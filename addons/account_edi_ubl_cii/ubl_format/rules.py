"""Rule packs shared by the EN 16931 UBL formats.

Each pack checks the built document against one specification and returns {constraint_key: message}.
The keys are the ones the UBL export always used, so the errors shown to the user don't change.
"""
from stdnum.be import vat as be_vat

from odoo.addons.account.tools import dict_to_xml
from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.ubl_format.core import RulePack


def _is_empty(node, tag, nsmap):
    return dict_to_xml(node, nsmap=nsmap, tag=tag) is None


def _line_nodes(document_node):
    return [
        line_node
        for line_key in ('cac:InvoiceLine', 'cac:CreditNoteLine')
        for line_node in document_node.get(line_key, [])
    ]


class RequiredFields(RulePack):
    """ The fields Odoo needs to fill the mandatory business terms. """
    name = 'required_fields'

    def check(self, ctx):
        builder = ctx.builder
        invoice = ctx.invoice
        return {
            **builder._invoice_constraints_common(invoice),
            'ubl20_supplier_name_required': builder._check_required_fields(ctx.supplier, 'name'),
            'ubl20_customer_name_required': builder._check_required_fields(ctx.customer.commercial_partner_id, 'name'),
            'ubl20_invoice_name_required': builder._check_required_fields(invoice, 'name'),
            'ubl20_invoice_date_required': builder._check_required_fields(invoice, 'invoice_date'),
        }


class En16931Rules(RulePack):
    """ Business rules of EN 16931-1 (BR-*) and of its UBL syntax binding (UBL-SR-*). """
    name = 'EN16931'

    def check(self, ctx):
        _ = ctx.env._
        builder = ctx.builder
        document_node = ctx.document_node
        nsmap = document_node['_nsmap']
        constraints = {}

        eu_countries = ctx.env.ref('base.europe').country_ids
        customer_country = ctx.customer.country_id
        supplier_country = ctx.supplier.country_id
        if customer_country in eu_countries and supplier_country in eu_countries and customer_country != supplier_country:
            # [BR-IC-12] An intra-community supply has a deliver to country code (BT-80).
            if _is_empty(document_node['cac:Delivery']['cac:DeliveryLocation'], 'cac:DeliveryLocation', nsmap):
                constraints['cen_en16931_delivery_country_code'] = _("For intracommunity supply, the delivery address should be included.")

            # [BR-IC-11] An intra-community supply has an actual delivery date (BT-72) or an invoicing period (BG-14).
            if (
                _is_empty(document_node['cac:Delivery']['cbc:ActualDeliveryDate'], 'cbc:ActualDeliveryDate', nsmap)
                and _is_empty(document_node['cac:InvoicePeriod'], 'cac:InvoicePeriod', nsmap)
            ):
                constraints['cen_en16931_delivery_date_invoicing_period'] = _("For intracommunity supply, the actual delivery date or the invoicing period should be included.")

        # [BR-61] A credit transfer (30, 58) has the payment account identifier (BT-84). The account
        # number is required on a bank account: only check there is one.
        for node in document_node['cac:PaymentMeans']:
            if node['cbc:PaymentMeansCode']['_text'] in (30, 58):
                constraints['cen_en16931_payment_account_identifier'] = builder._check_required_fields(ctx.invoice, 'partner_bank_id')

        line_nodes = _line_nodes(document_node)

        # [BR-25] Each invoice line (BG-25) has an item name (BT-153).
        if any(not (line_node['cac:Item']['cbc:Name'] or {}).get('_text') for line_node in line_nodes):
            constraints['cen_en16931_item_name'] = _("Each invoice line should have a product or a label.")

        tax_categories_per_line = [
            [node.get('cbc:ID', {}).get('_text') for node in line_node.get('cac:Item', {}).get('cac:ClassifiedTaxCategory', [])]
            for line_node in line_nodes
        ]

        # [UBL-SR-48] Each invoice line has one and only one classified tax category.
        if any(len(tax_categories) != 1 or None in tax_categories for tax_categories in tax_categories_per_line):
            constraints['cen_en16931_tax_line'] = _("Each invoice line shall have one and only one tax.")

        # [BR-O-02] and the other [BR-XX-02] contradict each other: "Not subject to VAT" (O) can't be
        # mixed with another category.
        has_category_o = any('O' in tax_categories for tax_categories in tax_categories_per_line)
        has_only_category_o = all(set(tax_categories) == {'O'} for tax_categories in tax_categories_per_line)
        if has_category_o and not has_only_category_o:
            constraints['cen_en16931_tax_category_o'] = _("Taxes of category 'Service outside scope of tax' shall not be mixed with tax from other categories. You should split your invoice in two")

        for party_node, role in (
            (document_node['cac:AccountingSupplierParty'], 'supplier'),
            (document_node['cac:AccountingCustomerParty'], 'customer'),
        ):
            # [BR-09]/[BR-11] The seller (BT-40) and buyer (BT-55) postal addresses have a country code.
            country_code_node = party_node['cac:Party']['cac:PostalAddress']['cac:Country']['cbc:IdentificationCode']
            if _is_empty(country_code_node, 'cbc:IdentificationCode', nsmap):
                constraints[f'cen_en16931_{role}_country'] = _("The country is required for the %s.", role)

            # [BR-CO-09] The VAT identifiers (BT-31, BT-48) are prefixed by an ISO 3166-1 alpha-2 country code.
            for tax_scheme_node in party_node['cac:Party']['cac:PartyTaxScheme']:
                if (
                    tax_scheme_node['cac:TaxScheme']['cbc:ID']['_text'] == 'VAT'
                    and not tax_scheme_node['cbc:CompanyID']['_text'][:2].isalpha()
                ):
                    constraints[f'cen_en16931_{role}_vat_country_code'] = _("The VAT of the %s should be prefixed with its country code.", role)

        # [BR-57] Each deliver to address (BG-15) has a deliver to country code (BT-80).
        delivery_node = document_node['cac:Delivery']
        if delivery_node and _is_empty(delivery_node['cac:DeliveryLocation']['cac:Address']['cac:Country']['cbc:IdentificationCode'], 'cbc:IdentificationCode', nsmap):
            constraints['cen_en16931_delivery_address'] = builder._check_required_fields(ctx.invoice.partner_shipping_id, 'country_id')

        return constraints


