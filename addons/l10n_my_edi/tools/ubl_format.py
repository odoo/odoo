"""MyInvois: the e-invoice of the Malaysian Inland Revenue Board (LHDN), UBL 2.1 version 1.1.

* MyInvois SDK, documents: https://sdk.myinvois.hasil.gov.my/documents/
* Invoice v1.1: https://sdk.myinvois.hasil.gov.my/documents/invoice-v1-1/

The document of a `myinvois.document`: one invoice, credit note, debit note or refund note, or a
consolidated invoice grouping several invoices (or PoS orders, see l10n_my_edi_pos) of the general
public. These are no EN 16931 documents: MYINVOIS_UBL is a base format of its own, none of its sections
comes from the EN 16931 ones. Compared to an EN 16931 invoice:
* every document is an Invoice: its InvoiceTypeCode (01 to 04, 11 to 14 when self-billed) tells the
  credit, debit and refund notes apart;
* the parties are identified by their TIN and their registration number (PartyIdentification), the
  supplier by its MSIC code (IndustryClassificationCode); the countries are ISO 3166-1 alpha-3 codes;
* the tax categories are the Malaysian tax types (01 sales tax, 02 service tax, ..., E exempted, 06
  not applicable), in the tax scheme OTH;
* the issue date and time are the time of the export, in UTC.
"""
import re
from datetime import UTC, datetime

from lxml import etree

from odoo.tools import html2plaintext
from odoo.tools.float_utils import float_is_zero, float_round

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.ubl_format.core import (
    DocKind,
    Preparation,
    RulePack,
    Section,
    UblFormat,
)

# The ISO 3166-1 alpha-3 code of each country, by alpha-2 code.
COUNTRY_CODE_MAP = {
    "BD": "BGD", "BE": "BEL", "BF": "BFA", "BG": "BGR", "BA": "BIH", "BB": "BRB", "WF": "WLF", "BL": "BLM", "BM": "BMU",
    "BN": "BRN", "BO": "BOL", "BH": "BHR", "BI": "BDI", "BJ": "BEN", "BT": "BTN", "JM": "JAM", "BV": "BVT", "BW": "BWA",
    "WS": "WSM", "BQ": "BES", "BR": "BRA", "BS": "BHS", "JE": "JEY", "BY": "BLR", "BZ": "BLZ", "RU": "RUS", "RW": "RWA",
    "RS": "SRB", "TL": "TLS", "RE": "REU", "TM": "TKM", "TJ": "TJK", "RO": "ROU", "TK": "TKL", "GW": "GNB", "GU": "GUM",
    "GT": "GTM", "GS": "SGS", "GR": "GRC", "GQ": "GNQ", "GP": "GLP", "JP": "JPN", "GY": "GUY", "GG": "GGY", "GF": "GUF",
    "GE": "GEO", "GD": "GRD", "GB": "GBR", "GA": "GAB", "SV": "SLV", "GN": "GIN", "GM": "GMB", "GL": "GRL", "GI": "GIB",
    "GH": "GHA", "OM": "OMN", "TN": "TUN", "JO": "JOR", "HR": "HRV", "HT": "HTI", "HU": "HUN", "HK": "HKG", "HN": "HND",
    "HM": "HMD", "VE": "VEN", "PR": "PRI", "PS": "PSE", "PW": "PLW", "PT": "PRT", "SJ": "SJM", "PY": "PRY", "IQ": "IRQ",
    "PA": "PAN", "PF": "PYF", "PG": "PNG", "PE": "PER", "PK": "PAK", "PH": "PHL", "PN": "PCN", "PL": "POL", "PM": "SPM",
    "ZM": "ZMB", "EH": "ESH", "EE": "EST", "EG": "EGY", "ZA": "ZAF", "EC": "ECU", "IT": "ITA", "VN": "VNM", "SB": "SLB",
    "ET": "ETH", "SO": "SOM", "ZW": "ZWE", "SA": "SAU", "ES": "ESP", "ER": "ERI", "ME": "MNE", "MD": "MDA", "MG": "MDG",
    "MF": "MAF", "MA": "MAR", "MC": "MCO", "UZ": "UZB", "MM": "MMR", "ML": "MLI", "MO": "MAC", "MN": "MNG", "MH": "MHL",
    "MK": "MKD", "MU": "MUS", "MT": "MLT", "MW": "MWI", "MV": "MDV", "MQ": "MTQ", "MP": "MNP", "MS": "MSR", "MR": "MRT",
    "IM": "IMN", "UG": "UGA", "TZ": "TZA", "MY": "MYS", "MX": "MEX", "IL": "ISR", "FR": "FRA", "IO": "IOT", "SH": "SHN",
    "FI": "FIN", "FJ": "FJI", "FK": "FLK", "FM": "FSM", "FO": "FRO", "NI": "NIC", "NL": "NLD", "NO": "NOR", "NA": "NAM",
    "VU": "VUT", "NC": "NCL", "NE": "NER", "NF": "NFK", "NG": "NGA", "NZ": "NZL", "NP": "NPL", "NR": "NRU", "NU": "NIU",
    "CK": "COK", "XK": "XKX", "CI": "CIV", "CH": "CHE", "CO": "COL", "CN": "CHN", "CM": "CMR", "CL": "CHL", "CC": "CCK",
    "CA": "CAN", "CG": "COG", "CF": "CAF", "CD": "COD", "CZ": "CZE", "CY": "CYP", "CX": "CXR", "CR": "CRI", "CW": "CUW",
    "CV": "CPV", "CU": "CUB", "SZ": "SWZ", "SY": "SYR", "SX": "SXM", "KG": "KGZ", "KE": "KEN", "SS": "SSD", "SR": "SUR",
    "KI": "KIR", "KH": "KHM", "KN": "KNA", "KM": "COM", "ST": "STP", "SK": "SVK", "KR": "KOR", "SI": "SVN", "KP": "PRK",
    "KW": "KWT", "SN": "SEN", "SM": "SMR", "SL": "SLE", "SC": "SYC", "KZ": "KAZ", "KY": "CYM", "SG": "SGP", "SE": "SWE",
    "SD": "SDN", "DO": "DOM", "DM": "DMA", "DJ": "DJI", "DK": "DNK", "VG": "VGB", "DE": "DEU", "YE": "YEM", "DZ": "DZA",
    "US": "USA", "UY": "URY", "YT": "MYT", "UM": "UMI", "LB": "LBN", "LC": "LCA", "LA": "LAO", "TV": "TUV", "TW": "TWN",
    "TT": "TTO", "TR": "TUR", "LK": "LKA", "LI": "LIE", "LV": "LVA", "TO": "TON", "LT": "LTU", "LU": "LUX", "LR": "LBR",
    "LS": "LSO", "TH": "THA", "TF": "ATF", "TG": "TGO", "TD": "TCD", "TC": "TCA", "LY": "LBY", "VA": "VAT", "VC": "VCT",
    "AE": "ARE", "AD": "AND", "AG": "ATG", "AF": "AFG", "AI": "AIA", "VI": "VIR", "IS": "ISL", "IR": "IRN", "AM": "ARM",
    "AL": "ALB", "AO": "AGO", "AQ": "ATA", "AS": "ASM", "AR": "ARG", "AU": "AUS", "AT": "AUT", "AW": "ABW", "IN": "IND",
    "AX": "ALA", "AZ": "AZE", "IE": "IRL", "ID": "IDN", "UA": "UKR", "QA": "QAT", "MZ": "MOZ",
}

