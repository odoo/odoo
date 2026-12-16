from odoo import models


class AccountEdiUBLPintJP(models.AbstractModel):
    """ Japanese implementation of Peppol International (PINT) Billing, built on the PINT layer.

    Replaces the export of account.edi.xml.pint_jp, which is built on Peppol BIS Billing 3.0:
    account.edi.xml.pint_jp delegates its export to this model, unless the system parameter
    'l10n_jp_ubl_pint.use_pint' is set to False.

    * PINT: https://docs.peppol.eu/poac/pint/pint/
    * PINT JP: https://docs.peppol.eu/poac/jp/pint-jp/
    """
    _name = 'account.edi.ubl_pint_jp'
    _inherit = ['account.edi.ubl_pint']
    _description = "Japanese implementation of Peppol International (PINT) model for Billing"

    def _export_invoice_filename(self, invoice):
        # OVERRIDE account_edi_ubl_cii
        return f"{invoice.name.replace('/', '_')}_pint_jp.xml"

    def _get_customization_id(self, process_type='billing'):
        """ Specification identifier (IBT-024), aligned-ibrp-001-jp.

        https://docs.peppol.eu/poac/jp/pint-jp/bis/#profiles
        """
        if process_type == 'billing':
            return 'urn:peppol:pint:billing-1@jp-1'
        return None

    # -------------------------------------------------------------------------
    # EXPORT: Templates
    # -------------------------------------------------------------------------

    def _ubl_add_customization_id_node(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_customization_id_node(vals)
        vals['document_node']['cbc:CustomizationID']['_text'] = self._get_customization_id()

    def _ubl_add_jp_invoice_period_node(self, vals):
        """ Invoicing period (IBG-14): from the invoice date to the invoice date.

        [aligned-ibrp-052] An Invoice MUST have an invoice period (ibg-14) or an Invoice line period (ibg-26).
        """
        invoice = vals['invoice']
        vals['document_node']['cac:InvoicePeriod'] = {
            'cbc:StartDate': {'_text': invoice.invoice_date},
            'cbc:EndDate': {'_text': invoice.invoice_date},
        }

    def _fill_document_values_invoice(self, vals):
        # EXTENDS account.edi.ubl
        super()._fill_document_values_invoice(vals)
        self._ubl_add_jp_invoice_period_node(vals)

    def _fill_document_values_credit_note(self, vals):
        # EXTENDS account.edi.ubl
        super()._fill_document_values_credit_note(vals)
        self._ubl_add_jp_invoice_period_node(vals)

    def _ubl_add_line_allowance_charge_nodes(self, vals):
        """ Add the discount of the line as its allowance: cac:InvoiceLine/cac:AllowanceCharge (IBG-27). """
        # EXTENDS account.edi.ubl
        super()._ubl_add_line_allowance_charge_nodes(vals)
        self._ubl_add_line_allowance_charge_nodes_for_discount(vals)

    def _ubl_add_party_legal_entity_nodes(self, vals):
        """ No Seller/Buyer legal registration identifier (IBT-030/IBT-047) for Japanese parties.

        The generic node puts the partner's Tax ID there, without scheme. For a Japanese party, it is the
        registration number for qualified invoice purposes, so the tax identifier (IBT-031/IBT-048), not a
        legal registration identifier: PINT JP BIS 2.1.1/2.1.2 want the scheme of IBT-030/IBT-047 from the
        ISO/IEC 6523 list, when it is used.
        """
        # EXTENDS account.edi.ubl_pint
        super()._ubl_add_party_legal_entity_nodes(vals)
        commercial_partner = vals['party_vals']['partner'].commercial_partner_id
        if commercial_partner.country_code == 'JP':
            for node in vals['party_node']['cac:PartyLegalEntity']:
                node['cbc:CompanyID'] = None

    def _ubl_tax_totals_node_grouping_key(self, base_line, tax_data, vals, currency):
        """ Keep the tax breakdown in accounting currency (IBG-38) when the invoice is not in JPY.

        account.edi.ubl_pint drops the TaxSubtotal of the TaxTotal in accounting currency. But under
        Japanese Consumption Tax law, the tax amount per tax rate of a Qualified Invoice must be in JPY:
        when the invoice currency is not JPY, it is the Tax category tax amount in accounting currency
        (IBT-190) of a breakdown per tax category code and rate (IBT-192/IBT-193). Its TaxCategory needs
        a code and a rate like any other (aligned-ibrp-047, aligned-ibrp-048), and its tax amount has no
        decimals (aligned-ibr-jp-06).

        PINT JP BIS 3.1.7, and 3.1.11 (example 1, note 3, and example 2):
        https://docs.peppol.eu/poac/jp/pint-jp/bis/#_tax_in_accounting_currency
        """
        # EXTENDS account.edi.ubl_pint
        tax_total_keys = super()._ubl_tax_totals_node_grouping_key(base_line, tax_data, vals, currency)
        tax_category_key = tax_total_keys['tax_category_key']
        company_currency = vals['company'].currency_id
        if (
            tax_total_keys['tax_total_key']
            and tax_category_key
            and not tax_total_keys['tax_subtotal_key']
            and company_currency != vals['currency']
            and tax_category_key['currency'] == company_currency
        ):
            tax_total_keys['tax_subtotal_key'] = {
                'currency': tax_category_key['currency'],
                'is_withholding': tax_category_key['is_withholding'],
                'tax_category_code': tax_category_key['tax_category_code'],
                'scheme_id': tax_category_key['scheme_id'],
                'percent': tax_category_key['percent'],
            }
        return tax_total_keys

    def _ubl_get_tax_subtotal_node(self, vals, tax_subtotal):
        """ The TaxSubtotals in accounting currency (IBG-38, see '_ubl_tax_totals_node_grouping_key') also have
        the rate as cbc:Percent, like the BIS 3 based export of account.edi.xml.pint_jp. The rate of IBG-38 is
        IBT-193, in its TaxCategory.
        """
        # EXTENDS account.edi.ubl_pint
        node = super()._ubl_get_tax_subtotal_node(vals, tax_subtotal)
        company_currency = vals['company'].currency_id
        if company_currency != vals['currency'] and tax_subtotal['currency'] == company_currency:
            node['cbc:Percent'] = {'_text': tax_subtotal['percent']}
        return node
