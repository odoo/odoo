"""ZATCA UBL 2.1: the electronic invoice of the Saudi Zakat, Tax and Customs Authority (FATOORA), an Invoice
even for a credit or debit note (InvoiceTypeCode 381, 383).

* E-invoicing XML implementation standard and data dictionary:
  https://zatca.gov.sa/en/E-Invoicing/SystemsDevelopers/Pages/E-Invoice-specifications.aspx

It is no EN 16931 document: ZATCA_UBL is a base format of its own, none of its sections comes from the
EN 16931 ones. Compared to an EN 16931 invoice:
* the document has an issue time, a UUID, the counter (ICV) and the hash of the previous document (PIH);
  a simplified (B2C) invoice also has a QR code and the signature;
* the type code has the transaction type of the invoice as name (see `_get_l10n_sa_edi_invoice_type_code`);
* the TaxTotal is reported twice: in the currency of the invoice, with its TaxSubtotal, and in the
  company currency (SAR), without;
* the lines have no TaxSubtotal, their RoundingAmount is their amount with taxes;
* a final invoice reports its prepayment invoices as lines, and their amount as prepaid amount;
* the withholding taxes (negative taxes) are not reported.
"""
import re

from odoo import fields
from odoo.tools import float_is_zero, html2plaintext

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.tools.ubl_20_optional_fields import (
    PEPPOL_INVOICE_OPTIONAL_FIELDS,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.core import (
    DocKind,
    Preparation,
    RulePack,
    Section,
    UblFormat,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import add_studio_nodes

# ZATCA Payment Means Codes (UN/ECE 4461)
PAYMENT_MEANS_CODE = {
    'bank': 42,      # Payment to bank account
    'card': 48,      # Bank card
    'cash': 10,      # In cash
    'transfer': 30,  # Credit transfer
    'unknown': 1,     # Instrument not defined
}

# The hash of the previous document (PIH) of the first document, or in sandbox mode.
INITIAL_PIH = "NWZlY2ViNjZmZmM4NmYzOGQ5NTI3ODZjNmQ2OTZjNzljMmRiYzIzOWRkNGU5MWI0NjcyOWQ3M2EyN2ZiNTdlOQ=="

# A credit or debit note is an Invoice too.
INVOICE = DocKind('invoice', 'invoice', 'billing', 388)
CREDIT_NOTE = DocKind('credit_note', 'invoice', 'billing', 381)
DEBIT_NOTE = DocKind('debit_note', 'invoice', 'billing', 383)
PREPAYMENT_INVOICE = DocKind('prepayment_invoice', 'invoice', 'billing', 386)

ZATCA_KINDS = {kind.code: kind for kind in (INVOICE, CREDIT_NOTE, DEBIT_NOTE, PREPAYMENT_INVOICE)}


def amount_node(vals, amount):
    """ An amount in the currency of the invoice. """
    return {
        '_text': FloatFmt(amount, vals['currency_dp']),
        'currencyID': vals['currency_name'],
    }


def riyadh_datetime(env, record):
    """ The confirmation datetime of `record` in Saudi Arabia. """
    return fields.Datetime.context_timestamp(env['res.partner'].with_context(tz='Asia/Riyadh'), record.l10n_sa_confirmation_datetime)


def is_document_allowance_charge(base_line):
    """ The early payment discounts and the global discounts (negative lines) are document
    AllowanceCharges, not lines.
    """
    return base_line['special_type'] == 'early_payment' or base_line['tax_details']['total_excluded_currency'] < 0


# -------------------------------------------------------------------------
# EXPORT VALUES
# -------------------------------------------------------------------------

class ZatcaPreparation(Preparation):
    """ The export values of an invoice: its parties, its base lines (without its prepayment lines) and the
    ones of its prepayment invoices, the tax grouping functions and the totals.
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
            'currency_id': invoice.currency_id,
            'company_currency_id': invoice.company_id.currency_id,
            'supplier': supplier,
            'customer': customer,
            'currency_suffix': '_currency',
            'currency_dp': builder._get_currency_decimal_places(invoice.currency_id),
            'currency_name': invoice.currency_id.name,
        }
        builder._ubl_add_values_document_type(vals)
        self._add_base_lines(builder, vals)
        vals['total_grouping_function'], vals['tax_grouping_function'] = self._grouping_functions(builder, vals)
        self._setup_base_lines(builder, vals)
        self._add_monetary_total_vals(builder, vals)
        return vals

    def _add_base_lines(self, builder, vals):
        invoice = vals['invoice']
        base_lines, _tax_lines = invoice._get_rounded_base_and_tax_lines()
        if invoice._is_downpayment():
            prepayment_moves = builder.env['account.move']
        else:
            # The prepayment lines of a final invoice are replaced by the prepayment invoices.
            base_lines = [base_line for base_line in base_lines if not base_line['record']._get_downpayment_lines()]
            prepayment_moves = invoice.line_ids._get_downpayment_lines().move_id.filtered(lambda m: m.move_type == 'out_invoice')
            if non_reversed := prepayment_moves.filtered(lambda m: m.payment_state != 'reversed'):
                prepayment_moves = non_reversed
        vals['base_lines'] = base_lines
        vals['prepayment_moves_base_lines'] = {
            prepayment_move: prepayment_move._get_rounded_base_and_tax_lines()[0]
            for prepayment_move in prepayment_moves
        }

    def _grouping_functions(self, builder, vals):
        """ The functions grouping the taxes of the totals and of the TaxTotal (by tax category), both
        without the withholding taxes.
        """
        customer = vals['customer'].commercial_partner_id
        supplier = vals['supplier']

        def total_grouping_function(base_line, tax_data):
            tax = tax_data and tax_data['tax']
            if tax and tax.amount < 0:
                return None
            return True

        def tax_grouping_function(base_line, tax_data):
            tax = tax_data and tax_data['tax']
            if tax and tax.amount < 0:
                return None
            return {
                'tax_category_code': builder._get_tax_category_code(customer, supplier, tax),
                **builder._get_tax_exemption_reason(customer, supplier, tax),
                'amount': tax.amount if tax else 0.0,
                'amount_type': tax.amount_type if tax else 'percent',
            }

        return total_grouping_function, tax_grouping_function

    def _setup_base_lines(self, builder, vals):
        """ Reports the recycling contributions (fixed taxes affecting the base of the other taxes) as line
        charges, the emptying taxes (fixed taxes not affecting it) as lines, and the cash rounding apart.
        """
        base_lines = vals['base_lines']
        for base_line in base_lines:
            line_name = base_line['record'] and base_line['record'].name
            base_line['_line_name'] = line_name and line_name.replace('\n', ' ')
            base_line['_ubl_values'] = {
                'recycling_contribution_taxes_data': [],
            }
            tax_details = base_line['tax_details']
            taxes_data = tax_details['taxes_data']
            tax_details['taxes_data'] = []
            for tax_data in taxes_data:
                tax = tax_data['tax']
                if tax.amount_type == 'fixed' and tax.include_base_amount:
                    base_line['_ubl_values']['recycling_contribution_taxes_data'].append({'tax_data': tax_data})
                    tax_details['raw_total_excluded_currency'] += tax_data['raw_tax_amount_currency']
                    tax_details['raw_total_excluded'] += tax_data['raw_tax_amount']
                    tax_details['total_excluded_currency'] += tax_data['tax_amount_currency']
                    tax_details['total_excluded'] += tax_data['tax_amount']
                else:
                    tax_details['taxes_data'].append(tax_data)

        base_lines = builder._ubl_turn_emptying_taxes_as_new_base_lines(base_lines, vals['company'], vals)
        vals['base_lines'] = [base_line for base_line in base_lines if base_line['special_type'] != 'cash_rounding']
        vals['cash_rounding_base_lines'] = [base_line for base_line in base_lines if base_line['special_type'] == 'cash_rounding']

    def _add_monetary_total_vals(self, builder, vals):
        """ The totals of the invoice: `total_lines`, `total_allowance`, `total_charge`,
        `tax_exclusive_amount`, `total_tax_amount`, `tax_inclusive_amount` and `cash_rounding_base_amount`,
        in the company currency and with the suffix '_currency' in the currency of the invoice.
        """
        AccountTax = builder.env['account.tax']
        for currency_suffix in ('', '_currency'):
            for key in ('total_allowance', 'total_charge', 'total_lines'):
                vals[f'{key}{currency_suffix}'] = 0.0

        for base_line in vals['base_lines']:
            for currency_suffix, total_excluded in line_total_excluded(builder.env, vals, base_line).items():
                if not is_document_allowance_charge(base_line):
                    vals[f'total_lines{currency_suffix}'] += total_excluded
                elif total_excluded < 0.0:
                    vals[f'total_allowance{currency_suffix}'] += -total_excluded
                else:
                    vals[f'total_charge{currency_suffix}'] += total_excluded

        for currency_suffix in ('', '_currency'):
            vals[f'tax_exclusive_amount{currency_suffix}'] = vals[f'total_lines{currency_suffix}'] \
                + vals[f'total_charge{currency_suffix}'] \
                - vals[f'total_allowance{currency_suffix}']

        def non_fixed_total_grouping_function(base_line, tax_data):
            if tax_data and tax_data['tax'].amount_type == 'fixed':
                return None
            return vals['total_grouping_function'](base_line, tax_data)

        base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(vals['base_lines'], non_fixed_total_grouping_function)
        aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
        for currency_suffix in ('', '_currency'):
            vals[f'total_tax_amount{currency_suffix}'] = sum(
                tax_details[f'tax_amount{currency_suffix}']
                for grouping_key, tax_details in aggregated_tax_details.items()
                if grouping_key
            )
            vals[f'tax_inclusive_amount{currency_suffix}'] = vals[f'tax_exclusive_amount{currency_suffix}'] + vals[f'total_tax_amount{currency_suffix}']
            vals[f'cash_rounding_base_amount{currency_suffix}'] = 0.0
            for base_line in vals['cash_rounding_base_lines']:
                vals[f'cash_rounding_base_amount{currency_suffix}'] += base_line['tax_details'][f'total_excluded{currency_suffix}']


def line_total_excluded(env, vals, base_line):
    """ The net amount of `base_line` with its fixed taxes, by currency suffix. """
    def fixed_tax_grouping_function(base_line, tax_data):
        if tax_data and tax_data['tax'].amount_type == 'fixed':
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

class ZatcaHeader(Section):
    """ The identifiers, date, time and type code of the invoice, the document a credit or debit note
    refers to, the counter (ICV) and the hash of the previous document (PIH), the QR code and the
    signature of a simplified invoice.
    """

    def build(self, ctx):
        vals = ctx.vals
        invoice = vals['invoice']
        issue_date = riyadh_datetime(ctx.env, invoice)
        is_simplified = invoice.l10n_sa_invoice_type == 'simplified'
        ctx.document_node.update({
            'cbc:UBLVersionID': {'_text': '2.1'},
            'cbc:ProfileID': {'_text': 'reporting:1.0'},
            'cbc:ID': {'_text': invoice.name},
            'cbc:UUID': {'_text': invoice.l10n_sa_uuid},
            'cbc:IssueDate': {'_text': issue_date.strftime('%Y-%m-%d')},
            'cbc:IssueTime': {'_text': issue_date.strftime('%H:%M:%S')},
            'cbc:InvoiceTypeCode': {
                '_text': ctx.kind.type_code,
                'name': invoice._get_l10n_sa_edi_invoice_type_code(),
            },
            'cbc:Note': {'_text': html2plaintext(invoice.narration) if invoice.narration else None},
            'cbc:DocumentCurrencyCode': {'_text': invoice.currency_id.name},
            'cbc:TaxCurrencyCode': {'_text': vals['company_currency_id'].name},
            'cbc:BuyerReference': {'_text': invoice.commercial_partner_id.ref},
            'cac:BillingReference': {
                'cac:InvoiceDocumentReference': {
                    'cbc:ID': {
                        '_text': (invoice.reversed_entry_id.name or invoice.ref)
                        if invoice.move_type == 'out_refund'
                        else invoice.debit_origin_id.name,
                    },
                },
            } if invoice.move_type == 'out_refund' or invoice.debit_origin_id else None,
            'cac:AdditionalDocumentReference': [
                {
                    'cbc:ID': {'_text': 'QR'},
                    'cac:Attachment': {
                        'cbc:EmbeddedDocumentBinaryObject': {
                            '_text': 'N/A',
                            'mimeCode': 'text/plain',
                        },
                    },
                } if is_simplified else None,
                {
                    'cbc:ID': {'_text': 'PIH'},
                    'cac:Attachment': {
                        'cbc:EmbeddedDocumentBinaryObject': {
                            '_text': (
                                INITIAL_PIH
                                if invoice.company_id.l10n_sa_api_mode == 'sandbox' or not invoice.journal_id.l10n_sa_latest_submission_hash
                                else invoice.journal_id.l10n_sa_latest_submission_hash
                            ),
                            'mimeCode': 'text/plain',
                        },
                    },
                },
                {
                    'cbc:ID': {'_text': 'ICV'},
                    'cbc:UUID': {'_text': invoice.l10n_sa_chain_index},
                },
            ],
            'cac:Signature': {
                'cbc:ID': {'_text': "urn:oasis:names:specification:ubl:signature:Invoice"},
                'cbc:SignatureMethod': {'_text': "urn:oasis:names:specification:ubl:dsig:enveloped:xades"},
            } if is_simplified else None,
        })


# -------------------------------------------------------------------------
# PARTIES
# -------------------------------------------------------------------------

def address_node(partner):
    """ The address of a partner or of a bank account. """
    is_partner = partner._name == 'res.partner'
    return {
        'cbc:StreetName': {'_text': partner.street},
        'cbc:BuildingNumber': {'_text': partner.l10n_sa_edi_building_number if is_partner else ''},
        'cbc:PlotIdentification': {'_text': partner.l10n_sa_edi_plot_identification if is_partner else ''},
        'cbc:CitySubdivisionName': {'_text': partner.street2},
        'cbc:CityName': {'_text': partner.city},
        'cbc:PostalZone': {'_text': partner.zip},
        'cbc:CountrySubentity': {'_text': partner.state_id.name},
        'cbc:CountrySubentityCode': {'_text': partner.state_id.code},
        'cac:Country': {
            'cbc:IdentificationCode': {'_text': partner.country_id.code},
            'cbc:Name': {'_text': partner.country_id.name},
        },
    }


def party_identification_number(partner):
    """ The additional identifier of `partner` (BT-29, BT-46): its VAT number abroad, the first 10 digits
    of its VAT number for a Tax Identification Number (TIN).
    """
    identification_number = partner.l10n_sa_edi_additional_identification_number
    vat = re.sub(r'[^a-zA-Z0-9]', '', partner.vat or "")
    if partner.country_code != "SA":
        identification_number = vat or identification_number
    elif partner.l10n_sa_edi_additional_identification_scheme == 'TIN':
        # according to ZATCA, the TIN number is always the first 10 digits of the VAT number
        identification_number = partner._l10n_sa_get_tin_from_vat(vat)
    return identification_number


class ZatcaParty(Section):
    """ The seller (the company) or the buyer, with its additional identifier. A buyer abroad has no
    PartyTaxScheme [BR-KSA-46].
    """

    def __init__(self, role):
        self.role = role

    def build(self, ctx):
        tag = 'cac:AccountingSupplierParty' if self.role == 'supplier' else 'cac:AccountingCustomerParty'
        ctx.document_node[tag] = {
            'cac:Party': self._party_node(ctx, ctx.vals[self.role]),
        }

    def _party_node(self, ctx, partner):
        commercial_partner = partner.commercial_partner_id
        party_node = {}
        if identification_number := party_identification_number(commercial_partner):
            party_node['cac:PartyIdentification'] = {
                'cbc:ID': {
                    '_text': identification_number,
                    'schemeID': 'OTH' if commercial_partner.country_code != 'SA' else commercial_partner.l10n_sa_edi_additional_identification_scheme,
                },
            }
        has_vat = commercial_partner.vat and commercial_partner.vat != '/'
        party_node.update({
            'cac:PartyName': {
                'cbc:Name': {'_text': partner.display_name},
            },
            'cac:PostalAddress': address_node(partner),
            'cac:PartyTaxScheme': {
                'cbc:RegistrationName': {'_text': commercial_partner.name},
                'cbc:CompanyID': {'_text': commercial_partner.vat},
                'cac:RegistrationAddress': address_node(commercial_partner),
                'cac:TaxScheme': {
                    'cbc:ID': {'_text': 'VAT'},
                },
            } if (self.role != 'customer' or partner.country_id.code == 'SA') and has_vat else None,
            'cac:PartyLegalEntity': {
                'cbc:RegistrationName': {'_text': commercial_partner.name},
                'cbc:CompanyID': {'_text': commercial_partner.vat} if commercial_partner.country_code == 'SA' else None,
                'cac:RegistrationAddress': address_node(commercial_partner),
            },
            'cac:Contact': {
                'cbc:ID': {'_text': partner.id},
                'cbc:Name': {'_text': partner.name},
                'cbc:Telephone': {
                    '_text': re.sub(r"[^+\d]", '', partner.phone) if partner.phone else None,
                },
                'cbc:ElectronicMail': {'_text': partner.email},
            },
        })
        return party_node


# -------------------------------------------------------------------------
# DELIVERY AND PAYMENT
# -------------------------------------------------------------------------

class ZatcaDelivery(Section):
    """ The supply date (KSA-5), the date of the confirmation by default, and the supply end date (KSA-24). """

    def build(self, ctx):
        invoice = ctx.vals['invoice']
        ctx.document_node['cac:Delivery'] = {
            'cbc:ActualDeliveryDate': {'_text': invoice.delivery_date or riyadh_datetime(ctx.env, invoice).date()},
            'cbc:LatestDeliveryDate': {'_text': invoice.l10n_sa_edi_supply_end_date} if invoice.l10n_sa_edi_supply_end_date else None,
        }


def financial_account_node(partner_bank):
    return {
        'cbc:ID': {'_text': partner_bank.sanitized_account_number},
        'cac:FinancialInstitutionBranch': {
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
                'cac:Address': address_node(partner_bank),
            },
        } if partner_bank.bank_bic else None,
    }


class ZatcaPaymentMeans(Section):
    """ The payment means (BT-81), the reason of a credit or debit note (KSA-10). """

    def build(self, ctx):
        invoice = ctx.vals['invoice']
        ctx.document_node['cac:PaymentMeans'] = {
            'cbc:PaymentMeansCode': {
                '_text': PAYMENT_MEANS_CODE.get(invoice._l10n_sa_get_payment_means_code(), PAYMENT_MEANS_CODE['unknown']),
                'listID': 'UN/ECE 4461',
            },
            'cbc:PaymentDueDate': {'_text': invoice.invoice_date_due or invoice.invoice_date},
            'cbc:InstructionID': {'_text': invoice.payment_reference},
            'cbc:PaymentID': {'_text': invoice.payment_reference or invoice.name},
            'cac:PayeeFinancialAccount': financial_account_node(invoice.partner_bank_id) if invoice.partner_bank_id else None,
            'cbc:InstructionNote': {'_text': invoice._l10n_sa_get_adjustment_reason()},
        }


class ZatcaPaymentTerms(Section):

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
        'cbc:ID': {'_text': grouping_key['tax_category_code']},
        'cbc:Name': {'_text': grouping_key.get('name')},
        'cbc:Percent': {'_text': grouping_key['amount']} if grouping_key['amount_type'] == 'percent' else None,
        'cbc:TaxExemptionReasonCode': {'_text': grouping_key.get('tax_exemption_reason_code')},
        'cbc:TaxExemptionReason': {'_text': grouping_key.get('tax_exemption_reason')},
        'cac:TaxScheme': {
            'cbc:ID': {'_text': 'VAT'},
        },
    }


def tax_category_nodes(ctx, base_line):
    """ The TaxCategory of each tax category of `base_line`. """
    aggregated_tax_details = ctx.env['account.tax']._aggregate_base_line_tax_details(base_line, ctx.vals['tax_grouping_function'])
    return [
        tax_category_node(grouping_key)
        for grouping_key in aggregated_tax_details
        if grouping_key
    ]


class ZatcaAllowanceCharges(Section):
    """ The early payment discounts and the global discounts (95). """

    def build(self, ctx):
        ctx.document_node['cac:AllowanceCharge'] = [
            self._node(ctx, base_line)
            for base_line in ctx.vals['base_lines']
            if is_document_allowance_charge(base_line)
        ]

    def _node(self, ctx, base_line):
        vals = ctx.vals
        base_amount = base_line['tax_details']['total_excluded_currency']
        if base_line['special_type'] == 'early_payment':
            return {
                'cbc:ChargeIndicator': {'_text': 'false' if base_amount < 0.0 else 'true'},
                'cbc:AllowanceChargeReasonCode': {'_text': '66' if base_amount < 0.0 else 'ZZZ'},
                'cbc:AllowanceChargeReason': {'_text': ctx.env._("Conditional cash/payment discount")},
                'cbc:Amount': amount_node(vals, abs(base_amount)),
                'cac:TaxCategory': tax_category_nodes(ctx, base_line),
            }
        return {
            'cbc:ChargeIndicator': {'_text': 'false'},
            'cbc:AllowanceChargeReasonCode': {'_text': '95'},
            'cbc:AllowanceChargeReason': {'_text': 'Discount'},
            'cbc:Amount': {
                '_text': FloatFmt(abs(base_amount), 2),
                'currencyID': vals['currency_id'].name,
            },
            'cac:TaxCategory': tax_category_nodes(ctx, base_line),
        }


class ZatcaTaxTotal(Section):
    """ The TaxTotal in the currency of the invoice, with a TaxSubtotal per tax category, and the one in
    the company currency (BT-111), without.
    """

    def build(self, ctx):
        AccountTax = ctx.env['account.tax']
        vals = ctx.vals
        base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(vals['base_lines'], vals['tax_grouping_function'])
        aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
        company_currency = vals['company_currency_id']
        ctx.document_node['cac:TaxTotal'] = [
            {
                'cbc:TaxAmount': amount_node(vals, sum(
                    values['tax_amount_currency']
                    for grouping_key, values in aggregated_tax_details.items()
                    if grouping_key
                )),
                'cac:TaxSubtotal': [
                    {
                        'cbc:TaxableAmount': amount_node(vals, values['base_amount_currency']),
                        'cbc:TaxAmount': amount_node(vals, values['tax_amount_currency']),
                        'cbc:Percent': {'_text': grouping_key['amount']} if grouping_key['amount_type'] == 'percent' else None,
                        'cac:TaxCategory': tax_category_node(grouping_key),
                    }
                    for grouping_key, values in aggregated_tax_details.items()
                    if grouping_key
                ],
            },
            {
                'cbc:TaxAmount': {
                    '_text': FloatFmt(
                        sum(
                            values['tax_amount']
                            for grouping_key, values in aggregated_tax_details.items()
                            if grouping_key
                        ),
                        ctx.builder._get_currency_decimal_places(company_currency),
                    ),
                    'currencyID': company_currency.name,
                },
            },
        ]


class ZatcaMonetaryTotal(Section):
    """ The totals of the invoice. The prepaid amount is the total of its prepayment invoices. """

    def build(self, ctx):
        vals = ctx.vals
        AccountTax = ctx.env['account.tax']
        prepaid_amount = 0.0
        for prepayment_move_base_lines in vals['prepayment_moves_base_lines'].values():
            base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(prepayment_move_base_lines, vals['total_grouping_function'])
            aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
            for grouping_key, values in aggregated_tax_details.items():
                if grouping_key:
                    prepaid_amount += values['base_amount_currency'] + values['tax_amount_currency']

        ctx.document_node['cac:LegalMonetaryTotal'] = {
            'cbc:LineExtensionAmount': amount_node(vals, vals['total_lines_currency']),
            'cbc:TaxExclusiveAmount': amount_node(vals, vals['tax_exclusive_amount_currency']),
            'cbc:TaxInclusiveAmount': amount_node(vals, vals['tax_inclusive_amount_currency']),
            'cbc:AllowanceTotalAmount': amount_node(vals, vals['total_allowance_currency']),
            'cbc:ChargeTotalAmount': amount_node(vals, vals['total_charge_currency']) if vals['total_charge_currency'] else None,
            'cbc:PrepaidAmount': amount_node(vals, prepaid_amount),
            'cbc:PayableRoundingAmount': amount_node(vals, vals['cash_rounding_base_amount_currency']) if vals['cash_rounding_base_amount_currency'] else None,
            'cbc:PayableAmount': amount_node(vals, vals['tax_inclusive_amount_currency'] - prepaid_amount + vals['cash_rounding_base_amount_currency']),
        }


# -------------------------------------------------------------------------
# LINES
# -------------------------------------------------------------------------

class ZatcaLines(Section):
    """ A line per product line, then a line per prepayment invoice of a final invoice. """

    def build(self, ctx):
        vals = ctx.vals
        line_nodes = ctx.document_node['cac:InvoiceLine'] = [
            ctx.add_line(self._line_node(ctx, base_line, line_idx), base_line, line_idx)
            for line_idx, base_line in enumerate(
                (base_line for base_line in vals['base_lines'] if not is_document_allowance_charge(base_line)),
                1,
            )
        ]
        for prepayment_move, prepayment_move_base_lines in vals['prepayment_moves_base_lines'].items():
            line_idx = len(line_nodes) + 1
            line_nodes.append(ctx.add_line(
                self._prepayment_line_node(ctx, prepayment_move, prepayment_move_base_lines, line_idx),
                None,
                line_idx,
            ))

    def _line_values(self, ctx, base_line):
        """ The amounts of the line: its net total, its gross price and its discount. """
        vals = ctx.vals
        tax_details = base_line['tax_details']
        line_values = {
            f'total_excluded{currency_suffix}': amount
            for currency_suffix, amount in line_total_excluded(ctx.env, vals, base_line).items()
        }

        raw_total_excluded_currency = tax_details['raw_total_excluded_currency']
        total_excluded_currency = tax_details['total_excluded_currency']
        for recycling_contribution_tax_data in base_line.get('_ubl_values', {}).get('recycling_contribution_taxes_data', []):
            tax_data = recycling_contribution_tax_data['tax_data']
            raw_total_excluded_currency -= tax_data['raw_tax_amount_currency']
            total_excluded_currency -= tax_data['tax_amount_currency']

        discount_factor = 1 - (base_line['discount'] / 100.0)
        if discount_factor != 0.0:
            gross_subtotal_currency = base_line['currency_id'].round(raw_total_excluded_currency / discount_factor)
        else:
            gross_subtotal_currency = base_line['currency_id'].round(base_line['price_unit'] * base_line['quantity'])

        if base_line['quantity'] == 0.0 or discount_factor == 0.0:
            gross_price_unit_currency = base_line['price_unit']
        else:
            gross_price_unit_currency = gross_subtotal_currency / base_line['quantity']

        line_values.update({
            'discount_amount_currency': gross_subtotal_currency - total_excluded_currency,
            'gross_price_unit_currency': gross_price_unit_currency,
        })
        return line_values

    def _line_node(self, ctx, base_line, line_idx):
        vals = ctx.vals
        line_values = self._line_values(ctx, base_line)
        return {
            'cbc:ID': {'_text': line_idx},
            'cbc:InvoicedQuantity': {
                '_text': base_line['quantity'],
                'unitCode': base_line['product_uom_id']._get_unece_code(),
            },
            'cbc:LineExtensionAmount': amount_node(vals, line_values['total_excluded_currency']),
            'cac:InvoicePeriod': {
                'cbc:StartDate': {'_text': base_line['deferred_start_date']},
                'cbc:EndDate': {'_text': base_line['deferred_end_date']},
            } if base_line.get('deferred_start_date') or base_line.get('deferred_end_date') else None,
            'cac:AllowanceCharge': self._allowance_charge_nodes(ctx, base_line, line_values),
            'cac:TaxTotal': self._tax_total_node(ctx, base_line),
            'cac:Item': self._item_node(ctx, base_line),
            'cac:Price': {
                # 10 decimals [BR-KSA-EN16931-11]
                'cbc:PriceAmount': {
                    '_text': round(line_values['gross_price_unit_currency'], 10),
                    'currencyID': vals['currency_name'],
                },
            },
        }

    def _allowance_charge_nodes(self, ctx, base_line, line_values):
        """ The discount of the line, its recycling contributions. """
        vals = ctx.vals
        nodes = []
        discount_amount = line_values['discount_amount_currency']
        if not float_is_zero(discount_amount, precision_digits=vals['currency_dp']):
            nodes.append({
                'cbc:ChargeIndicator': {'_text': 'false' if discount_amount > 0 else 'true'},
                'cbc:AllowanceChargeReasonCode': {'_text': '95'},
                'cbc:Amount': amount_node(vals, abs(discount_amount)),
            })
        for recycling_contribution_tax_data in base_line.get('_ubl_values', {}).get('recycling_contribution_taxes_data', []):
            tax_data = recycling_contribution_tax_data['tax_data']
            tax_amount = tax_data['tax_amount_currency']
            nodes.append({
                'cbc:ChargeIndicator': {'_text': 'true' if tax_amount > 0 else 'false'},
                'cbc:AllowanceChargeReasonCode': {'_text': 'AEO' if tax_amount > 0 else '100'},
                'cbc:AllowanceChargeReason': {'_text': tax_data['tax'].name},
                'cbc:Amount': amount_node(vals, abs(tax_amount)),
            })
        return nodes

    def _tax_total_node(self, ctx, base_line):
        """ The tax amount of the line and its amount with taxes (RoundingAmount, KSA-12). No TaxSubtotal:
        only the prepayment lines have one [BR-KSA-80].
        """
        vals = ctx.vals
        aggregated_tax_details = ctx.env['account.tax']._aggregate_base_line_tax_details(base_line, vals['tax_grouping_function'])
        total_tax_amount = sum(
            values['tax_amount_currency']
            for grouping_key, values in aggregated_tax_details.items()
            if grouping_key
        )
        total_base_amount = sum(
            values['base_amount_currency']
            for grouping_key, values in aggregated_tax_details.items()
            if grouping_key
        )
        return {
            'cbc:TaxAmount': amount_node(vals, total_tax_amount),
            'cbc:RoundingAmount': amount_node(vals, total_base_amount + total_tax_amount),
        }

    def _item_node(self, ctx, base_line):
        product = base_line['product_id']
        item = {
            'cbc:Description': {'_text': product.description_sale},
            'cbc:Name': {'_text': product.name},
            'cac:SellersItemIdentification': {
                'cbc:ID': {'_text': product.code or product.default_code},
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
            'cac:ClassifiedTaxCategory': tax_category_nodes(ctx, base_line),
        }
        if line_name := base_line['_line_name']:
            item['cbc:Description']['_text'] = line_name
            if not item['cbc:Name']['_text']:
                item['cbc:Name']['_text'] = line_name
        return item

    def _prepayment_line_node(self, ctx, prepayment_move, prepayment_move_base_lines, line_idx):
        """ A prepayment invoice: a line of 0, with the prepayment invoice as DocumentReference and its
        taxes as TaxSubtotal [BR-KSA-80].
        """
        vals = ctx.vals
        AccountTax = ctx.env['account.tax']
        base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(prepayment_move_base_lines, vals['tax_grouping_function'])
        aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
        issue_date = riyadh_datetime(ctx.env, prepayment_move)
        return {
            'cbc:ID': {'_text': line_idx},
            'cbc:InvoicedQuantity': {
                '_text': '1.0',
                'unitCode': 'C62',
            },
            'cbc:LineExtensionAmount': {
                '_text': '0.00',
                'currencyID': vals['currency_name'],
            },
            'cac:DocumentReference': {
                'cbc:ID': {'_text': prepayment_move.name},
                'cbc:IssueDate': {'_text': issue_date.strftime('%Y-%m-%d') if issue_date else None},
                'cbc:IssueTime': {'_text': issue_date.strftime('%H:%M:%S') if issue_date else None},
                'cbc:DocumentTypeCode': {'_text': '386'},
            },
            'cac:TaxTotal': {
                'cbc:TaxAmount': {
                    '_text': '0.00',
                    'currencyID': vals['currency_name'],
                },
                'cbc:RoundingAmount': {
                    '_text': '0.00',
                    'currencyID': vals['currency_name'],
                },
                'cac:TaxSubtotal': [
                    {
                        'cbc:TaxableAmount': amount_node(vals, values['base_amount_currency']),
                        'cbc:TaxAmount': amount_node(vals, values['tax_amount_currency']),
                        'cbc:Percent': {'_text': grouping_key['amount']},
                        'cac:TaxCategory': tax_category_node(grouping_key),
                    }
                    for grouping_key, values in aggregated_tax_details.items()
                    if grouping_key
                ],
            },
            'cac:Item': {
                'cbc:Description': {'_text': "Down Payment"},
                'cbc:Name': {'_text': "Down Payment"},
                'cac:ClassifiedTaxCategory': [
                    tax_category_node(grouping_key)
                    for grouping_key in aggregated_tax_details
                ],
            },
            'cac:Price': {
                'cbc:PriceAmount': {
                    '_text': '0',
                    'currencyID': vals['currency_name'],
                },
            },
        }


class ZatcaStudioFields(Section):
    """ The Studio fields `x_studio_peppol_*` of the invoice (see tools/ubl_20_optional_fields.py). """

    def build(self, ctx):
        add_studio_nodes(ctx.vals['invoice'], ctx.document_node, PEPPOL_INVOICE_OPTIONAL_FIELDS)


# -------------------------------------------------------------------------
# RULES
# -------------------------------------------------------------------------

class ZatcaRules(RulePack):
    """ A tax on each line; the names of the parties and of the invoice, its date. """
    name = 'ZATCA'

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


ZATCA_RULES = ZatcaRules()


ZATCA_UBL = UblFormat(
    code='ubl_21_zatca',
    customization_ids={},
    profile_ids={},
    kinds=ZATCA_KINDS,
    preparation=ZatcaPreparation(),
    sections={
        'header': ZatcaHeader(),
        'supplier': ZatcaParty('supplier'),
        'customer': ZatcaParty('customer'),
        'delivery': ZatcaDelivery(),
        'payment_means': ZatcaPaymentMeans(),
        'payment_terms': ZatcaPaymentTerms(),
        'lines': ZatcaLines(),
        'allowance_charges': ZatcaAllowanceCharges(),
        'tax_total': ZatcaTaxTotal(),
        'monetary_total': ZatcaMonetaryTotal(),
        'studio_fields': ZatcaStudioFields(),
    },
    rule_packs=(ZATCA_RULES,),
)
