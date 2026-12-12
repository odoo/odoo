# Part of Odoo. See LICENSE file for full copyright and licensing details.
import werkzeug

from odoo import Command, fields, models, api, _
from odoo.exceptions import ValidationError, UserError, AccessError


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    def _get_terminal_provider_selection(self):
        return super()._get_terminal_provider_selection() + [('stripe', 'Stripe')]

    # Stripe
    stripe_serial_number = fields.Char(help='[Serial number of the Stripe terminal], for example: WSC513105011295', copy=False)

    @api.model
    def _load_pos_data_fields(self, config):
        params = super()._load_pos_data_fields(config)
        params += ['stripe_serial_number']
        return params

    def _allowed_actions_in_self_order(self):
        return super()._allowed_actions_in_self_order() + ['stripe_connection_token', 'stripe_payment_intent', 'stripe_capture_payment']

    @api.constrains('stripe_serial_number')
    def _check_stripe_serial_number(self):
        for payment_method in self:
            if not payment_method.stripe_serial_number:
                continue
            existing_payment_method = payment_method._stripe_payment_methods_using([payment_method.stripe_serial_number])[:1]
            if existing_payment_method:
                raise ValidationError(_('Terminal %(terminal)s is already used on payment method %(payment_method)s.',
                     terminal=payment_method.stripe_serial_number, payment_method=existing_payment_method.display_name))

    def _stripe_payment_methods_using(self, serial_numbers):
        return self.search([('id', 'not in', self.ids), ('stripe_serial_number', 'in', serial_numbers)])

    def _get_stripe_payment_provider(self):
        company = self[:1].company_id or self.env.company
        Provider = self.env['payment.provider']
        providers = Provider.search([
            ('code', '=', 'stripe'),
            *Provider._check_company_domain(company),
        ])
        stripe_payment_provider = providers.filtered(lambda p: p.company_id == company)[:1] or providers[:1]

        if not stripe_payment_provider:
            raise UserError(_("Stripe payment provider for company %s is missing", company.name))

        return stripe_payment_provider

    @api.model
    def stripe_connection_token(self):
        self._stripe_check_access()

        return self.sudo()._get_stripe_payment_provider()._send_api_request('POST', 'terminal/connection_tokens')

    def _stripe_calculate_amount(self, amount):
        currency = self.journal_id.currency_id or self.company_id.currency_id
        return round(amount / currency.rounding)

    def _stripe_check_access(self):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("Do not have access to fetch token from Stripe"))

    def stripe_payment_intent(self, amount):
        self._stripe_check_access()

        # For Terminal payments, the 'payment_method_types' parameter must include
        # at least 'card_present' and the 'capture_method' must be set to 'manual'.
        currency = self.journal_id.currency_id or self.company_id.currency_id

        params = [
            ("currency", currency.name),
            ("amount", self._stripe_calculate_amount(amount)),
            ("payment_method_types[]", "card_present"),
            ("capture_method", "manual"),
        ]

        if currency.name == 'AUD' and self.company_id.country_code == 'AU':
            # See https://stripe.com/docs/terminal/payments/regional?integration-country=AU
            # This parameter overrides "capture_method": "manual" above.
            params.append(("payment_method_options[card_present][capture_method]", "manual_preferred"))
        elif currency.name == 'CAD' and self.company_id.country_code == 'CA':
            params.append(("payment_method_types[]", "interac_present"))

        return self.sudo()._get_stripe_payment_provider()._send_api_request('POST', 'payment_intents', data=params)

    def stripe_refund(self, payment_intent_id, amount):
        self._stripe_check_access()

        id_type = "payment_intent" if payment_intent_id.startswith("pi") else "charge"
        params = [
            (id_type, payment_intent_id),
            ("amount", self._stripe_calculate_amount(abs(amount))),
        ]

        try:
            return self.sudo()._get_stripe_payment_provider()._send_api_request("POST", "refunds", data=params)
        except ValidationError as error:
            return {"error": error}

    @api.model
    def stripe_capture_payment(self, paymentIntentId, amount=None):
        """Captures the payment identified by paymentIntentId.

        :param paymentIntentId: the id of the payment to capture
        :param amount: without this parameter the entire authorized
                       amount is captured. Specifying a larger amount allows
                       overcapturing to support tips.
        """
        self._stripe_check_access()

        endpoint = ('payment_intents/%s/capture') % (werkzeug.urls.url_quote(paymentIntentId))

        data = None
        if amount is not None:
            # No rounding values stored in a model method
            rounding = self.env.context.get('stripe_currency_rounding', 0.01)
            data = {
                "amount_to_capture": round(amount / rounding),
            }

        return self.sudo()._get_stripe_payment_provider()._send_api_request('POST', endpoint, data=data)

    def stripe_account_mcc(self):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("Do not have access to fetch the Stripe account"))

        account = self.sudo()._get_stripe_payment_provider()._send_api_request('GET', 'account')
        # Both business_profile and mcc can be null, see https://docs.stripe.com/api/accounts/object
        return (account.get('business_profile') or {}).get('mcc') or False

    def _stripe_get_readers(self, params):
        try:
            return self.sudo()._get_stripe_payment_provider()._send_api_request('GET', 'terminal/readers', params=params)['data']
        except ValidationError as error:
            raise UserError(_("Stripe connection failed: %s", error.args[0])) from error

    def action_stripe_detect_reader(self):
        self.check_access('write')
        self.ensure_one()
        registered = self._stripe_get_readers({'limit': 100})
        used_serials = set(self._stripe_payment_methods_using([reader['serial_number'] for reader in registered]).mapped('stripe_serial_number'))
        readers = [reader for reader in registered if reader['serial_number'] not in used_serials]
        if not readers:
            raise UserError(_("No available terminal found. Please register one on your Stripe account."))
        if len(readers) > 1:
            return self._stripe_open_reader_wizard(readers)
        self.stripe_serial_number = readers[0]['serial_number']
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _("Terminal %(name)s detected.", name=readers[0]['label'] or readers[0]['serial_number']),
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }

    def _stripe_open_reader_wizard(self, readers):
        wizard = self.env['pos.stripe.reader.wizard'].create({
            'payment_method_id': self.id,
            'line_ids': [
                Command.create({'serial_number': reader['serial_number'], 'name': reader['label']})
                for reader in readers
            ],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _("Select a Stripe Terminal"),
            'res_model': 'pos.stripe.reader.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_stripe_test_creds(self):
        self.ensure_one()
        self._stripe_check_access()
        if not self.stripe_serial_number:
            raise UserError(_("Please connect a Stripe terminal first."))
        is_simulated = self.stripe_serial_number == 'SIMULATOR'
        params = {'limit': 1} if is_simulated else {'limit': 1, 'serial_number': self.stripe_serial_number}
        readers = self._stripe_get_readers(params)

        if is_simulated:
            message, notification_type = _("Connected to Stripe (simulated terminal)."), 'success'
        elif readers:
            status = readers[0].get('status')
            message = _("Connected to Stripe. Terminal status: %s.", status)
            notification_type = 'success' if status == 'online' else 'warning'
        else:
            raise UserError(_("No terminal with serial number %s is registered on this Stripe account.", self.stripe_serial_number))

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'message': message, 'type': notification_type},
        }

    def action_stripe_key(self):
        res_id = self._get_stripe_payment_provider().id
        # Redirect
        return {
            'name': _('Stripe'),
            'res_model': 'payment.provider',
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_id': res_id,
        }