# The generic TINs (https://sdk.myinvois.hasil.gov.my/faq/#what-is-the-generic-tin-to-be-used): the
# general public (consolidated invoices), a foreign buyer, a foreign supplier (self-billing).
GENERAL_PUBLIC_TIN = 'EI00000000010'
FOREIGN_BUYER_TIN = 'EI00000000020'
FOREIGN_SUPPLIER_TIN = 'EI00000000030'


# -------------------------------------------------------------------------
# DOCUMENT KINDS
# -------------------------------------------------------------------------

# Every document is an Invoice (family 'invoice'): the InvoiceTypeCode tells the kinds apart.
INVOICE = DocKind('invoice', 'invoice', 'billing', '01')
CREDIT_NOTE = DocKind('credit_note', 'invoice', 'billing', '02')
DEBIT_NOTE = DocKind('debit_note', 'invoice', 'billing', '03')
REFUND_NOTE = DocKind('refund_note', 'invoice', 'billing', '04')
SELF_INVOICE = DocKind('self_invoice', 'invoice', 'selfbilling', '11')
SELF_CREDIT_NOTE = DocKind('self_credit_note', 'invoice', 'selfbilling', '12')
SELF_DEBIT_NOTE = DocKind('self_debit_note', 'invoice', 'selfbilling', '13')
SELF_REFUND_NOTE = DocKind('self_refund_note', 'invoice', 'selfbilling', '14')

MYINVOIS_KINDS = {
    kind.code: kind
    for kind in (INVOICE, CREDIT_NOTE, DEBIT_NOTE, REFUND_NOTE, SELF_INVOICE, SELF_CREDIT_NOTE, SELF_DEBIT_NOTE, SELF_REFUND_NOTE)
}
KINDS_BY_TYPE_CODE = {kind.type_code: kind for kind in MYINVOIS_KINDS.values()}


def is_adjustment(kind):
    """ A credit, debit or refund note, self-billed or not: it references the document it adjusts. """
    return kind.type_code not in (INVOICE.type_code, SELF_INVOICE.type_code)


def amount_node(vals, amount):
    """ An amount in the currency of the document. """
    return {
        '_text': FloatFmt(amount, vals['currency_dp']),
        'currencyID': vals['currency_name'],
    }


def formatted_phone_number(number):
    """ The phone number, in the E.164 format MyInvois requires. Don't try to reformat it too much. """
    if not number:
        return ''
    return number.replace(' ', '').replace('(', '').replace(')', '').replace('-', '')


def is_document_allowance_charge(base_line):
    """ The early payment discounts are reported as document AllowanceCharges rather than as lines. """
    return base_line['special_type'] == 'early_payment'


# -------------------------------------------------------------------------
# EXPORT VALUES
# -------------------------------------------------------------------------

