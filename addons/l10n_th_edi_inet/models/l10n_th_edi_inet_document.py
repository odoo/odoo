# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models
from odoo.exceptions import UserError

from odoo.addons.l10n_th_edi_inet.utils import call_inet_api, download_inet_file

INET_NOT_FOUND_ERROR_CODES = ('ER019', 'AU045')
INET_DUPLICATE_ERROR_CODE = 'ER011'


class L10nThEdiInetDocument(models.AbstractModel):
    _name = 'l10n_th_edi_inet.document'
    _inherit = ['l10n_th_edi.document']
    _description = "Thai e-Tax Document Signed by INET"

    l10n_th_edi_inet_transaction_code = fields.Char(string="INET Transaction Code", copy=False, readonly=True)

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
            {'ServiceCode': 'S04'},
            files={
                'XMLContent': (f'{file_name}.xml', xml_content, 'application/xml'),
                'PDFContent': (f'{file_name}.pdf', self._l10n_th_edi_get_pdf_content(), 'application/pdf'),
            },
        )
        if error:
            self.write({'l10n_th_edi_state': 'unknown', 'l10n_th_edi_error': error})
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
                vals = {'l10n_th_edi_state': 'signed', 'l10n_th_edi_error': False}
        elif status == 'PC':
            vals = {'l10n_th_edi_state': 'processing', 'l10n_th_edi_error': self._l10n_th_edi_inet_format_error(response)}
        elif status == 'ER':
            vals = {'l10n_th_edi_state': 'error', 'l10n_th_edi_error': self._l10n_th_edi_inet_format_error(response)}
        else:
            vals = {'l10n_th_edi_state': 'unknown', 'l10n_th_edi_error': self.env._("Unexpected answer from INET: %s", response)}
        self.write(vals)
