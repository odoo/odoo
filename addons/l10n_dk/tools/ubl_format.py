"""OIOUBL 2.1, the Danish UBL 2.1 (NemHandel).

* OIOUBL 2.1 classes and code lists: https://www.oioubl.info/Classes/en/
* Schematron: https://rep.erst.dk/git/openebusiness/common/-/tree/master/resources/Schematrons/OIOUBL

OIOUBL is no EN 16931 CIUS: it derives from the generic UBL_21. Compared to it:
* the amounts have 2 decimals, whatever the currency;
* the profile, the type codes, the addresses, the party identifiers, the tax categories and the tax
  scheme come from the OIOUBL code lists;
* the TaxExclusiveAmount of the monetary total is the tax amount, not the untaxed amount;
* the PriceAmount of a line is net of its discount.
"""
from odoo.tools import html2plaintext
from odoo.tools.business_data import street_split
from odoo.tools.float_utils import float_round

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.ubl_format.core import RulePack
from odoo.addons.account_edi_ubl_cii.ubl_format.reading import InvoiceLines, UntaxedAmount
from odoo.addons.account_edi_ubl_cii.ubl_format.ubl_21 import (
    UBL_21,
    UBL_21_RULES,
    Ubl21Address,
    Ubl21Header,
    Ubl21Lines,
    Ubl21MonetaryTotal,
    Ubl21Party,
    Ubl21PaymentMeans,
    Ubl21PaymentTerms,
    Ubl21Preparation,
    Ubl21Taxes,
    amount_node,
)

DANISH_NATIONAL_IT_AND_TELECOM_AGENCY_ID = '320'

UBL_TO_OIOUBL_TAX_CATEGORY_ID_MAPPING = {
    # Simple mapping between tax type provided in UBL and what is accepted in OIOUBL
    # https://docs.peppol.eu/poacc/billing/3.0/codelist/UNCL5305/
    # https://www.oioubl.info/codelists/en/urn_oioubl_id_taxcategoryid-1.1.html
    'AE': 'ReverseCharge',
    'E': 'ZeroRated',
    'S': 'StandardRated',
    'Z': 'ZeroRated',
    'G': 'ZeroRated',
    'O': 'ZeroRated',
    'K': 'ReverseCharge',
    'L': 'ZeroRated',
    'M': 'ZeroRated',
}

SCHEME_ID_MAPPING = {
    '0088': 'GLN',
    '0184': 'DK:CVR',
    '9918': 'IBAN',
    '0198': 'DK:SE',
}


def vat_tax_scheme_node():
    """ The VAT tax scheme (https://www.oioubl.info/codelists/en/urn_oioubl_id_taxschemeid-1.5.html). """
    return {
        'cbc:ID': {
            '_text': 63,
            'schemeID': 'urn:oioubl:id:taxschemeid-1.5',
        },
        'cbc:Name': {'_text': 'Moms'},
    }


def format_vat_number(partner, vat):
    vat = (vat or '').replace(' ', '')
    if vat[:2].isnumeric():
        vat = partner.country_code.upper() + vat
    return vat


def oioubl_type_code_node(type_code):
    return {
        '_text': type_code,
        'listID': 'urn:oioubl:codelist:invoicetypecode-1.2',
        'listAgencyID': DANISH_NATIONAL_IT_AND_TELECOM_AGENCY_ID,
    }


class OioublPreparation(Ubl21Preparation):
    """ OIOUBL needs the amounts with 2 decimals. """

    def currency_decimal_places(self, builder, currency):
        return 2


class OioublHeader(Ubl21Header):
    """ The OIOUBL profile and the type codes of the OIOUBL code list. """

    def build(self, ctx):
        super().build(ctx)
        family = ctx.kind.family
        ctx.document_node.update({
            'cbc:ProfileID': {
                '_text': 'Procurement-BilSim-1.0',
                'schemeID': 'urn:oioubl:id:profileid-1.6',
                'schemeAgencyID': DANISH_NATIONAL_IT_AND_TELECOM_AGENCY_ID,
            },
            'cbc:InvoiceTypeCode': oioubl_type_code_node(380) if family == 'invoice' else None,
            'cbc:CreditNoteTypeCode': oioubl_type_code_node(381) if family == 'credit_note' else None,
        })