class MyInvoisPreparation(Preparation):
    """ The export values of a `myinvois.document`: its kind, the parties, the base lines (one per
    group of records when it is a consolidated invoice, see `myinvois.document._get_rounded_base_lines`),
    the tax grouping functions and the totals.
    """

    def prepare(self, builder, myinvois_document):
        vals = {'myinvois_document': myinvois_document}
        self._add_config_vals(builder, vals)
        builder._define_document_type(vals, KINDS_BY_TYPE_CODE[vals['document_type_code']].code)
        vals['base_lines'] = myinvois_document._get_rounded_base_lines()
        self._setup_base_lines(builder, vals)
        currency = vals['currency_id']
        vals.update({
            'currency_suffix': '_currency',
            'currency_dp': builder._get_currency_decimal_places(currency),
            'currency_name': currency.name,
        })
        vals['total_grouping_function'], vals['tax_grouping_function'] = self._grouping_functions(vals)
        self._add_monetary_total_vals(builder, vals)
        self._add_paid_amount_vals(builder, vals)
        return vals

    def _add_config_vals(self, builder, vals):
        myinvois_document = vals['myinvois_document']
        supplier = myinvois_document.company_id.partner_id.commercial_partner_id

        if myinvois_document._is_consolidated_invoice() or myinvois_document._is_consolidated_invoice_refund():
            customer = builder.env['res.partner'].search(
                domain=[
                    *builder.env['res.partner']._check_company_domain(myinvois_document.company_id),
                    '|',
                    ('vat', '=', GENERAL_PUBLIC_TIN),
                    ('l10n_my_edi_malaysian_tin', '=', GENERAL_PUBLIC_TIN),
                ],
                limit=1,
            )

            if not customer and myinvois_document._is_consolidated_invoice():
                # This could happen if the General Public partner wasn't loaded, or was deleted.
                # To keep it simple, we will simply use a temporary partner record with the same data for that case.
                customer = builder.env['res.partner'].new({
                    'name': 'General Public',
                    'vat': GENERAL_PUBLIC_TIN,
                    'country_id': builder.env.ref('base.my'),
                    'state_id': builder.env.ref('base.state_my_jhr'),
                    'phone': 'NA',
                    'street': 'NA',
                    'city': 'NA',
                    'l10n_my_identification_type': 'BRN',
                    'l10n_my_identification_number': 'NA',
                    'l10n_my_edi_industrial_classification': builder.env.ref('l10n_my_edi.class_00000', raise_if_not_found=False),
                })
            delivery = customer  # The refund of a consolidated invoice is delivered to the general public.
            payment_term = None  # It wouldn't make sense in a consolidated invoice.
        else:
            invoice = myinvois_document.invoice_ids[0]  # Otherwise it would be a consolidated invoice.
            customer = invoice.partner_id
            delivery = invoice.partner_shipping_id or customer
            payment_term = invoice.invoice_payment_term_id

        document_type_code, original_documents = self._document_type_code(builder, myinvois_document)
        # In case of self billing, we want to invert the supplier and customer.
        if KINDS_BY_TYPE_CODE[document_type_code].is_self_billing:
            supplier, customer = customer, supplier
            delivery = customer
            document_ref = ','.join([invoice.ref for invoice in myinvois_document.invoice_ids if invoice.ref]) or None
        else:
            document_ref = None

        vals.update({
            'document_type_code': document_type_code,
            'original_documents': original_documents,
            'document_name': myinvois_document.name,
            'supplier': supplier,
            'customer': customer,
            'delivery': delivery,
            'company': myinvois_document.company_id,
            'currency': myinvois_document.currency_id,
            'currency_id': myinvois_document.currency_id,
            'company_currency_id': myinvois_document.company_id.currency_id,
            'custom_form_reference': myinvois_document.myinvois_custom_form_reference,
            'document_ref': document_ref,
            'incoterm_id': myinvois_document.invoice_ids.invoice_incoterm_id,
            'invoice_payment_term_id': payment_term,
        })

    def _document_type_code(self, builder, myinvois_document):
        """ The InvoiceTypeCode of the document, and the document(s) it adjusts if any. """
        document_type_code = INVOICE.type_code
        original_documents = None

        # For consolidated invoices, we treat PoS documents as invoice (01) but for accounting documents, we need to look into it for the exact type.
        if not myinvois_document._is_consolidated_invoice() or bool(myinvois_document.invoice_ids):
            invoices = myinvois_document.invoice_ids
            ref_invoice = invoices[0]  # There is only ever one move_type in a same document
            if builder.env['myinvois.document']._myinvois_is_debit_notes_used() and ref_invoice.debit_origin_id:
                document_type_code = '03' if ref_invoice.move_type == 'out_invoice' else '13'
                original_documents = invoices.debit_origin_id._get_active_myinvois_document()
            elif ref_invoice.is_refund():
                is_refund, refunded_document = builder._l10n_my_edi_get_refund_details(invoices)
                if is_refund:
                    document_type_code = '04' if ref_invoice.move_type == 'out_refund' else '14'
                else:
                    document_type_code = '02' if ref_invoice.move_type == 'out_refund' else '12'
                original_documents = refunded_document
            else:
                document_type_code = '01' if ref_invoice.move_type == 'out_invoice' else '11'

        return document_type_code, original_documents

    def _setup_base_lines(self, builder, vals):
        """ The fixed taxes: a recycling contribution (affecting the base of the other taxes) is a charge of
        its line, another fixed tax (e.g. an emptying tax) becomes a line of its own. The cash rounding
        lines go to PayableRoundingAmount.
        """
        base_lines = vals['base_lines']
        for base_line in base_lines:
            base_line['_ubl_values'] = {'recycling_contribution_taxes_data': []}
        self._dispatch_recycling_contribution_taxes(base_lines)
        base_lines = builder._ubl_turn_emptying_taxes_as_new_base_lines(base_lines, vals['company'], vals)
        vals['base_lines'] = [base_line for base_line in base_lines if base_line['special_type'] != 'cash_rounding']
        vals['cash_rounding_base_lines'] = [base_line for base_line in base_lines if base_line['special_type'] == 'cash_rounding']

    def _dispatch_recycling_contribution_taxes(self, base_lines):
        """ Moves the recycling contribution taxes (fixed, affecting the base of the other taxes) of each
        base line from its taxes to its `_ubl_values`, and their amount to its untaxed amount: they are
        reported as charges of the line.
        """
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            taxes_data = tax_details['taxes_data']
            recycling_contribution_taxes_data = base_line['_ubl_values']['recycling_contribution_taxes_data']

            new_taxes_data = tax_details['taxes_data'] = []
            for tax_data in taxes_data:
                tax = tax_data['tax']
                if tax.amount_type == 'fixed' and tax.include_base_amount:
                    recycling_contribution_taxes_data.append({'tax_data': tax_data})
                    tax_details['raw_total_excluded_currency'] += tax_data['raw_tax_amount_currency']
                    tax_details['raw_total_excluded'] += tax_data['raw_tax_amount']
                    tax_details['total_excluded_currency'] += tax_data['tax_amount_currency']
                    tax_details['total_excluded'] += tax_data['tax_amount']
                else:
                    new_taxes_data.append(tax_data)

    def _grouping_functions(self, vals):
        """ The grouping function of the totals (every tax) and the one of the tax totals (the key of a
        TaxSubtotal: its Malaysian tax type, rate and exemption reason).
        """
        def total_grouping_function(base_line, tax_data):
            return True

        def tax_grouping_function(base_line, tax_data):
            tax = tax_data and tax_data['tax']
            myinvois_document = base_line['myinvois_document']

            if (
                not tax
                and not myinvois_document._is_consolidated_invoice()
                and not myinvois_document._is_consolidated_invoice_refund()
            ):
                return None  # A line without tax is reported by the rules (tax_ids_required).

            is_exempt_tax = tax and tax.l10n_my_tax_type == 'E'
            tax_exemption_reason = is_exempt_tax and (
                myinvois_document.myinvois_exemption_reason
                or tax.l10n_my_tax_exemption_reason
            )

            return {
                'tax_category_code': tax.l10n_my_tax_type if tax else '06',
                'tax_exemption_reason': tax_exemption_reason,
                'amount': tax.amount if tax else 0.0,
                'amount_type': tax.amount_type if tax else 'percent',
            }

        return total_grouping_function, tax_grouping_function

    def _add_monetary_total_vals(self, builder, vals):
        """ The totals of the document, in both currencies. The fixed taxes are part of the line amounts. """
        AccountTax = builder.env['account.tax']

        def fixed_total_grouping_function(base_line, tax_data):
            if tax_data and tax_data['tax'].amount_type == 'fixed':
                return vals['total_grouping_function'](base_line, tax_data)
            return None

        def non_fixed_total_grouping_function(base_line, tax_data):
            if tax_data and tax_data['tax'].amount_type == 'fixed':
                return None
            return vals['total_grouping_function'](base_line, tax_data)

        for currency_suffix in ['', '_currency']:
            for key in ['total_allowance', 'total_charge', 'total_lines']:
                vals[f'{key}{currency_suffix}'] = 0.0

        for base_line in vals['base_lines']:
            aggregated_tax_details = AccountTax._aggregate_base_line_tax_details(base_line, fixed_total_grouping_function)
            for currency_suffix in ['', '_currency']:
                base_line_total_excluded = \
                    base_line['tax_details'][f'total_excluded{currency_suffix}'] \
                    + base_line['tax_details'][f'delta_total_excluded{currency_suffix}'] \
                    + sum(
                        tax_details[f'tax_amount{currency_suffix}']
                        for grouping_key, tax_details in aggregated_tax_details.items()
                        if grouping_key
                    )

                if is_document_allowance_charge(base_line):
                    if base_line_total_excluded < 0.0:
                        vals[f'total_allowance{currency_suffix}'] += -base_line_total_excluded
                    else:
                        vals[f'total_charge{currency_suffix}'] += base_line_total_excluded
                else:
                    vals[f'total_lines{currency_suffix}'] += base_line_total_excluded

        for currency_suffix in ['', '_currency']:
            vals[f'tax_exclusive_amount{currency_suffix}'] = vals[f'total_lines{currency_suffix}'] \
                + vals[f'total_charge{currency_suffix}'] \
                - vals[f'total_allowance{currency_suffix}']

        base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(vals['base_lines'], non_fixed_total_grouping_function)
        aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
        for currency_suffix in ['', '_currency']:
            vals[f'total_tax_amount{currency_suffix}'] = sum(
                tax_details[f'tax_amount{currency_suffix}']
                for grouping_key, tax_details in aggregated_tax_details.items()
                if grouping_key
            )
            vals[f'tax_inclusive_amount{currency_suffix}'] = vals[f'tax_exclusive_amount{currency_suffix}'] + vals[f'total_tax_amount{currency_suffix}']

        # The cash rounding lines of the 'add_invoice_line' strategy. The 'biggest_tax' strategy rounds
        # the tax amounts themselves.
        for currency_suffix in ['', '_currency']:
            vals[f'cash_rounding_base_amount{currency_suffix}'] = sum(
                base_line['tax_details'][f'total_excluded{currency_suffix}']
                for base_line in vals['cash_rounding_base_lines']
            )

    def _add_paid_amount_vals(self, builder, vals):
        """ The amount genuinely paid in advance (see `_l10n_my_edi_get_prepaid_amount`), in both currencies. """
        invoices = vals['myinvois_document'].invoice_ids
        prepaid_amounts = {invoice: builder._l10n_my_edi_get_prepaid_amount(invoice) for invoice in invoices}
        vals.update({
            'total_paid_amount': sum(amount * invoice.invoice_currency_rate for invoice, amount in prepaid_amounts.items()),
            'total_paid_amount_currency': sum(prepaid_amounts.values()),
        })


