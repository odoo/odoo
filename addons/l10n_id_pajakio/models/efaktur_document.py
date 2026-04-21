import logging

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import split_every

_logger = logging.getLogger(__name__)

UPDATE_CRON_BATCH_SIZE = 10


class EfakturDocument(models.Model):
    _inherit = "l10n_id_efaktur_coretax.document"

    document_type = fields.Selection(
        [
            ('coretax', 'Coretax'),
            ('pajakio', 'Pajak.io'),
        ],
        string="Document Type",
        default="coretax",
    )

    l10n_id_pajakio_transaction_id = fields.Char(
        string="Pajak.io Transaction ID",
        readonly=True,
        copy=False,
        help="Unique identifier of transaction to create invoice in Pajak.io",
    )
    l10n_id_pajakio_transaction_url = fields.Char(
        string="Pajak.io Document URL",
        readonly=True,
        copy=False,
        help="URL to access the receipt of DJP approval of the submitted invoice in Pajak.io",
    )
    l10n_id_pajakio_invoice_number = fields.Char(
        string="Pajak.io Invoice Number",
        readonly=True,
        copy=False,
        help="Invoice number assigned by DJP for the submitted invoices in Pajak.io",
    )
    l10n_id_pajakio_status = fields.Selection(
        selection=[
            ("draft", "Draft"),
            ("waiting", "Waiting For Approval"),
            ("approved", "Approved"),
            ('rejected', "Rejected"),
            ("cancel", "Cancelled"),
        ],
        string="Pajak.io Invoice Status",
        readonly=True,
        copy=False,
        help="Status of submitted invoices in Pajak.io",
        tracking=True,
    )
    l10n_id_pajakio_reject_reason = fields.Text(
        string="Pajak.io Rejected Reason",
        readonly=True,
        copy=False,
        help="When DJP rejects an invoice submitted via pajak.io, they will provide a reason",
    )
    l10n_id_pajakio_file = fields.Binary(
        string="Pajak.io File",
        copy=False,
        readonly=True,
        export_string_translation=False,
    )
    l10n_id_pajakio_cancel_reason = fields.Char(string="Reason for Cancellation")

    @api.constrains('document_type', 'invoice_ids')
    def _check_only_one_invoice(self):
        # Might remove in the future when Pajak.io supports batch operations
        for document in self:
            if document.document_type == 'pajakio' and len(document.invoice_ids) > 1:
                raise ValidationError(self.env._("A Pajak.io e-Faktur document can only be linked to a single invoice."))

    def _l10n_id_pajakio_prepare_line_payload(self, line_val):
        """ Build one 'barangJasa' entry from a line of vals['lines'] (see _l10n_id_coretax_build_invoice_line_vals) """
        idr = self.env.ref('base.IDR')
        price = float(line_val['Price'])
        tax_base = float(line_val['TaxBase'])
        other_tax_base = float(line_val['OtherTaxBase'])
        return {
            "jenis": "JASA" if line_val['Opt'] == "B" else "BARANG",
            "kode": line_val['Code'],
            "nama": line_val['Name'],
            "jumlah": line_val['Qty'],
            "kodeSatuan": line_val['Unit'],
            "harga": price,
            "totalHarga": idr.round(price * line_val['Qty']),
            "diskon": float(line_val['TotalDiscount']),
            "tarifPpn": line_val['VATRate'],
            "dpp": tax_base,
            # DJP requires dppLain == dpp unless the DPP Nilai Lain flag is set
            "cekDppLain": idr.compare_amounts(other_tax_base, tax_base) != 0,
            "dppLain": other_tax_base,
            "ppn": float(line_val['VAT']),
            "tarifPpnbm": line_val['STLGRate'],
            "ppnbm": float(line_val['STLG']),
        }

    def _prepare_invoice_payload_pajakio(self):
        """ Prepare the JSON data that will be used when sending invoice data to Pajak.io """

        self.ensure_one()
        invoice = self.invoice_ids
        if not invoice:
            raise ValidationError(self.env._("Unable to prepare e-Faktur data: no invoice linked to this document"))

        vals = {}
        invoice._l10n_id_coretax_build_invoice_vals(vals)

        base_lines, _remaining = invoice._l10n_id_coretax_dispatch_negative_lines()
        for base_line in base_lines:
            base_line['record']._l10n_id_coretax_build_invoice_line_vals(vals, base_line)

        document_type_mapping = {
            "TIN": "NPWP",
            "National ID": "NIK",
            "Passport": "PASPOR",
            "Other ID": "LAINNYA",
        }

        document = document_type_mapping.get(vals["BuyerDocument"], "NIK")
        idr = self.env.ref('base.IDR')
        lines = [
            self._l10n_id_pajakio_prepare_line_payload(line_val)
            for line_val in vals['lines']
        ]
        return {
            "autoUploadDjp": True,
            "pengganti": False,
            "noInvoice": vals["RefDesc"],
            "kdJenisTransaksi": 'TD.003' + vals['TrxCode'],
            "keteranganTambahan": {
                "kode": vals["AddInfo"],
                "nomorDokumenPendukung": vals["CustomDoc"],
            },
            "lawanTransaksi": {
                "identityType": document,
                "identityValue": vals["BuyerDocumentNumber"] if document != "NPWP" else vals["BuyerTin"],
                "nitku": vals["BuyerIDTKU"],
                "nama": vals["BuyerName"],
                "alamatJalan": vals["BuyerAdress"],
                "kodeNegara": vals["BuyerCountry"],
            },
            "masaPajak": invoice.invoice_date.strftime("%m"),
            "tahunPajak": invoice.invoice_date.strftime("%Y"),
            "tanggalFaktur": vals["TaxInvoiceDate"],
            "barangJasa": lines,
            "totalDpp": idr.round(sum(line['dpp'] for line in lines)),
            "totalDppLain": idr.round(sum(line['dppLain'] for line in lines)),
            "totalPpn": idr.round(sum(line['ppn'] for line in lines)),
            "totalPpnbm": idr.round(sum(line['ppnbm'] for line in lines)),
            "terminPembayaran": {
                "type": "NORMAL",
            },
            "penandatangan": {
                "nama": invoice.company_id.name,
                "npwp": invoice.company_id.vat,
                "jabatan": "Penandatangan",
                "kota": invoice.company_id.city,
                "passphrase": invoice.company_id.name,
            },
            "pembuatFaktur": {
                "npwp": invoice.company_id.vat,
                "nama": invoice.company_id.name,
            },
        }

    def _l10n_id_pajakio_send(self, json_content):
        """ Send invoice JSON payload to IAP, which will create an invoice in Pajak.io """

        self.ensure_one()
        response = self.env['iap.account'].with_company(self.company_id)._l10n_id_pajakio_iap_connect(
            {"invoice_payload": json_content},
            "/api/pajakio/1/create_invoice",
            include_account_token=True,
        )

        if 'error' in response:
            return response['error']

        data = response.get('data')
        self.l10n_id_pajakio_transaction_id = data.get('transactionId')
        self.l10n_id_pajakio_status = 'draft'
        return None

    def _l10n_id_pajakio_send_multi(self, payload_map):
        """ Create invoices in Pajak.io for every document in `self` (all must belong to
        the same company, mirroring `_l10n_id_pajakio_update_status`). Will use `_l10n_id_pajakio_send`
        if there is only a single document involved.
        The response will be one of the following:
        1. The API call failed:
            {'error': 'some error message'}
        2.The API call succeeded and actually returned a result
            {'data': {
                'invoice_number_1': {'transactionId': 'some_id'},
                'invoice_number_2': {'transactionId': 'some_id'},
                'invoice_number_3': {'error': 'some error message', 'transactionId': None},
            }}
        """
        if not self:
            return {}
        if len(self) == 1:
            if error := self._l10n_id_pajakio_send(payload_map[self]):
                return {self: error}
            return {}

        company = self.company_id
        response = self.env['iap.account'].with_company(company)._l10n_id_pajakio_iap_connect(
            {"invoice_payloads": [payload_map[document] for document in self]},
            "/api/pajakio/1/create_invoices",
            include_account_token=True,
        )
        # means there's some error unrelated to response from API call, so tag all invoices with same error
        if 'error' in response:
            return dict.fromkeys(self, response['error'])

        results = response.get('data', {})
        errors = {}
        for document in self:
            result = results.get(payload_map[document]['noInvoice']) or {}
            transaction_id = result.get('transactionId')
            if not transaction_id:
                errors[document] = result.get('error') or self.env._("No response received from Pajak.io for this invoice")
                continue
            document.l10n_id_pajakio_transaction_id = transaction_id
            document.l10n_id_pajakio_status = 'draft'
        return errors

    def _l10n_id_pajakio_update_status(self):
        """ Updating the status of invoice submission on Pajak.io platform.

        Can be called on several documents at once (they must belong to the same company),
        one IAP call is made per transaction to keep a consistent predictable timeout.
        Returns  {document: error} of the documents whose status could not be fetched. """

        if len(self.company_id) > 1:
            raise UserError(self.env._("All documents must belong to be the same company to be updated altogether"))

        # collecting errors from all transations
        errors = {}
        for document in self.filtered(lambda doc: doc.l10n_id_pajakio_transaction_id):
            response = self.env['iap.account'].with_company(self.company_id)._l10n_id_pajakio_iap_connect(
                {"transaction_ids": [document.l10n_id_pajakio_transaction_id]},
                "/api/pajakio/1/update",
            )
            if 'error' in response:
                errors[document] = response['error']
                continue

            invoice_response = (response.get('data') or {}).get(document.l10n_id_pajakio_transaction_id) or {}
            response_status = invoice_response.get('status')

            # transactions that are absent from the response or failed to be fetched have no
            # invoice data, so handle it and move on to the next transaction
            if not invoice_response or response_status == "missing":
                document.message_post(body=self.env._("This invoice is not found in Pajak.io"))
                continue
            if response_status == "error":
                reason = invoice_response.get("error")
                document.message_post(body=self.env._("The update failed with the following response: %(reason)s", reason=reason))
                continue

            invoice_data = invoice_response.get('data') or {}

            # "canceled" invoices are not reflected on the status but instead "jenisFaktur" (invoice type)
            if invoice_data.get('jenisFaktur') == "BATAL":
                document.l10n_id_pajakio_status = "cancel"
                continue

            message = ""
            if response_status == "APPROVAL_SUKSES":
                message = self.env._("The invoice has been approved by DJP")
                document.write({
                    "l10n_id_pajakio_status": "approved",
                    "l10n_id_pajakio_invoice_number": invoice_data.get('nofa'),
                    "l10n_id_pajakio_reject_reason": False,
                    "l10n_id_pajakio_transaction_url": invoice_data.get('urlPdf'),
                })
            elif response_status in ["MENUNGGU_VERIFIKASI_DJP", "SEDANG_DIKIRIM"]:
                document.l10n_id_pajakio_status = "waiting"
            elif response_status == "DITOLAK":
                # Pajak.io may return the DJP rejection reason under either key
                reason = invoice_data.get('keteranganDjp') or invoice_data.get('alasan')
                message = self.env._("The invoice has been rejected by DJP with the following reason: %(reason)s", reason=reason)
                document.write({
                    "l10n_id_pajakio_status": "rejected",
                    "l10n_id_pajakio_reject_reason": reason,
                })
            else:
                message = self.env._("The invoice status is unknown")

            if message:
                document.message_post(body=message)
        return errors

    def _cron_l10n_id_pajakio_update_waiting_status(self):
        """ Cron: refresh the DJP approval status of Pajak.io documents still 'draft' or 'waiting',
        in batches of STATUS_UPDATE_BATCH_SIZE same-company documents, committing progress after each batch. """
        documents = self.search([
            ('document_type', '=', 'pajakio'),
            ('l10n_id_pajakio_status', 'in', ('draft', 'waiting')),
            ('company_id.l10n_id_pajakio_active', '=', True),
        ])
        self.env['ir.cron']._commit_progress(remaining=len(documents))
        for company_docs in documents.grouped('company_id').values():
            for batch in split_every(UPDATE_CRON_BATCH_SIZE, company_docs.ids, self.browse):
                try:
                    with self.env.cr.savepoint():
                        for document, error in batch._l10n_id_pajakio_update_status().items():
                            _logger.warning("Pajak.io: status update failed for %s: %s", document.name, error)
                except (UserError, AccessError):
                    _logger.exception("Pajak.io: status update failed for %s", company_docs.company_id.name)
                self.env['ir.cron']._commit_progress(len(batch))

    def action_update_pajakio_status(self):
        """ User action to update the status of invoice submission on Pajak.io platform. This will call the API to get the latest status and update the invoice accordingly """
        if errors := self._l10n_id_pajakio_update_status():
            message = self.env._("Unable to update Pajak.io status for the following document(s):")
            for document, error in errors.items():
                message += "\n - %s: %s" % (document.display_name, error)
            raise UserError(message)

    def _l10n_id_pajakio_cancel_request(self):
        """Send invoice cancellation request to Pajak.io"""
        self.ensure_one()

        response = self.env['iap.account'].with_company(self.company_id)._l10n_id_pajakio_iap_connect(
            {"transaction_ids": [self.l10n_id_pajakio_transaction_id]},
            "/api/pajakio/1/cancel_invoice",
        )
        result = response.get('data', {}).get(self.l10n_id_pajakio_transaction_id) or {}
        if 'error' in response or 'error' in result:
            raise UserError(self.env._(
                "Pajak.io: Unable to cancel invoice with the following error: %(error)s",
                error=response.get('error') or result.get('error'),
            ))