class IbrRules(RulePack):
    """ The shared rules of Peppol PINT (IBR-*): https://docs.peppol.eu/poac/pint/pint/trn-invoice/rules/

    Most of them restate a rule of EN 16931 (IBR-003 is BR-2, ...). They are kept for their constraint
    keys, the ones the PINT export always used.
    """
    name = 'IBR'

    def check(self, ctx):
        _ = ctx.env._
        document_node = ctx.document_node
        constraints = {}

        # [IBR-003] Invoice issue date (ibt-002).
        if not document_node['cbc:IssueDate']['_text']:
            constraints['ibr_003_issue_date_required'] = _("Invoice Issue Date is missing [IBR-003].")

        # [IBR-005] Invoice currency code (ibt-005).
        if not document_node['cbc:DocumentCurrencyCode']['_text']:
            constraints['ibr_005_currency_code_required'] = _("Currency Code is missing [IBR-005].")

        supplier_party = document_node['cac:AccountingSupplierParty']['cac:Party']
        # [IBR-006] Seller name (ibt-027).
        if not supplier_party['cac:PartyName']['cbc:Name']['_text']:
            constraints['ibr_006_seller_name_required'] = _("Seller Name is missing [IBR-006].")
        # [IBR-009] Seller country code (ibt-040).
        if not supplier_party['cac:PostalAddress']['cac:Country']['cbc:IdentificationCode']['_text']:
            constraints['ibr_009_seller_country_required'] = _("Seller Country Code is missing [IBR-009].")
        # [IBR-081]/[IBR-062] Seller electronic address (ibt-034) and its scheme.
        seller_endpoint = supplier_party.get('cbc:EndpointID', {})
        if not seller_endpoint.get('_text'):
            constraints['ibr_081_seller_endpoint_required'] = _("Seller Electronic Address / Endpoint ID is missing [IBR-081].")
        if not seller_endpoint.get('schemeID'):
            constraints['ibr_062_seller_endpoint_scheme_required'] = _("Seller Electronic Address Scheme Identifier is missing [IBR-062].")

        customer_party = document_node['cac:AccountingCustomerParty']['cac:Party']
        # [IBR-007] Buyer name (ibt-044).
        if not customer_party['cac:PartyName']['cbc:Name']['_text']:
            constraints['ibr_007_buyer_name_required'] = _("Buyer Name is missing [IBR-007].")
        # [IBR-011] Buyer country code (ibt-055).
        if not customer_party['cac:PostalAddress']['cac:Country']['cbc:IdentificationCode']['_text']:
            constraints['ibr_011_buyer_country_required'] = _("Buyer Country Code is missing [IBR-011].")
        # [IBR-080]/[IBR-063] Buyer electronic address (ibt-049) and its scheme.
        buyer_endpoint = customer_party.get('cbc:EndpointID', {})
        if not buyer_endpoint.get('_text'):
            constraints['ibr_080_buyer_endpoint_required'] = _("Buyer Electronic Address / Endpoint ID is missing [IBR-080].")
        if not buyer_endpoint.get('schemeID'):
            constraints['ibr_063_buyer_endpoint_scheme_required'] = _("Buyer Electronic Address Scheme Identifier is missing [IBR-063].")

        is_credit_note = ctx.kind.is_credit_note
        line_nodes = document_node['cac:CreditNoteLine' if is_credit_note else 'cac:InvoiceLine']

        # [IBR-016] At least one invoice line (ibg-25).
        if not line_nodes:
            constraints['ibr_016_invoice_line_required'] = _("At least one Invoice Line is required [IBR-016].")

        for line_idx, line_node in enumerate(line_nodes, start=1):
            # [IBR-022]/[IBR-023] Invoiced quantity (ibt-129) and its unit of measure code (ibt-130).
            quantity_node = line_node.get('cbc:CreditedQuantity', {}) if is_credit_note else line_node['cbc:InvoicedQuantity']
            if quantity_node.get('_text') is None:
                constraints[f'ibr_022_line_qty_required_{line_idx}'] = _("Line %s: Invoiced quantity is missing [IBR-022].", line_idx)
            if not quantity_node.get('unitCode'):
                constraints[f'ibr_023_line_unit_code_required_{line_idx}'] = _("Line %s: Invoiced quantity unit of measure code is missing [IBR-023].", line_idx)

            # [IBR-024] Invoice line net amount (ibt-131).
            if not isinstance(line_node['cbc:LineExtensionAmount']['_text'], FloatFmt):
                constraints[f'ibr_024_line_net_amount_required_{line_idx}'] = _("Line %s: Invoice line net amount is missing [IBR-024].", line_idx)

            item_node = line_node['cac:Item']
            # [IBR-025] Item name (ibt-153).
            if not (item_node.get('cbc:Name') or {}).get('_text'):
                constraints[f'ibr_025_item_name_required_{line_idx}'] = _("Line %s: Item name is missing [IBR-025].", line_idx)

            # [IBR-026]/[IBR-027] Item net price (ibt-146), not negative.
            net_price = line_node['cac:Price']['cbc:PriceAmount']['_text']
            if not isinstance(net_price, FloatFmt):
                constraints[f'ibr_026_price_amount_required_{line_idx}'] = _("Line %s: Item net price is missing [IBR-026].", line_idx)
            elif float(net_price) < 0:
                constraints[f'ibr_027_price_amount_negative_{line_idx}'] = _("Line %s: Item net price MUST NOT be negative [IBR-027].", line_idx)

            # [IBR-SR-58] Invoiced item tax category code (ibt-151).
            if not all(node['cbc:ID']['_text'] for node in item_node['cac:ClassifiedTaxCategory']):
                constraints[f'ibr_sr_58_line_tax_category_required_{line_idx}'] = _("Line %s: Item tax category code is missing [IBR-SR-58].", line_idx)

            # Line allowances (ibg-27) and charges (ibg-28).
            for charge_idx, allowance_charge_node in enumerate(line_node['cac:AllowanceCharge'], start=1):
                amount = allowance_charge_node['cbc:Amount']['_text']
                reason = (allowance_charge_node.get('cbc:AllowanceChargeReason') or {}).get('_text')
                reason_code = (allowance_charge_node.get('cbc:AllowanceChargeReasonCode') or {}).get('_text')
                if allowance_charge_node['cbc:ChargeIndicator']['_text'] == 'true':
                    # [IBR-036]/[IBR-038] A charge has an amount and a reason or reason code.
                    if not isinstance(amount, FloatFmt):
                        constraints[f'ibr_036_charge_amount_required_{charge_idx}'] = _("Document Charge %(charge)s of line %(line)s: Amount is missing [IBR-036].", charge=charge_idx, line=line_idx)
                    if not reason and not reason_code:
                        constraints[f'ibr_038_charge_reason_required_{charge_idx}'] = _("Document Charge %(charge)s of line %(line)s: Reason or Reason Code is required [IBR-038].", charge=charge_idx, line=line_idx)
                else:
                    # [IBR-031]/[IBR-033] An allowance has an amount and a reason or reason code.
                    if not isinstance(amount, FloatFmt):
                        constraints[f'ibr_031_allowance_amount_required_{charge_idx}'] = _("Document Allowance %(charge)s of line %(line)s: Amount is missing [IBR-031].", charge=charge_idx, line=line_idx)
                    if not reason and not reason_code:
                        constraints[f'ibr_033_allowance_reason_required_{charge_idx}'] = _("Document Allowance %(charge)s of line %(line)s: Reason or Reason Code is required [IBR-033].", charge=charge_idx, line=line_idx)

        return constraints


