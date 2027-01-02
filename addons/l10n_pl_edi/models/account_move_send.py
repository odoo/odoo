import logging
from time import sleep

from odoo import fields, models

from odoo.addons.l10n_pl_edi.exceptions import KSeFUnavailableError
from odoo.addons.l10n_pl_edi.tools.ksef_api_service import KsefApiService

_logger = logging.getLogger(__name__)


class AccountMoveSend(models.AbstractModel):
    _inherit = 'account.move.send'

    def _get_all_extra_edis(self):
        res = super()._get_all_extra_edis()
        res.update({
            'pl_ksef': {
                'label': self.env._("by KSeF (e-Faktura)"),
                'is_applicable': lambda move: (
                    move.company_id.country_code == 'PL'
                    and move.company_id.l10n_pl_edi_register
                ),
                'help': self.env._('Send the electronic invoice to the Polish National e-Invoicing System (KSeF).'),
            }
        })
        return res

    def _get_alerts(self, moves, moves_data):
        # EXTENDS 'account'
        alerts = super()._get_alerts(moves, moves_data)

        pl_moves = moves.filtered(lambda move:
            'pl_ksef' in moves_data[move]['extra_edis']
            or moves_data[move]['invoice_edi_format'] == 'fa3_pl'
        )
        if it_alerts := pl_moves._l10n_pl_edi_check_mandatory_fields():
            alerts.update(**it_alerts)

        partners_with_long_phone = (pl_moves.company_id.partner_id | pl_moves.commercial_partner_id).filtered(
            lambda partner: partner.phone and not self.env['account.move']._l10n_pl_edi_get_phone(partner.phone)
        )
        if partners_with_long_phone:
            alerts['l10n_pl_edi_phone_too_long'] = {
                'level': 'warning',
                'message': self.env._(
                    "The phone number of %(partners)s is longer than 16 characters: it will not be sent to KSeF.",
                    partners=", ".join(partners_with_long_phone.mapped('display_name')),
                ),
                'action_text': self.env._("View Partner(s)"),
                'action': partners_with_long_phone._get_records_action(name=self.env._("Check Partner(s) Phone(s)")),
            }

        return alerts

    def _hook_invoice_document_before_pdf_report_render(self, invoice, invoice_data):
        # EXTENDS 'account'
        super()._hook_invoice_document_before_pdf_report_render(invoice, invoice_data)
        if 'pl_ksef' not in invoice_data.get('extra_edis', ()) or invoice.l10n_pl_edi_status:
            return
        if errors := invoice._l10n_pl_edi_check_mandatory_fields():
            invoice_data['error'] = {
                'error_title': self.env._("Errors occurred while creating the e-invoice file:"),
                'errors': [error['message'] for error in errors.values()],
            }

    def _call_web_service_before_invoice_pdf_render(self, invoices_data):
        super()._call_web_service_before_invoice_pdf_render(invoices_data)

        def set_error(moves, error_message):
            for move in moves:
                invoices_data[move]['error'] = {
                    'error_title': self.env._("Error when sending invoices to the KSeF"),
                    'errors': [error_message],
                }

        def is_ksef(move):
            return 'pl_ksef' in invoices_data[move].get('extra_edis', []) and not move.l10n_pl_edi_status

        def handle_ksef_unavailable(move, error, xml_content=None, session_id=None):
            try:
                with self.env.cr.savepoint():
                    if move._l10n_pl_edi_handle_ksef_unavailable(error, xml_content=xml_content, session_id=session_id):
                        return
            except Exception as hook_error:  # noqa: BLE001
                error = hook_error
            set_error(move, str(error))

        moves_by_company = self.env['account.move'].union(*invoices_data).filtered(is_ksef).grouped('company_id')
        for company, moves in moves_by_company.items():

            service = KsefApiService(company)
            try:
                service.open_ksef_session()
            except KSeFUnavailableError as error:
                for move in moves:
                    if move.invoice_date > fields.Date.context_today(self) or not self.env['res.company']._with_locked_records(move, allow_raising=False):
                        set_error(move, str(error))
                    else:
                        handle_ksef_unavailable(move, error)
                continue
            except Exception as errors:  # noqa: BLE001
                set_error(moves, str(errors))
                continue

            for move in moves:

                if move.invoice_date > fields.Date.context_today(self):
                    set_error(move, self.env._("The move was skipped because it is future-dated"))
                    continue

                try:
                    self.env['res.company']._with_locked_records(move)
                    xml_content = move._l10n_pl_edi_render_xml()
                    xml_content = xml_content.encode('utf-8')
                    response_data = service.send_invoice(xml_content)
                    l10n_pl_edi_ref = response_data.get('referenceNumber')

                    move.write({
                        'l10n_pl_edi_status': 'sent',
                        'l10n_pl_edi_ref': l10n_pl_edi_ref,
                        'l10n_pl_edi_session_id': move.company_id.sudo().l10n_pl_edi_session_id,
                        'l10n_pl_edi_header': False,
                        'l10n_pl_edi_attachment_id': self.env['ir.attachment'].sudo().create({
                            'description': self.env._('KSeF Sent Invoice XML'),
                            'name': f"FA3-{move.name.replace('/', '_')}.xml",
                            'type': 'binary',
                            'mimetype': 'application/xml',
                            'raw': xml_content,
                            'res_id': move.id,
                            'res_model': move._name,
                            'res_field': 'l10n_pl_edi_attachment_file',
                        }).id,
                    })
                    move.sudo().with_context(no_new_invoice=True).message_post(
                        body=self.env._("The KSeF XML has been attached."),
                        attachment_ids=move.l10n_pl_edi_attachment_id.ids,
                    )
                    move.invalidate_recordset(fnames=['l10n_pl_edi_attachment_id', 'l10n_pl_edi_attachment_file'])

                except KSeFUnavailableError as error:
                    # KSeF may have received the invoice: keep the sent XML and its session to find it again.
                    handle_ksef_unavailable(
                        move, error,
                        xml_content=xml_content,
                        session_id=move.company_id.sudo().l10n_pl_edi_session_id,
                    )
                except Exception as errors:  # noqa: BLE001
                    set_error(move, str(errors))

            if self._can_commit():
                self.env.cr.commit()

        # Check the status already
        if moves_by_company:
            self._l10n_pl_edi_try_status_fetch_from_ksef(invoices_data)

    def _l10n_pl_edi_try_status_fetch_from_ksef(self, invoices_data):
        moves_to_update = self.env['account.move'].union(*invoices_data).filtered(lambda m: m.l10n_pl_edi_ref and not m.l10n_pl_edi_number)
        attempts = 5
        while attempts > 0 and moves_to_update:
            sleep(2)  # We sleep first as it always fails on the first iteration
            updated = self.env['account.move']

            for move in moves_to_update:
                move.action_l10n_pl_edi_update_invoice_status()
                if move.l10n_pl_edi_status != 'sent':
                    updated |= move
                else:
                    # If a move failed, it's probably too early for all moves, not just this one, and we're going to sleep anyways. Therefore we break.
                    break

            moves_to_update -= updated
            attempts -= 1

        if moves_to_update:

            for move in moves_to_update:
                invoices_data[move]['error'] = {
                    'error_title': self.env._("Warning: KSeF status check failed"),
                    'errors': [self.env._(
                        "The invoice was successfully sent to KSeF but the status check failed and will be retried later,"
                        " 'Check Sending' to retry immediately.",
                    )],
                }

            self.env.ref('l10n_pl_edi.cron_auto_checks_the_polish_invoice_status')._trigger()
