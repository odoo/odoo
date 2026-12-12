from odoo import models


class AccountEdiBuilder(models.AbstractModel):
    """ The interface of an electronic invoicing format (UBL, CII, ...): what the rest of Odoo calls on the
    builder of a format (see res.partner._get_edi_builder and account.move._get_edi_decoder), and nothing else.
    """
    _name = 'account.edi.builder'
    _description = "Electronic invoicing format"

    # -------------------------------------------------------------------------
    # FORMAT
    # -------------------------------------------------------------------------

    def _get_customization_id(self, process_type='billing'):
        """ The specification identifier of the format (the CustomizationID of a UBL document), used to check the
        documents accepted by a Peppol participant.

        :param process_type:    'billing' for invoices and credit notes, 'selfbilling' for self-billed ones.
        :return:                The identifier, or None if the format does not support this process.
        """
        return None

    def _can_export_selfbilling(self):
        """ Whether the format can export self-billed invoices, i.e. vendor bills issued by the customer.

        :return: A boolean.
        """
        return False

    # -------------------------------------------------------------------------
    # EXPORT
    # -------------------------------------------------------------------------

    def _get_edi_document_filename(self, record):
        """ The name of the file holding the electronic document of a record.

        :param record:  The record the document is generated for: an invoice, or an order for the formats
                        exporting them.
        :return:        The file name, as a string.
        """
        raise NotImplementedError()

    def _export_invoice_vals(self, invoice):
        """ Compute the electronic document of an invoice, without rendering it yet (see '_render_invoice').

        :param invoice: An account.move record.
        :return:        The values of the document (format specific), with under 'errors' a set of error messages
                        preventing it from being sent (empty when the document is valid).
        """
        raise NotImplementedError()

    def _render_invoice(self, vals):
        """ Render an electronic document computed by '_export_invoice_vals'.

        :param vals:    The values of the document.
        :return:        The document, as bytes.
        """
        raise NotImplementedError()

    def _export_invoice(self, invoice):
        """ Generate the electronic document of an invoice.

        :param invoice: An account.move record.
        :return:        A tuple (content, errors): the document as bytes, and a set of error messages
                        preventing it from being sent (empty when the document is valid).
        """
        vals = self._export_invoice_vals(invoice)
        return self._render_invoice(vals), vals['errors']

    def _embed_attachments(self, vals, attachments_values):
        """ Add attachments, such as the PDF of the invoice, to an electronic document computed by
        '_export_invoice_vals', before it is rendered. By default, the format can't hold attachments and the
        document is left as is.

        :param vals:                The values of the document.
        :param attachments_values:  A list of dicts with the 'filename', 'raw' and 'mimetype' of each attachment.
        """
        return

    # -------------------------------------------------------------------------
    # IMPORT
    # -------------------------------------------------------------------------

    def _import_invoice_ubl_cii(self, invoice, file_data, new=False):
        """ Fill an invoice from an electronic document.

        :param invoice:     An account.move record, without any line.
        :param file_data:   The data of the imported file (see account.document.import.mixin._to_files_data),
                            its parsed content being under 'xml_tree'.
        :param new:         Whether the invoice has been created for this import.
        :return:            None when the document has been imported, or the reason it could not be decoded.
        """
        raise NotImplementedError()
