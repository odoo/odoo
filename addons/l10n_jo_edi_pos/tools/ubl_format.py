"""JoFotara UBL 2.1 for the point of sale: the electronic invoice of a PoS order (JO_POS_UBL), derived from
POS_UBL (see pos_edi_ubl/tools/ubl_format.py), with the rules of JoFotara (see
l10n_jo_edi/tools/ubl_format.py).
"""
from odoo.addons.account_edi_ubl_cii.ubl_format.core import Section
from odoo.addons.account_edi_ubl_cii.ubl_format.ubl_21 import Ubl21Party
from odoo.addons.l10n_jo_edi.tools.ubl_format import (
    JO_KINDS,
    JO_MAX_DP,
    SellerSupplierParty,
    address_node,
    amount_node,
    currency_9_dp,
    edi_line_ids,
    gross_values,
    jo_float,
    round_base_lines_9_dp,
    sanitize_phone,
)
from odoo.addons.pos_edi_ubl.tools.ubl_format import POS_UBL, PosOrderPreparation

JOD_CURRENCY = currency_9_dp('JOD')


def is_refund(ctx):
    return ctx.kind.code == 'credit_note'


def is_income(ctx):
    """ A company not registered for the sales tax reports no tax. """
    return ctx.vals['company'].l10n_jo_edi_taxpayer_type == 'income'


def is_sales_refund(ctx):
    return is_refund(ctx) and ctx.vals['company'].l10n_jo_edi_taxpayer_type == 'sales'


def tax_category_node(grouping_key):
    return {
        'cbc:ID': {'_text': grouping_key['tax_category_code'], 'schemeAgencyID': 6, 'schemeID': 'UN/ECE 5305'},
        'cbc:Percent': {'_text': grouping_key['amount']} if grouping_key['amount_type'] == 'percent' else None,
        'cac:TaxScheme': {
            'cbc:ID': {
                '_text': 'VAT' if grouping_key['amount_type'] == 'percent' else 'OTH',
                'schemeAgencyID': 6,
                'schemeID': 'UN/ECE 5153',
            },
        },
    }


# -------------------------------------------------------------------------
# EXPORT VALUES
# -------------------------------------------------------------------------

class JoPosPreparation(PosOrderPreparation):
    """ The export values of a PoS order: its base lines rounded with 9 decimals, the ID of the lines of a
    refund, the sum of the line discounts. The fixed taxes are taxes.
    """
    fixed_taxes_as_allowance_charges = False

    def _add_base_lines(self, builder, vals):
        pos_order = vals['pos_order']
        vals['base_lines'] = self._base_lines(builder, pos_order)
        vals['discount_amount_currency'] = sum(
            abs(gross_values(base_line)['discount_amount_currency'])
            for base_line in vals['base_lines']
        )
        vals['base_lines_edi_ids'] = edi_line_ids(
            builder.env,
            vals['base_lines'],
            self._base_lines(builder, pos_order.refunded_order_id),
            quantity=lambda base_line: abs(base_line['quantity']),
        ) if pos_order.amount_total < 0 else {}

    def _base_lines(self, builder, pos_order):
        base_lines = pos_order.lines._prepare_base_lines_for_taxes_computation()
        round_base_lines_9_dp(builder.env, base_lines, pos_order.company_id, currency=JOD_CURRENCY)
        return base_lines

    def _add_currency_vals(self, builder, vals):
        vals.update({
            'currency_suffix': '_currency',
            'currency_dp': JO_MAX_DP,
            # Every amount is reported with currencyID="JO".
            'currency_name': 'JO',
        })


# -------------------------------------------------------------------------
# SECTIONS
# -------------------------------------------------------------------------

