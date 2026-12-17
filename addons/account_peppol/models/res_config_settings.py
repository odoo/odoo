# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models, modules, tools
from odoo.exceptions import UserError, ValidationError, RedirectWarning

from odoo.addons.account_edi_proxy_client.models.account_edi_proxy_user import AccountEdiProxyError
from odoo.addons.account_edi_ubl_cii.models.account_edi_common import EAS_MAPPING
from odoo.addons.account_peppol.tools.demo_utils import handle_demo

# at the moment, only European countries are accepted
ALLOWED_COUNTRIES = set(EAS_MAPPING.keys()) - {'AU', 'SG', 'NZ'}


class EndpointAlreadyRegisteredError(UserError):
    """Raised when endpoint is already registered on the network."""


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    account_peppol_edi_user = fields.Many2one(
        comodel_name='account_edi_proxy_client.user',
        string='EDI user',
        compute='_compute_account_peppol_edi_user',
    )
    account_peppol_contact_email = fields.Char(related='company_id.account_peppol_contact_email', readonly=False)
    account_peppol_eas = fields.Selection(related='company_id.peppol_eas', readonly=False)
    account_peppol_edi_identification = fields.Char(related='account_peppol_edi_user.edi_identification')
    account_peppol_endpoint = fields.Char(related='company_id.peppol_endpoint', readonly=False)
    account_peppol_endpoint_warning = fields.Char(
        string="Warning",
        compute="_compute_account_peppol_endpoint_warning",
    )
    account_peppol_migration_key = fields.Char(related='company_id.account_peppol_migration_key', readonly=False)
    account_peppol_phone_number = fields.Char(related='company_id.account_peppol_phone_number', readonly=False)
    account_peppol_proxy_state = fields.Selection(related='company_id.account_peppol_proxy_state', readonly=False)
    account_peppol_purchase_journal_id = fields.Many2one(related='company_id.peppol_purchase_journal_id', readonly=False, domain="[('type', '=', 'purchase'), ('company_id', 'parent_of', company_id)]")
    account_peppol_verification_code = fields.Char(related='account_peppol_edi_user.peppol_verification_code', readonly=False)
    is_account_peppol_participant = fields.Boolean(
        string='Use PEPPOL',
        related='company_id.is_account_peppol_participant', readonly=False,
        help='Register as a PEPPOL user',
    )
    account_peppol_edi_mode = fields.Selection(
        selection=[('demo', 'Demo'), ('test', 'Test'), ('prod', 'Live')],
        compute='_compute_account_peppol_edi_mode',
        inverse='_inverse_account_peppol_edi_mode',
        readonly=False,
    )
    account_peppol_mode_constraint = fields.Selection(
        selection=[('demo', 'Demo'), ('test', 'Test'), ('prod', 'Live')],
        compute='_compute_account_peppol_mode_constraint',
        help="Using the config params, this field specifies which edi modes may be selected from the UI"
    )
    peppol_use_parent_company = fields.Boolean(compute='_compute_peppol_use_parent_company')

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        res = super().fields_get(allfields, attributes)

        proxy_state = res.get('account_peppol_proxy_state')
        if proxy_state and ('sender', 'Can send but not receive') not in proxy_state.get('selection', []):
            company_proxy_state_field = self.env['res.company']._fields['account_peppol_proxy_state']
            self.env['ir.model.fields'].invalidate_model(['selection_ids'])
            self.env['ir.model.fields.selection']._update_selection(
                'res.company', 'account_peppol_proxy_state', company_proxy_state_field.selection,
            )
            self.env.registry.clear_cache()
            res = super().fields_get(allfields, attributes)

        return res

    # -------------------------------------------------------------------------
    # HELPER METHODS
    # -------------------------------------------------------------------------

    def _call_peppol_proxy(self, endpoint, params=None, edi_user=None):
        if not edi_user:
            edi_user = self.company_id.account_edi_proxy_client_ids.filtered(lambda u: u.proxy_type in self.env['account_edi_proxy_client.user']._get_peppol_proxy_types())

        return edi_user._call_peppol_proxy(endpoint, params=params)

    def _peppol_deregister(self):
        edi_user = self.account_peppol_edi_user
        company = edi_user.company_id or self.company_id
        if edi_user and company.account_peppol_proxy_state not in ('not_registered', 'rejected'):
            try:
                edi_user._make_request(edi_user._get_server_url() + edi_user._get_peppol_proxy_endpoint('1/cancel_peppol_registration'))
            except AccountEdiProxyError as e:
                # if user no longer exists, we can consider it deregistered
                if e.code not in ['client_gone', 'no_such_user_found']:
                    raise
        # even if edi proxy user doesn't exist, we still need to ensure registration_state = 'not_registered'
        company._reset_peppol_configuration()

    def _use_parent_connection(self, company):
        for parent_company in company.parent_ids[::-1][1:]:
            if all((
                parent_company.sudo().account_edi_proxy_client_ids.filtered(lambda u: u.proxy_type in self.env['account_edi_proxy_client.user']._get_peppol_proxy_types()),  # `sudo` needed otherwise empty from no access right
                parent_company.peppol_eas == company.peppol_eas,
                parent_company.peppol_endpoint == company.peppol_endpoint,
            )):
                return True

        return False

    # -------------------------------------------------------------------------
    # ONCHANGE METHODS
    # -------------------------------------------------------------------------

    @api.onchange('account_peppol_endpoint')
    def _onchange_account_peppol_endpoint(self):
        if self.account_peppol_endpoint:
            self.account_peppol_endpoint = ''.join(char for char in self.account_peppol_endpoint if not char.isspace())

    # -------------------------------------------------------------------------
    # COMPUTE METHODS
    # -------------------------------------------------------------------------
    @api.depends('is_account_peppol_eligible', 'account_peppol_edi_user')
    def _compute_account_peppol_mode_constraint(self):
        mode_constraint = self.env['ir.config_parameter'].sudo().get_param('account_peppol.mode_constraint')
        trial_param = self.env['ir.config_parameter'].sudo().get_param('saas_trial.confirm_token')
        self.account_peppol_mode_constraint = trial_param and 'demo' or mode_constraint or 'prod'

    @api.depends('is_account_peppol_eligible', 'account_peppol_edi_user')
    def _compute_account_peppol_edi_mode(self):
        for config in self:
            config.account_peppol_edi_mode = config.company_id._get_peppol_edi_mode()

    def _inverse_account_peppol_edi_mode(self):
        for config in self:
            if not config.account_peppol_edi_user and config.account_peppol_edi_mode:
                self.env['ir.config_parameter'].sudo().set_param('account_peppol.edi.mode', config.account_peppol_edi_mode)
                return

    @api.depends("company_id.account_edi_proxy_client_ids")
    def _compute_account_peppol_edi_user(self):
        for config in self:
            config.account_peppol_edi_user = config.company_id.account_edi_proxy_client_ids.filtered(
                lambda u: u.proxy_type in self.env['account_edi_proxy_client.user']._get_peppol_proxy_types())

    @api.depends('account_peppol_eas', 'account_peppol_endpoint')
    def _compute_account_peppol_endpoint_warning(self):
        for config in self:
            if (
                not config.account_peppol_eas
                or config.company_id._check_peppol_endpoint_number(warning=True)
            ):
                config.account_peppol_endpoint_warning = False
            else:
                config.account_peppol_endpoint_warning = _("The endpoint number might not be correct. "
                                                           "Please check if you entered the right identification number.")

    @api.depends('account_peppol_edi_user', 'company_id.peppol_eas', 'company_id.peppol_endpoint')
    def _compute_peppol_use_parent_company(self):
        self.peppol_use_parent_company = False
        for config in self:
            if config.account_peppol_edi_user:
                for parent_company in config.company_id.parent_ids[::-1][1:]:
                    if all((
                            config.company_id.peppol_eas,
                            config.company_id.peppol_endpoint,
                            config.company_id.peppol_eas == parent_company.peppol_eas,
                            config.company_id.peppol_endpoint == parent_company.peppol_endpoint,
                    )):
                        config.peppol_use_parent_company = True
                        break

    # -------------------------------------------------------------------------
    # BUSINESS ACTIONS
    # -------------------------------------------------------------------------

    def _ensure_pdp_not_sent_through_peppol(self):
        self.ensure_one()
        if self.account_peppol_eas != '0225':
            return

        # We use an explicit search instead of `_get` because `_get_id` is cached
        # via ormcache in 17.0 and will not return accurate results after `base.action_view_base_module_update`.
        # This issue is resolved in 18.0.
        pdp_module = self.env['ir.module.module'].search([('name', '=', 'l10n_fr_pdp')], limit=1)
        if pdp_module and pdp_module.state != 'installed':
            redirect_action = pdp_module._get_records_action()
            message = _(
                "If you want to register for the French e-invoicing, first install the PDP module: France - E-Invoicing (Approved Platform).",
            )
            redirect_button_text = _("Install module")
        else:
            redirect_action = self.env.ref('base.action_view_base_module_update').id
            message = _(
                "If you want to register for the French e-invoicing, first install the PDP module: France - E-Invoicing (Approved Platform).\n"
                "The module was not found. Please update the available apps first.",
            )
            redirect_button_text = _("Update Apps List")

        raise RedirectWarning(
                message=message,
                action=redirect_action,
                button_text=redirect_button_text,
            )

    @handle_demo
    def button_create_peppol_proxy_user(self):
        """
        The first step of the Peppol onboarding.
        - Creates an EDI proxy user on the iap side, then the client side
        - Calls /activate_participant to mark the EDI user as peppol user
        - If endpoint is already on Peppol, can register as sender-only after explicit confirmation
        """
        # DEPRECATED, USE button_register_with_kyc
        self.ensure_one()
        self._ensure_pdp_not_sent_through_peppol()
        company = self.company_id

        if self.account_peppol_proxy_state != 'not_registered':
            raise UserError(_('Cannot register a user with a %s application', self.account_peppol_proxy_state))

        blocking_proxy_types = set(self.env['account_edi_proxy_client.user']._get_peppol_proxy_types()) - {'peppol'}
        blocking_user = self.company_id.account_edi_proxy_client_ids.filtered(lambda u: u.proxy_type in blocking_proxy_types)
        if blocking_user:
            blocking_proxy_type = dict(blocking_user._fields['proxy_type']._description_selection(self.env))[blocking_user[:1].proxy_type]
            raise UserError(_("A connection to '%s' already exists.", blocking_proxy_type))

        if not self.account_peppol_phone_number:
            raise ValidationError(_("Please enter a mobile number to verify your application."))
        if not self.account_peppol_contact_email:
            raise ValidationError(_("Please enter a primary contact email to verify your application."))

        edi_proxy_client = self.env['account_edi_proxy_client.user']
        edi_identification = edi_proxy_client._get_proxy_identification(company, 'peppol')

        recovered_edi_users = self.env['account_edi_proxy_client.user']._try_recover_peppol_proxy_users(company, peppol_identifier=edi_identification)
        if recovered_edi_users:
            return

        company.partner_id._check_peppol_eas()

        if self._use_parent_connection(company):
            edi_user = edi_proxy_client.sudo()._register_proxy_user(company, 'peppol', self.account_peppol_edi_mode)

            if not tools.config['test_enable'] and not modules.module.current_test:
                self.env.cr.commit()

            self._call_peppol_proxy(
                endpoint=edi_user._get_peppol_proxy_endpoint('1/register_sender'),
                params={'company_details': edi_user._get_company_details()},
                edi_user=edi_user,
            )

            self.account_peppol_proxy_state = 'sender'

            return

        participant_info = company.partner_id._check_peppol_participant_exists(edi_identification, check_company=True)
        should_offer_sender_only = bool(participant_info and not self.account_peppol_migration_key)

        if should_offer_sender_only and not self.env.context.get('account_peppol_register_sender_only'):
            error_msg = _(
                "A participant with these details has already been registered on the network. "
                "If you continue, Odoo will register this company as sender only."
            )

            if isinstance(participant_info, str):
                error_msg += _("The Peppol service that is used is likely to be %s.", participant_info)
            raise EndpointAlreadyRegisteredError(error_msg)

        edi_user = edi_proxy_client.sudo()._register_proxy_user(company, 'peppol', self.account_peppol_edi_mode)

        # if there is an error when activating the participant below,
        # the client side is rolled back and the edi user is deleted on the client side
        # but remains on the proxy side.
        # it is important to keep these two in sync, so commit before activating.
        if not tools.config['test_enable'] and not modules.module.current_test:
            self.env.cr.commit()

        self.account_peppol_proxy_state = 'not_verified'
        if should_offer_sender_only:
            self._call_peppol_proxy(
                endpoint=edi_user._get_peppol_proxy_endpoint('1/register_sender'),
                params={'company_details': edi_user._get_company_details()},
                edi_user=edi_user,
            )
            self.account_peppol_proxy_state = 'sender'
        else:
            params = {
                'migration_key': self.account_peppol_migration_key,
                'company_details': edi_user._get_company_details(),
                'supported_identifiers': list(edi_user._get_peppol_supported_document_types()),
            }

            self._call_peppol_proxy(
                endpoint=edi_user._get_peppol_proxy_endpoint('1/activate_participant'),
                params=params,
                edi_user=edi_user,
            )
        # once we sent the migration key over, we don't need it
        # but we need the field for future in case the user decided to migrate away from Odoo
        self.account_peppol_migration_key = False

    @handle_demo
    def button_create_peppol_proxy_user_sender_only(self):
        self.ensure_one()
        return self.with_context(account_peppol_register_sender_only=True).button_register_with_kyc()

    def _check_mandatory_peppol_user_data(self):
        self.ensure_one()
        if not self.account_peppol_contact_email or not self.account_peppol_phone_number:
            raise ValidationError(_("Contact email and mobile number are required."))

    @handle_demo
    def button_update_peppol_user_data(self):
        """
        Action for the user to be able to update their contact details any time
        Calls /update_user on the iap server
        """
        self.ensure_one()

        self._check_mandatory_peppol_user_data()

        params = {
            'update_data': {
                **({'peppol_phone_number': self.account_peppol_phone_number} if self.account_peppol_phone_number else {}),
                'peppol_contact_email': self.account_peppol_contact_email,
            }
        }

        self._call_peppol_proxy(
            endpoint=self.account_peppol_edi_user._get_peppol_proxy_endpoint('1/update_user'),
            params=params,
        )

    def button_send_peppol_verification_code(self):
        """
        Request user verification via SMS
        Calls the /send_verification_code to send the 6-digit verification code
        """
        self.ensure_one()

        # update contact details in case the user made changes
        self.button_update_peppol_user_data()

        self._call_peppol_proxy(
            endpoint=self.account_peppol_edi_user._get_peppol_proxy_endpoint('1/send_verification_code'),
            params={'message': _("Your Peppol activation code in Odoo is")},
        )
        self.account_peppol_proxy_state = 'sent_verification'

    def button_check_peppol_verification_code(self):
        """
        Calls /verify_phone_number to compare user's input and the
        code generated on the IAP server
        """
        self.ensure_one()

        if len(self.account_peppol_verification_code) != 6:
            raise ValidationError(_("The verification code should contain six digits."))

        self._call_peppol_proxy(
            endpoint=self.account_peppol_edi_user._get_peppol_proxy_endpoint('1/verify_phone_number'),
            params={'verification_code': self.account_peppol_verification_code},
        )
        self.account_peppol_proxy_state = 'pending'
        self.account_peppol_verification_code = False
        # in case they have already been activated on the IAP side
        self.env.ref('account_peppol.ir_cron_peppol_get_participant_status')._trigger()

    def button_cancel_peppol_registration(self):
        """
        Sets the peppol registration to not_registered
        - If the user is active on the SMP, we can't just cancel it.
          They have to request a migration key using the `button_migrate_peppol_registration` action
          or deregister.
        - 'not_registered', 'rejected' proxy states mean that canceling the registration
          makes no sense, so we don't do it
        - Calls the IAP server first before setting the state as not_registered on the client side,
          in case they've been activated on the IAP side in the meantime
        """
        self.ensure_one()
        # check if the participant has been already registered
        self.account_peppol_edi_user._peppol_get_participant_status()
        if not tools.config['test_enable'] and not modules.module.current_test:
            self.env.cr.commit()

        if self.account_peppol_proxy_state == 'active':
            raise UserError(_("Can't cancel an active registration. Please request a migration or deregister instead."))

        self._peppol_deregister()

    @handle_demo
    def button_migrate_peppol_registration(self):
        """
        If the user is active, they need to request a migration key, generated on the IAP server.
        The migration key is then displayed in Peppol settings.
        Currently, reopening after migrating away is not supported.
        """
        raise UserError(_("This feature is deprecated. Contact odoo support if you need a migration key."))

    @handle_demo
    def button_deregister_peppol_participant(self):
        """
        Deregister the edi user from Peppol network
        """
        self.ensure_one()

        edi_user = self.account_peppol_edi_user
        if not edi_user:
            self.company_id._reset_peppol_configuration()
            return

        proxy_state = None
        try:
            # call _make_request directly because _peppol_get_participant_status()
            # is cron-safe and swallows AccountEdiProxyError.
            proxy_user = edi_user._make_request(edi_user._get_server_url() + edi_user._get_peppol_proxy_endpoint('1/participant_status'))
            proxy_state = proxy_user.get('peppol_state')
        except AccountEdiProxyError as e:
            # If user no longer exists on IAP side, don't try to fetch docs/statuses (they will fail).
            if e.code not in ['client_gone', 'no_such_user_found']:
                raise
        if proxy_state == 'active':
            # fetch all documents and message statuses before deregistration
            # so that the invoices are acknowledged
            self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
            self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()
            if not tools.config['test_enable'] and not modules.module.current_test:
                self.env.cr.commit()

        self._peppol_deregister()

    @handle_demo
    def button_peppol_reset_to_sender(self):
        """Reset the participant back to sender and deregister it from the SMP."""
        self.ensure_one()

        if self.account_peppol_proxy_state == 'active':
            # fetch all documents and message statuses before unregistering from receiver role
            # so that the invoices are acknowledged
            self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
            self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()
            if not tools.config['test_enable'] and not modules.module.current_test:
                self.env.cr.commit()

        if self.account_peppol_proxy_state != 'sender':
            self._call_peppol_proxy(endpoint=self.account_peppol_edi_user._get_peppol_proxy_endpoint('1/unregister_to_sender'))

        self.account_peppol_proxy_state = 'sender'
        self.account_peppol_migration_key = False
        return True

    @handle_demo
    def button_peppol_register_sender_as_receiver(self):
        """Promote a sender-only connection back to receiver flow."""
        self.ensure_one()

        if self.account_peppol_proxy_state != 'sender':
            raise UserError(_('Only sender-only connections can be reactivated for reception.'))

        edi_user = self.account_peppol_edi_user
        self._call_peppol_proxy(
            endpoint=edi_user._get_peppol_proxy_endpoint('1/register_sender_as_receiver'),
            params={
                'supported_identifiers': list(edi_user._get_peppol_supported_document_types()),
            },
        )

        connection_status = self._call_peppol_proxy(endpoint=edi_user._get_peppol_proxy_endpoint('2/participant_status'))
        connection_state = connection_status.get('peppol_state')

        if connection_state == 'sender':
            raise UserError(_(
                "A receiver connection is already registered for this participant. "
                "Please deregister that receiver connection first."
            ))

        if connection_state == 'receiver':
            self.account_peppol_proxy_state = 'active'
        else:
            self.account_peppol_proxy_state = 'pending'

        self.account_peppol_migration_key = False
        self.env.ref('account_peppol.ir_cron_peppol_get_participant_status')._trigger()
        return True

    def _get_peppol_proxy_type(self):
        self.ensure_one()
        return self.account_peppol_edi_user.proxy_type

    def action_open_peppol_form(self):
        # There is no form / wizard for peppol registration in 17.0 (only in 18.0+)
        return self.button_register_with_kyc()

    def button_peppol_reregister(self):
        self.ensure_one()
        if self.country_code == 'FR' and self.env['ir.module.module']._get('l10n_fr_pdp').state != 'installed':
            raise UserError(_("Please install the 'France - E-Invoicing (Approved Platform)' module (l10n_fr_pdp) first"))
        self.button_deregister_peppol_participant()
        self.company_id._reset_peppol_configuration()
        return self.action_open_peppol_form()

    def button_register_with_kyc(self):
        self.ensure_one()
        self._ensure_pdp_not_sent_through_peppol()
        company = self.company_id

        if self.account_peppol_proxy_state != 'not_registered':
            raise UserError(_('Cannot register a user with a %s application', self.account_peppol_proxy_state))

        edi_proxy_client = self.env['account_edi_proxy_client.user']
        blocking_proxy_types = set(edi_proxy_client._get_peppol_proxy_types()) - {'peppol'}
        blocking_user = company.account_edi_proxy_client_ids.filtered(lambda u: u.proxy_type in blocking_proxy_types)
        if blocking_user:
            blocking_proxy_type = dict(blocking_user._fields['proxy_type']._description_selection(self.env))[blocking_user[:1].proxy_type]
            raise UserError(_("A connection to '%s' already exists.", blocking_proxy_type))

        self._check_mandatory_peppol_user_data()
        company.partner_id._check_peppol_eas()

        edi_identification = edi_proxy_client._get_proxy_identification(company, 'peppol')
        recovered_edi_users = edi_proxy_client._try_recover_peppol_proxy_users(company, peppol_identifier=edi_identification)
        if recovered_edi_users:
            return {'type': 'ir.actions.client', 'tag': 'reload'}

        participant_info = (
            not self._use_parent_connection(company)
            and company.partner_id._check_peppol_participant_exists(edi_identification, check_company=True)
        )
        if (
            participant_info
            and not self.account_peppol_migration_key
            and not self.env.context.get('account_peppol_register_sender_only')
        ):
            error_msg = _(
                "A participant with these details has already been registered on the network. "
                "If you continue, Odoo will register this company as sender only."
            )

            if isinstance(participant_info, str):
                error_msg += _("The Peppol service that is used is likely to be %s.", participant_info)
            raise EndpointAlreadyRegisteredError(error_msg)

        # archive before can_connect because _get_peppol_edi_mode() reads the active user
        edi_proxy_client.sudo().search([
            ('company_id', '=', company.id),
            ('proxy_type', '=', 'peppol'),
        ]).active = False
        edi_proxy_client.flush_model(['active'])

        authorization_url = self.env['res.company']._peppol_select_kyc_url(
            company._peppol_can_connect(edi_identification.lower())
        )

        if authorization_url:
            # redirect to IAP KYC link (that will redirect back to here thru callback)
            return {'type': 'ir.actions.act_url', 'url': authorization_url, 'target': 'self'}

        company._peppol_create_connection(edi_identification.lower())  # no auth, IAP will authorize connection directly
        return {'type': 'ir.actions.client', 'tag': 'reload'}
