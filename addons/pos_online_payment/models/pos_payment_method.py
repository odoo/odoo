# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, _, api, fields, models
from odoo.exceptions import ValidationError


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    online_payment_provider_ids = fields.Many2many('payment.provider', string="Allowed Providers", domain="[('is_published', '=', True)]")
    has_an_online_payment_provider = fields.Boolean(compute='_compute_has_an_online_payment_provider', readonly=True)
    type = fields.Selection(
        selection_add=[('online', 'Online')],
        ondelete={"online": "cascade"},
    )

    @api.model
    def _load_pos_data_read(self, records, config):
        read_records = super()._load_pos_data_read(records, config)

        for record in read_records:
            if record['type'] != 'online':
                continue

            pm = self.env['pos.payment.method'].browse(record['id']).exists()
            providers = pm._get_online_payment_providers().mapped('code') if pm else []
            record['_customer_required'] = bool(set(providers) & set(self._get_customer_required_providers_code()))
        return read_records

    def _get_online_payment_providers(self, pos_config_id=False, error_if_invalid=True):
        self.ensure_one()
        providers_sudo = self.sudo().online_payment_provider_ids
        if not providers_sudo:  # Empty = all published providers
            providers_sudo = self.sudo().env['payment.provider'].search([('is_published', '=', True)])

        if not pos_config_id:
            return providers_sudo

        config_currency = self.sudo().env['pos.config'].browse(pos_config_id).currency_id
        valid_providers = providers_sudo.filtered(lambda p: not p.journal_id.currency_id or p.journal_id.currency_id == config_currency)
        if error_if_invalid and len(providers_sudo) != len(valid_providers):
            raise ValidationError(_("All payment providers configured for an online payment method must use the same currency as the Sales Journal, or the company currency if that is not set, of the POS config."))
        return valid_providers

    @api.depends('type', 'online_payment_provider_ids')
    def _compute_has_an_online_payment_provider(self):
        for pm in self:
            if pm.type == 'online':
                pm.has_an_online_payment_provider = bool(pm._get_online_payment_providers())
            else:
                pm.has_an_online_payment_provider = False

    @api.constrains('config_ids', 'type')
    def _check_pos_config_online_payment(self):
        """ Check that each POS config has at most one online payment method,"""
        for pm in self.filtered(lambda p: p.type == 'online'):
            for config in pm.config_ids:
                other_online_pms = config.payment_method_ids.filtered(lambda other_pm: other_pm.type == 'online' and other_pm.id != pm.id)
                if other_online_pms:
                    raise ValidationError(_("The %s already has one online payment.", config.name))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('type', '') == 'online':
                self._force_online_payment_values(vals)
        return super().create(vals_list)

    def write(self, vals):
        if 'type' in vals and vals['type'] == 'online':
            self._force_online_payment_values(vals)
            return super().write(vals)

        opm = self.filtered(lambda p: p.type == 'online')
        not_opm = self - opm

        res = True
        if opm:
            forced_vals = vals.copy()
            self._force_online_payment_values(forced_vals, True)
            res = super(PosPaymentMethod, opm).write(forced_vals) and res
        if not_opm:
            res = super(PosPaymentMethod, not_opm).write(vals) and res

        return res

    @staticmethod
    def _force_online_payment_values(vals, if_present=False):
        if 'type' in vals:
            vals['type'] = 'online'

        disabled_fields_name = ('receivable_account_id', 'outstanding_account_id', 'journal_id', 'payment_provider', 'qr_code_method')
        if if_present:
            for name in disabled_fields_name:
                if name in vals:
                    vals[name] = False
            if 'payment_method_type' in vals:
                vals['payment_method_type'] = 'none'
        else:
            for name in disabled_fields_name:
                vals[name] = False
            vals['payment_method_type'] = 'none'

    def _get_provider_selection(self):
        if len(self) == 1 and self.type == 'online':
            return []
        return super()._get_provider_selection()

    @api.model
    def _get_or_create_online_payment_method(self, company_id, pos_config_id):
        """ Get the first online payment method compatible with the provided pos.config.
            If there isn't any, try to find an existing one in the same company and return it without adding the pos.config to it.
            If there is not, create a new one for the company and return it without adding the pos.config to it.
        """
        # Parameters are ids instead of a pos.config record because this method can be called from a web controller or internally
        payment_method_id = self.env['pos.payment.method'].search([('type', '=', 'online'), ('company_id', '=', company_id), ('config_ids', 'in', pos_config_id)], limit=1).exists()
        if not payment_method_id:
            payment_method_id = self.env['pos.payment.method'].search([('type', '=', 'online'), ('company_id', '=', company_id)], limit=1).exists()
            if not payment_method_id:
                payment_method_id = self.env['pos.payment.method'].create({
                    'name': _('Online Payment'),
                    'type': 'online',
                    'company_id': company_id,
                    'sequence': 3,
                })
                if not payment_method_id:
                    raise ValidationError(_(
                        "Could not create an online payment method (company_id=%(company_id)d, pos_config_id=%(pos_config_id)d)",
                        company_id=company_id,
                        pos_config_id=pos_config_id,
                    ))
        return payment_method_id

    @api.onchange('type')
    def _onchange_type(self):
        """Reset method to hide widget `pos_payment_provider_cards` in form view."""
        self.payment_method_type = 'none'

    def _get_customer_required_providers_code(self):
        return ['aps', 'flutterwave']

    def _create_online_payment_line_transfer(self, session):
        """
        Since online payments are created in another account receivable than
        the PoS one, we need to create a transfer journal entry to link them.

        The online payment creates:
          - Debit: Outstanding account
          - Credit: Payment provider receivable (destination_account_id)

        We create a transfer entry:
          - Debit: Payment provider receivable, reconciled with the online payment
          - Credit: POS receivable

        This allows reconciliation with the POS session closing entry payment_term
        lines. Only the online payments of the orders that are not invoiced are
        transferred, the invoiced ones are already reconciled with their invoice.
        """
        self.ensure_one()
        pos_payments = session.order_ids.filtered(
            lambda order: not order.is_singly_invoiced,
        ).payment_ids.filtered(lambda payment: payment.payment_method_id == self)
        return self._create_online_payment_lines(
            session,
            session._get_receivable_account(),
            session.config_id._default_partner(),
            pos_payments,
        )

    def _create_online_payment_lines(self, session, account, partner, pos_payments):
        """
        Online payments are created on the receivable account of the customer
        who paid, which can differ from the account or the partner of the PoS
        move they pay (e.g. the PoS receivable of the session closing entry, or
        an order invoiced to a customer after being paid without one).

        When it differs, a transfer entry moves each online payment to `account`
        and `partner`:

        - Debit: receivable of the online payment, reconciled with it
        - Credit: `account`, returned to be reconciled with the PoS move

        An online payment without journal entry (accounting installed and no
        outstanding account) has no receivable line yet: it is linked to the
        invoice like any customer payment, or its debit is left open for the
        bank reconciliation.
        """
        self.ensure_one()
        pos_payments = pos_payments.sudo()  # A PoS user may not read account.payment.
        account_payments = pos_payments.online_account_payment_id
        moveless_payments = account_payments.filtered(lambda payment: not payment.move_id)
        invoices = pos_payments.pos_order_id.account_move.filtered(lambda move: move.is_invoice())
        if invoices and moveless_payments:
            # The invoice is In Payment until the bank reconciliation of these payments.
            invoices.write({'matched_payment_ids': [Command.link(payment.id) for payment in moveless_payments]})
            moveless_payments = moveless_payments.browse()

        # Open receivable line of each online payment with a journal entry
        # (credit on the payer's receivable).
        counterpart_lines = self.env['account.move.line'].sudo().concat(
            account_payment._seek_for_lines()[1] for account_payment in account_payments
        ).filtered(lambda line: not line.reconciled)
        # Same account and partner as the PoS move line (e.g. an invoice paid by its
        # own customer): reconciled directly by the caller, no transfer needed.
        lines_to_transfer = counterpart_lines.filtered(
            lambda line: line.account_id != account
            or line.partner_id.commercial_partner_id != partner.commercial_partner_id,
        )
        if not lines_to_transfer and not moveless_payments:
            return counterpart_lines

        # (line to reconcile with the debit, debit account, payer, balance, amount_currency, currency)
        transfer_sources = [
            (line, line.account_id, line.partner_id, -line.balance, -line.amount_currency, line.currency_id)
            for line in lines_to_transfer
        ] + [
            (
                None,
                payment.destination_account_id,
                payment.partner_id,
                payment.currency_id._convert(payment.amount, payment.company_currency_id, payment.company_id, payment.date),
                payment.amount,
                payment.currency_id,
            )
            for payment in moveless_payments
        ]

        # One debit/credit pair per online payment, so each one keeps its payer
        # and is reconciled with its own transfer line.
        line_commands = []
        for _line, debit_account, payer, balance, amount_currency, currency in transfer_sources:
            line_commands += [
                Command.create({
                    "account_id": debit_account.id,
                    "partner_id": payer.id,
                    "balance": balance,
                    "amount_currency": amount_currency,
                    "currency_id": currency.id,
                    "name": _("Online Payment Transfer"),
                }),
                Command.create({
                    "account_id": account.id,
                    "partner_id": partner.id,
                    "balance": -balance,
                    "amount_currency": -amount_currency,
                    "currency_id": currency.id,
                    "name": _("POS Receivable Transfer"),
                }),
            ]
        debit_accounts = self.env["account.account"].union(source[1] for source in transfer_sources)
        transfer_move = self.env["account.move"].sudo().create({
            "move_type": "entry",
            "journal_id": session.config_id.journal_id.id,
            "ref": _(
                "Transfer Online payment %(account_name)s => %(pos_receivable_name)s",
                account_name=", ".join(debit_accounts.mapped("name")),
                pos_receivable_name=account.name,
            ),
            "line_ids": line_commands,
        })
        transfer_move._post()

        # Lines keep the order of the commands: even ones are the debits on the
        # payer side, odd ones the credits on `account`. Pairing by account would
        # fail when only the partner differs. The debit of a payment without
        # journal entry stays open for the bank reconciliation.
        transfer_lines = transfer_move.line_ids.sorted("id")
        for source, transfer_line in zip(transfer_sources, transfer_lines[0::2]):
            if line := source[0]:
                (line + transfer_line).reconcile()
        return (counterpart_lines - lines_to_transfer) + transfer_lines[1::2]

    def _create_payment_line(self, session, amount, account=None, message=None, partner=None, foreign_currency=None, amount_currency=None):
        if self.type == 'online':
            # Callers without the payments in context (e.g. pos_settle_due) keep the
            # session-wide transfer of _create_online_payment_line_transfer.
            # TODO master: receive the payments as an argument instead of the context.
            pos_payment_ids = self.env.context.get('pos_payment_ids')
            if pos_payment_ids is None:
                return self._create_online_payment_line_transfer(session)
            return self._create_online_payment_lines(
                session,
                account or session._get_receivable_account(),
                partner or session.config_id._default_partner(),
                self.env['pos.payment'].browse(pos_payment_ids),
            )
        return super()._create_payment_line(session, amount, account, message, partner, foreign_currency, amount_currency)
