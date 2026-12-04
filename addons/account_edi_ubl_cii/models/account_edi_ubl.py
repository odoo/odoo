from odoo import api, models
from odoo.tools import html_escape

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import SUPPORTED_FILE_TYPES
from odoo.addons.account_edi_ubl_cii.ubl_format import XmlContext

UBL_NAMESPACES = {
    'cbc': "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    'cac': "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
}


class AccountEdiUBL(models.AbstractModel):
    """ A UBL builder: it returns its UblFormat from `_xml_format()` (see account.edi.common), which exports
    and imports its documents.

    The methods below are the helpers the formats call on their builder (`ctx.builder`): base lines,
    export values, notes, attachments.
    """
    _name = "account.edi.ubl"
    _inherit = 'account.edi.common'
    _description = "Base helpers for UBL"

    def _find_value(self, xpath, tree, nsmap=False):
        # EXTENDS account.edi.common
        return super()._find_value(xpath, tree, UBL_NAMESPACES)

    # -------------------------------------------------------------------------
    # FORMAT
    # -------------------------------------------------------------------------

    def _get_customization_id(self, process_type='billing'):
        return self._xml_format().customization_id(process_type)

    def _can_export_selfbilling(self):
        # EXTENDS account.edi.common
        return bool(self._get_customization_id(process_type='selfbilling'))

    # -------------------------------------------------------------------------
    # EXPORT
    # -------------------------------------------------------------------------

    def _add_invoice_config_vals(self, vals):
        """ The values `_get_document_nsmap` reads, for the PDF embedded by the send flow
        (account.move.send._postprocess_invoice_ubl_xml). """
        self._ubl_add_values_document_type(vals)

    def _get_document_nsmap(self, vals):
        ctx = XmlContext(self._xml_format(), self, vals)
        return ctx.format.nsmap(ctx.kind)

    def _get_document_type_code_node(self, invoice, invoice_data):
        """Returns the `DocumentTypeCode` node tag"""
        # To be overriden by custom format if required
        pass

    def _ubl_add_values_document_type(self, vals):
        invoice = vals['invoice']

        if invoice.move_type == 'out_invoice':
            document_type = 'invoice'
        elif invoice.move_type == 'out_refund':
            document_type = 'credit_note'
        elif invoice.move_type == 'in_invoice':
            document_type = 'self_invoice'
        elif invoice.move_type == 'in_refund':
            document_type = 'self_credit_note'

        self._define_document_type(vals, document_type)

    def _ubl_add_values_company(self, vals, company):
        vals['company'] = company

    def _ubl_add_values_currency(self, vals, currency):
        vals['currency'] = currency

    def _ubl_add_values_supplier(self, vals, supplier):
        vals['supplier'] = supplier

    def _ubl_add_values_customer(self, vals, customer):
        vals['customer'] = customer

    def _ubl_add_values_delivery(self, vals, delivery):
        vals['delivery'] = delivery

    # -------------------------------------------------------------------------
    # BASE LINES HELPERS
    # -------------------------------------------------------------------------

    def _ubl_is_recycling_contribution_tax(self, tax_data):
        """ Indicate if the 'tax_data' passed as parameter is a recycling contribution tax.

        :param tax_data:    One of the tax data in base_line['tax_details']['taxes_data'].
        :return:            True if tax_data['tax'] is a recycling contribution tax, False otherwise.
        """
        if not tax_data:
            return False

        tax = tax_data['tax']
        return tax.amount_type == 'fixed' and tax.include_base_amount

    def _ubl_is_excise_tax(self, tax_data):
        """ Indicate if the 'tax_data' passed as parameter is an excise tax.

        :param tax_data:    One of the tax data in base_line['tax_details']['taxes_data'].
        :return:            True if tax_data['tax'] is an excise tax, False otherwise.
        """
        if not tax_data:
            return False

        tax = tax_data['tax']
        return tax.amount_type == 'code' and tax.include_base_amount

    def _ubl_is_reverse_charge_tax(self, tax_data):
        """ Indicate if the 'tax_data' passed as parameter is an intracommunity reverse charge purchase tax.

        :param tax_data:    One of the tax data in base_line['tax_details']['taxes_data'].
        :return:            True if tax_data['tax'] is an intracommunity reverse charge purchase tax, False otherwise.
        """
        if not tax_data:
            return False

        tax = tax_data['tax']
        return tax.amount_type == 'percent' and tax.has_negative_factor

    def _ubl_is_early_payment_base_line(self, base_line):
        """ Indicate if the 'base_line' passed as parameter has been generated by an 'mixed' early payment.

        :param      base_line: A base line (see '_prepare_base_line_for_taxes_computation').
        :return:    True if the 'base_line' is a 'mixed' early payment line, False otherwise.
        """
        return base_line['special_type'] == 'early_payment'

    def _ubl_is_global_discount_base_line(self, base_line):
        """ Indicate if the 'base_line' passed as parameter is a global discount line.

        :param      base_line: A base line (see '_prepare_base_line_for_taxes_computation').
        :return:    True if the 'base_line' is a global discount line, False otherwise.
        """
        return base_line['special_type'] == 'global_discount'

    def _ubl_is_cash_rounding_base_line(self, base_line):
        """ Indicate if the 'base_line' passed as parameter has been generated by a cash rounding method.

        :param      base_line: A base line (see '_prepare_base_line_for_taxes_computation').
        :return:    True if the 'base_line' is a cash rounding line, False otherwise.
        """
        return base_line['special_type'] == 'cash_rounding'

    def _ubl_turn_base_lines_price_unit_as_always_positive(self, vals):
        """ Helper to make sure the base_lines don't contain any negative price_unit.

        :param vals: Some custom data.
        """
        for base_line in vals['base_lines']:
            if base_line['price_unit'] < 0.0:
                base_line['quantity'] *= -1
                base_line['price_unit'] *= -1

    def _ubl_turn_emptying_taxes_as_new_base_lines(self, base_lines, company, vals):
        """ Extract emptying taxes such as "Vidanges" on bottles from the current base lines and turn them into
        additional base lines.

        :param base_lines:  The original 'base_lines' of the document.
        :param company:     The company owning the 'base_lines'.
        :param vals:        Some custom data.
        """
        AccountTax = self.env['account.tax']

        def exclude_function(base_line, tax_data):
            if not tax_data:
                return

            tax = tax_data['tax']
            return tax.amount_type in ('fixed', 'code') and not tax.include_base_amount

        new_base_lines = AccountTax._dispatch_taxes_into_new_base_lines(base_lines, company, exclude_function)

        # fixed tax are not affected by discount, so the removed_tax_data_base_lines should get their discount remove
        # to have the total equal to the fixed tax
        for new_base_line in new_base_lines:
            for removed_taxes_data_base_line in new_base_line['removed_taxes_data_base_lines']:
                removed_taxes_data_base_line['discount'] = 0

        def aggregate_function(target_base_line, base_line):
            target_base_line.setdefault('_aggregated_quantity', 0.0)
            target_base_line['_aggregated_quantity'] += base_line['quantity']

        def grouping_function(base_line):
            return {'tax': base_line['_removed_tax_data']['tax']}

        extra_base_lines = AccountTax._turn_removed_taxes_into_new_base_lines(
            base_lines=new_base_lines,
            company=company,
            grouping_function=grouping_function,
            aggregate_function=aggregate_function,
        )

        # Restore back the values per quantity.
        for base_line in extra_base_lines:
            base_line['quantity'] = base_line['_aggregated_quantity']
            if base_line['_aggregated_quantity']:
                base_line['price_unit'] /= base_line['_aggregated_quantity']
            base_line['product_id'] = self.env['product.product']

        return new_base_lines + extra_base_lines

    def _ubl_get_collapsed_base_line_grouping_key(self, base_line):
        """ The lines of a collapsed section merged into one: those sharing their taxes, by default.
        A format adds the values a single line must not mix.

        :param base_line:   A base line of a collapsed section.
        :return:            A dict, added to the taxes in the grouping key of
                            account.tax._reduce_base_lines_with_grouping_function.
        """
        return {}

    def _preprocess_base_lines(self, invoice, base_lines):
        """Collapse the base_lines of sections/subsections flagged with 'collapse_composition'.

        For each section or subsection with `collapse_composition` enabled, all of its
        product base_lines are hidden and replaced by a single base_line per
        tax group, whose amounts are the sum of the hidden lines it represents.

        base_lines belonging to sections without `collapse_composition` are left untouched.
        """
        AccountTax = self.env['account.tax']

        def _get_collapsed_section_line_ids(invoice, base_lines):
            """Return collapse roots (sections/subsections), their subsections, and the hidden product lines."""

            collapsed_roots = invoice.invoice_line_ids.filtered(
                lambda line: line.display_type in ('line_section', 'line_subsection')
                and all([line.collapse_composition, not line.parent_id.collapse_composition]),  # a collapsed subsection of a collapsed section shouldn't be considered as a root
            )
            hidden_lines = [
                bl for bl in base_lines
                if bl['record'].parent_id in collapsed_roots  # children of a collapsed section
                or bl['record'].parent_id.parent_id in collapsed_roots  # children of a standalone collapsed subsection
            ]
            return collapsed_roots, hidden_lines

        def _get_collapsed_section_base_lines(invoice, hidden_base_lines, collapsed_roots):
            """For each collapsed (section/subsection), return one base_line per tax group."""

            result = []
            for section in collapsed_roots:
                section_bls = [
                    bl for bl in hidden_base_lines
                    if section in (bl['record'].parent_id, bl['record'].parent_id.parent_id)
                ]
                if not section_bls:
                    continue

                reduced_lines = AccountTax._reduce_base_lines_with_grouping_function(
                    section_bls,
                    grouping_function=self._ubl_get_collapsed_base_line_grouping_key,
                )

                for bl in reduced_lines:
                    bl.update({
                        'name': section.name,
                        '_line_name': section.name,
                        'product_id': self.env['product.product'],
                    })
                result.extend(reduced_lines)
            return result

        collapsed_roots, hidden_lines = _get_collapsed_section_line_ids(invoice, base_lines)
        if not hidden_lines:
            return base_lines

        # Keep the original document order
        # A hidden line is dropped, and its section's collapsed lines are inserted once, in place of its first hidden line.
        preprocessed_base_lines = []
        inserted_sections = set()
        for bl in base_lines:
            if bl not in hidden_lines:
                preprocessed_base_lines.append(bl)
                continue
            record = bl['record']
            section = record.parent_id if record.parent_id in collapsed_roots else record.parent_id.parent_id
            if section not in inserted_sections:
                preprocessed_base_lines += _get_collapsed_section_base_lines(invoice, hidden_lines, [section])
                inserted_sections.add(section)

        return preprocessed_base_lines

    # -------------------------------------------------------------------------
    # IMPORT
    # -------------------------------------------------------------------------

    def _import_ubl_get_narration(self, collected_values):
        """ The narration of the imported invoice, None to keep the default one: the notes of the document
        and of its payment terms (see the 'narration' reader).
        """
        return ''.join(f'<p>{note}</p>' for note in self._get_notes(collected_values)) or None

    @api.model
    def _get_notes(self, collected_values):
        tree = collected_values["tree"]
        nodes = tree.findall("./{*}Note") + tree.findall("./{*}PaymentTerms/{*}Note")
        return [html_escape(node.text) for node in nodes if node.text]

    def _import_attachments(self, invoice, tree):
        """ EXTENDS 'account_edi_common': import the embedded documents in the UBL xml if some are found."""
        attachments = super()._import_attachments(invoice, tree)
        if invoice.message_main_attachment_id.mimetype == 'application/pdf':
            # Invoice look like it was already imported, don't import attachments again
            return attachments
        attachments_vals = []
        additional_docs = tree.findall('./{*}AdditionalDocumentReference')
        for document in additional_docs:
            attachment_name = document.find('{*}ID')
            attachment_data = document.find('{*}Attachment/{*}EmbeddedDocumentBinaryObject')
            if attachment_name is not None and attachment_data is not None:
                mimetype = attachment_data.attrib.get('mimeCode')
                # Strip internal newlines/spaces to prevent 'raw' field validation failure on create
                if not (extension := SUPPORTED_FILE_TYPES.get(mimetype)) or not (text := ''.join((attachment_data.text or '').split())):
                    continue
                # Normalize the name of the file : some e-fff emitters put the full path of the file
                # (Windows or Linux style) and/or the name of the xml instead of the pdf.
                # Get only the filename with the right extension.
                name = (attachment_name.text or 'invoice').split('\\')[-1].split('/')[-1].split('.')[0] + extension
                attachments_vals.append({
                    'name': name,
                    'res_id': invoice.id,
                    'res_model': 'account.move',
                    'raw': text + '=' * (len(text) % 4),  # Fix incorrect padding
                    'type': 'binary',
                    'mimetype': mimetype,
                })
        new_attachments = self.env['ir.attachment'].create(attachments_vals)

        # Upon receiving an email (containing an xml) with a configured alias to create invoice, the xml is
        # set as the main_attachment. To be rendered in the form view, the pdf should be the main_attachment.
        pdf_attachments = new_attachments.filtered(lambda a: a.mimetype == 'application/pdf')
        if (
            pdf_attachments
            and invoice.message_main_attachment_id
            and invoice.message_main_attachment_id.name.endswith('.xml')
            and 'pdf' not in invoice.message_main_attachment_id.mimetype
        ):
            invoice._message_set_main_attachment_id(pdf_attachments[0], force=True, filter_xml=False)

        return attachments | new_attachments
