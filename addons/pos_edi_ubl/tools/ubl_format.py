"""UBL 2.1 document of a PoS order (POS_UBL): an Invoice, a CreditNote for a refund.

It is no EN 16931 document: POS_UBL is a base format of its own, for the localizations reporting their
PoS orders in UBL (e.g. JoFotara, see l10n_jo_edi_pos). None of its sections comes from the EN 16931
ones.

The lines of a PoS order have no special type: the document has no AllowanceCharge.
"""
from odoo.tools.float_utils import float_is_zero, float_round

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.ubl_format.core import (
    CREDIT_NOTE,
    INVOICE,
    Preparation,
    Section,
    UblFormat,
)

# DocKind family -> the tags of its document.
TAGS = {
    'invoice': {
        'line': 'cac:InvoiceLine',
        'line_quantity': 'cbc:InvoicedQuantity',
    },
    'credit_note': {
        'line': 'cac:CreditNoteLine',
        'line_quantity': 'cbc:CreditedQuantity',
    },
}


def amount_node(vals, amount):
    """ An amount in the currency of the document. """
    return {
        '_text': FloatFmt(amount, vals['currency_dp']),
        'currencyID': vals['currency_name'],
    }


# -------------------------------------------------------------------------
# EXPORT VALUES
# -------------------------------------------------------------------------

class PosOrderPreparation(Preparation):
    """ The export values of a PoS order: its parties, its base lines, the tax grouping functions and the
    totals.
    """
    # Whether the fixed taxes are part of the net amount of the lines, rather than of the tax amount.
    fixed_taxes_in_line_amount = True

    def prepare(self, builder, pos_order):
        pos_order = pos_order.with_context(lang=pos_order.partner_id.lang)
        company = pos_order.company_id
        vals = {
            'pos_order': pos_order,
            'company': company,
            'journal': pos_order.config_id.journal_id,
            'name': pos_order.name,
            'supplier': company.partner_id.commercial_partner_id,
            'customer': pos_order.partner_id,
            'currency': pos_order.currency_id,
            'currency_id': pos_order.currency_id,
            'company_currency_id': company.currency_id,
            'fixed_taxes_in_line_amount': self.fixed_taxes_in_line_amount,
        }
        builder._define_document_type(vals, self._document_type(pos_order))
        self._add_base_lines(builder, vals)
        self._add_currency_vals(builder, vals)
        vals['total_grouping_function'], vals['tax_grouping_function'] = self._grouping_functions(builder, vals)
        self._add_monetary_total_vals(builder, vals)
        return vals

    def _document_type(self, pos_order):
        return 'invoice' if pos_order.amount_total >= 0 else 'credit_note'

    def _add_base_lines(self, builder, vals):
        pos_order = vals['pos_order']
        AccountTax = builder.env['account.tax']
        base_lines = pos_order.lines._prepare_base_lines_for_taxes_computation()
        AccountTax._add_tax_details_in_base_lines(base_lines, pos_order.company_id)
        AccountTax._round_base_lines_tax_details(base_lines, pos_order.company_id)
        vals['base_lines'] = base_lines

    def _add_currency_vals(self, builder, vals):
        currency = vals['currency_id']
        vals.update({
            'currency_suffix': '_currency',
            'currency_dp': builder._get_currency_decimal_places(currency),
            'currency_name': currency.name,
        })

    def _grouping_functions(self, builder, vals):
        """ The functions grouping the taxes of the totals (all of them) and of the TaxTotal (by tax
        category).
        """
        customer = vals['customer'].commercial_partner_id
        supplier = vals['supplier']

        def total_grouping_function(base_line, tax_data):
            return True

        def tax_grouping_function(base_line, tax_data):
            tax = tax_data and tax_data['tax']
            return {
                'tax_category_code': builder._get_tax_category_code(customer, supplier, tax),
                **builder._get_tax_exemption_reason(customer, supplier, tax),
                # The reverse-charge taxes (+100/-100% repartition lines) are reported at 0%.
                'amount': tax.amount if tax and not tax.has_negative_factor else 0.0,
                'amount_type': tax.amount_type if tax else 'percent',
            }

        return total_grouping_function, tax_grouping_function

    def _add_monetary_total_vals(self, builder, vals):
        """ The totals of the document: `total_lines`, `tax_exclusive_amount`, `total_tax_amount` and
        `tax_inclusive_amount`, in the company currency and with the suffix '_currency' in the currency of
        the order.
        """
        AccountTax = builder.env['account.tax']
        for currency_suffix in ('', '_currency'):
            vals[f'total_lines{currency_suffix}'] = 0.0
        for base_line in vals['base_lines']:
            for currency_suffix, amount in line_total_excluded(builder.env, vals, base_line).items():
                vals[f'total_lines{currency_suffix}'] += amount
        for currency_suffix in ('', '_currency'):
            vals[f'tax_exclusive_amount{currency_suffix}'] = vals[f'total_lines{currency_suffix}']

        def tax_amount_grouping_function(base_line, tax_data):
            if vals['fixed_taxes_in_line_amount'] and tax_data and tax_data['tax'].amount_type == 'fixed':
                return None
            return vals['total_grouping_function'](base_line, tax_data)

        base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(vals['base_lines'], tax_amount_grouping_function)
        aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
        for currency_suffix in ('', '_currency'):
            vals[f'total_tax_amount{currency_suffix}'] = sum(
                tax_details[f'tax_amount{currency_suffix}']
                for grouping_key, tax_details in aggregated_tax_details.items()
                if grouping_key
            )
            vals[f'tax_inclusive_amount{currency_suffix}'] = vals[f'tax_exclusive_amount{currency_suffix}'] + vals[f'total_tax_amount{currency_suffix}']


