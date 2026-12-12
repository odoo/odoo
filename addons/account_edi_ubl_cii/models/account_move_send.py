import logging
import io

from odoo import _, api, fields, models, tools, SUPERUSER_ID
from odoo.addons.account_edi_ubl_cii.models.account_edi_common import SUPPORTED_FILE_TYPES
from odoo.tools.pdf import OdooPdfFileReader, OdooPdfFileWriter

_logger = logging.getLogger(__name__)


class AccountMoveSend(models.AbstractModel):
    _inherit = 'account.move.send'

    # -------------------------------------------------------------------------
    # CONSTRAINTS
    # -------------------------------------------------------------------------

    @api.model
    def _get_move_constraints(self, move):
        constraints = super()._get_move_constraints(move)
        if move._is_exportable_as_self_invoice():
            constraints.pop('not_sale_document', None)
        return constraints

    # -------------------------------------------------------------------------
    # ALERTS
    # -------------------------------------------------------------------------

    def _get_alerts(self, moves, moves_data):
        # EXTENDS 'account'
        alerts = super()._get_alerts(moves, moves_data)

        peppol_formats = set(self.env['res.partner']._get_peppol_formats())
        if peppol_format_moves := moves.filtered(lambda m: moves_data[m]['invoice_edi_format'] in peppol_formats):
            not_configured_company_partners = peppol_format_moves.company_id.partner_id.filtered(
                lambda partner: not partner.routing_identifier
            )
            if not_configured_company_partners:
                alerts['account_edi_ubl_cii_configure_company'] = {
                    'message': _("Please fill in your company's VAT or Peppol Address to generate a complete XML file."),
                    'level': 'info',
                    'action_text': _("Configure"),
                    'action': not_configured_company_partners._get_records_action(),
                }
            not_configured_partners = peppol_format_moves.partner_id.commercial_partner_id.filtered(
                lambda partner: not partner.routing_identifier
            )
            if not_configured_partners:
                alerts['account_edi_ubl_cii_configure_partner'] = {
                    'message': _("Please fill in partner's VAT or Peppol Address."),
                    'level': 'info',
                    'action_text': _("View Partner(s)"),
                    'action': not_configured_partners._get_records_action(name=_("Check Partner(s)"))
                }

            if any(
                    self.env['account.edi.xml.ubl_bis3']._is_customer_behind_chorus_pro(partner)
                    for partner in peppol_format_moves.partner_id.commercial_partner_id
                ):
                chorus_pro = self.env['ir.module.module'].sudo().search([('name', '=', 'l10n_fr_facturx_chorus_pro')], limit=1)
                if chorus_pro and chorus_pro.state != 'installed':
                    alerts['account_edi_ubl_cii_chorus_pro_install'] = {
                        'message': _("Please install the french Chorus pro module to have all the specific rules."),
                        'level': 'info',
                        'action': chorus_pro._get_records_action(),
                        'action_text': _("Install Chorus Pro"),
                    }
        return alerts

    # -------------------------------------------------------------------------
    # ATTACHMENTS
    # -------------------------------------------------------------------------

    @api.model
    def _is_xml_embedded_in_pdf(self, move):
        """ Check if the invoice PDF really contains the Factur-X/ZUGFeRD XML.
        The PDF isn't regenerated when it already exists so
        it can be a plain one made before the XML embedding
        (check _hook_invoice_document_after_pdf_report_render)
        """
        pdf_content = move.invoice_pdf_report_file.content
        if b'%PDF-' not in pdf_content[:1024]:
            return False
        try:
            reader = OdooPdfFileReader(io.BytesIO(pdf_content), strict=False)
            return 'factur-x.xml' in (name.lower() for name, _data in reader.get_attachments())
        except Exception:  # noqa: BLE001
            return False

    def _get_placeholder_mail_attachments_data(self, move, invoice_edi_format=None, extra_edis=None, pdf_report=None):
        # EXTENDS 'account'
        results = super()._get_placeholder_mail_attachments_data(move, invoice_edi_format=invoice_edi_format, extra_edis=extra_edis, pdf_report=pdf_report)
        if invoice_edi_format in ('facturx', 'zugferd') and (not move.invoice_pdf_report_file or self._is_xml_embedded_in_pdf(move)):
            # The XML is embedded in the PDF itself and never added as a separate attachment
            # (see _get_invoice_files), so no placeholder for it. If the PDF is already
            # there without the XML, the XML is sent separately, so the placeholder stays.
            return results

        sending_method = self.env.context.get('sending_method')
        if move.with_context(sending_method=sending_method or {})._need_ubl_cii_xml(invoice_edi_format):
            builder = move.partner_id.commercial_partner_id._get_edi_builder(invoice_edi_format)
            filename = builder._get_edi_document_filename(move)
            results.append({
                'id': f'placeholder_{filename}',
                'name': filename,
                'mimetype': 'application/xml',
                'placeholder': True,
            })
        return results

    @api.model
    def _display_attachments_widget(self, edi_format, sending_methods):
        ubl_format_info = self.env['res.partner']._get_ubl_cii_formats_info()
        return (
            super()._display_attachments_widget(edi_format, sending_methods)
            or ubl_format_info.get(edi_format, {}).get('embed_attachments')
        )

    @api.model
    def _get_ubl_available_attachments(self, mail_attachments_widget, invoice_edi_format):
        if not invoice_edi_format or not mail_attachments_widget:
            return self.env['ir.attachment'], self.env['ir.attachment']
        attachment_ids = [values['id'] for values in mail_attachments_widget if values.get('manual') or values.get('mail_template_id')]
        attachments = self.env['ir.attachment'].browse(attachment_ids)

        ubl_format_info = self.env['res.partner']._get_ubl_cii_formats_info().get(invoice_edi_format, {})
        if not ubl_format_info.get('embed_attachments'):
            return self.env['ir.attachment'], attachments

        accepted_attachments = attachments.filtered(lambda attachment: attachment.mimetype in SUPPORTED_FILE_TYPES)
        return accepted_attachments, attachments - accepted_attachments

    # -------------------------------------------------------------------------
    # BUSINESS ACTIONS
    # -------------------------------------------------------------------------

    def _hook_invoice_document_before_pdf_report_render(self, invoice, invoice_data):
        # EXTENDS 'account'
        super()._hook_invoice_document_before_pdf_report_render(invoice, invoice_data)

        if invoice.with_context(sending_method=invoice_data['sending_methods'])._need_ubl_cii_xml(invoice_data['invoice_edi_format']):
            builder = invoice.partner_id.commercial_partner_id._get_edi_builder(invoice_data['invoice_edi_format'])
            vals = (
                builder
                .with_context(from_peppol='peppol' in invoice_data['sending_methods'])
                ._export_invoice_vals(invoice)
            )

            # Failed.
            if vals['errors']:
                invoice_data['error'] = {
                    'error_title': _("Errors occurred while creating the EDI document (format: %s):", builder._description),
                    'errors': vals['errors'],
                }
                invoice_data['error_but_continue'] = True
            else:
                invoice_data['ubl_cii_xml_builder'] = builder
                invoice_data['ubl_cii_xml_vals'] = vals
                # The PDF already exists: the hook after its rendering won't be called.
                if invoice.invoice_pdf_report_file:
                    self._embed_attachments_in_edi_document(invoice, invoice_data)

    def _hook_invoice_document_after_pdf_report_render(self, invoice, invoice_data):
        # EXTENDS 'account'
        super()._hook_invoice_document_after_pdf_report_render(invoice, invoice_data)

        # Add the PDF and the attachments to the EDI document
        if invoice_data.get('ubl_cii_xml_vals'):
            self._embed_attachments_in_edi_document(invoice, invoice_data)

        # Add a CII XML inside the PDF for inter-portability
        self._embed_cii_in_pdf(invoice, invoice_data)

    @api.model
    def _render_ubl_cii_xml(self, invoice_data):
        """ Render the UBL/CII XML computed for the invoice (see ubl_cii_xml_vals). """
        return invoice_data['ubl_cii_xml_builder']._render_invoice(invoice_data['ubl_cii_xml_vals'])

    @api.model
    def _embed_cii_in_pdf(self, invoice, invoice_data):
        if invoice_data.get('invoice_edi_format') in ('facturx', 'zugferd') and invoice_data.get('ubl_cii_xml_vals'):
            xml_facturx = self._render_ubl_cii_xml(invoice_data)
        else:
            xml_facturx = self.env['account.edi.xml.cii']._export_invoice(invoice)[0]

        # during tests, no wkhtmltopdf, create the attachment for test purposes
        if tools.config['test_enable']:
            self.env['ir.attachment'].sudo().create({
                'name': 'factur-x.xml',
                'raw': xml_facturx,
                'res_id': invoice.id,
                'res_model': 'account.move',
            })
            return

        # Read pdf content.
        pdf_values = invoice_data.get('pdf_attachment_values') or invoice_data['proforma_pdf_attachment_values']
        reader_buffer = io.BytesIO(pdf_values['raw'])
        reader = OdooPdfFileReader(reader_buffer, strict=False)

        # Post-process.
        writer = OdooPdfFileWriter()
        writer.clone_reader_document_root(reader)

        writer.add_attachment('factur-x.xml', xml_facturx, subtype='text/xml', afrelationship='/Alternative')

        # PDF-A.
        # An explicit facturx/zugferd format must always be PDF/A-3, whatever the company country is
        if ((invoice_data.get('invoice_edi_format') in ('facturx', 'zugferd')
                or (
                    invoice.commercial_partner_id.country_code in ('FR', 'DE')
                    and not invoice.commercial_partner_id._get_additional_identifier('DE_LTW')
                    and invoice.country_code in ('FR', 'DE')
                ))
                and not writer.is_pdfa
            ):
            try:
                writer.convert_to_pdfa()
            except Exception:
                _logger.exception("Error while converting to PDF/A")

            # Extra metadata to be Factur-x PDF-A compliant.
            content = self.env['ir.qweb']._render(
                'account_edi_ubl_cii.account_invoice_pdfa_3_facturx_metadata',
                {
                    'title': invoice.name,
                    'date': fields.Date.context_today(self),
                },
            )
            if "<pdfaid:conformance>B</pdfaid:conformance>" in content:
                content.replace("<pdfaid:conformance>B</pdfaid:conformance>", "<pdfaid:conformance>A</pdfaid:conformance>")
            writer.add_file_metadata(content.encode())

        # Replace the current content.
        writer_buffer = io.BytesIO()
        writer.write(writer_buffer)
        pdf_values['raw'] = writer_buffer.getvalue()
        reader_buffer.close()
        writer_buffer.close()

    @api.model
    def _embed_attachments_in_edi_document(self, invoice, invoice_data):
        """ Include the PDF, and the attachments selected to be sent, in the electronic document of the invoice
        (see account.edi.builder's '_embed_attachments').
        """
        if invoice_pdf := invoice.invoice_pdf_report_file:
            pdf_values = {'name': invoice_pdf.filename, 'raw': invoice_pdf, 'mimetype': invoice_pdf.mimetype}
        else:
            pdf_values = invoice_data.get('pdf_attachment_values') or invoice_data['proforma_pdf_attachment_values']

        attachments_to_embed = [{
            'filename': pdf_values['name'],
            'raw': bytes(pdf_values['raw']),
            'mimetype': pdf_values['mimetype'],
        }]
        if invoice_data.get('mail_attachments_widget'):
            attachments_to_embed += [
                {
                    'filename': attachment.name,
                    'raw': attachment.raw,
                    'mimetype': attachment.mimetype,
                }
                for attachment in self._get_ubl_available_attachments(
                    invoice_data['mail_attachments_widget'],
                    invoice_data['invoice_edi_format']
                )[0]
            ]

        invoice_data['ubl_cii_xml_builder']._embed_attachments(invoice_data['ubl_cii_xml_vals'], attachments_to_embed)

    def _link_invoice_documents(self, invoices_data):
        # EXTENDS 'account'
        super()._link_invoice_documents(invoices_data)

        attachments_vals = [
            {
                'name': invoice_data['ubl_cii_xml_builder']._get_edi_document_filename(invoice),
                'raw': self._render_ubl_cii_xml(invoice_data),
                'mimetype': 'application/xml',
                'res_model': invoice._name,
                'res_id': invoice.id,
                'res_field': 'ubl_cii_xml_file',  # Binary field
            }
            for invoice, invoice_data in invoices_data.items()
            if invoice_data.get('ubl_cii_xml_vals')
        ]
        if attachments_vals:
            self.env['ir.attachment'].with_user(SUPERUSER_ID).create(attachments_vals)
