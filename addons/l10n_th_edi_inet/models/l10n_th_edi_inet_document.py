# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from stdnum.th import tin

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import hash_sign, verify_hash_signed

from odoo.addons.l10n_th_edi_inet.utils import call_inet_api, download_inet_file

INET_NOT_FOUND_ERROR_CODES = ('ER019', 'AU045')
INET_DUPLICATE_ERROR_CODE = 'ER011'
INET_RD_STATES = {
    'B': 'sending',
    'W': 'in_review',
    'R': 'accepted',
    'E': 'failed',
}
INET_RD_STATUS_SCOPE = 'l10n_th_edi_inet_rd_status'


class L10nThEdiInetDocument(models.AbstractModel):
    _name = 'l10n_th_edi_inet.document'
    _inherit = ['l10n_th_edi.document']
    _description = "Thai e-Tax Document Signed by INET"

    l10n_th_edi_inet_transaction_code = fields.Char(string="INET Transaction Code", copy=False, readonly=True)
    l10n_th_edi_inet_retry_at = fields.Datetime(string="RD Status Retry At", copy=False, readonly=True)

    # -------------------------------------------------------------------------
    # SENDING
    # -------------------------------------------------------------------------

    def _l10n_th_edi_check(self, document_values):
        # EXTENDS 'l10n_th_edi.document'
        errors = super()._l10n_th_edi_check(document_values)
        if not self.company_id.sudo().l10n_th_edi_inet_authorization_code:
            errors.append(self.env._("Set the INET authorization code in the settings."))
        return errors

    def _l10n_th_edi_send(self):
        # EXTENDS 'l10n_th_edi.document'
        self.ensure_one()
        # INET may already hold this document: it must never be signed twice.
        if self.l10n_th_edi_state in ('processing', 'unknown') and self._l10n_th_edi_inet_fetch():
            return

        document_values = self._l10n_th_edi_get_document_values()
        if errors := self._l10n_th_edi_check(document_values):
            raise UserError("\n".join(errors))

        file_name = self._l10n_th_edi_get_file_name(document_values)
        xml_content = self._l10n_th_edi_get_xml(document_values)
        response, error = call_inet_api(
            self.company_id,
            '/service/etaxsigndocument',
            {'ServiceCode': 'S04', 'RdStatusCallbackURL': self._l10n_th_edi_inet_get_callback_url()},
            files={
                'XMLContent': (f'{file_name}.xml', xml_content, 'application/xml'),
                'PDFContent': (f'{file_name}.pdf', self._l10n_th_edi_get_pdf_content(), 'application/pdf'),
            },
        )
        if error:
            # A document sent again after an RD rejection still has the code of the rejected transaction.
            self.write({'l10n_th_edi_state': 'unknown', 'l10n_th_edi_error': error, 'l10n_th_edi_inet_transaction_code': False})
        else:
            self.l10n_th_edi_inet_transaction_code = response.get('status') != 'ER' and response.get('transactionCode')
            self._l10n_th_edi_inet_process_response(response, document_values)
            if self.l10n_th_edi_state == 'error':
                move = document_values['move']
                sent_at = fields.Datetime.now().strftime('%Y%m%d%H%M%S')
                self.env['ir.attachment'].create({
                    'name': f'{file_name}_{sent_at}.xml (refused)',
                    'raw': xml_content,
                    'mimetype': 'application/xml',
                    'res_model': move._name,
                    'res_id': move.id,
                })

    def _l10n_th_edi_inet_fetch(self):
        """ Update the document with what INET holds.

        :return: False if INET confirmed that it has no such document, so that it can be sent.
        """
        self.ensure_one()
        document_values = self._l10n_th_edi_get_document_values()
        if self.l10n_th_edi_inet_transaction_code:
            response, error = call_inet_api(self.company_id, '/getdocument/getdocumentstatus', {
                'TransactionCode': self.l10n_th_edi_inet_transaction_code,
            })
        else:
            # The answer to the sending was lost: look the document up by its number.
            response, error = call_inet_api(self.company_id, '/getdocument/getdocumentparams', {
                'InvoiceNumber': document_values['number'],
                'InvoiceDate': document_values['date'].strftime('%Y%m%d'),
            })
            if response.get('totalRecord'):
                # One pair of links per document found with that number.
                response = {**response, 'xmlURL': response['xmlURL'][0], 'pdfURL': response['pdfURL'][0]}
                # INET still holds the document the RD rejected: finding only that one means the new one never arrived.
                rejected_file = self.l10n_th_edi_xml_file_id
                if rejected_file:
                    xml_content, error = download_inet_file(self.env, response['xmlURL'])
                    if xml_content == rejected_file.raw.content:
                        return False
        if error:
            self.l10n_th_edi_error = error
            return True
        if response.get('errorCode') in INET_NOT_FOUND_ERROR_CODES:
            return False
        self._l10n_th_edi_inet_process_response(response, document_values, found_by_number=not self.l10n_th_edi_inet_transaction_code)
        return True

    def _l10n_th_edi_inet_format_error(self, response):
        return f"[{response.get('errorCode')}] {response.get('errorMessage')}"

    def _l10n_th_edi_inet_process_response(self, response, document_values, found_by_number=False):
        """ Update the document from INET's answer to a sending or a status request: save the signed
        files and mark it signed, or keep the error.

        :param found_by_number: the answer comes from a lookup by number, so its document may not be ours.
        """
        status = response.get('status')
        if response.get('errorCode') == INET_DUPLICATE_ERROR_CODE:
            # INET already holds a document with this number, and returns its signed files.
            status, found_by_number = 'OK', True
        if status == 'OK':
            xml_content, error = download_inet_file(self.env, response.get('xmlURL'))
            if not error:
                pdf_content, error = download_inet_file(self.env, response.get('pdfURL'))
            if error:
                # The document is signed, and its status gives new download links.
                vals = {'l10n_th_edi_state': 'processing', 'l10n_th_edi_error': error}
            elif found_by_number and not self._l10n_th_edi_is_same_document(xml_content, document_values):
                vals = {
                    'l10n_th_edi_state': 'error',
                    'l10n_th_edi_error': self.env._("INET holds another document numbered %s.", document_values['number']),
                }
            else:
                self._l10n_th_edi_save_signed_files(xml_content, pdf_content, document_values)
                vals = {'l10n_th_edi_state': 'signed', 'l10n_th_edi_error': False, 'l10n_th_edi_rd_state': 'waiting'}
        elif status == 'PC':
            vals = {'l10n_th_edi_state': 'processing', 'l10n_th_edi_error': self._l10n_th_edi_inet_format_error(response)}
        elif status == 'ER':
            vals = {'l10n_th_edi_state': 'error', 'l10n_th_edi_error': self._l10n_th_edi_inet_format_error(response)}
        else:
            vals = {'l10n_th_edi_state': 'unknown', 'l10n_th_edi_error': self.env._("Unexpected answer from INET: %s", response)}
        self.write(vals)

    # -------------------------------------------------------------------------
    # RD STATUS
    # -------------------------------------------------------------------------

    def _l10n_th_edi_inet_get_callback_url(self):
        """ INET calls this URL when the RD status of the document changes. Its token identifies the document. """
        token = hash_sign(self.sudo().env, INET_RD_STATUS_SCOPE, [self._name, self.id])
        return f'{self.get_base_url()}/l10n_th_edi_inet/rd_status/{token}'

    @api.model
    def _l10n_th_edi_inet_get_document_from_token(self, token):
        try:
            document_ref = verify_hash_signed(self.sudo().env, INET_RD_STATUS_SCOPE, token)
        except ValueError:
            return None
        if document_ref:
            model_name, document_id = document_ref
            return self.env[model_name].sudo().browse(document_id).exists()
        return None

    def _l10n_th_edi_inet_update_rd_state(self, response):
        """ Update the RD status from INET's webhook or status answer, which carry the same values. """
        if rd_state := INET_RD_STATES.get(response.get('rd_status_code')):
            log_rejection = rd_state == 'failed' and self.l10n_th_edi_rd_state != 'failed'
            self.write({
                'l10n_th_edi_rd_state': rd_state,
                'l10n_th_edi_error': rd_state == 'failed' and response.get('rd_error_message'),
            })
            if log_rejection:
                document_values = self._l10n_th_edi_get_document_values()
                document_values['move']._message_log(
                    body=self.env._(
                        "The submission of e-Tax document %(number)s to the RD failed: %(message)s",
                        number=document_values['number'],
                        message=response.get('rd_error_message'),
                    ),
                    # The webhook runs as the public user.
                    author_id=self.env.ref('base.partner_root').id if self.env.user.share else None,
                )

    def _l10n_th_edi_inet_fetch_rd_state(self):
        self.ensure_one()
        response, error = call_inet_api(self.company_id, '/option-service/document-status-rd', {
            'taxid': tin.compact(self.company_id.vat or ''),
            'transaction_code': self.l10n_th_edi_inet_transaction_code,
        }, as_json=True)
        if error or response.get('status') == 'ER':
            self.l10n_th_edi_error = error or self._l10n_th_edi_inet_format_error(response)
        else:
            self._l10n_th_edi_inet_update_rd_state(response.get('result', {}))

    def action_l10n_th_edi_inet_update_rd_state(self):
        for document in self:
            document._l10n_th_edi_inet_fetch_rd_state()

    @api.model
    def _cron_l10n_th_edi_inet_update_rd_states(self):
        """ Fallback for the webhooks that did not reach Odoo. """
        documents = self.search([
            ('l10n_th_edi_rd_state', 'in', ('waiting', 'sending', 'in_review')),
            # A document found at INET by its number has no transaction code to follow.
            ('l10n_th_edi_inet_transaction_code', '!=', False),
            # Out of time, the cron runs again at once: skip the documents it just checked.
            '|', ('l10n_th_edi_inet_retry_at', '=', False), ('l10n_th_edi_inet_retry_at', '<=', fields.Datetime.now()),
        ])
        self.env['ir.cron']._commit_progress(remaining=len(documents))
        for document in documents:
            document._l10n_th_edi_inet_fetch_rd_state()
            document.l10n_th_edi_inet_retry_at = fields.Datetime.now() + timedelta(hours=1)
            if not self.env['ir.cron']._commit_progress(1):
                break