def line_total_excluded(env, vals, base_line):
    """ The net amount of `base_line`, by currency suffix: with its fixed taxes if
    `vals['fixed_taxes_in_line_amount']`.
    """
    def fixed_tax_grouping_function(base_line, tax_data):
        if vals['fixed_taxes_in_line_amount'] and tax_data and tax_data['tax'].amount_type == 'fixed':
            return vals['total_grouping_function'](base_line, tax_data)

    aggregated_tax_details = env['account.tax']._aggregate_base_line_tax_details(base_line, fixed_tax_grouping_function)
    tax_details = base_line['tax_details']
    return {
        currency_suffix: (
            tax_details[f'total_excluded{currency_suffix}']
            + tax_details[f'delta_total_excluded{currency_suffix}']
            + sum(
                values[f'tax_amount{currency_suffix}']
                for grouping_key, values in aggregated_tax_details.items()
                if grouping_key
            )
        )
        for currency_suffix in ('', '_currency')
    }


# -------------------------------------------------------------------------
# HEADER
# -------------------------------------------------------------------------

class PosHeader(Section):
    """ The identifiers, date and type code of the order. """

    def build(self, ctx):
        ctx.document_node.update(self._nodes(ctx))

    def _nodes(self, ctx):
        vals = ctx.vals
        pos_order = vals['pos_order']
        return {
            'cbc:UBLVersionID': {'_text': '2.0'},
            'cbc:ID': {'_text': vals['name']},
            'cbc:IssueDate': {'_text': pos_order.date_order.date()},
            'cbc:InvoiceTypeCode': {'_text': ctx.kind.type_code} if ctx.kind.family == 'invoice' else None,
            'cbc:Note': {'_text': pos_order.general_customer_note},
            'cbc:DocumentCurrencyCode': {'_text': pos_order.currency_id.name},
            'cac:OrderReference': {
                'cbc:ID': {'_text': vals['name']},
            },
        }


# -------------------------------------------------------------------------
# PARTIES
# -------------------------------------------------------------------------

def address_node(partner):
    return {
        'cbc:StreetName': {'_text': partner.street},
        'cbc:AdditionalStreetName': {'_text': partner.street2},
        'cbc:CityName': {'_text': partner.city},
        'cbc:PostalZone': {'_text': partner.zip},
        'cbc:CountrySubentity': {'_text': partner.state_id.name},
        'cbc:CountrySubentityCode': {'_text': partner.state_id.code},
        'cac:Country': {
            'cbc:IdentificationCode': {'_text': partner.country_id.code},
            'cbc:Name': {'_text': partner.country_id.name},
        },
    }


class PosParty(Section):
    """ The supplier (the company) or the customer of the order. """

    def __init__(self, role):
        self.role = role

    def build(self, ctx):
        tag = 'cac:AccountingSupplierParty' if self.role == 'supplier' else 'cac:AccountingCustomerParty'
        ctx.document_node[tag] = {
            'cac:Party': self._party_node(ctx, ctx.vals[self.role]),
        }

    def _party_node(self, ctx, partner):
        commercial_partner = partner.commercial_partner_id
        party_node = {
            'cac:PartyIdentification': {
                'cbc:ID': {'_text': commercial_partner.ref},
            },
            'cac:PartyName': {
                'cbc:Name': {'_text': partner.display_name if partner.name else commercial_partner.display_name},
            },
            'cac:PostalAddress': address_node(partner),
            'cac:PartyLegalEntity': {
                'cbc:RegistrationName': {'_text': commercial_partner.name},
                'cbc:CompanyID': {'_text': commercial_partner.vat},
                'cac:RegistrationAddress': address_node(commercial_partner),
            },
            'cac:Contact': {
                'cbc:ID': {'_text': partner.id},
                'cbc:Name': {'_text': partner.name},
                'cbc:Telephone': {'_text': partner.phone},
                'cbc:ElectronicMail': {'_text': partner.email},
            },
        }
        if partner.has_vat:
            party_node['cac:PartyTaxScheme'] = {
                'cbc:RegistrationName': {'_text': commercial_partner.name},
                'cbc:CompanyID': {'_text': commercial_partner.vat},
                'cac:RegistrationAddress': address_node(commercial_partner),
                'cac:TaxScheme': {
                    'cbc:ID': {
                        '_text': (
                            'NOT_EU_VAT'
                            if commercial_partner.country_id
                            and commercial_partner.vat
                            and not commercial_partner.vat[:2].isalpha()
                            else 'VAT'
                        ),
                    },
                },
            }
        return party_node