# -------------------------------------------------------------------------
# HEADER
# -------------------------------------------------------------------------

def original_document_id(kind, original_document):
    """ The ID of the document adjusted by a credit, debit or refund note: the one of its file if any. """
    if not original_document:
        return None
    if original_document.myinvois_file:
        try:
            root = etree.fromstring(original_document.myinvois_file.content)
        except etree.XMLSyntaxError:
            return None
        id_nodes = root.xpath("//*[local-name()='Invoice']/*[local-name()='ID']")
        return id_nodes[0].text if id_nodes else None
    original_invoice = original_document.invoice_ids[:1]
    if kind.is_self_billing and original_invoice.ref:
        return original_invoice.ref
    return original_document.name or None


class MyInvoisHeader(Section):
    """ The identifiers, dates, type code and references of the document. """

    def build(self, ctx):
        vals = ctx.vals
        kind = ctx.kind
        myinvois_document = vals['myinvois_document']
        # The issue date and time must be the current time in UTC.
        now = datetime.now(tz=UTC)

        document_id = vals['document_name']
        # Self-billed invoices must use the number given by the supplier.
        if kind.is_self_billing and vals['document_ref'] and not myinvois_document._is_consolidated_invoice():
            document_id = vals['document_ref']

        ctx.document_node.update({
            'cbc:ID': {'_text': document_id},
            'cbc:IssueDate': {'_text': now.strftime("%Y-%m-%d")},
            'cbc:IssueTime': {'_text': now.strftime("%H:%M:%SZ")},
            # The current version is 1.1 (document with signature).
            'cbc:InvoiceTypeCode': {
                '_text': kind.type_code,
                'listVersionID': '1.1',
            },
            'cbc:DocumentCurrencyCode': {'_text': vals['currency_id'].name},
            'cbc:BuyerReference': {'_text': vals['customer'].commercial_partner_id.ref},
            # The document adjusted by a credit, debit or refund note. It is mandatory, but can be unknown
            # (e.g. a credit note of an invoice managed outside Odoo).
            'cac:BillingReference': [
                {
                    'cac:InvoiceDocumentReference': {
                        'cbc:ID': {'_text': original_document_id(kind, original_document) or 'NA'},
                        'cbc:UUID': {'_text': (original_document and original_document.myinvois_external_uuid) or 'NA'},
                    },
                }
                for original_document in vals['original_documents'] or [None]
            ] if is_adjustment(kind) else None,
            'cac:AdditionalDocumentReference': [
                {
                    'cbc:ID': {'_text': vals['custom_form_reference']},
                    'cbc:DocumentType': {'_text': 'CustomsImportForm'},
                } if kind.is_self_billing and vals['custom_form_reference'] else None,
                {
                    'cbc:ID': {'_text': vals['incoterm_id'].code},
                } if vals['incoterm_id'] else None,
                {
                    'cbc:ID': {'_text': vals['custom_form_reference']},
                    'cbc:DocumentType': {'_text': 'K2'},
                } if not kind.is_self_billing and vals['custom_form_reference'] else None,
            ],
        })


class MyInvoisExchangeRate(Section):
    """ The exchange rate to MYR of a document in a foreign currency. """

    def build(self, ctx):
        vals = ctx.vals
        if vals['currency_id'].name == 'MYR':
            return
        # The rate is computed from the amounts so that it is right for consolidated invoices too, and
        # rounded as MYR amounts: the precision MyInvois accepts isn't documented.
        total_amount_in_company_currency = total_amount_in_currency = 0.0
        for base_line in vals['base_lines']:
            total_amount_in_company_currency += base_line['tax_details']['raw_total_included']
            total_amount_in_currency += base_line['tax_details']['raw_total_included_currency']
        rate = ctx.env.ref('base.MYR').round(abs(total_amount_in_company_currency) / (total_amount_in_currency or 1))
        ctx.document_node['cac:TaxExchangeRate'] = {
            'cbc:SourceCurrencyCode': {'_text': vals['currency_id'].name},
            'cbc:TargetCurrencyCode': {'_text': 'MYR'},
            'cbc:CalculationRate': {'_text': rate},
        }


# -------------------------------------------------------------------------
# PARTIES
# -------------------------------------------------------------------------

def address_node(partner):
    """ The address of a partner: the states and countries are ISO 3166-2 and ISO 3166-1 alpha-3 codes. """
    subentity_code = ''
    country = partner.country_id

    if partner.state_id:
        if (
            partner._l10n_my_edi_get_tin_for_myinvois() == GENERAL_PUBLIC_TIN
            and partner.l10n_my_identification_number == 'NA'
        ) or country.code != 'MY':
            # The consolidated entities (e.g. the general public) and the foreign partners use the
            # code '17' ("not applicable"): the Malaysian state codes don't apply to them.
            subentity_code = '17'
        else:
            subentity_code = partner.state_id.code

        # Only the number part of the code: 'MY-01' -> '01'.
        subentity_code = subentity_code.split('-')[1] if 'MY-' in subentity_code else subentity_code

    return {
        'cbc:CityName': {'_text': partner.city},
        'cbc:PostalZone': {'_text': partner.zip},
        'cbc:CountrySubentity': {'_text': partner.state_id.name},
        'cbc:CountrySubentityCode': {'_text': subentity_code},
        'cac:AddressLine': [
            {'cbc:Line': {'_text': partner.street}},
            {'cbc:Line': {'_text': partner.street2}},
        ],
        'cac:Country': {
            'cbc:IdentificationCode': {
                '_text': COUNTRY_CODE_MAP.get(country.code),
                'listAgencyID': '6',
                'listID': 'ISO3166-1',
            },
            'cbc:Name': {'_text': country.name},
        },
    }