class JoPosHeader(Section):
    """ The identifiers, date and type code of the order, the order its refund refers to. The type code
    has the scope, the payment method and the taxpayer type of the order as name.
    """

    def build(self, ctx):
        pos_order = ctx.vals['pos_order']
        pos_order._compute_l10n_jo_edi_pos_uuid()
        refunded_order = pos_order.refunded_order_id
        ctx.document_node.update({
            'cbc:ProfileID': {'_text': 'reporting:1.0'},
            'cbc:ID': {'_text': (pos_order.name or '').replace('/', '_')},
            'cbc:UUID': {'_text': pos_order.l10n_jo_edi_pos_uuid},
            'cbc:IssueDate': {'_text': '2020-01-01' if pos_order.company_id.l10n_jo_edi_pos_testing_mode else pos_order.date_order.date()},
            'cbc:InvoiceTypeCode': {
                '_text': ctx.kind.type_code,
                'name': pos_order._get_order_scope_code() + pos_order._get_order_payment_method_code() + pos_order._get_order_tax_payer_type_code(),
            },
            'cbc:Note': {'_text': pos_order.general_customer_note},
            'cbc:DocumentCurrencyCode': {'_text': pos_order.currency_id.name},
            'cbc:TaxCurrencyCode': {'_text': pos_order.currency_id.name},
            'cac:BillingReference': {
                'cac:InvoiceDocumentReference': {
                    'cbc:ID': {'_text': (refunded_order.name or '').replace('/', '_')},
                    'cbc:UUID': {'_text': refunded_order.l10n_jo_edi_pos_uuid},
                    'cbc:DocumentDescription': {'_text': jo_float(abs(refunded_order.amount_total))},
                },
            } if is_refund(ctx) else None,
            'cac:AdditionalDocumentReference': {
                'cbc:ID': {'_text': 'ICV'},
                'cbc:UUID': {'_text': pos_order.id},
            },
        })


class JoPosParty(Ubl21Party):
    """ The seller (the company) or the buyer. The buyer is identified by its tax number (TN) in Jordan,
    by its personal number (PN) otherwise.
    """

    def build(self, ctx):
        super().build(ctx)
        if self.role == 'customer':
            ctx.document_node['cac:AccountingCustomerParty']['cac:AccountingContact'] = {
                'cbc:Telephone': {'_text': sanitize_phone(ctx.vals['customer'].phone)},
            }

    def party_node(self, ctx, partner):
        commercial_partner = partner.commercial_partner_id
        return {
            'cac:PartyIdentification': {
                'cbc:ID': {'_text': commercial_partner.vat, 'schemeID': 'TN' if partner.country_code == 'JO' else 'PN'},
            } if self.role == 'customer' else None,
            'cac:PostalAddress': address_node(partner),
            'cac:PartyTaxScheme': {
                'cbc:CompanyID': {'_text': commercial_partner.vat},
                'cac:TaxScheme': {
                    'cbc:ID': {'_text': 'VAT'},
                },
            },
            'cac:PartyLegalEntity': {
                'cbc:RegistrationName': {'_text': commercial_partner.name},
            },
        }


class JoPosPaymentMeans(Section):
    """ A refund is paid in cash (10); its reason is the instruction note. """

    def build(self, ctx):
        if is_refund(ctx):
            ctx.document_node['cac:PaymentMeans'] = {
                'cbc:PaymentMeansCode': {'listID': 'UN/ECE 4461', '_text': 10},
                'cbc:InstructionNote': {'_text': ctx.vals['pos_order'].l10n_jo_edi_pos_return_reason},
            }


class JoPosAllowanceCharge(Section):
    """ The only document AllowanceCharge: the sum of the line discounts. """

    def build(self, ctx):
        vals = ctx.vals
        ctx.document_node['cac:AllowanceCharge'] = {
            'cbc:ChargeIndicator': {'_text': 'false'},
            'cbc:AllowanceChargeReason': {'_text': 'discount'},
            'cbc:Amount': amount_node(vals, vals['discount_amount_currency']),
        }


class JoPosTaxTotal(Section):
    """ The general taxes (not the fixed ones) of the order, unrounded, with a TaxSubtotal per tax
    category for a refund of a company registered for the sales tax only. The lines have theirs too (see
    JoPosLines).
    """

    def build(self, ctx):
        if is_income(ctx):
            return
        AccountTax = ctx.env['account.tax']
        vals = ctx.vals
        base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(vals['base_lines'], vals['tax_grouping_function'])
        aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
        ctx.document_node['cac:TaxTotal'] = self._tax_total_node(ctx, aggregated_tax_details)

    def _tax_total_node(self, ctx, aggregated_tax_details, base_line=None):
        """ The TaxTotal of the document, or of `base_line`. The taxable amount of the TaxSubtotal of a
        line is the net amount of the line.
        """
        vals = ctx.vals
        return {
            'cbc:TaxAmount': amount_node(vals, sum(
                values['raw_tax_amount_currency']
                for grouping_key, values in aggregated_tax_details.items()
                if grouping_key and grouping_key['amount_type'] != 'fixed'
            )),
            'cbc:RoundingAmount': amount_node(vals, base_line['tax_details']['raw_total_included_currency']) if base_line else None,
            'cac:TaxSubtotal': [
                {
                    'cbc:TaxableAmount': amount_node(vals, (
                        base_line['tax_details']['raw_total_excluded_currency']
                        if base_line
                        else values['raw_total_excluded_currency']
                    )),
                    'cbc:TaxAmount': amount_node(vals, values['raw_tax_amount_currency']),
                    'cac:TaxCategory': tax_category_node(grouping_key),
                }
                for grouping_key, values in aggregated_tax_details.items()
                if grouping_key
            ] if base_line or is_sales_refund(ctx) else None,
        }