class PeppolRules(RulePack):
    """ Rules of Peppol for every document exchanged on the network (PEPPOL-EN16931-R*, PEPPOL-COMMON-R*):
    https://docs.peppol.eu/poacc/billing/3.0/rules/ubl-peppol/
    """
    name = 'PEPPOL'

    def check(self, ctx):
        _ = ctx.env._
        document_node = ctx.document_node
        constraints = {}

        # [PEPPOL-EN16931-R003] A buyer reference (BT-10) or a purchase order reference (BT-13).
        if not document_node['cbc:BuyerReference']['_text'] and not document_node['cac:OrderReference']['cbc:ID']['_text']:
            constraints['cen_en16931_buyer_reference_and_order_reference_must_not_be_both_present'] = _("A buyer reference or purchase order reference must be provided.")

        if ctx.env.context.get('from_peppol'):
            # [PEPPOL-EN16931-R010] The buyer electronic address (BT-49).
            if not document_node['cac:AccountingCustomerParty']['cac:Party']['cbc:EndpointID']['_text']:
                constraints['ubl_peppol_en16931-r010'] = _(
                    "[PEPPOL-EN16931-R010] An electronic address (EAS) must be provided on the customer '%s'.",
                    ctx.customer.display_name,
                )
            # [PEPPOL-EN16931-R020] The seller electronic address (BT-34).
            if not document_node['cac:AccountingSupplierParty']['cac:Party']['cbc:EndpointID']['_text']:
                constraints['ubl_peppol_en16931-r020'] = _(
                    "[PEPPOL-EN16931-R020] An electronic address (EAS) must be provided on the company '%s'.",
                    ctx.supplier.display_name,
                )

        # [PEPPOL-COMMON-R043] A Belgian enterprise number (0208) is valid.
        for partner, role in ((ctx.supplier, 'supplier'), (ctx.customer, 'customer')):
            if (
                partner.country_id.code == 'BE'
                and (be_en := partner._get_additional_identifier('BE_EN'))
                and not be_vat.is_valid(be_en)
            ):
                constraints[f'PEPPOL-COMMON-R043_{role}'] = _("%s should have a valid KBO/BCE number set as additional identifier (BE_EN).", partner.display_name)

        return constraints


REQUIRED_FIELDS = RequiredFields()
EN16931_RULES = En16931Rules()
IBR_RULES = IbrRules()
PEPPOL_RULES = PeppolRules()