def party_identification_nodes(kind, partner, role):
    """ The identifiers of a party: its TIN, then its registration number: business registration number
    (BRN), MyKad/MyTentera (NRIC), passport or MyPR/MyKAS (PASSPORT), or army number (ARMY). A party
    registered for the sales and service tax gives its SST number, a supplier registered for the tourism
    tax its TTX number.
    """
    tin = partner._l10n_my_edi_get_tin_for_myinvois()

    # A partner with a generic TIN of a foreigner uses the one matching its role.
    if not kind.is_self_billing and tin == FOREIGN_SUPPLIER_TIN and role == 'customer':
        tin = FOREIGN_BUYER_TIN
    elif kind.is_self_billing and tin == FOREIGN_BUYER_TIN and role == 'supplier':
        tin = FOREIGN_SUPPLIER_TIN

    nodes = [{'cbc:ID': {'_text': tin, 'schemeID': 'TIN'}}]
    if partner.l10n_my_identification_type and partner.l10n_my_identification_number:
        nodes.append({
            'cbc:ID': {
                '_text': partner.l10n_my_identification_number,
                'schemeID': partner.l10n_my_identification_type,
            },
        })
        if partner.sst_registration_number:
            nodes.append({'cbc:ID': {'_text': partner.sst_registration_number, 'schemeID': 'SST'}})
        if partner.ttx_registration_number and role == 'supplier':
            nodes.append({'cbc:ID': {'_text': partner.ttx_registration_number, 'schemeID': 'TTX'}})
    return nodes


def party_node(ctx, partner, role):
    """ The Party of the supplier, the customer or the delivery ('delivery': no name nor contact). """
    commercial_partner = partner.commercial_partner_id
    return {
        'cbc:IndustryClassificationCode': {
            '_text': commercial_partner.l10n_my_edi_industrial_classification.code,
            'name': commercial_partner.l10n_my_edi_industrial_classification.name,
        } if role == 'supplier' else None,
        'cac:PartyIdentification': party_identification_nodes(ctx.kind, commercial_partner, role),
        'cac:PartyName': {
            'cbc:Name': {'_text': partner.display_name},
        } if role != 'delivery' else None,
        'cac:PostalAddress': address_node(partner),
        'cac:PartyLegalEntity': {
            'cbc:RegistrationName': {'_text': commercial_partner.name},
        },
        'cac:Contact': {
            'cbc:ID': {'_text': partner.id},
            'cbc:Name': {'_text': partner.name},
            'cbc:Telephone': {'_text': formatted_phone_number(partner.phone)},
            'cbc:ElectronicMail': {'_text': partner.email},
        } if role != 'delivery' else None,
    }


class MyInvoisParty(Section):
    """ AccountingSupplierParty or AccountingCustomerParty. """

    TAGS = {
        'supplier': 'cac:AccountingSupplierParty',
        'customer': 'cac:AccountingCustomerParty',
    }

    def __init__(self, role):
        self.role = role

    def build(self, ctx):
        ctx.document_node[self.TAGS[self.role]] = {
            'cac:Party': party_node(ctx, ctx.vals[self.role], self.role),
        }


class MyInvoisDelivery(Section):
    """ The shipping recipient: the delivery address of the invoice, the buyer of a self-billed invoice.
    A consolidated invoice has none.
    """

    def build(self, ctx):
        if ctx.vals['myinvois_document']._is_consolidated_invoice():
            return
        ctx.document_node['cac:Delivery'] = {
            'cac:DeliveryParty': party_node(ctx, ctx.vals['delivery'], 'delivery'),
        }


class MyInvoisPaymentTerms(Section):
    """ The note of the payment terms, but on a consolidated invoice. """

    def build(self, ctx):
        payment_term = ctx.vals['invoice_payment_term_id']
        if ctx.vals['myinvois_document']._is_consolidated_invoice() or not payment_term:
            return
        ctx.document_node['cac:PaymentTerms'] = {
            # The note of the payment term is an html field.
            'cbc:Note': {'_text': html2plaintext(payment_term.note)},
        }


# -------------------------------------------------------------------------
# TAXES
# -------------------------------------------------------------------------

def tax_category_node(grouping_key):
    """ The Malaysian tax type of a tax (see `MyInvoisPreparation._grouping_functions`). """
    return {
        'cbc:ID': {'_text': grouping_key['tax_category_code']},
        'cbc:Name': {'_text': grouping_key['tax_exemption_reason']},
        'cbc:Percent': {'_text': grouping_key['amount']} if grouping_key['amount_type'] == 'percent' else None,
        'cbc:TaxExemptionReason': {'_text': grouping_key['tax_exemption_reason']},
        'cac:TaxScheme': {
            'cbc:ID': {
                '_text': 'OTH',
                'schemeID': 'UN/ECE 5153',
                'schemeAgencyID': '6',
            },
        },
    }


def tax_total_node(vals, aggregated_tax_details):
    """ A TaxTotal: the total tax amount and a TaxSubtotal per tax type, rate and exemption reason. """
    currency_suffix = vals['currency_suffix']
    return {
        'cbc:TaxAmount': amount_node(vals, sum(
            tax_details[f'tax_amount{currency_suffix}']
            for grouping_key, tax_details in aggregated_tax_details.items()
            if grouping_key
        )),
        'cac:TaxSubtotal': [
            {
                'cbc:TaxableAmount': amount_node(vals, tax_details[f'base_amount{currency_suffix}']),
                'cbc:TaxAmount': amount_node(vals, tax_details[f'tax_amount{currency_suffix}']),
                'cbc:Percent': {'_text': grouping_key['amount']} if grouping_key['amount_type'] == 'percent' else None,
                'cac:TaxCategory': tax_category_node(grouping_key),
            }
            for grouping_key, tax_details in aggregated_tax_details.items()
            if grouping_key
        ],
    }


class MyInvoisTaxTotal(Section):

    def build(self, ctx):
        AccountTax = ctx.env['account.tax']
        vals = ctx.vals
        base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(vals['base_lines'], vals['tax_grouping_function'])
        aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
        ctx.document_node['cac:TaxTotal'] = tax_total_node(vals, aggregated_tax_details)