class JoPosMonetaryTotal(Section):
    """ The totals: the tax exclusive amount is before discount, the allowance total is the sum of the
    line discounts.
    """

    def build(self, ctx):
        vals = ctx.vals
        ctx.document_node['cac:LegalMonetaryTotal'] = {
            'cbc:TaxExclusiveAmount': amount_node(vals, vals['tax_exclusive_amount_currency'] + vals['discount_amount_currency']),
            'cbc:TaxInclusiveAmount': amount_node(vals, vals['tax_inclusive_amount_currency']),
            'cbc:AllowanceTotalAmount': amount_node(vals, vals['discount_amount_currency']),
            'cbc:PrepaidAmount': amount_node(vals, 0) if is_sales_refund(ctx) else None,
            'cbc:PayableAmount': amount_node(vals, vals['tax_inclusive_amount_currency']),
        }


class JoPosLines(Section):
    """ A line per order line, with the ID of the line it refunds (see edi_line_ids), its taxes, its item
    and its gross price, discounted in the Price.
    """

    def build(self, ctx):
        ctx.document_node['cac:InvoiceLine'] = [
            ctx.add_line(self._line_node(ctx, base_line, line_idx), base_line, line_idx)
            for line_idx, base_line in enumerate(ctx.vals['base_lines'], 1)
        ]

    def _line_node(self, ctx, base_line, line_idx):
        vals = ctx.vals
        tax_details = base_line['tax_details']
        line_values = gross_values(base_line)
        if is_income(ctx):
            tax_total_node = None
        else:
            aggregated_tax_details = ctx.env['account.tax']._aggregate_base_line_tax_details(base_line, vals['tax_grouping_function'])
            tax_total_node = ctx.section('tax_total')._tax_total_node(ctx, aggregated_tax_details, base_line=base_line)
        return {
            'cbc:ID': {'_text': vals['base_lines_edi_ids'].get(line_idx, line_idx)},
            'cbc:InvoicedQuantity': {
                '_text': base_line['quantity'],
                'unitCode': 'PCE',
            },
            'cbc:LineExtensionAmount': amount_node(vals, tax_details['total_excluded_currency'] + tax_details['delta_total_excluded_currency']),
            'cac:Item': {
                'cbc:Name': {'_text': base_line['product_id'].name},
            },
            'cac:TaxTotal': tax_total_node,
            'cac:Price': {
                'cbc:PriceAmount': amount_node(vals, line_values['gross_price_unit_currency']),
                'cac:AllowanceCharge': {
                    'cbc:ChargeIndicator': {'_text': 'false'},
                    'cbc:AllowanceChargeReason': {'_text': 'DISCOUNT'},
                    'cbc:Amount': amount_node(vals, abs(line_values['discount_amount_currency'])),
                },
            },
        }


JO_POS_UBL = POS_UBL.derive(
    code='pos_ubl_21_jo',
    kinds=JO_KINDS,
    preparation=JoPosPreparation(),
    sections={
        'header': JoPosHeader(),
        'supplier_party': JoPosParty('supplier'),
        'customer_party': JoPosParty('customer'),
        'seller_supplier': SellerSupplierParty(),
        'payment_means': JoPosPaymentMeans(),
        'allowance_charge': JoPosAllowanceCharge(),
        'tax_total': JoPosTaxTotal(),
        'monetary_total': JoPosMonetaryTotal(),
        'lines': JoPosLines(),
    },
)