# -------------------------------------------------------------------------
# TAXES AND TOTALS
# -------------------------------------------------------------------------

def tax_category_node(grouping_key):
    return {
        'cbc:ID': {'_text': grouping_key['tax_category_code']},
        'cbc:Name': {'_text': grouping_key.get('name')},
        'cbc:Percent': {'_text': grouping_key['amount']} if grouping_key['amount_type'] == 'percent' else None,
        'cbc:TaxExemptionReasonCode': {'_text': grouping_key.get('tax_exemption_reason_code')},
        'cbc:TaxExemptionReason': {'_text': grouping_key.get('tax_exemption_reason')},
        'cac:TaxScheme': {
            'cbc:ID': {'_text': 'VAT'},
        },
    }


class PosTaxTotal(Section):
    """ The TaxTotal of the document, with a TaxSubtotal per tax category. The lines have theirs too (see
    PosLines). """

    def build(self, ctx):
        AccountTax = ctx.env['account.tax']
        vals = ctx.vals
        base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(vals['base_lines'], vals['tax_grouping_function'])
        aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
        ctx.document_node['cac:TaxTotal'] = self._tax_total_node(ctx, aggregated_tax_details)

    def _tax_total_node(self, ctx, aggregated_tax_details, base_line=None):
        """ The TaxTotal of the document, or of `base_line`. """
        vals = ctx.vals
        currency_suffix = vals['currency_suffix']
        return {
            'cbc:TaxAmount': amount_node(vals, sum(
                values[f'tax_amount{currency_suffix}']
                for grouping_key, values in aggregated_tax_details.items()
                if grouping_key
            )),
            'cac:TaxSubtotal': [
                self._tax_subtotal_node(ctx, grouping_key, values)
                for grouping_key, values in aggregated_tax_details.items()
                if grouping_key
            ],
        }

    def _tax_subtotal_node(self, ctx, grouping_key, values):
        vals = ctx.vals
        currency_suffix = vals['currency_suffix']
        return {
            'cbc:TaxableAmount': amount_node(vals, values[f'base_amount{currency_suffix}']),
            'cbc:TaxAmount': amount_node(vals, values[f'tax_amount{currency_suffix}']),
            'cbc:Percent': {'_text': grouping_key['amount']} if grouping_key['amount_type'] == 'percent' else None,
            'cac:TaxCategory': tax_category_node(grouping_key),
        }


class PosMonetaryTotal(Section):
    """ The totals of the order (LegalMonetaryTotal). """

    def build(self, ctx):
        vals = ctx.vals
        pos_order = vals['pos_order']
        currency_suffix = vals['currency_suffix']
        # FIXME: PrepaidAmount and PayableAmount don't follow UBL: the prepaid amount is the untaxed
        # amount minus the paid amount, the payable amount is the paid amount.
        ctx.document_node['cac:LegalMonetaryTotal'] = {
            'cbc:LineExtensionAmount': amount_node(vals, vals[f'total_lines{currency_suffix}']),
            'cbc:TaxExclusiveAmount': amount_node(vals, vals[f'tax_exclusive_amount{currency_suffix}']),
            'cbc:TaxInclusiveAmount': amount_node(vals, vals[f'tax_inclusive_amount{currency_suffix}']),
            'cbc:PrepaidAmount': amount_node(vals, vals[f'tax_exclusive_amount{currency_suffix}'] - pos_order.amount_paid),
            'cbc:PayableAmount': amount_node(vals, pos_order.amount_paid),
        }


# -------------------------------------------------------------------------
# LINES
# -------------------------------------------------------------------------