class MyInvoisAllowanceCharges(Section):
    """ The early payment discounts. """

    def build(self, ctx):
        AccountTax = ctx.env['account.tax']
        vals = ctx.vals
        currency_suffix = vals['currency_suffix']
        nodes = ctx.document_node['cac:AllowanceCharge'] = []
        for base_line in vals['base_lines']:
            if not is_document_allowance_charge(base_line):
                continue
            aggregated_tax_details = AccountTax._aggregate_base_line_tax_details(base_line, vals['tax_grouping_function'])
            base_amount = base_line['tax_details'][f'total_excluded{currency_suffix}']
            nodes.append({
                'cbc:ChargeIndicator': {'_text': 'false' if base_amount < 0.0 else 'true'},
                'cbc:AllowanceChargeReasonCode': {'_text': '66' if base_amount < 0.0 else 'ZZZ'},
                'cbc:AllowanceChargeReason': {'_text': ctx.env._("Conditional cash/payment discount")},
                'cbc:Amount': amount_node(vals, abs(base_amount)),
                'cac:TaxCategory': [
                    tax_category_node(grouping_key)
                    for grouping_key in aggregated_tax_details
                    if grouping_key
                ],
            })


# -------------------------------------------------------------------------
# MONETARY TOTAL
# -------------------------------------------------------------------------

class MyInvoisMonetaryTotal(Section):
    """ LegalMonetaryTotal, and the amount paid in advance (PrepaidPayment). """

    def build(self, ctx):
        vals = ctx.vals
        currency_suffix = vals['currency_suffix']
        amount_paid = self._amount_paid(ctx)
        if amount_paid:
            ctx.document_node['cac:PrepaidPayment'] = {
                'cbc:PaidAmount': amount_node(vals, amount_paid),
            }
        ctx.document_node['cac:LegalMonetaryTotal'] = {
            'cbc:LineExtensionAmount': amount_node(vals, vals[f'total_lines{currency_suffix}']),
            'cbc:TaxExclusiveAmount': amount_node(vals, vals[f'tax_exclusive_amount{currency_suffix}']),
            'cbc:TaxInclusiveAmount': amount_node(vals, vals[f'tax_inclusive_amount{currency_suffix}']),
            'cbc:AllowanceTotalAmount': amount_node(vals, vals[f'total_allowance{currency_suffix}']) if vals[f'total_allowance{currency_suffix}'] else None,
            'cbc:ChargeTotalAmount': amount_node(vals, vals[f'total_charge{currency_suffix}']) if vals[f'total_charge{currency_suffix}'] else None,
            'cbc:PrepaidAmount': amount_node(vals, 0.0),
            'cbc:PayableRoundingAmount': amount_node(vals, vals[f'cash_rounding_base_amount{currency_suffix}']) if vals[f'cash_rounding_base_amount{currency_suffix}'] else None,
            # Total Payable Amount = Total Including Tax - Pre-Payment Amount + Rounding Amount.
            'cbc:PayableAmount': amount_node(
                vals,
                vals[f'tax_inclusive_amount{currency_suffix}'] - amount_paid + vals[f'cash_rounding_base_amount{currency_suffix}'],
            ),
        }

    def _amount_paid(self, ctx):
        """ The amount paid in advance. A consolidated invoice has none. The PayableAmount of a credit,
        debit or refund note is the full amount of the adjustment, it is not reduced by a prepayment.
        """
        if ctx.vals['myinvois_document']._is_consolidated_invoice() or is_adjustment(ctx.kind):
            return 0
        return ctx.vals[f"total_paid_amount{ctx.vals['currency_suffix']}"]


# -------------------------------------------------------------------------
# LINES
# -------------------------------------------------------------------------

