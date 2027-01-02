from odoo import models

from odoo.addons.l10n_sg_ubl_pint.models.account_edi_xml_pint_sg import (
    SG_GST_CODES_REQUIRING_ADDRESS,
    SG_TAX_CATEGORIES,
)


class AccountEdiUBLPintSG(models.AbstractModel):
    """ Singaporean implementation of Peppol International (PINT) Billing, built on the PINT layer.

    account.edi.xml.pint_sg delegates its export to this model, unless the system parameter
    'l10n_sg_ubl_pint.use_pint' is set to False.

    * PINT: https://docs.peppol.eu/poac/pint/pint/
    * PINT SG: https://docs.peppol.eu/poac/sg/2024-Q2/pint-sg/
    """
    _name = 'account.edi.ubl_pint_sg'
    _inherit = ['account.edi.ubl_pint']
    _description = "Singapore implementation of Peppol International (PINT) model for Billing"

    def _export_invoice_filename(self, invoice):
        # OVERRIDE account_edi_ubl_cii
        return f"{invoice.name.replace('/', '_')}_pint_sg.xml"

    def _get_customization_id(self, process_type='billing'):
        """ Specification identifier (IBT-024), PEPPOL-EN16931-R004-SG.

        https://docs.peppol.eu/poac/sg/2024-Q2/pint-sg/bis/#_bis_identifiers
        """
        if process_type == 'billing':
            return 'urn:peppol:pint:billing-1@sg-1'
        return None

    def _init_invoice_export_values(self, invoice):
        """ Turn the lines with a negative unit price into lines with a positive unit price and a negative quantity,
        which account.edi.ubl_pint keeps as they are: [ibr-027] The Item net price (ibt-146) MUST NOT be negative.
        """
        # EXTENDS account.edi.ubl_pint
        vals = super()._init_invoice_export_values(invoice)
        self._ubl_turn_base_lines_price_unit_as_always_positive(vals)
        return vals

    # -------------------------------------------------------------------------
    # EXPORT: Templates
    # -------------------------------------------------------------------------

    def _ubl_add_customization_id_node(self, vals):
        """ Set the PINT SG specification identifier (IBT-024), which account.edi.ubl leaves empty. """
        # EXTENDS account.edi.ubl
        super()._ubl_add_customization_id_node(vals)
        vals['document_node']['cbc:CustomizationID']['_text'] = self._get_customization_id()

    def _ubl_add_id_node(self, vals):
        """ Add the universally unique invoice identifier (BT-SG-003) as cbc:UUID, next to the invoice number.

        - BR-108-GST-SG: mandatory as soon as a GST category is SR, SRCA-S, SRCA-C, ZR, SRRC, SROVR-RS, SROVR-LVG,
          SRLVG or NA.
        - BR-109-GST-SG: in the UUID format (see account.move._l10n_sg_get_uuid).
        """
        # EXTENDS account.edi.ubl
        super()._ubl_add_id_node(vals)
        if self._is_document(vals, 'invoice', 'credit_note'):
            vals['document_node']['cbc:UUID'] = {'_text': vals['invoice']._l10n_sg_get_uuid()}

    def _ubl_add_tax_currency_code_node(self, vals):
        """ Add the invoice totals without and with GST in the GST accounting currency (SGD) as
        cac:AdditionalDocumentReference when account.edi.ubl_pint sets the tax currency code (IBT-006).

        - BR-53-GST-SG: with a tax currency code, the GST total in SGD (the TaxTotal without TaxSubtotal of
          account.edi.ubl_pint) and these totals ('sgdtotal-excl-gst', 'sgdtotal-incl-gst') are mandatory.
        - BR-110-GST-SG: no such totals without a tax currency code.

        PINT SG BIS 3.1.5:
        https://docs.peppol.eu/poac/sg/2024-Q2/pint-sg/bis/#_invoice_totals_in_gst_accounting_currency
        """
        # EXTENDS account.edi.ubl_pint
        super()._ubl_add_tax_currency_code_node(vals)
        if not vals['document_node']['cbc:TaxCurrencyCode']['_text']:
            return

        invoice = vals['invoice']
        vals['document_node']['cac:AdditionalDocumentReference'] = [
            {
                'cbc:ID': {'_text': invoice.company_id.currency_id.name},
                'cbc:DocumentTypeCode': {'_text': code},
                'cbc:DocumentDescription': {'_text': amount},
            }
            for code, amount in (
                ('sgdtotal-excl-gst', invoice.amount_untaxed_signed),
                ('sgdtotal-incl-gst', invoice.amount_total_signed),
            )
        ]

    def _ubl_add_line_allowance_charge_nodes(self, vals):
        """ Add the discount of the line as an invoice line allowance (IBG-27), and its fixed taxes included in the
        base of the next taxes (recycling contributions, excises) as invoice line charges (IBG-28).

        account.edi.ubl already counts them in the invoice line net amount (IBT-131), which must be the quantity
        times the net price, plus the line charges, minus the line allowances (PEPPOL-EN16931-R120-SG).
        """
        # EXTENDS account.edi.ubl
        super()._ubl_add_line_allowance_charge_nodes(vals)
        self._ubl_add_line_allowance_charge_nodes_for_discount(vals)
        self._ubl_add_line_allowance_charge_nodes_for_recycling_contribution_taxes(vals)
        self._ubl_add_line_allowance_charge_nodes_for_excise_taxes(vals)

    # -------------------------------------------------------------------------
    # EXPORT: Constraints
    # -------------------------------------------------------------------------

    def _export_document_node_constraints(self, vals):
        """ Add the checks on the Singaporean GST categories.

        - BR-CL-17-GST-SG, BR-CL-18-GST-SG: the GST category codes are the Singaporean ones (PINT SG BIS 3.1).
        - BR-106-GST-SG: with a GST category SR, SRCA-S, SRCA-C, ZR, SRRC, SROVR-RS, SROVR-LVG, SRLVG or NA, the
          seller address line 1 (IBT-035) and post code (IBT-038) are mandatory.
        """
        # EXTENDS account.edi.ubl_pint
        constraints = super()._export_document_node_constraints(vals)

        for tax_total_node in vals['document_node']['cac:TaxTotal']:
            for tax_subtotal_node in tax_total_node['cac:TaxSubtotal']:
                for tax_category_node in tax_subtotal_node['cac:TaxCategory']:
                    tax_category_code = tax_category_node['cbc:ID']['_text']
                    if tax_category_code not in SG_TAX_CATEGORIES:
                        constraints['sg_vat_category_required'] = self.env._(
                            "You must set a Singaporean tax category on each taxes of the invoice.",
                        )
                    if tax_category_code in SG_GST_CODES_REQUIRING_ADDRESS:
                        constraints['sg_seller_street_addr_required'] = self._check_required_fields(vals['supplier'], 'street')
                        constraints['sg_seller_post_code_required'] = self._check_required_fields(vals['supplier'], 'zip')

        return constraints