class OioublAddress(Ubl21Address):
    """ A structured Danish address (https://www.oioubl.info/Classes/en/Address.html). """

    def node(self, partner):
        address_node = super().node(partner)
        address = street_split(partner.street)
        address_node.update({
            # Could be 'UN/CEFACT codelist 3477' instead of 'StructuredDK' for a partner out of Denmark: not
            # implemented, as 'StructuredDK' is enough.
            'cbc:AddressFormatCode': {
                '_text': 'StructuredDK',
                'listAgencyID': DANISH_NATIONAL_IT_AND_TELECOM_AGENCY_ID,
                'listID': 'urn:oioubl:codelist:addressformatcode-1.1',
            },
            'cbc:StreetName': {'_text': address.get('street_name')},
            'cbc:BuildingNumber': {'_text': address.get('street_number')},
        })
        return address_node


class OioublParty(Ubl21Party):
    """ The party identifiers: the NemHandel endpoint, the CVR and the SE number. """

    def party_node(self, ctx, partner):
        party_node = super().party_node(ctx, partner)
        partner = partner.commercial_partner_id
        vat = format_vat_number(partner, partner.vat)
        # Legal registration id, country-prefixed (DK CVR, FR SIRET, ...); fall back to the VAT.
        legal_value = partner._get_preferred_legal_entity_identifier_vals().get('value')
        cvr = format_vat_number(partner, legal_value) or vat
        # Even if not enforced by the Schematron, only the CVR (or the CPR, unused) can be used
        # (https://oioubl21.oioubl.dk/Classes/da/PartyLegalEntity.html).
        party_node['cac:PartyLegalEntity']['cbc:CompanyID'] = {
            '_text': cvr,
            'schemeID': 'DK:CVR' if vat[:2] == 'DK' else 'ZZZ',
        }
        if vat and vat != '/':
            party_node['cac:PartyTaxScheme'].update({
                # Only DK:SE in PartyTaxScheme (https://oioubl21.oioubl.dk/Classes/da/PartyTaxScheme.html).
                'cbc:CompanyID': {
                    '_text': vat,
                    'schemeID': 'DK:SE' if vat[:2] == 'DK' else 'ZZZ',
                },
                'cac:TaxScheme': vat_tax_scheme_node(),
            })
        prefix = 'DK' if partner.nemhandel_identifier_type in {'0184', '0198'} else ''
        if partner.nemhandel_identifier_type and partner.nemhandel_identifier_value:
            party_node['cbc:EndpointID'] = {
                '_text': f'{prefix}{partner.nemhandel_identifier_value}',
                'schemeID': SCHEME_ID_MAPPING[partner.nemhandel_identifier_type],
            }
        if partner.nemhandel_identifier_value or partner.ref:
            party_node['cac:PartyIdentification'] = {
                'cbc:ID': {
                    '_text': f'{prefix}{partner.nemhandel_identifier_value or partner.ref}',
                    'schemeID': SCHEME_ID_MAPPING[partner.nemhandel_identifier_type],
                },
            }
        return party_node


class OioublTaxes(Ubl21Taxes):
    """ The tax categories and the tax scheme of the OIOUBL code lists. """

    def category_node(self, grouping_key):
        # https://www.oioubl.info/Classes/en/TaxCategory.html
        tax_category_node = super().category_node(grouping_key)
        tax_category_node['cbc:ID'] = {
            '_text': UBL_TO_OIOUBL_TAX_CATEGORY_ID_MAPPING.get(grouping_key['tax_category_code']),
            'schemeID': 'urn:oioubl:id:taxcategoryid-1.3',
            'schemeAgencyID': DANISH_NATIONAL_IT_AND_TELECOM_AGENCY_ID,
        }
        tax_category_node['cac:TaxScheme'] = vat_tax_scheme_node()
        # [W-LIB230] The Name of a tax category is only used in the NES profiles.
        tax_category_node['cbc:Name'] = None
        return tax_category_node

    def subtotal_node(self, vals, grouping_key, tax_details):
        # No Percent in a TaxSubtotal (https://www.oioubl.info/Classes/en/TaxSubtotal.html).
        return {**super().subtotal_node(vals, grouping_key, tax_details), 'cbc:Percent': None}