class MyInvoisLines(Section):
    """ InvoiceLine: a line of the document, or a group of records of a consolidated invoice. """

    def build(self, ctx):
        vals = ctx.vals
        line_nodes = ctx.document_node['cac:InvoiceLine'] = []
        line_idx = 1
        for base_line in vals['base_lines']:
            if is_document_allowance_charge(base_line):
                continue
            line_node = self._line_node(ctx, {**vals, 'line_idx': line_idx, 'base_line': base_line})
            line_nodes.append(ctx.add_line(line_node, base_line, line_idx))
            line_idx += 1

    def _line_node(self, ctx, vals):
        AccountTax = ctx.env['account.tax']
        base_line = vals['base_line']
        currency_suffix = vals['currency_suffix']
        self._add_line_total_vals(ctx, vals)
        self._add_gross_subtotal_and_discount_vals(ctx, vals)
        aggregated_tax_details = AccountTax._aggregate_base_line_tax_details(base_line, vals['tax_grouping_function'])

        item_node = self._item_node(ctx, vals)
        item_node['cac:ClassifiedTaxCategory'] = [
            tax_category_node(grouping_key)
            for grouping_key in aggregated_tax_details
            if grouping_key
        ]
        return {
            'cbc:ID': {'_text': vals['line_idx']},
            'cbc:InvoicedQuantity': {
                '_text': base_line['quantity'],
                'unitCode': base_line['product_uom_id']._get_unece_code(),
            },
            'cbc:LineExtensionAmount': amount_node(vals, vals[f'total_excluded{currency_suffix}']),
            # Subtotal = Unit Price * Quantity, before the discounts and charges of the line.
            'cac:ItemPriceExtension': {
                'cbc:Amount': amount_node(vals, vals[f'gross_subtotal{currency_suffix}']),
            },
            'cac:AllowanceCharge': self._allowance_charge_nodes(ctx, vals),
            'cac:TaxTotal': tax_total_node(vals, aggregated_tax_details),
            'cac:Item': item_node,
            'cac:Price': {
                'cbc:PriceAmount': {
                    '_text': float_round(
                        vals[f'gross_price_unit{currency_suffix}'],
                        precision_digits=ctx.env['decimal.precision'].precision_get('Product Price'),
                    ),
                    'currencyID': vals['currency_name'],
                },
            },
        }

    def _add_line_total_vals(self, ctx, vals):
        """ The line amount: its untaxed amount, with its fixed taxes. """
        base_line = vals['base_line']

        def fixed_total_grouping_function(base_line, tax_data):
            if tax_data and tax_data['tax'].amount_type == 'fixed':
                return vals['total_grouping_function'](base_line, tax_data)
            return None

        aggregated_tax_details = ctx.env['account.tax']._aggregate_base_line_tax_details(base_line, fixed_total_grouping_function)
        for currency_suffix in ['', '_currency']:
            total_fixed_taxes = sum(
                tax_details[f'tax_amount{currency_suffix}']
                for grouping_key, tax_details in aggregated_tax_details.items()
                if grouping_key
            )
            vals[f'total_excluded{currency_suffix}'] = \
                base_line['tax_details'][f'total_excluded{currency_suffix}'] \
                + base_line['tax_details'][f'delta_total_excluded{currency_suffix}'] \
                + total_fixed_taxes

    def _add_gross_subtotal_and_discount_vals(self, ctx, vals):
        """ The gross price and the discount amount of the line. A line of a consolidated invoice groups
        several records: it has no discount rate, its base line holds its discount amount.
        """
        base_line = vals['base_line']
        company_currency = vals['company_currency_id']

        raw_total_excluded_currency = base_line['tax_details']['raw_total_excluded_currency']
        raw_total_excluded = base_line['tax_details']['raw_total_excluded']
        total_excluded_currency = base_line['tax_details']['total_excluded_currency']
        total_excluded = base_line['tax_details']['total_excluded']
        for recycling_contribution_tax_data in base_line['_ubl_values']['recycling_contribution_taxes_data']:
            tax_data = recycling_contribution_tax_data['tax_data']
            raw_total_excluded_currency -= tax_data['raw_tax_amount_currency']
            raw_total_excluded -= tax_data['raw_tax_amount']
            total_excluded_currency -= tax_data['tax_amount_currency']
            total_excluded -= tax_data['tax_amount']

        discount_factor = 1 - (base_line['discount'] / 100.0)
        if discount_factor:
            gross_subtotal_currency = base_line['currency_id'].round(raw_total_excluded_currency / discount_factor)
            gross_subtotal = company_currency.round(raw_total_excluded / discount_factor)
        else:
            gross_subtotal_currency = base_line['currency_id'].round(base_line['price_unit'] * base_line['quantity'])
            gross_subtotal = company_currency.round(gross_subtotal_currency / base_line['rate'])

        if not base_line['quantity'] or not discount_factor:
            gross_price_unit_currency = base_line['price_unit']
            gross_price_unit = company_currency.round(base_line['price_unit'] / base_line['rate'])
        else:
            gross_price_unit_currency = gross_subtotal_currency / base_line['quantity']
            gross_price_unit = gross_subtotal / base_line['quantity']

        vals.update({
            'discount_amount_currency': gross_subtotal_currency - total_excluded_currency,
            'discount_amount': gross_subtotal - total_excluded,
            'gross_subtotal_currency': gross_subtotal_currency,
            'gross_subtotal': gross_subtotal,
            'gross_price_unit_currency': gross_price_unit_currency,
            'gross_price_unit': gross_price_unit,
        })

        if vals['myinvois_document']._is_consolidated_invoice():
            for currency_suffix in ['', '_currency']:
                discount_amount = base_line[f'discount_amount{currency_suffix}']
                vals[f'discount_amount{currency_suffix}'] = discount_amount
                # The price unit and the subtotal are before the discount.
                vals[f'gross_price_unit{currency_suffix}'] += discount_amount
                vals[f'gross_subtotal{currency_suffix}'] += discount_amount

    def _allowance_charge_nodes(self, ctx, vals):
        """ The discount of the line, and its recycling contributions as charges. """
        base_line = vals['base_line']
        currency_suffix = vals['currency_suffix']
        nodes = []
        discount_amount = vals[f'discount_amount{currency_suffix}']
        if not float_is_zero(discount_amount, precision_digits=vals['currency_dp']):
            nodes.append({
                'cbc:ChargeIndicator': {'_text': 'false' if discount_amount > 0 else 'true'},
                'cbc:AllowanceChargeReasonCode': {'_text': '95'},
                'cbc:Amount': amount_node(vals, abs(discount_amount)),
            })
        for recycling_contribution_tax_data in base_line['_ubl_values']['recycling_contribution_taxes_data']:
            tax_data = recycling_contribution_tax_data['tax_data']
            tax_amount = tax_data[f'tax_amount{currency_suffix}']
            nodes.append({
                'cbc:ChargeIndicator': {'_text': 'true' if tax_amount > 0 else 'false'},
                'cbc:AllowanceChargeReasonCode': {'_text': 'AEO' if tax_amount > 0 else '100'},
                'cbc:AllowanceChargeReason': {'_text': tax_data['tax'].name},
                'cbc:Amount': amount_node(vals, abs(tax_amount)),
            })
        return nodes

    def _item_node(self, ctx, vals):
        """ The item: the product, the label of the line and its classification code. A line of a
        consolidated invoice (or of its refund) has the classification '004' (consolidated e-invoice),
        whatever its products.
        """
        base_line = vals['base_line']
        product = base_line['product_id']
        record = base_line['record']
        if record and record.name:
            line_name = record.name.replace('\n', ' ')
        else:
            line_name = base_line.get('line_name', '')

        myinvois_document = vals['myinvois_document']
        if myinvois_document._is_consolidated_invoice() or myinvois_document._is_consolidated_invoice_refund():
            class_code = '004'
        else:
            class_code = record.l10n_my_edi_classification_code or record.product_id.product_tmpl_id.l10n_my_edi_classification_code

        return {
            'cbc:Description': {'_text': line_name or product.description_sale},
            'cbc:Name': {'_text': (line_name and not product.name and line_name) or product.name},
            'cac:SellersItemIdentification': {
                'cbc:ID': {'_text': product.default_code},
            },
            'cac:StandardItemIdentification': {
                'cbc:ID': {
                    '_text': product.barcode,
                    'schemeID': '0160',  # GTIN
                } if product.barcode else None,
            },
            'cac:CommodityClassification': {
                'cbc:ItemClassificationCode': {
                    '_text': class_code,
                    'listID': 'CLASS',
                },
            } if class_code else None,
            'cac:AdditionalItemProperty': [
                {
                    'cbc:Name': {'_text': value.attribute_id.name},
                    'cbc:Value': {'_text': value.name},
                } for value in product.product_template_attribute_value_ids
            ],
        }


# -------------------------------------------------------------------------
# RULES
# -------------------------------------------------------------------------

E_164_REGEX = re.compile(r"^\+[1-9]\d{1,14}$")


