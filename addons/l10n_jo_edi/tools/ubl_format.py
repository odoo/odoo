"""JoFotara UBL 2.1: the electronic invoice of the Jordanian Income and Sales Tax Department (ISTD), an
Invoice even for a credit note (InvoiceTypeCode 381).

* JoFotara: https://www.istd.gov.jo/EN/Pages/e-invoice

It is no EN 16931 document: JO_UBL is a base format of its own, none of its sections comes from the
EN 16931 ones. Compared to an EN 16931 invoice:
* the web service has no tolerance: the taxes are rounded per line with 9 decimals, and every amount is
  reported with 3 to 9 decimals, in the currency "JO";
* the line discount is in the Price of the line; the document AllowanceCharge sums the line discounts;
* the fixed taxes ("special" taxes) are taxes, reported only on the lines;
* a company not registered for the sales tax (taxpayer type 'income') reports no tax.
"""
import functools
import re
from types import SimpleNamespace

from odoo.tools import float_compare, float_is_zero, float_round, html2plaintext

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.tools.ubl_20_optional_fields import (
    PEPPOL_INVOICE_OPTIONAL_FIELDS,
    PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.core import (
    DocKind,
    Preparation,
    RulePack,
    Section,
    UblFormat,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import add_studio_nodes

JO_MAX_DP = 9

# A credit note is an Invoice too.
INVOICE = DocKind('invoice', 'invoice', 'billing', 388)
CREDIT_NOTE = DocKind('credit_note', 'invoice', 'billing', 381)

JO_KINDS = {kind.code: kind for kind in (INVOICE, CREDIT_NOTE)}


class HashableNamespace(SimpleNamespace):
    """ We need to use a hashable namespace to be able to use it as a key in a dictionary.
    This is because the `SimpleNamespace` class is not hashable by default.
    """
    def __hash__(self):
        return hash(self.name)


def currency_9_dp(name):
    """ A currency rounding to 9 decimals. A `res.currency` can't: the definition of its `rounding` field
    prevents rounding to more than 6 decimals.
    """
    return HashableNamespace(
        name=name,
        round=functools.partial(float_round, precision_digits=JO_MAX_DP),
        is_zero=functools.partial(float_is_zero, precision_digits=JO_MAX_DP),
        rounding=10**-JO_MAX_DP,
        decimal_places=JO_MAX_DP,
    )


# The currency of the base lines: the same for all of them, as the taxes are rounded by currency.
JO_CURRENCY = currency_9_dp('JO')


def jo_float(amount):
    """ An amount with at least 3 and at most 9 decimals. """
    return FloatFmt(amount, 3, max_dp=JO_MAX_DP)


def amount_node(vals, amount):
    return {
        '_text': jo_float(amount),
        'currencyID': vals['currency_name'],
    }


def tax_category_code(tax):
    """ The tax category of `tax`: exempt (Z), standard (S) or out of scope (O). The builders return it
    from `_get_tax_category_code`, which the default exemption reason reads too.
    """
    if tax and tax._l10n_jo_is_exempt_tax():
        return "Z"
    if tax and tax.amount:
        return "S"
    return "O"


def sanitize_phone(raw):
    return re.sub(r'[^0-9]', '', raw or '')[:15]


def address_node(partner):
    return {
        'cbc:PostalZone': {'_text': partner.zip},
        'cbc:CountrySubentityCode': {'_text': partner.state_id.code},
        'cac:Country': {
            'cbc:IdentificationCode': {'_text': partner.country_id.code},
        },
    }


def tax_grouping_function(builder, vals):
    """ The function grouping the taxes by tax category. """
    customer = vals['customer'].commercial_partner_id
    supplier = vals['supplier']

    def grouping_function(base_line, tax_data):
        tax = tax_data and tax_data['tax']
        return {
            'tax_category_code': builder._get_tax_category_code(customer, supplier, tax),
            **builder._get_tax_exemption_reason(customer, supplier, tax),
            # The reverse-charge taxes (+100/-100% repartition lines) are reported at 0%.
            'amount': tax.amount if tax and not tax.has_negative_factor else 0.0,
            'amount_type': tax.amount_type if tax else 'percent',
        }

    return grouping_function


def round_base_lines_9_dp(env, base_lines, company, currency=JO_CURRENCY):
    """ Rounds the taxes of `base_lines` per line, with 9 decimals: the web service has no tolerance. """
    AccountTax = env['account.tax']
    for base_line in base_lines:
        base_line['currency_id'] = currency
        AccountTax._add_tax_details_in_base_line(base_line, base_line['record'].company_id, 'round_per_line')
    AccountTax._round_base_lines_tax_details(base_lines, company=company)

    # The raw totals are computed with `round_globally`: they should not be rounded per line. The taxes are
    # computed with `round_per_line`, so that _round_base_lines_tax_details doesn't compute the taxes of the
    # lines from unrounded base amounts.
    for base_line in base_lines:
        new_base_line = base_line.copy()
        AccountTax._add_tax_details_in_base_line(new_base_line, new_base_line['record'].company_id, 'round_globally')
        for key in ('raw_total_excluded_currency', 'raw_total_excluded', 'raw_total_included_currency', 'raw_total_included'):
            base_line['tax_details'][key] = new_base_line['tax_details'][key]


def gross_values(base_line):
    """ The gross unit price and subtotal of `base_line`, and its discount. The gross unit price is rounded
    to 9 decimals first, the discount is computed from it.
    """
    currency = base_line['currency_id']
    discount_factor = 1 - (base_line['discount'] / 100.0)
    if discount_factor != 0.0:
        gross_subtotal = base_line['tax_details']['raw_total_excluded_currency'] / discount_factor
    else:
        gross_subtotal = base_line['currency_id'].round(base_line['price_unit'] * base_line['quantity'])

    gross_price_unit = currency.round(gross_subtotal / base_line['quantity']) if base_line['quantity'] else 0.0
    gross_subtotal = currency.round(gross_price_unit * base_line['quantity'])
    return {
        'gross_price_unit_currency': gross_price_unit,
        'gross_subtotal_currency': gross_subtotal,
        'discount_amount_currency': gross_subtotal - base_line['tax_details']['total_excluded_currency'],
    }


def edi_line_ids(env, base_lines, origin_base_lines, quantity=lambda base_line: base_line['quantity']):
    """ The ID of the lines of a refund ({index of the line: ID}): the ID of the line it refunds in the
    original document, the next free IDs for the other lines.

    :param base_lines:          The lines of the refund.
    :param origin_base_lines:   The base lines of the original document.
    :param quantity:            The quantity of a line of the refund.
    """
    DecimalPrecision = env['decimal.precision']
    line_ids = {}
    origin_base_line_by_id = dict(enumerate(origin_base_lines, 1))
    overflow_id = len(origin_base_line_by_id) + 1
    for line_idx, base_line in enumerate(base_lines, 1):
        matching_ids = [
            line_id for line_id, origin_base_line in origin_base_line_by_id.items()
            if origin_base_line['product_id'] == base_line['product_id']
            and float_compare(origin_base_line['price_unit'], base_line['price_unit'], precision_digits=DecimalPrecision.precision_get('Product Price')) == 0
            and float_compare(origin_base_line['discount'], base_line['discount'], precision_digits=DecimalPrecision.precision_get('Discount')) == 0
            and float_compare(origin_base_line['quantity'], quantity(base_line), precision_digits=DecimalPrecision.precision_get('Product Unit')) >= 0
        ]
        if matching_ids:
            line_id = min(matching_ids, key=lambda line_id: origin_base_line_by_id[line_id]['quantity'])
            line_ids[line_idx] = line_id
            origin_base_line_by_id.pop(line_id)
        else:
            line_ids[line_idx] = overflow_id
            overflow_id += 1
    return line_ids


def is_document_allowance_charge(base_line):
    """ The early payment discounts are no lines: they are only part of the document AllowanceCharge. """
    return base_line['special_type'] == 'early_payment'


# -------------------------------------------------------------------------
# EXPORT VALUES
# -------------------------------------------------------------------------

class JoPreparation(Preparation):
    """ The export values of an invoice: its parties, its base lines rounded with 9 decimals and the ID of
    its lines.
    """

    def prepare(self, builder, invoice):
        invoice = invoice.with_context(lang=invoice.partner_id.lang)
        supplier = invoice.company_id.partner_id.commercial_partner_id
        customer = invoice.partner_id
        if invoice.is_purchase_document():
            supplier, customer = customer, supplier

        vals = {
            'invoice': invoice,
            'company': invoice.company_id,
            'journal': invoice.journal_id,
            'currency': invoice.currency_id,
            'company_currency_id': invoice.company_id.currency_id,
            'supplier': supplier,
            'customer': customer,
            'currency_suffix': '_currency',
            'currency_dp': JO_MAX_DP,
            # Every amount is reported with currencyID="JO".
            'currency_name': 'JO',
        }
        builder._ubl_add_values_document_type(vals)
        base_lines = self._base_lines(builder, invoice)
        vals['base_lines_edi_ids'] = self._edi_line_ids(builder, invoice, base_lines)
        vals['base_lines'] = [base_line for base_line in base_lines if base_line['special_type'] != 'cash_rounding']
        for base_line in vals['base_lines']:
            line_name = base_line['record'] and base_line['record'].name
            base_line['_line_name'] = line_name and line_name.replace('\n', ' ')
        vals['tax_grouping_function'] = tax_grouping_function(builder, vals)
        return vals

    def _base_lines(self, builder, invoice):
        """ The base lines of the products, of the early payment discounts and of the cash rounding of
        `invoice`.
        """
        base_amls, epd_amls, cash_rounding_amls, _other_amls = invoice.line_ids.partitioned(
            lambda line: line.display_type == 'product',
            lambda line: line.display_type == 'epd',
            lambda line: line.display_type == 'rounding' and not line.tax_repartition_line_id,
        )
        base_lines = [invoice._prepare_product_base_line_for_taxes_computation(line) for line in base_amls]
        base_lines += [invoice._prepare_epd_base_line_for_taxes_computation(line) for line in epd_amls]
        base_lines += [invoice._prepare_cash_rounding_base_line_for_taxes_computation(line) for line in cash_rounding_amls]
        round_base_lines_9_dp(builder.env, base_lines, invoice.company_id)
        return base_lines

    def _edi_line_ids(self, builder, invoice, base_lines):
        if not invoice.reversed_entry_id:
            return {}
        return edi_line_ids(
            builder.env,
            [base_line for base_line in base_lines if not is_document_allowance_charge(base_line)],
            self._base_lines(builder, invoice.reversed_entry_id),
        )


# -------------------------------------------------------------------------
# HEADER
# -------------------------------------------------------------------------

class JoHeader(Section):
    """ The identifiers, date and type code of the invoice, the invoice its credit note refers to. The
    type code has the scope, the payment method and the taxpayer type of the invoice as name.
    """

    def build(self, ctx):
        vals = ctx.vals
        invoice = vals['invoice']
        invoice._compute_l10n_jo_edi_uuid()
        ctx.document_node.update({
            'cbc:ProfileID': {'_text': 'reporting:1.0'},
            'cbc:ID': {'_text': invoice.name.replace('/', '_')},
            'cbc:UUID': {'_text': invoice.l10n_jo_edi_uuid},
            'cbc:IssueDate': {'_text': invoice.invoice_date},
            'cbc:InvoiceTypeCode': {
                '_text': str(ctx.kind.type_code),
                'name': invoice._get_invoice_scope_code() + invoice._get_invoice_payment_method_code() + invoice._get_invoice_tax_payer_type_code(),
            },
            'cbc:Note': {'_text': html2plaintext(invoice.narration) if invoice.narration else None},
            'cbc:DocumentCurrencyCode': {'_text': invoice.currency_id.name},
            'cbc:TaxCurrencyCode': {'_text': invoice.currency_id.name},
            'cac:AdditionalDocumentReference': {
                'cbc:ID': {'_text': 'ICV'},
                'cbc:UUID': {'_text': invoice.id},
            },
        })
        if invoice.reversed_entry_id:
            ctx.document_node['cac:BillingReference'] = {
                'cac:InvoiceDocumentReference': {
                    'cbc:ID': {'_text': (invoice.reversed_entry_id.name or '').replace('/', '_')},
                    'cbc:UUID': {'_text': invoice.reversed_entry_id.l10n_jo_edi_uuid},
                    'cbc:DocumentDescription': {'_text': jo_float(abs(invoice.reversed_entry_id.amount_total))},
                },
            }


# -------------------------------------------------------------------------
# PARTIES
# -------------------------------------------------------------------------

class JoParty(Section):
    """ The seller (the company) or the buyer. The buyer is identified by its tax number (TN) in Jordan,
    by its personal number (PN) otherwise.
    """

    def __init__(self, role):
        self.role = role

    def build(self, ctx):
        if self.role == 'supplier':
            ctx.document_node['cac:AccountingSupplierParty'] = {
                'cac:Party': self._party_node(ctx, ctx.vals['supplier']),
            }
        else:
            ctx.document_node['cac:AccountingCustomerParty'] = {
                'cac:Party': self._party_node(ctx, ctx.vals['customer']),
                'cac:AccountingContact': {
                    'cbc:Telephone': {'_text': sanitize_phone(self._phone(ctx))},
                },
            }

    def _phone(self, ctx):
        return ctx.vals['invoice'].partner_id.phone

    def _party_node(self, ctx, partner):
        return {
            'cac:PartyIdentification': {
                'cbc:ID': {
                    '_text': partner.vat if partner.vat and partner.vat != '/' else '',
                    'schemeID': 'TN' if partner.country_code == 'JO' else 'PN',
                },
            } if self.role != 'supplier' else None,
            'cac:PostalAddress': address_node(partner),
            'cac:PartyTaxScheme': {
                'cbc:CompanyID': {'_text': partner.vat},
                'cac:TaxScheme': {
                    'cbc:ID': {'_text': 'VAT'},
                },
            },
            'cac:PartyLegalEntity': {
                'cbc:RegistrationName': {'_text': partner.name},
            },
        }


class SellerSupplierParty(Section):
    """ The sequence of the income source of the company. """

    def build(self, ctx):
        ctx.document_node['cac:SellerSupplierParty'] = {
            'cac:Party': {
                'cac:PartyIdentification': {
                    'cbc:ID': {'_text': ctx.vals['company'].l10n_jo_edi_sequence_income_source},
                },
            },
        }


# -------------------------------------------------------------------------
# PAYMENT
# -------------------------------------------------------------------------

class JoPaymentMeans(Section):
    """ A credit note is paid in cash (10); its reason is the instruction note. """

    def build(self, ctx):
        invoice = ctx.vals['invoice']
        if invoice.move_type == 'out_refund':
            ctx.document_node['cac:PaymentMeans'] = {
                'cbc:PaymentMeansCode': {
                    '_text': 10,
                    'listID': "UN/ECE 4461",
                },
                'cbc:InstructionNote': {
                    '_text': (invoice.ref or '').replace('/', '_'),
                },
            }


class JoPaymentTerms(Section):

    def build(self, ctx):
        if payment_term := ctx.vals['invoice'].invoice_payment_term_id:
            ctx.document_node['cac:PaymentTerms'] = {
                # The payment term's note is automatically embedded in a <p> tag in Odoo
                'cbc:Note': {'_text': html2plaintext(payment_term.note)},
            }


# -------------------------------------------------------------------------
# TAXES AND TOTALS
# -------------------------------------------------------------------------

def tax_category_node(grouping_key):
    return {
        'cbc:ID': {
            '_text': grouping_key['tax_category_code'],
            'schemeID': 'UN/ECE 5305',
            'schemeAgencyID': '6',
        },
        'cbc:Percent': {'_text': grouping_key['amount']} if grouping_key['amount_type'] == 'percent' else None,
        'cac:TaxScheme': {
            'cbc:ID': {
                '_text': 'VAT' if grouping_key['amount_type'] == 'percent' else 'OTH',
                'schemeID': 'UN/ECE 5153',
                'schemeAgencyID': '6',
            },
        },
    }


class JoAllowanceCharge(Section):
    """ The only document AllowanceCharge: the sum of the line discounts. """

    def build(self, ctx):
        vals = ctx.vals
        ctx.document_node['cac:AllowanceCharge'] = {
            'cbc:ChargeIndicator': {'_text': 'false'},
            'cbc:AllowanceChargeReason': {'_text': 'discount'},
            'cbc:Amount': amount_node(vals, sum(
                gross_values(base_line)['discount_amount_currency']
                for base_line in vals['base_lines']
            )),
        }


class JoTaxTotal(Section):
    """ The general taxes (not the fixed ones) of the invoice, with a TaxSubtotal per tax category for a
    credit note only.
    """

    def build(self, ctx):
        vals = ctx.vals
        invoice = vals['invoice']
        if invoice.company_id.l10n_jo_edi_taxpayer_type == 'income':
            return

        def grouping_function(base_line, tax_data):
            if tax_data and tax_data['tax'].amount_type == 'fixed':
                return None
            return vals['tax_grouping_function'](base_line, tax_data)

        AccountTax = ctx.env['account.tax']
        base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(vals['base_lines'], grouping_function)
        aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
        ctx.document_node['cac:TaxTotal'] = {
            'cbc:TaxAmount': amount_node(vals, sum(
                values['tax_amount_currency']
                for grouping_key, values in aggregated_tax_details.items()
                if grouping_key
            )),
            'cac:TaxSubtotal': [
                {
                    'cbc:TaxableAmount': amount_node(vals, values['base_amount_currency']),
                    'cbc:TaxAmount': amount_node(vals, values['tax_amount_currency']),
                    'cac:TaxCategory': tax_category_node(grouping_key),
                }
                for grouping_key, values in aggregated_tax_details.items()
                if grouping_key
            ] if invoice._is_sales_refund() else None,
        }


class JoMonetaryTotal(Section):
    """ The totals: the tax exclusive amount is the sum of the gross amounts of the lines (before
    discount), the allowance total the sum of their discounts.
    """

    def build(self, ctx):
        vals = ctx.vals
        AccountTax = ctx.env['account.tax']
        allowance_total_amount = 0.0
        tax_exclusive_amount = 0.0
        for base_line in vals['base_lines']:
            line_values = gross_values(base_line)
            allowance_total_amount += line_values['discount_amount_currency']
            tax_exclusive_amount += line_values['gross_subtotal_currency']

        tax_inclusive_amount = tax_exclusive_amount - allowance_total_amount
        base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(vals['base_lines'], lambda base_line, tax_data: True)
        aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
        for grouping_key, tax_details in aggregated_tax_details.items():
            if grouping_key:
                tax_inclusive_amount += tax_details['tax_amount_currency']

        ctx.document_node['cac:LegalMonetaryTotal'] = {
            'cbc:TaxExclusiveAmount': amount_node(vals, tax_exclusive_amount),
            'cbc:TaxInclusiveAmount': amount_node(vals, tax_inclusive_amount),
            'cbc:AllowanceTotalAmount': amount_node(vals, allowance_total_amount),
            'cbc:PrepaidAmount': amount_node(vals, 0.0) if vals['invoice']._is_sales_refund() else None,
            'cbc:PayableAmount': amount_node(vals, tax_inclusive_amount),
        }


# -------------------------------------------------------------------------
# LINES
# -------------------------------------------------------------------------

class JoLines(Section):
    """ A line per product line, with the ID of the line it refunds (see edi_line_ids), its taxes, its
    item and its gross price, discounted in the Price.
    """

    def build(self, ctx):
        vals = ctx.vals
        ctx.document_node['cac:InvoiceLine'] = [
            ctx.add_line(self._line_node(ctx, base_line, line_idx), base_line, line_idx)
            for line_idx, base_line in enumerate(
                (base_line for base_line in vals['base_lines'] if not is_document_allowance_charge(base_line)),
                1,
            )
        ]

    def _line_node(self, ctx, base_line, line_idx):
        vals = ctx.vals
        tax_details = base_line['tax_details']
        line_values = gross_values(base_line)
        line_node = {
            'cbc:ID': {'_text': vals['base_lines_edi_ids'].get(line_idx, line_idx)},
            'cbc:InvoicedQuantity': {
                '_text': base_line['quantity'],
                'unitCode': 'PCE',
            },
            'cbc:LineExtensionAmount': amount_node(vals, tax_details['total_excluded_currency'] + tax_details['delta_total_excluded_currency']),
            'cac:InvoicePeriod': {
                'cbc:StartDate': {'_text': base_line['deferred_start_date']},
                'cbc:EndDate': {'_text': base_line['deferred_end_date']},
            } if base_line.get('deferred_start_date') or base_line.get('deferred_end_date') else None,
            'cac:TaxTotal': self._tax_total_node(ctx, base_line),
            'cac:Item': self._item_node(ctx, base_line),
            'cac:Price': {
                'cbc:PriceAmount': amount_node(vals, line_values['gross_price_unit_currency']),
                'cac:AllowanceCharge': {
                    'cbc:ChargeIndicator': {'_text': 'false'},
                    'cbc:AllowanceChargeReason': {'_text': 'DISCOUNT'},
                    'cbc:Amount': amount_node(vals, abs(line_values['discount_amount_currency'])),
                },
            },
        }
        add_studio_nodes(base_line['record'], line_node, PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS)
        return line_node

    def _tax_total_node(self, ctx, base_line):
        """ The taxes of the line: the TaxAmount of the general (percent) taxes, a TaxSubtotal per tax
        category. The taxable amount of a TaxSubtotal is the net amount of the line, even when it isn't
        the base of the tax (e.g. a percent tax after a fixed tax), as JoFotara requires.
        """
        vals = ctx.vals
        if base_line['record'].move_id.company_id.l10n_jo_edi_taxpayer_type == 'income':
            return None
        aggregated_tax_details = ctx.env['account.tax']._aggregate_base_line_tax_details(base_line, vals['tax_grouping_function'])
        return {
            'cbc:TaxAmount': amount_node(vals, sum(
                values['tax_amount_currency']
                for grouping_key, values in aggregated_tax_details.items()
                if grouping_key and grouping_key['amount_type'] == 'percent'
            )),
            'cbc:RoundingAmount': amount_node(vals, base_line['tax_details']['total_included_currency']),
            'cac:TaxSubtotal': [
                {
                    'cbc:TaxableAmount': amount_node(vals, base_line['tax_details']['total_excluded_currency']),
                    'cbc:TaxAmount': amount_node(vals, values['tax_amount_currency']),
                    'cac:TaxCategory': tax_category_node(grouping_key),
                }
                for grouping_key, values in aggregated_tax_details.items()
                if grouping_key
            ],
        }

    def _item_node(self, ctx, base_line):
        product = base_line['product_id']
        return {
            'cbc:Name': {'_text': product.name or base_line['_line_name']},
            'cac:SellersItemIdentification': {
                'cbc:ID': {'_text': product.default_code},
            },
            'cac:StandardItemIdentification': {
                'cbc:ID': {
                    '_text': product.barcode,
                    'schemeID': '0160',  # GTIN
                } if product.barcode else None,
            },
            'cac:AdditionalItemProperty': [
                {
                    'cbc:Name': {'_text': value.attribute_id.name},
                    'cbc:Value': {'_text': value.name},
                }
                for value in product.product_template_attribute_value_ids
            ],
        }


class JoStudioFields(Section):
    """ The Studio fields `x_studio_peppol_*` of the invoice (see tools/ubl_20_optional_fields.py). """

    def build(self, ctx):
        add_studio_nodes(ctx.vals['invoice'], ctx.document_node, PEPPOL_INVOICE_OPTIONAL_FIELDS)


# -------------------------------------------------------------------------
# RULES
# -------------------------------------------------------------------------

class JoRules(RulePack):
    """ A tax on each line; the names of the parties and of the invoice, its date. """
    name = 'JO'

    def check(self, ctx):
        builder = ctx.builder
        invoice = ctx.vals['invoice']
        return {
            **builder._invoice_constraints_common(invoice),
            'ubl20_supplier_name_required': builder._check_required_fields(ctx.vals['supplier'], 'name'),
            'ubl20_customer_name_required': builder._check_required_fields(ctx.vals['customer'].commercial_partner_id, 'name'),
            'ubl20_invoice_name_required': builder._check_required_fields(invoice, 'name'),
            'ubl20_invoice_date_required': builder._check_required_fields(invoice, 'invoice_date'),
        }


JO_RULES = JoRules()


JO_UBL = UblFormat(
    code='ubl_21_jo',
    customization_ids={},
    profile_ids={},
    kinds=JO_KINDS,
    preparation=JoPreparation(),
    sections={
        'header': JoHeader(),
        'supplier': JoParty('supplier'),
        'customer': JoParty('customer'),
        'seller_supplier': SellerSupplierParty(),
        'payment_means': JoPaymentMeans(),
        'payment_terms': JoPaymentTerms(),
        'lines': JoLines(),
        'allowance_charge': JoAllowanceCharge(),
        'tax_total': JoTaxTotal(),
        'monetary_total': JoMonetaryTotal(),
        'studio_fields': JoStudioFields(),
    },
    rule_packs=(JO_RULES,),
)
