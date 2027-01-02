# Part of Odoo. See LICENSE file for full copyright and licensing details.
import re

from odoo import _, models
from odoo.tools import float_is_zero

ANZ_TAX_CATEGORIES = {'S', 'E', 'Z', 'G', 'O'}
ANZ_LEGAL_ENTITY_SCHEMES = {'AU': '0151', 'NZ': '0088'}


class AccountEdiXmlPint_Anz(models.AbstractModel):
    _name = 'account.edi.xml.pint_anz'
    _inherit = ["account.edi.xml.ubl_bis3"]
    _description = "Australia & New Zealand implementation of Peppol International (PINT) model for Billing"
    """
    Pint is a standard for International Billing from Peppol. It is based on Peppol BIS Billing 3.
    It serves as a base for per-country specialization, while keeping a standard core for data being used
    across countries. This is not meant to be used directly, but rather to be extended by country-specific modules.

    The ANZ PINT format is the Australia & New Zealand implementation of PINT.

    * PINT Official documentation: https://docs.peppol.eu/poac/pint/pint/
    * PINT ANZ Official documentation: https://docs.peppol.eu/poac/aunz/pint-aunz/
    * A-NZ guidance notes (GN01, GN08, ...): https://a-nz-peppol.github.io/Guidance-documents/
    """

    def _export_invoice_filename(self, invoice):
        # EXTENDS account_edi_ubl_cii
        return f"{invoice.name.replace('/', '_')}_pint_anz.xml"

    def _get_customization_id(self, process_type='billing'):
        if process_type == 'billing':
            return 'urn:peppol:pint:billing-1@aunz-1'

    # -------------------------------------------------------------------------
    # EXPORT: Helpers
    # -------------------------------------------------------------------------

    def _is_supplier_gst_registered(self, supplier):
        """ Return whether the seller is registered for GST, i.e. allowed to charge GST.
        In Australia, the company ticks a checkbox. In New Zealand, having a GST number is enough.
        """
        if supplier.commercial_partner_id.country_code == 'NZ':
            return supplier.commercial_partner_id.has_vat
        return supplier.ref_company_ids[:1].l10n_au_is_gst_registered

    def _get_legal_entity_identifier(self, partner):
        """ Return the official company number of the partner: its ABN (Australia) or NZBN (New Zealand). """
        commercial_partner = partner.commercial_partner_id
        country_code = commercial_partner.country_code
        scheme = ANZ_LEGAL_ENTITY_SCHEMES.get(country_code)
        if not scheme:
            return None

        if country_code == 'AU':
            # The Tax ID of an Australian company is its ABN.
            value = commercial_partner.has_vat and commercial_partner.vat
            value = value or commercial_partner._get_additional_identifier('AU_ABN')
        else:
            # Careful: in New Zealand, the Tax ID is the GST number, not the NZBN.
            value = commercial_partner._get_additional_identifier('NZ_EN')

        # If nothing found, the Peppol address often is that same number.
        if not value:
            routing_vals = partner._get_preferred_routing_identifier_vals()
            if routing_vals.get('scheme') == scheme:
                value = routing_vals['value']

        if not value:
            return None
        return self.env['res.partner']._validate_identifier_by_scheme(scheme, value).get('value') or value

    # -------------------------------------------------------------------------
    # EXPORT: Templates
    # -------------------------------------------------------------------------

    def _ubl_is_excise_tax(self, tax_data):
        # EXTENDS account.edi.ubl
        # In A-NZ, a line can only carry GST. A tax that GST is charged on (e.g. WET, the wine tax) adds to the
        # price, so it goes as a charge on the line. See GN01.
        if super()._ubl_is_excise_tax(tax_data):
            return True
        return bool(tax_data) and tax_data['tax'].amount_type == 'percent' and tax_data['tax'].include_base_amount

    def _ubl_get_line_allowance_charge_excise_node(self, vals, excise_values):
        # EXTENDS account.edi.ubl
        node = super()._ubl_get_line_allowance_charge_excise_node(vals, excise_values)
        if excise_values['is_charge']:
            node['cbc:AllowanceChargeReasonCode'] = {'_text': 'ZZZ'}
        tax = excise_values['tax']
        node['cbc:AllowanceChargeReason'] = {'_text': tax.invoice_label or tax.name}
        return node

    def _add_invoice_line_note_nodes(self, line_node, vals):
        # EXTENDS account.edi.xml.ubl_20
        super()._add_invoice_line_note_nodes(line_node, vals)

        # A tax that GST is not charged on (e.g. LCT, the luxury car tax) is a line of its own: name it in the note.
        if removed_tax_data := vals['base_line'].get('_removed_tax_data'):
            tax = removed_tax_data['tax']
            line_node['cbc:Note'] = {'_text': tax.invoice_label or tax.name}

    def _ubl_add_line_item_commodity_classification_nodes(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_line_item_commodity_classification_nodes(vals)

        # Also tag that tax line with a code, so the buyer's software can recognise it. See GN01.
        if removed_tax_data := vals['line_vals']['base_line'].get('_removed_tax_data'):
            tax = removed_tax_data['tax']
            vals['item_node']['cac:CommodityClassification'].append({
                'cbc:ItemClassificationCode': {
                    '_text': tax.invoice_label or tax.name,
                    'listID': 'ZZZ',
                    'listVersionID': None,
                },
            })

    def _get_tax_exemption_reason(self, customer, supplier, tax):
        # EXTENDS account.edi.common
        exemption_reason = super()._get_tax_exemption_reason(customer, supplier, tax)

        # For exports (G), the default reason is a European one ("Export outside the EU").
        # A-NZ doesn't need a reason, so we only keep the one the user wrote on the tax.
        if exemption_reason.get('tax_exemption_reason_code') == 'VATEX-EU-G':
            exemption_reason = {
                'tax_exemption_reason_code': None,
                'tax_exemption_reason': (tax and tax.ubl_cii_tax_exemption_reason) or None,
            }
        return exemption_reason

    def _ubl_default_tax_category_grouping_key(self, base_line, tax_data, vals, currency):
        # EXTENDS account.edi.xml.ubl_bis3
        grouping_key = super()._ubl_default_tax_category_grouping_key(base_line, tax_data, vals, currency)
        if not grouping_key:
            return

        # A seller not registered for GST can't charge GST, so all its sales are O (outside the scope of tax).
        # See https://docs.peppol.eu/poac/aunz/pint-aunz/bis/#_tax_category_code
        # The reasons of the original categories are dropped, so that all the lines end up in a single O group.
        if not self._is_supplier_gst_registered(vals['supplier']):
            grouping_key.update({
                'tax_category_code': 'O',
                'tax_exemption_reason_code': None,
                'tax_exemption_reason': None,
            })

        # [aligned-ibrp-o-05-aunz] Category O must not have a rate ('cbc:Percent').
        if (
            grouping_key['tax_category_code'] == 'O'
            and not grouping_key['percent']
        ):
            grouping_key['percent'] = None

        return grouping_key

    def _add_invoice_header_nodes(self, document_node, vals):
        # EXTENDS account.edi.xml.ubl_bis3
        super()._add_invoice_header_nodes(document_node, vals)

        # see https://docs.peppol.eu/poac/aunz/pint-aunz/bis/#_identifying_the_a_nz_billing_specialisation
        document_node['cbc:ProfileID'] = {'_text': 'urn:peppol:bis:billing'}

    def _ubl_add_buyer_reference_node(self, vals):
        # EXTENDS account.edi.ubl_pint
        super()._ubl_add_buyer_reference_node(vals)

        # The buyer reference is a code the buyer gives us. Our own reference for the customer is not one. See GN08.
        vals['document_node']['cbc:BuyerReference'] = {'_text': None}

    def _ubl_add_order_reference_node(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_order_reference_node(vals)

        # The buyer's purchase order number. Peppol requires one: without it, GN08 says to send "NA", not our
        # invoice number.
        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            vals['document_node']['cac:OrderReference']['cbc:ID']['_text'] = vals['invoice'].ref or 'NA'

    def _ubl_add_party_tax_scheme_nodes(self, vals):
        # EXTENDS account.edi.ubl_pint
        super()._ubl_add_party_tax_scheme_nodes(vals)
        commercial_partner = vals['party_vals']['partner'].commercial_partner_id
        country_code = commercial_partner.country_code
        if country_code not in ANZ_LEGAL_ENTITY_SCHEMES or not self._need_party_tax_scheme_nodes(vals):
            return

        # The tax number is the GST number. No GST number, no tax number.
        vals['party_node']['cac:PartyTaxScheme'] = []
        if not commercial_partner.has_vat:
            return

        if country_code == 'NZ':
            # A NZ GST number has 9 digits: add a leading zero to the 8-digit ones (49098576 -> 049098576).
            gst_number = re.sub(r'\D', '', commercial_partner.vat).zfill(9)
        else:
            gst_number = self.env['res.partner']._validate_identifier_by_scheme('0151', commercial_partner.vat).get('value')
            gst_number = gst_number or commercial_partner.vat
        vals['party_node']['cac:PartyTaxScheme'].append({
            'cbc:CompanyID': {'_text': gst_number},
            'cac:TaxScheme': {
                'cbc:ID': {'_text': 'GST'},
            },
        })

    def _ubl_add_accounting_supplier_party_tax_scheme_nodes(self, vals):
        # EXTENDS account.edi.ubl_pint
        super()._ubl_add_accounting_supplier_party_tax_scheme_nodes(vals)

        # A seller not registered for GST has no GST number. Its ABN is only sent as company number.
        if not self._is_supplier_gst_registered(vals['supplier']):
            vals['party_node']['cac:PartyTaxScheme'] = []

    def _ubl_add_party_legal_entity_nodes(self, vals):
        # EXTENDS account.edi.ubl_pint
        super()._ubl_add_party_legal_entity_nodes(vals)
        partner = vals['party_vals']['partner']
        commercial_partner = partner.commercial_partner_id
        country_code = commercial_partner.country_code
        if country_code not in ANZ_LEGAL_ENTITY_SCHEMES:
            return

        # The company number is the ABN (Australia) or the NZBN (New Zealand). See GN08.
        legal_identifier = self._get_legal_entity_identifier(partner)
        vals['party_node']['cac:PartyLegalEntity'] = [{
            'cbc:RegistrationName': {'_text': commercial_partner.name},
            'cbc:CompanyID': {
                '_text': legal_identifier,
                'schemeID': ANZ_LEGAL_ENTITY_SCHEMES[country_code] if legal_identifier else None,
            },
        }]

    def _ubl_get_payment_means_payee_financial_account_node_from_partner_bank(self, vals, partner_bank):
        # EXTENDS account.edi.ubl
        node = super()._ubl_get_payment_means_payee_financial_account_node_from_partner_bank(vals, partner_bank)

        # The account name lets the buyer's bank check who it pays (Confirmation of Payee). See GN02.
        node['cbc:Name'] = {'_text': partner_bank.holder_name}

        # An Australian account number alone isn't enough: the BSB tells the bank and branch. See GN02.
        if bsb := partner_bank._get_clearing_number('AU'):
            node['cac:FinancialInstitutionBranch'] = {
                'cbc:ID': {'_text': re.sub(r'\D', '', bsb)},
            }
        return node

    def _ubl_add_customization_id_node(self, vals):
        # EXTENDS account.edi.xml.ubl_bis3
        super()._ubl_add_customization_id_node(vals)
        vals['document_node']['cbc:CustomizationID']['_text'] = 'urn:peppol:pint:billing-1@aunz-1'

    # -------------------------------------------------------------------------
    # EXPORT: Constraints
    # -------------------------------------------------------------------------

    def _export_invoice_constraints(self, invoice, vals):
        # EXTENDS account_edi_ubl_cii
        constraints = super()._export_invoice_constraints(invoice, vals)

        # Each tax needs one of the A-NZ tax categories.
        tax_total_node = vals['document_node']['cac:TaxTotal'][0]
        for tax_subtotal_node in tax_total_node['cac:TaxSubtotal']:
            if any(tax_category_node['cbc:ID']['_text'] not in ANZ_TAX_CATEGORIES for tax_category_node in tax_subtotal_node['cac:TaxCategory']):
                constraints['anz_vat_category_required'] = _("You must set a tax category on each taxes of the invoice.\nValid categories are: S, E, Z, G, O")

        # Category O (outside the scope of tax) must have no tax amount.
        is_supplier_gst_registered = self._is_supplier_gst_registered(vals['supplier'])
        count_outside_of_scope_breakdown = 0
        for tax_subtotal in tax_total_node['cac:TaxSubtotal']:
            if any(tax_category_node['cbc:ID']['_text'] != 'O' for tax_category_node in tax_subtotal['cac:TaxCategory']):
                continue
            count_outside_of_scope_breakdown += 1

            if float_is_zero(tax_subtotal['cbc:TaxAmount']['_text'], precision_digits=2):
                continue

            if is_supplier_gst_registered:
                constraints['anz_tax_breakdown_amount'] = \
                    self.env._("A tax category of type 'Not subject to tax' must have tax"
                               " amount set to 0")
            else:
                # Here the category O comes from us: we turned every tax into O because the seller isn't
                # registered for GST. So explain the real problem instead: such a seller can't charge tax.
                constraints['anz_non_gst_supplier_tax_scope'] = \
                    self.env._("Suppliers not registered for GST cannot use taxes that are"
                               " not zero-rated. Please ensure the tax category is set to"
                               " 'O' (Services outside scope of tax) with a tax amount of 0.")

        # Category O can appear only once in the tax summary.
        if count_outside_of_scope_breakdown > 1 and is_supplier_gst_registered:
            constraints['anz_duplicate_tax_breakdown'] = \
                self.env._("A tax breakdown of type 'Not subject to tax' should appear at most"
                           " once in the tax breakdown")

        for partner_type in ('supplier', 'customer'):
            partner = vals[partner_type]

            # [aligned-ibr-001-aunz] / [aligned-ibr-002-aunz] Peppol address type: ABN in Australia, GLN in New Zealand.
            identifier_vals = partner._get_preferred_routing_identifier_vals()
            partner_eas = identifier_vals.get('scheme')
            if partner.country_code == 'AU' and partner_eas != '0151':
                constraints[f'au_{partner_type}_eas_0151'] = _("The Peppol EAS must be set to ABN (0151) if the partner country is Australia.")
            elif partner.country_code == 'NZ' and partner_eas != '0088':
                constraints[f'nz_{partner_type}_eas_0088'] = _("The Peppol EAS must be set to EAN (0088) if the partner country is New Zealand.")

            # The company number (ABN or NZBN) is required for both sides. See GN08.
            country_code = partner.commercial_partner_id.country_code
            if country_code in ANZ_LEGAL_ENTITY_SCHEMES and not self._get_legal_entity_identifier(partner):
                if country_code == 'AU':
                    constraints[f'au_{partner_type}_abn_required'] = _(
                        "The ABN of %(partner)s is missing. Set it as its Tax ID.",
                        partner=partner.commercial_partner_id.display_name,
                    )
                else:
                    constraints[f'nz_{partner_type}_nzbn_required'] = _(
                        "The NZBN of %(partner)s is missing. Set it in its identifiers.",
                        partner=partner.commercial_partner_id.display_name,
                    )

        return constraints