class MyInvoisRules(RulePack):
    """ The data MyInvois requires: the parties, the lines (classification and taxes), the
    classification '004' of the general public, the length of the document ID.
    """
    name = 'MyInvois'

    def check(self, ctx):
        builder = ctx.builder
        vals = ctx.vals
        document_node = ctx.document_node
        myinvois_document = vals['myinvois_document']
        constraints = {
            'myinvois_supplier_name_required': builder._check_required_fields(vals['supplier'], 'name'),
            'myinvois_customer_name_required': builder._check_required_fields(vals['customer'].commercial_partner_id, 'name'),
            'myinvois_document_name_required': builder._check_required_fields(vals, 'document_name'),
        }

        def add_error(code, record_identifier, record_name):
            constraints[f'myinvois_{record_identifier}_{code}'] = self._message(ctx, code, record_name)

        if not vals['supplier'].commercial_partner_id.l10n_my_edi_industrial_classification:
            add_error('industrial_classification_required', 'supplier', vals['supplier'].display_name)

        for partner_type in ('supplier', 'customer'):
            partner = vals[partner_type]
            phone_number = partner.phone
            # 'NA' is a valid value in some cases, e.g. consolidated invoices.
            if not phone_number:
                add_error('phone_number_required', partner_type, partner.display_name)
            elif phone_number != 'NA' and not E_164_REGEX.match(formatted_phone_number(phone_number)):
                add_error('phone_number_format', partner_type, partner.display_name)

            # We need to provide both l10n_my_identification_type and l10n_my_identification_number
            if not partner.commercial_partner_id.l10n_my_identification_type or not partner.commercial_partner_id.l10n_my_identification_number:
                add_error('required_id', partner_type, partner.commercial_partner_id.display_name)

            if not partner.state_id:
                add_error('no_state', partner_type, partner.display_name)
            if not partner.city:
                add_error('no_city', partner_type, partner.display_name)
            if not partner.country_id:
                add_error('no_country', partner_type, partner.display_name)
            if not partner.street:
                add_error('no_street', partner_type, partner.display_name)

            if partner.commercial_partner_id.sst_registration_number and len(partner.commercial_partner_id.sst_registration_number.split(';')) > 2:
                add_error('too_many_sst', partner_type, partner.commercial_partner_id.display_name)

        for line_node in document_node['cac:InvoiceLine']:
            line_item = line_node['cac:Item']
            line_id = line_node['cbc:ID']['_text']
            line_name = line_item['cbc:Name']['_text']
            if not line_item.get('cac:CommodityClassification'):
                add_error('class_code_required', line_id, line_name)
            if not line_item.get('cac:ClassifiedTaxCategory'):
                add_error('tax_ids_required', line_id, line_name)
            for tax_category in line_item['cac:ClassifiedTaxCategory']:
                if tax_category['cbc:ID']['_text'] == 'E' and not tax_category['cbc:TaxExemptionReason']['_text']:
                    if not myinvois_document._is_consolidated_invoice():
                        add_error('tax_exemption_required', line_id, line_name)
                    else:  # The reason can't be set on a consolidated invoice, only on its taxes.
                        add_error('tax_exemption_required_on_tax', line_id, line_name)

        # The classification '004' (consolidated e-invoice) requires the general public (its TIN and the
        # identification number 'NA'), and the general public requires it on every line.
        if ctx.kind.is_self_billing:  # The general public is the supplier of a self-billed invoice.
            identification_nodes = document_node['cac:AccountingSupplierParty']['cac:Party']['cac:PartyIdentification']
        else:
            identification_nodes = document_node['cac:AccountingCustomerParty']['cac:Party']['cac:PartyIdentification']
        tin = identification_nodes[0]['cbc:ID']['_text']
        identification_number = identification_nodes[1]['cbc:ID']['_text'] if len(identification_nodes) > 1 else None
        is_general_public = tin == GENERAL_PUBLIC_TIN and identification_number == 'NA'

        line_classification_codes = [
            (line_node['cac:Item'].get('cac:CommodityClassification') or {}).get('cbc:ItemClassificationCode', {}).get('_text')
            for line_node in document_node['cac:InvoiceLine']
        ]
        if any(code == '004' for code in line_classification_codes) and not is_general_public:
            add_error('missing_general_public', vals['customer'].id, vals['customer'].name)
        if is_general_public and any(code != '004' for code in line_classification_codes):
            add_error('general_public_requires_004', vals['customer'].id, vals['customer'].name)

        # MyInvois limits the internal ID to 50 characters.
        document_id = document_node['cbc:ID']['_text']
        if document_id and len(document_id) > 50:
            add_error('document_id_too_long', myinvois_document.id, myinvois_document.display_name)

        return constraints

    @staticmethod
    def _message(ctx, code, record_name):
        env = ctx.env
        if code == 'industrial_classification_required':
            return env._("The industrial classification must be defined on company: %(company_name)s", company_name=record_name)
        if code == 'phone_number_format':
            return env._("The following partner's phone number should follow the E.164 format: %(partner_name)s", partner_name=record_name)
        if code == 'phone_number_required':
            return env._("The following partner's phone number is missing: %(partner_name)s", partner_name=record_name)
        if code == 'required_id':
            return env._("The following partner's identification type or number is missing: %(partner_name)s", partner_name=record_name)
        if code == 'no_state':
            return env._("The following partner's state is missing: %(partner_name)s", partner_name=record_name)
        if code == 'no_city':
            return env._("The following partner's city is missing: %(partner_name)s", partner_name=record_name)
        if code == 'no_country':
            return env._("The following partner's country is missing: %(partner_name)s", partner_name=record_name)
        if code == 'no_street':
            return env._("The following partner's street is missing: %(partner_name)s", partner_name=record_name)
        if code == 'class_code_required':
            return env._("You must set a classification code either on the line itself or on the product of line: %(line_name)s", line_name=record_name)
        if code == 'too_many_sst':
            return env._("The following partner's should have at most two SST numbers, separated by a semicolon : %(partner_name)s", partner_name=record_name)
        if code == 'tax_ids_required':
            return env._(
                "You must set a tax on the line : %(line_name)s.\nIf taxes are not applicable, please set a 0%% tax with a tax type 'Not Applicable'.",
                line_name=record_name,
            )
        if code == 'tax_exemption_required':
            return env._(
                "You must set a Tax Exemption Reason on the invoice : %(invoice_name)s as some taxes have the type 'Tax exemption' without a reason set.",
                invoice_name=record_name,
            )
        if code == 'tax_exemption_required_on_tax':
            return env._("You must set a Tax Exemption Reason on each tax exempt taxes in order to use them in a Consolidated Invoice.")
        if code == 'missing_general_public':
            return env._(
                "Classification code '004' can only be used for consolidated e-invoice issued to general public "
                "(TIN of 'EI00000000010', BRN/NRIC of 'NA')",
            )
        if code == 'general_public_requires_004':
            return env._(
                "TIN 'EI00000000010' (General Public / Consolidated e-Invoice) with BRN/NRIC of 'NA' requires "
                "classification code '004' on every invoice line.",
            )
        if code == 'document_id_too_long':
            return env._('The "Bill Reference" for %(invoice_name)s exceeds the maximum limit of 50 characters.', invoice_name=record_name)
        raise ValueError(code)


MYINVOIS_RULES = MyInvoisRules()


# -------------------------------------------------------------------------
# FORMAT
# -------------------------------------------------------------------------

# The rules read the nodes of the parties and of the lines.
MYINVOIS_UBL = UblFormat(
    code='myinvois_my',
    customization_ids={},
    profile_ids={},
    sections={
        'header': MyInvoisHeader(),
        'supplier_party': MyInvoisParty('supplier'),
        'customer_party': MyInvoisParty('customer'),
        'delivery': MyInvoisDelivery(),
        'payment_terms': MyInvoisPaymentTerms(),
        'allowance_charges': MyInvoisAllowanceCharges(),
        'exchange_rate': MyInvoisExchangeRate(),
        'tax_total': MyInvoisTaxTotal(),
        'monetary_total': MyInvoisMonetaryTotal(),
        'lines': MyInvoisLines(),
    },
    rule_packs=(MYINVOIS_RULES,),
    kinds=MYINVOIS_KINDS,
    preparation=MyInvoisPreparation(),
)
