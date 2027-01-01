import logging

from base64 import b64encode
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import str2bool

from odoo.addons.account.models.company import PEPPOL_DEFAULT_COUNTRIES, PEPPOL_LIST
from odoo.addons.account_edi_proxy_client.models.account_edi_proxy_user import AccountEdiProxyError

_logger = logging.getLogger(__name__)


class AccountMoveSend(models.AbstractModel):
    _inherit = 'account.move.send'

    @api.model
    def _get_default_sending_method(self, move) -> str:
        # EXTENDS 'account'
        preferred_method = move.commercial_partner_id.with_company(move.company_id).invoice_sending_method
        company_registered_on_peppol = move.company_id.account_peppol_proxy_state not in ('not_registered', 'in_verification')
        if (
            company_registered_on_peppol
            and not preferred_method
            and self._is_applicable_to_move('peppol', move)
            and any(country in PEPPOL_DEFAULT_COUNTRIES for country in move.commercial_partner_id.mapped('country_id.code'))
        ):
            return 'peppol'
        return super()._get_default_sending_method(move)

    @api.model
    def _get_default_sending_settings(self, move, from_cron=False, **custom_settings):
        # EXTENDS 'account' - an invoice that is only reported still has to reach the customer another way
        if 'sending_methods' not in custom_settings and self._is_peppol_reported_by_default(move):
            preferred_method = move.commercial_partner_id.with_company(move.company_id).invoice_sending_method
            custom_settings['sending_methods'] = [preferred_method if preferred_method not in (False, 'peppol') else 'email', 'peppol']
        return super()._get_default_sending_settings(move, from_cron=from_cron, **custom_settings)

    @api.model
    def _generate_and_send_invoices(self, moves, from_cron=False, allow_raising=True, allow_fallback_pdf=False, **custom_settings):
        # EXTENDS 'account'
        self._refresh_peppol_tax_reported_partners(moves)
        return super()._generate_and_send_invoices(moves, from_cron=from_cron, allow_raising=allow_raising, allow_fallback_pdf=allow_fallback_pdf, **custom_settings)

    # -------------------------------------------------------------------------
    # ALERTS
    # -------------------------------------------------------------------------

    def _get_peppol_what_is_peppol_alert(self, moves, moves_data, relevant_moves):
        any_moves_french = bool(relevant_moves.company_id.filtered(lambda c: c._peppol_is_french_company()))
        install_pdp_action = False  # Only set if we should install the PDP module
        if any_moves_french:
            pdp_info = self.env['res.config.settings']._get_pdp_module_info()
            name = self.env._("Why should I use French E-Invoicing ?")
            action_text = pdp_info['module_name']
            if not pdp_info['is_installed']:
                install_pdp_action = pdp_info['action']
        else:
            name = self.env._("Why should I use Peppol?")
            action_text = self.env._("Why should you use it?")

        if install_pdp_action:
            action = install_pdp_action
        else:
            action = {
                'name': name,
                'type': 'ir.actions.client',
                'tag': 'account_peppol.what_is_peppol',
                'target': 'new',
                'context': {
                    'footer': False,
                    'dialog_size': 'medium',
                    'action_on_activate': self.action_what_is_peppol_activate(moves),
                },
            }
        return {
            'level': 'info',
            'action_text': action_text,
            'action': action,
        }

    def _get_peppol_what_is_peppol_message(self, companies, moves, relevant_moves):
        if relevant_moves.company_id.filtered(lambda c: c._peppol_is_french_company()):
            return self.env._("To use the Approved Platform for French E-Invoicing, install the module")
        return self.env._("You can send this invoice electronically via Peppol.")

    def _get_peppol_partner_want_peppol_message(self, partners, relevant_moves):
        if relevant_moves.company_id.filtered(lambda c: c._peppol_is_french_company()):
            return self.env._("To use the Approved Platform for French E-Invoicing, install the module")
        return self.env._("%s has requested electronic invoices reception on Peppol.", partners.display_name)

    def _get_peppol_what_is_pdp_message(self, companies, moves, relevant_moves):
        return self.env._("To use the Approved Platform for French E-Invoicing, install the module")

    def _get_alerts(self, moves, moves_data):
        # EXTENDS 'account'
        def peppol_partner(moves):
            return moves.partner_id.commercial_partner_id

        def filter_peppol_state(moves, states):
            return peppol_partner(moves.filtered(
                lambda m: self.env['res.partner'].with_company(m.company_id)._get_peppol_verification_state(
                    peppol_partner(m).peppol_endpoint,
                    peppol_partner(m).peppol_eas,
                    moves_data[m]['invoice_edi_format']) in states))

        alerts = super()._get_alerts(moves, moves_data)
        # Check for invalid peppol partners.
        peppol_moves = moves.filtered(lambda m: 'peppol' in moves_data[m]['sending_methods'])
        invalid_partners = filter_peppol_state(peppol_moves, ['not_valid_format'])
        if invalid_partners and not 'account_edi_ubl_cii_configure_partner' in alerts:
            alerts['account_peppol_warning_partner'] = {
                'message': _("Customer is on Peppol but did not enable receiving documents."),
                'action_text': _("View Partner(s)"),
                'action': invalid_partners._get_records_action(name=_("Check Partner(s)")),
            }
        not_peppol_moves = moves.filtered(lambda m: 'peppol' not in moves_data[m]['sending_methods'])
        info_always_on_countries = {'BE', 'FI', 'LU', 'LV', 'NL', 'NO', 'SE', 'SK', 'FR'}
        can_send = self.env['account_edi_proxy_client.user']._get_can_send_domain()
        moves_not_sent_peppol = moves.filtered(lambda m: not m.peppol_is_sent)
        any_moves_not_sent_peppol = bool(moves_not_sent_peppol)
        what_is_peppol_alert = self._get_peppol_what_is_peppol_alert(moves, moves_data, moves_not_sent_peppol)
        always_on_companies = moves.company_id.filtered(
            lambda c: c.country_code in info_always_on_countries and c.account_peppol_proxy_state not in can_send
        )
        if always_on_companies and any_moves_not_sent_peppol and not filter_peppol_state(moves, ['not_valid', 'not_verified']):
            alerts.pop('account_edi_ubl_cii_configure_company', False)
            alerts['account_peppol_what_is_peppol'] = {
                'message': self._get_peppol_what_is_peppol_message(always_on_companies, moves, moves_not_sent_peppol),
                **what_is_peppol_alert,
            }
        elif (
            (peppol_not_selected_partners := filter_peppol_state(not_peppol_moves, ['valid']))
            and any_moves_not_sent_peppol
            and any(code in PEPPOL_DEFAULT_COUNTRIES for code in peppol_partner(moves).mapped('country_id.code'))
            and len(peppol_not_selected_partners) == 1  # Check for not peppol partners that are on the network
        ):
            alerts['account_peppol_partner_want_peppol'] = {
                'message': self._get_peppol_partner_want_peppol_message(peppol_not_selected_partners, moves_not_sent_peppol),
                **what_is_peppol_alert,
            }
        elif (
            not str2bool(self.env['ir.config_parameter'].sudo().get_param("account_peppol.disable_pdp_warning", False), default=False)
            and (french_non_pdp_companies := moves.company_id.filtered(
                 lambda company: company._peppol_is_french_company() and company._get_peppol_proxy_type() != 'pdp'
             ))
        ):
            alerts['l10n_fr_pdp_what_is_pdp'] = {
                'message': self._get_peppol_what_is_pdp_message(french_non_pdp_companies, moves, moves),
                **what_is_peppol_alert,
            }
        return alerts

    # -------------------------------------------------------------------------
    # SENDING METHODS
    # -------------------------------------------------------------------------

    def _can_peppol_report(self, move):
        return (
            not move.peppol_is_sent
            and move._is_peppol_tax_reported()
            and move.company_id.account_peppol_proxy_state in self.env['account_edi_proxy_client.user']._get_can_send_domain()
            and self._is_applicable_to_company('peppol', move.company_id)
        )

    def _is_peppol_reported_by_default(self, move):
        return move._is_peppol_report_only() and self._can_peppol_report(move)

    def _refresh_peppol_tax_reported_partners(self, moves):
        """ The customer may have joined Peppol since the last check: the invoice must then be delivered, not only reported. """
        for partner, company in moves.filtered(self._can_peppol_report).grouped(lambda m: (m.commercial_partner_id, m.company_id)):
            if partner.with_company(company).peppol_verification_state != 'valid':
                partner.button_account_peppol_check_partner_endpoint(company=company)

    def _get_peppol_document_params(self, partner, invoice, invoice_data):
        edi_user = invoice.company_id.account_peppol_edi_user
        if not edi_user:
            return None, None

        if invoice_data.get('ubl_cii_xml_attachment_values'):
            xml_file = invoice_data['ubl_cii_xml_attachment_values']['raw']
            filename = invoice_data['ubl_cii_xml_attachment_values']['name']
        elif invoice.ubl_cii_xml_id and not invoice.peppol_is_sent:
            xml_file = invoice.ubl_cii_xml_id.raw
            filename = invoice.ubl_cii_xml_id.name
        else:
            invoice.peppol_move_state = 'error'
            builder = invoice.partner_id.commercial_partner_id._get_edi_builder(invoice_data['invoice_edi_format'])
            invoice_data['error'] = self.env._(
                "Errors occurred while creating the EDI document (format: %s):",
                builder._description
            )
            return None, None

        if invoice.invoice_pdf_report_id and self._needs_ubl_postprocessing(invoice_data):
            self._postprocess_invoice_ubl_xml(invoice, invoice_data)
            xml_file = invoice_data['ubl_cii_xml_attachment_values']['raw']
            filename = invoice_data['ubl_cii_xml_attachment_values']['name']

        if len(xml_file) > 64000000:
            invoice_data['error'] = self.env._(
                "Invoice %(invoice_name)s exceeds the size limit of 64 MB to be sent via %(network_name)s.",
                invoice_name=invoice.name,
                network_name=invoice.company_id._get_einvoicing_network_name(),
            )
            return None, None

        document = {
            'filename': filename,
            'receiver': f"{partner.peppol_eas}:{partner.peppol_endpoint}",
            'ubl': b64encode(xml_file).decode(),
        }

        return edi_user, document

    def _get_default_invoice_edi_format(self, move, **kwargs) -> str:
        # EXTENDS 'account' - default on bis3 if Peppol is set but no format on the partner
        invoice_edi_format = super()._get_default_invoice_edi_format(move, **kwargs)
        if 'peppol' in kwargs.get('sending_methods', {}):
            return move.partner_id.with_company(move.company_id)._get_peppol_edi_format()
        return invoice_edi_format

    def _get_mail_layout(self):
        # EXTENDS 'account'
        # TODO remove the fallback in master
        if self.env.ref('account_peppol.mail_notification_layout_with_responsible_signature_and_peppol',
                        raise_if_not_found=False):
            return 'account_peppol.mail_notification_layout_with_responsible_signature_and_peppol'
        return super()._get_mail_layout()

    def _do_peppol_pre_send(self, moves):
        if len(moves.company_id) == 1:
            can_send = self.env['account_edi_proxy_client.user']._get_can_send_domain()
            if moves.company_id.account_peppol_proxy_state not in can_send:
                registration_wizard = self.env['peppol.registration'].create({'company_id': moves.company_id.id})
                return registration_wizard._action_open_peppol_form(reopen=False)

        for move in moves:
            if move.peppol_move_state in ('ready', False):
                move.peppol_move_state = 'to_send'

    def _is_applicable_to_company(self, method, company):
        # EXTENDS 'account'
        if method == 'peppol':
            return company.country_code in PEPPOL_LIST and company.account_peppol_proxy_state != 'rejected'
        else:
            return super()._is_applicable_to_company(method, company)

    def _is_applicable_to_move(self, method, move, **move_data):
        # EXTENDS 'account'
        if method == 'peppol':
            partner = move.partner_id.commercial_partner_id.with_company(move.company_id)
            invoice_edi_format = move_data.get('invoice_edi_format') or partner._get_peppol_edi_format()

            partner.button_account_peppol_check_partner_endpoint(company=move.company_id)
            if partner.peppol_verification_state != 'valid' and partner.peppol_endpoint and partner.peppol_eas in ('0208', '9925'):
                # only for BE participants
                inverse_eas = '9925' if partner.peppol_eas == '0208' else '0208'
                inverse_endpoint = f'BE{partner.peppol_endpoint}' if partner.peppol_eas == '0208' else partner.peppol_endpoint[2:]
                if (
                    not partner._build_error_peppol_endpoint(inverse_eas, inverse_endpoint)
                    and partner._get_peppol_verification_state(inverse_endpoint, inverse_eas, invoice_edi_format) == 'valid'
                ):
                    partner.write({
                        'peppol_eas': inverse_eas,
                        'peppol_endpoint': inverse_endpoint,
                    })
                    partner.button_account_peppol_check_partner_endpoint(company=move.company_id)

            result = all([
                self._is_applicable_to_company(method, move.company_id),
                partner.peppol_verification_state == 'valid',
                move.company_id.account_peppol_proxy_state != 'rejected',
                move._need_ubl_cii_xml(invoice_edi_format) or move.ubl_cii_xml_id and not move.peppol_is_sent,
            ])
            return result
        else:
            return super()._is_applicable_to_move(method, move, **move_data)

    def _hook_if_errors(self, moves_data, allow_raising=True):
        # EXTENDS 'account'
        # to update `peppol_move_state` as `error` to show users that something went wrong
        # because those moves that failed XML/PDF files generation are not sent via Peppol
        moves_failed_file_generation = self.env['account.move']
        for move, move_data in moves_data.items():
            if 'peppol' in move_data['sending_methods'] and move_data.get('blocking_error'):
                moves_failed_file_generation |= move

        moves_failed_file_generation.peppol_move_state = 'error'

        res = super()._hook_if_errors(moves_data, allow_raising=allow_raising)

        # The customer must still get an invoice that could not be reported.
        if not_reported := {
            move: move_data
            for move, move_data in moves_data.items()
            if 'peppol' in move_data['sending_methods'] and move._is_peppol_report_only()
        }:
            for move_data in not_reported.values():
                move_data.pop('ubl_cii_xml_attachment_values', None)  # not saved, to generate it again on the next try
            # The PDF is not generated when the XML failed
            without_pdf = {
                move: move_data
                for move, move_data in not_reported.items()
                if not move.invoice_pdf_report_id and not move_data.get('pdf_attachment_values')
            }
            self._prepare_invoice_pdf_report(without_pdf)
            for move, move_data in without_pdf.items():
                self._hook_invoice_document_after_pdf_report_render(move, move_data)
            self._link_invoice_documents({move: move_data for move, move_data in not_reported.items() if not move.invoice_pdf_report_id})
            self._hook_if_success(not_reported)
        return res

    def _call_web_service_after_invoice_pdf_render(self, invoices_data):
        # EXTENDS 'account'
        super()._call_web_service_after_invoice_pdf_render(invoices_data)

        params_per_edi_user = {}
        invoices_data_peppol_per_edi_user = {}
        to_lock_peppol_invoices = self.env['account.move']
        for invoice, invoice_data in invoices_data.items():
            partner = invoice.partner_id.commercial_partner_id.with_company(invoice.company_id)
            if 'peppol' in invoice_data['sending_methods']:
                report_only = invoice_data['peppol_report_only'] = invoice._is_peppol_report_only()
                network_name = invoice.company_id._get_einvoicing_network_name()
                if not partner.peppol_eas or not partner.peppol_endpoint:
                    invoice.peppol_move_state = 'error'
                    invoice_data['error'] = _(
                        'The partner is missing their %(identifier_name)s.',
                        identifier_name=invoice.company_id._get_einvoicing_identifier_name(),
                    )
                    continue

                if (
                    not report_only
                    and (peppol_verification_state := self.env['res.partner']
                        .with_context(check_self_billing_support=invoice._is_exportable_as_self_invoice())
                        .with_company(invoice.company_id)
                        ._get_peppol_verification_state(partner.peppol_endpoint, partner.peppol_eas, invoice_data['invoice_edi_format'])
                    ) != 'valid'
                ):
                    invoice.peppol_move_state = 'error'
                    if peppol_verification_state == 'not_valid_format':
                        invoice_data['error'] = _(
                            'The partner has indicated it does not accept this document type, so you cannot send this invoice via %(network_name)s.',
                            network_name=network_name,
                        )
                    else:
                        invoice_data['error'] = _('Please verify partner configuration in partner settings.')
                    continue

                if not report_only and not self._is_applicable_to_move('peppol', invoice, **invoice_data):
                    continue

                edi_user, document = self._get_peppol_document_params(partner, invoice, invoice_data)
                if not edi_user or not document:
                    continue

                params = params_per_edi_user.setdefault(edi_user, {'documents': []})
                params['documents'].append(document)

                invoices_data_peppol = invoices_data_peppol_per_edi_user.setdefault(edi_user, {})
                invoices_data_peppol[invoice] = invoice_data
                to_lock_peppol_invoices |= invoice

        if not params_per_edi_user:
            return

        if not self.env['res.company']._with_locked_records(to_lock_peppol_invoices, allow_raising=False):
            _logger.error('Failed to lock invoices for Peppol sending')
            return

        for edi_user, params in params_per_edi_user.items():
            invoices_data_peppol = invoices_data_peppol_per_edi_user[edi_user]
            try:
                self._send_peppol_documents(invoices_data_peppol, edi_user, params)
            except UserError as e:
                if not any(invoice_data['peppol_report_only'] for invoice_data in invoices_data_peppol.values()):
                    raise
                # The customers who are not reachable must still get their invoice another way
                for invoice, invoice_data in invoices_data_peppol.items():
                    invoice.peppol_move_state = 'error'
                    invoice_data['error'] = str(e)

        if self._can_commit():
            self._cr.commit()

    def _send_peppol_documents(self, invoices_data_peppol, edi_user, params):
        try:
            response = edi_user._call_peppol_proxy(
                endpoint=edi_user._get_peppol_proxy_endpoint('1/send_document'),
                params=params,
            )
        except AccountEdiProxyError as e:
            for invoice, invoice_data in invoices_data_peppol.items():
                invoice.peppol_move_state = 'error'
                invoice_data['error'] = e.message
        else:
            if response.get('error'):
                # at the moment the only error that can happen here is ParticipantNotReady error
                for invoice, invoice_data in invoices_data_peppol.items():
                    invoice.peppol_move_state = 'error'
                    invoice_data['error'] = response['error']['message']
            else:
                # the response only contains message uuids,
                # so we have to rely on the order to connect peppol messages to account.move
                attachments_linked_message = self._get_peppol_attachments_linked_message(edi_user)
                attachments_not_linked_message = _("Some attachments could not be sent with the XML:")
                for message, (invoice, invoice_data) in zip(response['messages'], invoices_data_peppol.items()):
                    invoice.peppol_message_uuid = message['message_uuid']
                    invoice.peppol_move_state = 'processing'
                    attachments_linked, attachments_not_linked = self._get_ubl_available_attachments(
                        invoice_data.get('mail_attachments_widget', []),
                        invoice_data['invoice_edi_format']
                    )
                    if attachments_not_linked:
                        invoice._message_log(body=attachments_not_linked_message, attachment_ids=attachments_not_linked.mapped('id'))

                    # the pdf/xml values only exist when they were just generated, if the invoice was
                    # already sent another way before, fallback on the ones linked to the invoice
                    base_attachments = []
                    for key, existing_attachment in (
                        ('pdf_attachment_values', invoice.invoice_pdf_report_id),
                        ('ubl_cii_xml_attachment_values', invoice.ubl_cii_xml_id),
                    ):
                        if invoice_data.get(key):
                            base_attachments.append((invoice_data[key]['name'], invoice_data[key]['raw']))
                        elif existing_attachment:
                            base_attachments.append((existing_attachment.name, existing_attachment.raw))

                    attachments_embedded = [
                        (attachment.name, attachment.raw)
                        for attachment in attachments_linked
                    ] + base_attachments

                    if invoice_data['peppol_report_only']:
                        body_message = self.env._(
                            "Sent to %(tax_authority)s only. The customer is not registered on %(network_name)s.",
                            tax_authority=invoice.company_id._get_einvoicing_tax_authority_name(),
                            network_name=invoice.company_id._get_einvoicing_network_name(),
                        )
                    else:
                        body_message = attachments_linked_message
                    new_message = invoice.with_context(no_new_invoice=True, no_document=True).message_post(
                        body=body_message,
                        attachments=attachments_embedded
                    )

                    if new_message.attachment_ids.ids:
                        self.env.cr.execute("UPDATE ir_attachment SET res_id = NULL WHERE id IN %s", [tuple(new_message.attachment_ids.ids)])
                        new_message.attachment_ids.invalidate_recordset(['res_id', 'res_model'], flush=False)
                        new_message.attachment_ids.write({
                            'res_model': new_message._name,
                            'res_id': new_message.id,
                        })
                self.env.ref('account_peppol.ir_cron_peppol_get_message_status')._trigger(at=fields.Datetime.now() + timedelta(minutes=5))

    def _get_peppol_attachments_linked_message(self, edi_user):
        return _("The invoice has been sent to the Peppol Access Point. The following attachments were sent with the XML:")

    def action_what_is_peppol_activate(self, moves):
        companies = moves.company_id
        can_send = self.env['account_edi_proxy_client.user']._get_can_send_domain()
        if len(companies) == 1 and companies.account_peppol_proxy_state not in can_send:
            action = self.env['peppol.registration']._action_open_peppol_form()
            action['context'].update({
                'active_model': 'account.move',
                'active_ids': moves.ids,
                'dialog_size': 'medium',
            })
            return action
        else:
            return moves.action_send_and_print()