class OioublPaymentMeans(Ubl21PaymentMeans):
    """ The payment means code 1 ("unknown"): 30 isn't allowed, and the actual means can't be deduced
    from the invoice. The address of the supplier's bank is left out.
    """

    def payment_means_code(self, ctx):
        return 1, 'unknown'

    def payment_means_node(self, ctx):
        payment_means_node = super().payment_means_node(ctx)
        financial_institution = (
            (payment_means_node.get('cac:PayeeFinancialAccount') or {})
            .get('cac:FinancialInstitutionBranch') or {}
        ).get('cac:FinancialInstitution')
        if ctx.invoice.partner_bank_id in ctx.supplier.bank_ids and financial_institution:
            financial_institution['cac:Address'] = None
        return payment_means_node


class OioublPaymentTerms(Ubl21PaymentTerms):
    """ One PaymentTerms per installment, with its amount and due date. """

    def build(self, ctx):
        invoice = ctx.invoice
        if not (payment_term := invoice.invoice_payment_term_id):
            return
        sign = 1 if invoice.is_inbound(include_receipts=True) else -1
        ctx.document_node['cac:PaymentTerms'] = [
            {
                'cbc:ID': {'_text': line.id},
                'cbc:Note': {'_text': html2plaintext(payment_term.note)},
                'cbc:Amount': {
                    '_text': FloatFmt(sign * line.amount_currency, 2),
                    'currencyID': line.currency_id.name,
                },
                'cac:SettlementPeriod': {
                    'cbc:StartDate': {'_text': invoice.invoice_date},
                    'cbc:EndDate': {'_text': line.date_maturity},
                },
            }
            for line in invoice.line_ids.filtered(lambda line: line.display_type == 'payment_term').sorted('date_maturity')
        ]


class OioublMonetaryTotal(Ubl21MonetaryTotal):
    """ The TaxExclusiveAmount is the tax amount; no PrepaidAmount when nothing is paid. """

    def monetary_total_node(self, ctx):
        vals = ctx.vals
        currency_suffix = vals['currency_suffix']
        monetary_total_node = super().monetary_total_node(ctx)
        monetary_total_node['cbc:TaxExclusiveAmount'] = amount_node(
            vals,
            vals[f'tax_inclusive_amount{currency_suffix}'] - vals[f'tax_exclusive_amount{currency_suffix}'],
        )
        if monetary_total_node['cbc:PrepaidAmount']['_text'] == 0:
            monetary_total_node['cbc:PrepaidAmount'] = None
        return monetary_total_node


class OioublLines(Ubl21Lines):
    """ The PriceAmount is net of the discount; the discount has the tax categories of the line. """

    def price_node(self, ctx, vals):
        product_price_dp = ctx.env['decimal.precision'].precision_get('Product Price')
        return {
            # [F-INV348] The LineExtensionAmount is PriceAmount * Quantity.
            'cbc:PriceAmount': {
                '_text': float_round(
                    vals[f"gross_price_unit{vals['currency_suffix']}"] * (1 - vals['base_line']['discount'] / 100),
                    precision_digits=product_price_dp,
                ),
                'currencyID': vals['currency_name'],
            },
        }

    def discount_allowance_charge_node(self, ctx, vals):
        if not (charge_node := super().discount_allowance_charge_node(ctx, vals)):
            return None
        aggregated_tax_details = ctx.env['account.tax']._aggregate_base_line_tax_details(vals['base_line'], vals['tax_grouping_function'])
        return {
            **charge_node,
            'cac:TaxCategory': ctx.section('taxes').category_nodes(aggregated_tax_details),
        }


