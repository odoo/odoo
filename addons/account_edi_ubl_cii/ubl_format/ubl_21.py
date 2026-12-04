"""Generic UBL 2.1: an invoice, a credit note or a debit note, without any CIUS.

* OASIS UBL 2.1: https://docs.oasis-open.org/ubl/os-UBL-2.1/UBL-2.1.html

UBL_21 is a base format of its own, none of its sections comes from the EN 16931 ones: the formats
derived from it (OIOUBL, RS eFaktura) were built on the generic UBL layers (account.edi.xml.ubl_20 and
account.edi.xml.ubl_21), not on EN 16931. Compared to an EN 16931 invoice:
* a vendor bill is exported as the vendor's invoice: there is no self-billing;
* a debit note is a DebitNote document, with a RequestedMonetaryTotal;
* the lines have a TaxTotal; the fixed taxes are line AllowanceCharges;
* the payable amount is the amount residual of the invoice.
"""
from odoo import models
from odoo.tools import html2plaintext
from odoo.tools.float_utils import float_is_zero, float_round

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.tools import CreditNote, DebitNote, Invoice
from odoo.addons.account_edi_ubl_cii.tools.ubl_20_optional_fields import (
    PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS,
    PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS,
    PEPPOL_INVOICE_OPTIONAL_FIELDS,
    PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.core import DocKind, Preparation, RulePack, Section, UblFormat
from odoo.addons.account_edi_ubl_cii.ubl_format.reading import UBL_READERS
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import add_studio_nodes

INVOICE = DocKind('invoice', 'invoice', 'billing', 380)
CREDIT_NOTE = DocKind('credit_note', 'credit_note', 'billing', 381)
DEBIT_NOTE = DocKind('debit_note', 'debit_note', 'billing', None)

UBL_21_KINDS = {kind.code: kind for kind in (INVOICE, CREDIT_NOTE, DEBIT_NOTE)}

# DocKind family -> the tags of its document.
TAGS = {
    'invoice': {
        'monetary_total': 'cac:LegalMonetaryTotal',
        'document_line': 'cac:InvoiceLine',
        'line_quantity': 'cbc:InvoicedQuantity',
    },
    'credit_note': {
        'monetary_total': 'cac:LegalMonetaryTotal',
        'document_line': 'cac:CreditNoteLine',
        'line_quantity': 'cbc:CreditedQuantity',
    },
    'debit_note': {
        'monetary_total': 'cac:RequestedMonetaryTotal',
        'document_line': 'cac:DebitNoteLine',
        'line_quantity': 'cbc:DebitedQuantity',
    },
}

# DocKind family -> the Studio fields of the document and of its lines.
STUDIO_FIELDS = {
    'invoice': (PEPPOL_INVOICE_OPTIONAL_FIELDS, PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS),
    'credit_note': (PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS, PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS),
}


def ubl_21_document_type(invoice):
    """ The DocKind code of `invoice` in UBL_21: a vendor bill is an invoice, a vendor refund a credit note. """
    if 'debit_origin_id' in invoice._fields and invoice.debit_origin_id:
        return 'debit_note'
    if invoice.move_type in ('out_refund', 'in_refund'):
        return 'credit_note'
    return 'invoice'


def tags(ctx):
    return TAGS[ctx.kind.family]


def amount_node(vals, amount):
    return {
        '_text': FloatFmt(amount, vals['currency_dp']),
        'currencyID': vals['currency_name'],
    }


def is_document_allowance_charge(base_line):
    """ Whether the base line is reported as a document AllowanceCharge rather than as a line. """
    return base_line['special_type'] == 'early_payment'


# -------------------------------------------------------------------------
# PREPARATION
# -------------------------------------------------------------------------

class Ubl21Preparation(Preparation):
    """ The export values of an invoice: the parties, the currency, the base lines (recycling
    contribution and emptying taxes, cash rounding), the tax grouping functions and the totals.
    """
    # Whether the amounts are in the company currency rather than in the invoice currency.
    use_company_currency = False
    # Whether the fixed taxes are line AllowanceCharges rather than taxes.
    fixed_taxes_as_allowance_charges = True

    def currency_decimal_places(self, builder, currency):
        return builder._get_currency_decimal_places(currency)

    def is_document_allowance_charge(self, base_line):
        """ Whether the base line is reported as a document AllowanceCharge rather than as a line. """
        return is_document_allowance_charge(base_line)

    def prepare(self, builder, invoice):
        vals = {'invoice': invoice.with_context(lang=invoice.partner_id.lang)}
        builder._ubl_add_values_document_type(vals)
        invoice = vals['invoice']

        supplier = invoice.company_id.partner_id.commercial_partner_id
        customer = invoice.partner_id
        partner_shipping = invoice.partner_shipping_id or invoice.partner_id
        if invoice.is_purchase_document():
            supplier, customer = customer, supplier
            partner_shipping = customer

        vals.update({
            'supplier': supplier,
            'customer': customer,
            'partner_shipping': partner_shipping,
            'currency': invoice.currency_id,
            'currency_id': invoice.currency_id,
            'company_currency_id': invoice.company_id.currency_id,
            'company': invoice.company_id,
            'journal': invoice.journal_id,
            'use_company_currency': self.use_company_currency,
            'fixed_taxes_as_allowance_charges': self.fixed_taxes_as_allowance_charges,
        })
        vals['base_lines'] = self._invoice_base_lines(builder, vals)
        self._add_currency_vals(builder, vals)
        vals['total_grouping_function'], vals['tax_grouping_function'] = self._grouping_functions(builder, vals)
        self._setup_base_lines(builder, vals)
        self._add_monetary_total_vals(builder, vals)
        return vals

    def _invoice_base_lines(self, builder, vals):
        """ The base lines of the invoice, rounded. """
        base_lines, _tax_lines = vals['invoice']._get_rounded_base_and_tax_lines()
        return base_lines

    def _add_currency_vals(self, builder, vals):
        """ The currency of the amounts: its suffix in the export values, its decimal places and its code. """
        currency = vals['company_currency_id'] if vals['use_company_currency'] else vals['currency_id']
        vals.update({
            'currency_suffix': '' if vals['use_company_currency'] else '_currency',
            'currency_dp': self.currency_decimal_places(builder, currency),
            'currency_name': currency.name,
        })

    def _grouping_functions(self, builder, vals):
        """ The grouping function of the totals (True for the taxes counted in the totals) and the one of
        the tax totals (the key of a TaxSubtotal: its tax category and rate).
        """
        customer = vals['customer']
        supplier = vals['supplier']

        def total_grouping_function(base_line, tax_data):
            return True

        def tax_grouping_function(base_line, tax_data):
            tax = tax_data and tax_data['tax']
            return {
                'tax_category_code': builder._get_tax_category_code(customer.commercial_partner_id, supplier, tax),
                **builder._get_tax_exemption_reason(customer.commercial_partner_id, supplier, tax),
                # Reverse-charge taxes with +100/-100% repartition lines are used in vendor bills: they
                # are reported from the seller's perspective, at 0%.
                'amount': tax.amount if tax and not tax.has_negative_factor else 0.0,
                'amount_type': tax.amount_type if tax else 'percent',
            }

        return total_grouping_function, tax_grouping_function

    def _setup_base_lines(self, builder, vals):
        base_lines = vals['base_lines']
        company = vals['company']

        for base_line in base_lines:
            base_line['_invoice_line'] = base_line['record']
            line_name = base_line['record'] and base_line['record'].name
            base_line['_line_name'] = line_name and line_name.replace('\n', ' ')
            base_line['_ubl_values'] = {
                'recycling_contribution_taxes_data': [],
            }

        if vals['fixed_taxes_as_allowance_charges']:
            self._dispatch_recycling_contribution_taxes(base_lines)
            base_lines = builder._ubl_turn_emptying_taxes_as_new_base_lines(base_lines, company, vals)

        vals['base_lines'] = [base_line for base_line in base_lines if base_line['special_type'] != 'cash_rounding']
        vals['cash_rounding_base_lines'] = [base_line for base_line in base_lines if base_line['special_type'] == 'cash_rounding']

    def _dispatch_recycling_contribution_taxes(self, base_lines):
        """ The recycling contribution taxes (RECUPEL, AUVIBEL, ...), fixed taxes affecting the base of the
        other taxes, are reported as line charges: they move from the taxes of the base line to
        `_ubl_values['recycling_contribution_taxes_data']`, and their amount to its untaxed amount.
        (The emptying taxes, fixed taxes not affecting the base, become base lines of their own.)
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

    def _add_monetary_total_vals(self, builder, vals):
        """ The totals of the document, in both currencies: the lines, the allowances, the charges, the
        taxes and the cash rounding.
        """
        AccountTax = builder.env['account.tax']

        def fixed_total_grouping_function(base_line, tax_data):
            if vals['fixed_taxes_as_allowance_charges'] and tax_data and tax_data['tax'].amount_type == 'fixed':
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

                if self.is_document_allowance_charge(base_line):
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

        def non_fixed_total_grouping_function(base_line, tax_data):
            if vals['fixed_taxes_as_allowance_charges'] and tax_data and tax_data['tax'].amount_type == 'fixed':
                return None
            return vals['total_grouping_function'](base_line, tax_data)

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


# -------------------------------------------------------------------------
# POLICIES
# -------------------------------------------------------------------------

class Ubl21Address:
    """ The Address of a partner (PostalAddress, RegistrationAddress, the delivery location) or of a bank
    account (the address of its financial institution).
    """

    def node(self, partner):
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


class Ubl21Taxes:
    """ The TaxTotal, TaxSubtotal and TaxCategory nodes, of the document and of the lines. """

    def category_node(self, grouping_key):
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

    def category_nodes(self, aggregated_tax_details):
        return [
            self.category_node(grouping_key)
            for grouping_key in aggregated_tax_details
            if grouping_key
        ]

    def subtotal_node(self, vals, grouping_key, tax_details):
        currency_suffix = vals['currency_suffix']
        return {
            'cbc:TaxableAmount': amount_node(vals, tax_details[f'base_amount{currency_suffix}']),
            'cbc:TaxAmount': amount_node(vals, tax_details[f'tax_amount{currency_suffix}']),
            'cbc:Percent': {'_text': grouping_key['amount']} if grouping_key['amount_type'] == 'percent' else None,
            'cac:TaxCategory': self.category_node(grouping_key),
        }

    def total_node(self, vals, aggregated_tax_details):
        currency_suffix = vals['currency_suffix']
        total_tax_amount = sum(
            values[f'tax_amount{currency_suffix}']
            for grouping_key, values in aggregated_tax_details.items()
            if grouping_key
        )
        return {
            'cbc:TaxAmount': amount_node(vals, total_tax_amount),
            'cac:TaxSubtotal': [
                self.subtotal_node(vals, grouping_key, tax_details)
                for grouping_key, tax_details in aggregated_tax_details.items()
                if grouping_key
            ],
        }


# -------------------------------------------------------------------------
# HEADER
# -------------------------------------------------------------------------

class Ubl21Header(Section):
    """ The identification of the document, its dates, type code, notes, currency and order reference. """

    def build(self, ctx):
        invoice = ctx.invoice
        kind = ctx.kind
        ctx.document_node.update({
            'cbc:UBLVersionID': {'_text': '2.1'},
            'cbc:CustomizationID': {'_text': ctx.format.customization_id(kind.process)},
            'cbc:ID': {'_text': invoice.name},
            'cbc:IssueDate': {'_text': invoice.invoice_date},
            'cbc:DueDate': {'_text': invoice.invoice_date_due} if kind.family == 'invoice' else None,
            'cbc:InvoiceTypeCode': {'_text': kind.type_code} if kind.family == 'invoice' else None,
            'cbc:CreditNoteTypeCode': {'_text': kind.type_code} if kind.family == 'credit_note' else None,
            'cbc:Note': {'_text': html2plaintext(invoice.narration) if invoice.narration else None},
            'cbc:DocumentCurrencyCode': {'_text': invoice.currency_id.name},
            'cbc:BuyerReference': {'_text': invoice.commercial_partner_id.ref},
            'cac:OrderReference': {
                # OrderReference/ID is mandatory inside the OrderReference node.
                'cbc:ID': {'_text': invoice.ref or invoice.name},
                'cbc:SalesOrderID': {
                    '_text': ",".join(invoice.invoice_line_ids.sale_line_ids.order_id.mapped('name'))
                } if 'sale_line_ids' in invoice.invoice_line_ids._fields else None,
            },
        })


# -------------------------------------------------------------------------
# PARTIES
# -------------------------------------------------------------------------

class Ubl21Party(Section):
    """ The AccountingSupplierParty or the AccountingCustomerParty. """

    def __init__(self, role):
        self.role = role

    def build(self, ctx):
        tag = 'cac:AccountingSupplierParty' if self.role == 'supplier' else 'cac:AccountingCustomerParty'
        ctx.document_node[tag] = {'cac:Party': self.party_node(ctx, ctx.vals[self.role])}

    def party_node(self, ctx, partner):
        address = ctx.section('address')
        commercial_partner = partner.commercial_partner_id
        party_node = {
            'cbc:EndpointID': {
                '_text': None,
                'schemeID': None,
            },
            'cac:PartyIdentification': {
                'cbc:ID': {'_text': commercial_partner.ref},
            },
            'cac:PartyName': {
                'cbc:Name': {'_text': partner.display_name if partner.name else commercial_partner.display_name},
            },
            'cac:PostalAddress': address.node(partner),
            'cac:PartyLegalEntity': {
                'cbc:RegistrationName': {'_text': commercial_partner.name},
                'cbc:CompanyID': {'_text': commercial_partner.vat},
                'cac:RegistrationAddress': address.node(commercial_partner),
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
                'cac:RegistrationAddress': address.node(commercial_partner),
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
# DELIVERY, PAYMENT
# -------------------------------------------------------------------------

class Ubl21Delivery(Section):
    """ The delivery date and the delivery address. """

    def build(self, ctx):
        invoice = ctx.invoice
        partner_shipping = ctx.vals['partner_shipping']
        delivery_node = ctx.document_node['cac:Delivery'] = {
            'cbc:ActualDeliveryDate': {'_text': invoice.delivery_date},
            'cac:DeliveryLocation': {
                'cac:Address': ctx.section('address').node(partner_shipping),
            },
        }
        if gln := partner_shipping.global_location_number:
            delivery_node['cac:DeliveryLocation']['cbc:ID'] = {'schemeID': '0088', '_text': gln}


class Ubl21PaymentMeans(Section):
    """ The payment means of an invoice: a credit transfer to its bank account, if any. """

    def build(self, ctx):
        ctx.document_node['cac:PaymentMeans'] = self.payment_means_node(ctx)

    def payment_means_code(self, ctx):
        """ The PaymentMeansCode (UNCL4461) and its name. """
        invoice = ctx.invoice
        if invoice.move_type == 'out_invoice':
            if invoice.partner_bank_id:
                payment_means_code, payment_means_name = 30, 'credit transfer'
            else:
                payment_means_code, payment_means_name = 'ZZZ', 'mutually defined'
        else:
            payment_means_code, payment_means_name = 57, 'standing agreement'

        # In Denmark, the payment means code 30 is not allowed: 1 ("unknown"), as it can't be deduced from
        # the invoice.
        if invoice.partner_id.country_code == 'DK':
            payment_means_code, payment_means_name = 1, 'unknown'
        return payment_means_code, payment_means_name

    def payment_means_node(self, ctx):
        invoice = ctx.invoice
        payment_means_code, payment_means_name = self.payment_means_code(ctx)
        return {
            'cbc:PaymentMeansCode': {
                '_text': payment_means_code,
                'name': payment_means_name,
            },
            'cbc:PaymentDueDate': {'_text': invoice.invoice_date_due or invoice.invoice_date},
            'cbc:InstructionID': {'_text': invoice.payment_reference},
            'cbc:PaymentID': {'_text': invoice.payment_reference or invoice.name},
            'cac:PayeeFinancialAccount': self.financial_account_node(ctx, invoice.partner_bank_id) if invoice.partner_bank_id else None,
        }

    def financial_account_node(self, ctx, partner_bank):
        financial_institution_branch = None
        if partner_bank.bank_bic:
            financial_institution_branch = {
                'cbc:ID': {
                    '_text': partner_bank.bank_bic,
                    'schemeID': 'BIC',
                },
                'cac:FinancialInstitution': {
                    'cbc:ID': {
                        '_text': partner_bank.bank_bic,
                        'schemeID': 'BIC',
                    },
                    'cbc:Name': {'_text': partner_bank.bank_name},
                    'cac:Address': ctx.section('address').node(partner_bank),
                },
            }
        return {
            'cbc:ID': {'_text': partner_bank.sanitized_account_number},
            'cac:FinancialInstitutionBranch': financial_institution_branch,
        }


class Ubl21PaymentTerms(Section):
    """ The note of the payment terms. """

    def build(self, ctx):
        if payment_term := ctx.invoice.invoice_payment_term_id:
            ctx.document_node['cac:PaymentTerms'] = {
                # The note of the payment term is HTML.
                'cbc:Note': {'_text': html2plaintext(payment_term.note)},
            }


# -------------------------------------------------------------------------
# ALLOWANCES / CHARGES
# -------------------------------------------------------------------------

class Ubl21AllowanceCharges(Section):
    """ The document AllowanceCharges: the early payment discounts. """

    def build(self, ctx):
        ctx.document_node['cac:AllowanceCharge'] = [
            self.allowance_charge_node(ctx, base_line)
            for base_line in ctx.vals['base_lines']
            if ctx.format.preparation.is_document_allowance_charge(base_line)
        ]

    def allowance_charge_node(self, ctx, base_line):
        vals = ctx.vals
        aggregated_tax_details = ctx.env['account.tax']._aggregate_base_line_tax_details(base_line, vals['tax_grouping_function'])
        base_amount = base_line['tax_details'][f"total_excluded{vals['currency_suffix']}"]
        return {
            'cbc:ChargeIndicator': {'_text': 'false' if base_amount < 0.0 else 'true'},
            'cbc:AllowanceChargeReasonCode': {'_text': '66' if base_amount < 0.0 else 'ZZZ'},
            'cbc:AllowanceChargeReason': {'_text': ctx.env._("Conditional cash/payment discount")},
            'cbc:Amount': amount_node(vals, abs(base_amount)),
            'cac:TaxCategory': ctx.section('taxes').category_nodes(aggregated_tax_details),
        }


# -------------------------------------------------------------------------
# TAXES, TOTALS
# -------------------------------------------------------------------------

class Ubl21TaxTotal(Section):
    """ The TaxTotal of the document, one TaxSubtotal per tax category and rate. """

    def build(self, ctx):
        AccountTax = ctx.env['account.tax']
        vals = ctx.vals
        base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(vals['base_lines'], vals['tax_grouping_function'])
        aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
        ctx.document_node['cac:TaxTotal'] = self.tax_total_node(ctx, aggregated_tax_details)

    def tax_total_node(self, ctx, aggregated_tax_details):
        return ctx.section('taxes').total_node(ctx.vals, aggregated_tax_details)


class Ubl21MonetaryTotal(Section):
    """ The LegalMonetaryTotal (RequestedMonetaryTotal of a debit note). Its PrepaidAmount and
    PayableAmount are the paid amount and the amount residual of the invoice.
    """

    def build(self, ctx):
        ctx.document_node[tags(ctx)['monetary_total']] = self.monetary_total_node(ctx)

    def monetary_total_node(self, ctx):
        vals = ctx.vals
        invoice = ctx.invoice
        currency_suffix = vals['currency_suffix']
        return {
            'cbc:LineExtensionAmount': amount_node(vals, vals[f'total_lines{currency_suffix}']),
            'cbc:TaxExclusiveAmount': amount_node(vals, vals[f'tax_exclusive_amount{currency_suffix}']),
            'cbc:TaxInclusiveAmount': amount_node(vals, vals[f'tax_inclusive_amount{currency_suffix}']),
            'cbc:AllowanceTotalAmount': amount_node(vals, vals[f'total_allowance{currency_suffix}']) if vals[f'total_allowance{currency_suffix}'] else None,
            'cbc:ChargeTotalAmount': amount_node(vals, vals[f'total_charge{currency_suffix}']) if vals[f'total_charge{currency_suffix}'] else None,
            'cbc:PrepaidAmount': amount_node(vals, invoice.amount_total - invoice.amount_residual),
            'cbc:PayableRoundingAmount': amount_node(vals, vals['cash_rounding_base_amount_currency']) if vals['cash_rounding_base_amount_currency'] else None,
            'cbc:PayableAmount': amount_node(vals, invoice.amount_residual),
        }


# -------------------------------------------------------------------------
# LINES
# -------------------------------------------------------------------------

class Ubl21Lines(Section):
    """ The lines of the document (InvoiceLine, CreditNoteLine, DebitNoteLine): every base line but the
    document allowances/charges.
    """

    def build(self, ctx):
        is_allowance_charge = ctx.format.preparation.is_document_allowance_charge
        base_lines = [base_line for base_line in ctx.vals['base_lines'] if not is_allowance_charge(base_line)]
        ctx.document_node[tags(ctx)['document_line']] = [
            ctx.add_line(self.line_node(ctx, self.line_vals(ctx, base_line, line_idx)), base_line, line_idx)
            for line_idx, base_line in enumerate(base_lines, start=1)
        ]

    def line_vals(self, ctx, base_line, line_idx):
        """ The export values of a line: those of the document, with the amounts of the line. """
        vals = {**ctx.vals, 'line_idx': line_idx, 'base_line': base_line}
        self._add_total_vals(ctx, vals)
        self._add_gross_subtotal_and_discount_vals(vals)
        return vals

    def _add_total_vals(self, ctx, vals):
        base_line = vals['base_line']

        def fixed_total_grouping_function(base_line, tax_data):
            if vals['fixed_taxes_as_allowance_charges'] and tax_data and tax_data['tax'].amount_type == 'fixed':
                return vals['total_grouping_function'](base_line, tax_data)

        aggregated_tax_details = ctx.env['account.tax']._aggregate_base_line_tax_details(base_line, fixed_total_grouping_function)

        for currency_suffix in ['', '_currency']:
            vals[f'total_fixed_taxes{currency_suffix}'] = sum(
                tax_details[f'tax_amount{currency_suffix}']
                for grouping_key, tax_details in aggregated_tax_details.items()
                if grouping_key
            )
            vals[f'total_excluded{currency_suffix}'] = \
                base_line['tax_details'][f'total_excluded{currency_suffix}'] \
                + base_line['tax_details'][f'delta_total_excluded{currency_suffix}'] \
                + vals[f'total_fixed_taxes{currency_suffix}']

    def _add_gross_subtotal_and_discount_vals(self, vals):
        base_line = vals['base_line']
        company_currency = vals['company_currency_id']

        raw_total_excluded_currency = base_line['tax_details']['raw_total_excluded_currency']
        raw_total_excluded = base_line['tax_details']['raw_total_excluded']
        total_excluded_currency = base_line['tax_details']['total_excluded_currency']
        total_excluded = base_line['tax_details']['total_excluded']
        for recycling_contribution_tax_data in base_line.get('_ubl_values', {}).get('recycling_contribution_taxes_data', []):
            tax_data = recycling_contribution_tax_data['tax_data']
            raw_total_excluded_currency -= tax_data['raw_tax_amount_currency']
            raw_total_excluded -= tax_data['raw_tax_amount']
            total_excluded_currency -= tax_data['tax_amount_currency']
            total_excluded -= tax_data['tax_amount']

        discount_factor = 1 - (base_line['discount'] / 100.0)

        if discount_factor != 0.0:
            gross_subtotal_currency = base_line['currency_id'].round(raw_total_excluded_currency / discount_factor)
            gross_subtotal = company_currency.round(raw_total_excluded / discount_factor)
        else:
            gross_subtotal_currency = base_line['currency_id'].round(base_line['price_unit'] * base_line['quantity'])
            gross_subtotal = company_currency.round(gross_subtotal_currency / base_line['rate'])

        if base_line['quantity'] == 0.0 or discount_factor == 0.0:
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

    def line_node(self, ctx, vals):
        AccountTax = ctx.env['account.tax']
        taxes = ctx.section('taxes')
        base_line = vals['base_line']
        aggregated_tax_details = AccountTax._aggregate_base_line_tax_details(base_line, vals['tax_grouping_function'])

        line_node = {
            'cbc:ID': {'_text': vals['line_idx']},
            tags(ctx)['line_quantity']: self.quantity_node(ctx, vals),
            'cbc:LineExtensionAmount': amount_node(vals, vals[f"total_excluded{vals['currency_suffix']}"]),
            'cac:InvoicePeriod': self.period_node(ctx, vals),
            'cac:AllowanceCharge': self.allowance_charge_nodes(ctx, vals),
            'cac:TaxTotal': self.tax_total_node(ctx, vals, aggregated_tax_details),
            'cac:Item': self.item_node(ctx, vals),
            'cac:Price': self.price_node(ctx, vals),
        }
        line_node['cac:Item']['cac:ClassifiedTaxCategory'] = taxes.category_nodes(aggregated_tax_details)
        self.add_studio_nodes(ctx, vals, line_node)
        return line_node

    def tax_total_node(self, ctx, vals, aggregated_tax_details):
        """ The TaxTotal of the line, one TaxSubtotal per tax category and rate. """
        return ctx.section('taxes').total_node(vals, aggregated_tax_details)

    def add_studio_nodes(self, ctx, vals, line_node):
        """ The nodes filled from the Studio fields `x_studio_peppol_*` of an invoice line. """
        if studio_fields := STUDIO_FIELDS.get(ctx.kind.family):
            record = vals['base_line']['record']
            if isinstance(record, models.BaseModel) and record._name == 'account.move.line':
                add_studio_nodes(record, line_node, studio_fields[1])

    def quantity_node(self, ctx, vals):
        base_line = vals['base_line']
        return {
            '_text': base_line['quantity'],
            'unitCode': base_line['product_uom_id']._get_unece_code(),
        }

    def period_node(self, ctx, vals):
        """ The deferred dates of the line (enterprise only). """
        base_line = vals['base_line']
        if ctx.kind.family in {'invoice', 'credit_note'} and (base_line.get('deferred_start_date') or base_line.get('deferred_end_date')):
            return {
                'cbc:StartDate': {'_text': base_line['deferred_start_date']},
                'cbc:EndDate': {'_text': base_line['deferred_end_date']},
            }
        return None

    def allowance_charge_nodes(self, ctx, vals):
        nodes = []
        if node := self.discount_allowance_charge_node(ctx, vals):
            nodes.append(node)
        if vals['fixed_taxes_as_allowance_charges']:
            nodes.extend(self.fixed_tax_allowance_charge_nodes(ctx, vals))
        return nodes

    def discount_allowance_charge_node(self, ctx, vals):
        discount_amount = vals[f"discount_amount{vals['currency_suffix']}"]
        if float_is_zero(discount_amount, precision_digits=vals['currency_dp']):
            return None
        return {
            'cbc:ChargeIndicator': {'_text': 'false' if discount_amount > 0 else 'true'},
            'cbc:AllowanceChargeReasonCode': {'_text': '95'},
            'cbc:Amount': amount_node(vals, abs(discount_amount)),
        }

    def fixed_tax_allowance_charge_nodes(self, ctx, vals):
        """ A charge per recycling contribution tax of the line. """
        currency_suffix = vals['currency_suffix']
        nodes = []
        for recycling_contribution_tax_data in vals['base_line'].get('_ubl_values', {}).get('recycling_contribution_taxes_data', []):
            tax_data = recycling_contribution_tax_data['tax_data']
            tax_amount = tax_data[f'tax_amount{currency_suffix}']
            nodes.append({
                'cbc:ChargeIndicator': {'_text': 'true' if tax_amount > 0 else 'false'},
                'cbc:AllowanceChargeReasonCode': {'_text': 'AEO' if tax_amount > 0 else '100'},
                'cbc:AllowanceChargeReason': {'_text': tax_data['tax'].name},
                'cbc:Amount': amount_node(vals, abs(tax_amount)),
            })
        return nodes

    def item_node(self, ctx, vals):
        product = vals['base_line']['product_id']
        line_name = vals['base_line']['_line_name']
        return {
            'cbc:Description': {'_text': line_name or product.description_sale},
            'cbc:Name': {'_text': line_name if line_name and not product.name else product.name},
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
                } for value in product.product_template_attribute_value_ids
            ],
        }

    def price_node(self, ctx, vals):
        product_price_dp = ctx.env['decimal.precision'].precision_get('Product Price')
        return {
            'cbc:PriceAmount': {
                '_text': float_round(vals[f"gross_price_unit{vals['currency_suffix']}"], precision_digits=product_price_dp),
                'currencyID': vals['currency_name'],
            },
        }


class Ubl21StudioFields(Section):
    """ Nodes filled from the Studio fields `x_studio_peppol_*` of an invoice or a credit note. Built last:
    a field may complete a node built by another section.
    """

    def build(self, ctx):
        if studio_fields := STUDIO_FIELDS.get(ctx.kind.family):
            add_studio_nodes(ctx.invoice, ctx.document_node, studio_fields[0])


# -------------------------------------------------------------------------
# RULES
# -------------------------------------------------------------------------

class Ubl21Rules(RulePack):
    """ Every line has a tax; the parties, the number and the date of the invoice are set. """
    name = 'UBL 2.1'

    def check(self, ctx):
        builder = ctx.builder
        invoice = ctx.invoice
        vals = ctx.vals
        return {
            **builder._invoice_constraints_common(invoice),
            'ubl20_supplier_name_required': builder._check_required_fields(vals['supplier'], 'name'),
            'ubl20_customer_name_required': builder._check_required_fields(vals['customer'].commercial_partner_id, 'name'),
            'ubl20_invoice_name_required': builder._check_required_fields(invoice, 'name'),
            'ubl20_invoice_date_required': builder._check_required_fields(invoice, 'invoice_date'),
        }


UBL_21_RULES = Ubl21Rules()


# -------------------------------------------------------------------------
# FORMAT
# -------------------------------------------------------------------------

UBL_21 = UblFormat(
    code='ubl_21',
    customization_ids={},
    profile_ids={},
    sections={
        'address': Ubl21Address(),
        'taxes': Ubl21Taxes(),
        'header': Ubl21Header(),
        'supplier_party': Ubl21Party('supplier'),
        'customer_party': Ubl21Party('customer'),
        'delivery': Ubl21Delivery(),
        'payment_means': Ubl21PaymentMeans(),
        'payment_terms': Ubl21PaymentTerms(),
        'lines': Ubl21Lines(),
        'allowance_charges': Ubl21AllowanceCharges(),
        'tax_total': Ubl21TaxTotal(),
        'monetary_total': Ubl21MonetaryTotal(),
        'studio_fields': Ubl21StudioFields(),
    },
    rule_packs=(UBL_21_RULES,),
    kinds=UBL_21_KINDS,
    preparation=Ubl21Preparation(),
    templates={'invoice': Invoice, 'credit_note': CreditNote, 'debit_note': DebitNote},
    readers=UBL_READERS,
)