class PosLines(Section):
    """ A line per order line, with its discount, its taxes, its item and its gross price. """

    def build(self, ctx):
        line_tag = TAGS[ctx.kind.family]['line']
        ctx.document_node[line_tag] = [
            ctx.add_line(self._line_node(ctx, base_line, line_idx), base_line, line_idx)
            for line_idx, base_line in enumerate(ctx.vals['base_lines'], 1)
        ]

    def _line_values(self, ctx, base_line):
        """ The amounts of the line: its net total, its gross price and subtotal, its discount. """
        vals = ctx.vals
        company_currency = vals['company_currency_id']
        tax_details = base_line['tax_details']
        line_values = {
            f'total_excluded{currency_suffix}': amount
            for currency_suffix, amount in line_total_excluded(ctx.env, vals, base_line).items()
        }

        discount_factor = 1 - (base_line['discount'] / 100.0)
        if discount_factor != 0.0:
            gross_subtotal_currency = base_line['currency_id'].round(tax_details['raw_total_excluded_currency'] / discount_factor)
            gross_subtotal = company_currency.round(tax_details['raw_total_excluded'] / discount_factor)
        else:
            gross_subtotal_currency = base_line['currency_id'].round(base_line['price_unit'] * base_line['quantity'])
            gross_subtotal = company_currency.round(gross_subtotal_currency / base_line['rate'])

        if base_line['quantity'] == 0.0 or discount_factor == 0.0:
            gross_price_unit_currency = base_line['price_unit']
            gross_price_unit = company_currency.round(base_line['price_unit'] / base_line['rate'])
        else:
            gross_price_unit_currency = gross_subtotal_currency / base_line['quantity']
            gross_price_unit = gross_subtotal / base_line['quantity']

        line_values.update({
            'discount_amount_currency': gross_subtotal_currency - tax_details['total_excluded_currency'],
            'discount_amount': gross_subtotal - tax_details['total_excluded'],
            'gross_subtotal_currency': gross_subtotal_currency,
            'gross_subtotal': gross_subtotal,
            'gross_price_unit_currency': gross_price_unit_currency,
            'gross_price_unit': gross_price_unit,
        })
        return line_values

    def _line_node(self, ctx, base_line, line_idx):
        vals = ctx.vals
        currency_suffix = vals['currency_suffix']
        line_values = self._line_values(ctx, base_line)
        aggregated_tax_details = ctx.env['account.tax']._aggregate_base_line_tax_details(base_line, vals['tax_grouping_function'])
        item = self._item_node(ctx, base_line)
        item['cac:ClassifiedTaxCategory'] = [
            tax_category_node(grouping_key)
            for grouping_key in aggregated_tax_details
            if grouping_key
        ]
        return {
            'cbc:ID': {'_text': line_idx},
            TAGS[ctx.kind.family]['line_quantity']: {
                '_text': base_line['quantity'],
                'unitCode': base_line['product_uom_id']._get_unece_code(),
            },
            'cbc:LineExtensionAmount': amount_node(vals, line_values[f'total_excluded{currency_suffix}']),
            'cac:AllowanceCharge': self._allowance_charge_nodes(ctx, line_values),
            'cac:TaxTotal': ctx.section('tax_total')._tax_total_node(ctx, aggregated_tax_details, base_line=base_line),
            'cac:Item': item,
            'cac:Price': {
                'cbc:PriceAmount': {
                    '_text': float_round(
                        line_values[f'gross_price_unit{currency_suffix}'],
                        precision_digits=ctx.env['decimal.precision'].precision_get('Product Price'),
                    ),
                    'currencyID': vals['currency_name'],
                },
            },
        }

    def _allowance_charge_nodes(self, ctx, line_values):
        """ The discount of the line. """
        vals = ctx.vals
        discount_amount = line_values[f"discount_amount{vals['currency_suffix']}"]
        if float_is_zero(discount_amount, precision_digits=vals['currency_dp']):
            return []
        return [{
            'cbc:ChargeIndicator': {'_text': 'false' if discount_amount > 0 else 'true'},
            'cbc:AllowanceChargeReasonCode': {'_text': '95'},
            'cbc:Amount': amount_node(vals, abs(discount_amount)),
        }]

    def _item_node(self, ctx, base_line):
        product = base_line['product_id']
        item = {
            'cbc:Description': {'_text': product.description_sale},
            'cbc:Name': {'_text': product.name},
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
        line = base_line['record']
        if line_name := line.name and line.name.replace('\n', ' '):
            item['cbc:Description']['_text'] = line_name
            if not item['cbc:Name']['_text']:
                item['cbc:Name']['_text'] = line_name
        return item


POS_UBL = UblFormat(
    code='pos_ubl_21',
    customization_ids={},
    profile_ids={},
    kinds={kind.code: kind for kind in (INVOICE, CREDIT_NOTE)},
    preparation=PosOrderPreparation(),
    sections={
        'header': PosHeader(),
        'supplier': PosParty('supplier'),
        'customer': PosParty('customer'),
        'tax_total': PosTaxTotal(),
        'monetary_total': PosMonetaryTotal(),
        'lines': PosLines(),
    },
)
