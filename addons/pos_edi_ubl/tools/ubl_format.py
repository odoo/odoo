"""UBL 2.1 document of a PoS order (POS_UBL): an Invoice, a CreditNote for a refund.

POS_UBL derives UBL_21 (see account_edi_ubl_cii/ubl_format/ubl_21.py), for the localizations reporting
their PoS orders in UBL (e.g. JoFotara, see l10n_jo_edi_pos): the parties, the tax total and the lines are
the ones of an invoice. Compared to UBL_21:
* the export values are the ones of the order: its lines have no special type, so no document
  AllowanceCharge, no recycling contribution charge and no cash rounding;
* the header identifies the order: UBLVersionID 2.0, its name, its date and its customer note;
* there is no delivery, payment means nor payment terms, and no check;
* the prepaid and payable amounts are not the ones of UBL (see PosMonetaryTotal).
"""
from odoo.addons.account_edi_ubl_cii.ubl_format.core import Section
from odoo.addons.account_edi_ubl_cii.ubl_format.ubl_21 import (
    UBL_21,
    Ubl21MonetaryTotal,
    Ubl21Preparation,
    amount_node,
)

# -------------------------------------------------------------------------
# EXPORT VALUES
# -------------------------------------------------------------------------


class PosOrderPreparation(Ubl21Preparation):
    """ The export values of a PoS order: its parties, its base lines, the tax grouping functions and the
    totals (see Ubl21Preparation). The fixed taxes are part of the net amount of the lines.
    """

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
            'use_company_currency': self.use_company_currency,
            'fixed_taxes_as_allowance_charges': self.fixed_taxes_as_allowance_charges,
            'cash_rounding_base_lines': [],
        }
        builder._define_document_type(vals, self._document_type(pos_order))
        self._add_base_lines(builder, vals)
        for base_line in vals['base_lines']:
            line_name = base_line['record'] and base_line['record'].name
            base_line['_line_name'] = line_name and line_name.replace('\n', ' ')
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
# TOTALS
# -------------------------------------------------------------------------

class PosMonetaryTotal(Ubl21MonetaryTotal):
    """ The totals of the order (LegalMonetaryTotal). """

    def monetary_total_node(self, ctx):
        vals = ctx.vals
        pos_order = vals['pos_order']
        currency_suffix = vals['currency_suffix']
        # FIXME: PrepaidAmount and PayableAmount don't follow UBL: the prepaid amount is the untaxed
        # amount minus the paid amount, the payable amount is the paid amount.
        return {
            'cbc:LineExtensionAmount': amount_node(vals, vals[f'total_lines{currency_suffix}']),
            'cbc:TaxExclusiveAmount': amount_node(vals, vals[f'tax_exclusive_amount{currency_suffix}']),
            'cbc:TaxInclusiveAmount': amount_node(vals, vals[f'tax_inclusive_amount{currency_suffix}']),
            'cbc:PrepaidAmount': amount_node(vals, vals[f'tax_exclusive_amount{currency_suffix}'] - pos_order.amount_paid),
            'cbc:PayableAmount': amount_node(vals, pos_order.amount_paid),
        }


# -------------------------------------------------------------------------
# FORMAT
# -------------------------------------------------------------------------

POS_UBL = UBL_21.derive(
    code='pos_ubl_21',
    preparation=PosOrderPreparation(),
    sections={
        'header': PosHeader(),
        'delivery': None,
        'payment_means': None,
        'payment_terms': None,
        'allowance_charges': None,
        'monetary_total': PosMonetaryTotal(),
        'studio_fields': None,
    },
    rule_packs=(),
    readers={name: None for name in UBL_21.readers},
)