class OioublRules(RulePack):
    """ The building number of the parties' street, their VAT, the CVR of the supplier and the SIRET of a
    French partner.
    """
    name = 'OIOUBL'

    def check(self, ctx):
        builder = ctx.builder
        supplier = ctx.supplier
        constraints = {}
        for partner_type in ('supplier', 'customer'):
            partner = ctx.vals[partner_type]
            if not street_split(partner.street).get('street_number'):
                constraints[f'oioubl21_{partner_type}_building_number_required'] = ctx.env._(
                    "The following partner's street number is missing: %s", partner.display_name,
                )
            if partner.country_code == 'FR' and not partner.commercial_partner_id._get_additional_identifier('FR_SIRET'):
                constraints['oioubl21_siret_required_for_french_partner'] = ctx.env._(
                    "A SIRET is required for the french partner: %s", partner.display_name,
                )
            constraints[f'oioubl21_{partner_type}_vat_required'] = builder._check_required_fields(partner.commercial_partner_id, 'vat')
        if not supplier._get_additional_identifier('DK_CVR'):
            constraints['oioubl21_supplier_cvr_required'] = ctx.env._(
                "The Danish CVR is required for the supplier: %s", supplier.display_name,
            )
        return constraints


OIOUBL_RULES = OioublRules()


# -------------------------------------------------------------------------
# IMPORT
# -------------------------------------------------------------------------

class OioublLinesReader(InvoiceLines):
    """ The PriceAmount is net of the line allowances/charges (see OioublLines): the gross price unit is
    restored, so that they're kept as a discount.
    """

    def _add_price_unit_quantity_discount(self, ictx, line_values):
        super()._add_price_unit_quantity_discount(ictx, line_values)
        to_write = line_values['to_write']
        quantity = to_write['quantity']
        if not quantity or not line_values['line_tree'].findtext('./{*}Price/{*}PriceAmount'):
            return

        total_allowances = sum(allowance['amount'] for allowance in line_values['allowances'])
        total_charges = sum(charge['amount'] for charge in line_values['charges'])
        discount_amount = to_write['price_unit'] * quantity * to_write['discount'] / 100
        to_write['price_unit'] += (total_allowances - total_charges) / quantity
        gross_subtotal = to_write['price_unit'] * quantity
        to_write['discount'] = (discount_amount * 100 / gross_subtotal) if gross_subtotal else 0.0


class OioublUntaxedAmount(UntaxedAmount):
    """ The TaxExclusiveAmount is the tax amount (see OioublMonetaryTotal). """

    def _tax_exclusive_amount(self, ictx):
        tax_amount_str = ictx.tree.findtext('./{*}LegalMonetaryTotal/{*}TaxExclusiveAmount')
        tax_inclusive_amount_str = ictx.tree.findtext('./{*}LegalMonetaryTotal/{*}TaxInclusiveAmount')
        if not tax_amount_str or not tax_inclusive_amount_str:
            return None
        return float(tax_inclusive_amount_str) - float(tax_amount_str)


# -------------------------------------------------------------------------
# FORMAT
# -------------------------------------------------------------------------

OIOUBL_21 = UBL_21.derive(
    code='oioubl_21',
    customization_ids={'billing': 'OIOUBL-2.1'},
    sections={
        'address': OioublAddress(),
        'taxes': OioublTaxes(),
        'header': OioublHeader(),
        'supplier_party': OioublParty('supplier'),
        'customer_party': OioublParty('customer'),
        'payment_means': OioublPaymentMeans(),
        'payment_terms': OioublPaymentTerms(),
        'lines': OioublLines(),
        'monetary_total': OioublMonetaryTotal(),
    },
    rule_packs=(UBL_21_RULES, OIOUBL_RULES),
    preparation=OioublPreparation(),
    readers={
        'lines': OioublLinesReader(),
        'untaxed_amount': OioublUntaxedAmount(),
    },
)
