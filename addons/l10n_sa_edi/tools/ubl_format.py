"""ZATCA UBL 2.1: the electronic invoice of the Saudi Zakat, Tax and Customs Authority (FATOORA), an Invoice
even for a credit or debit note (InvoiceTypeCode 381, 383).

* E-invoicing XML implementation standard and data dictionary:
  https://zatca.gov.sa/en/E-Invoicing/SystemsDevelopers/Pages/E-Invoice-specifications.aspx

ZATCA_UBL derives UBL_21 (see account_edi_ubl_cii/ubl_format/ubl_21.py). Compared to UBL_21:
* a credit note, a debit note and a prepayment invoice are Invoices (381, 383, 386); the type code has the
  transaction type of the invoice as name (see `_get_l10n_sa_edi_invoice_type_code`);
* the document has an issue time, a UUID, the counter (ICV) and the hash of the previous document (PIH);
  a simplified (B2C) invoice also has a QR code and the signature;
* the withholding taxes (negative taxes) are not reported;
* the global discounts (negative lines) are document AllowanceCharges, not lines;
* an address has a building number, a plot identification and a district (CitySubdivisionName);
* the parties have their additional identifier; the payment means its UN/ECE 4461 list;
* the TaxTotal is reported twice: in the currency of the invoice, with its TaxSubtotal, and in the
  company currency (SAR), without;
* the lines have no TaxSubtotal, their RoundingAmount is their amount with taxes;
* a final invoice reports its prepayment invoices as lines, and their amount as prepaid amount;
* the delivery has the supply dates, not the delivery address; the lines have no Studio fields.
"""
import re

from odoo import fields
from odoo.tools import html2plaintext

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.ubl_format.core import DocKind, Section
from odoo.addons.account_edi_ubl_cii.ubl_format.ubl_21 import (
    UBL_21,
    Ubl21Address,
    Ubl21AllowanceCharges,
    Ubl21Lines,
    Ubl21MonetaryTotal,
    Ubl21Party,
    Ubl21PaymentMeans,
    Ubl21Preparation,
    Ubl21TaxTotal,
    amount_node,
)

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


def riyadh_datetime(env, record):
    """ The confirmation datetime of `record` in Saudi Arabia. """
    return fields.Datetime.context_timestamp(env['res.partner'].with_context(tz='Asia/Riyadh'), record.l10n_sa_confirmation_datetime)


# -------------------------------------------------------------------------
# EXPORT VALUES
# -------------------------------------------------------------------------

class ZatcaPreparation(Ubl21Preparation):
    """ The export values of UBL_21 (see Ubl21Preparation), without the withholding taxes. The prepayment
    lines of a final invoice are replaced by its prepayment invoices (`prepayment_moves_base_lines`).
    """

    def is_document_allowance_charge(self, base_line):
        """ The early payment discounts and the global discounts (negative lines). """
        return super().is_document_allowance_charge(base_line) or base_line['tax_details']['total_excluded_currency'] < 0

    def _invoice_base_lines(self, builder, vals):
        invoice = vals['invoice']
        base_lines = super()._invoice_base_lines(builder, vals)
        if invoice._is_downpayment():
            prepayment_moves = builder.env['account.move']
        else:
            base_lines = [base_line for base_line in base_lines if not base_line['record']._get_downpayment_lines()]
            prepayment_moves = invoice.line_ids._get_downpayment_lines().move_id.filtered(lambda m: m.move_type == 'out_invoice')
            if non_reversed := prepayment_moves.filtered(lambda m: m.payment_state != 'reversed'):
                prepayment_moves = non_reversed
        vals['prepayment_moves_base_lines'] = {
            prepayment_move: prepayment_move._get_rounded_base_and_tax_lines()[0]
            for prepayment_move in prepayment_moves
        }
        return base_lines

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

class ZatcaAddress(Ubl21Address):
    """ The address of a partner, with its building number, plot identification and district (the second
    line of its street), or of a bank account.
    """

    def node(self, partner):
        is_partner = partner._name == 'res.partner'
        return {
            **super().node(partner),
            'cbc:AdditionalStreetName': None,
            'cbc:BuildingNumber': {'_text': partner.l10n_sa_edi_building_number if is_partner else ''},
            'cbc:PlotIdentification': {'_text': partner.l10n_sa_edi_plot_identification if is_partner else ''},
            'cbc:CitySubdivisionName': {'_text': partner.street2},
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


class ZatcaParty(Ubl21Party):
    """ The seller (the company) or the buyer, with its additional identifier. A buyer abroad has no
    PartyTaxScheme [BR-KSA-46].
    """

    def party_node(self, ctx, partner):
        address = ctx.section('address')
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
            'cac:PostalAddress': address.node(partner),
            'cac:PartyTaxScheme': {
                'cbc:RegistrationName': {'_text': commercial_partner.name},
                'cbc:CompanyID': {'_text': commercial_partner.vat},
                'cac:RegistrationAddress': address.node(commercial_partner),
                'cac:TaxScheme': {
                    'cbc:ID': {'_text': 'VAT'},
                },
            } if (self.role != 'customer' or partner.country_id.code == 'SA') and has_vat else None,
            'cac:PartyLegalEntity': {
                'cbc:RegistrationName': {'_text': commercial_partner.name},
                'cbc:CompanyID': {'_text': commercial_partner.vat} if commercial_partner.country_code == 'SA' else None,
                'cac:RegistrationAddress': address.node(commercial_partner),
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


class ZatcaPaymentMeans(Ubl21PaymentMeans):
    """ The payment means (BT-81), the reason of a credit or debit note (KSA-10). """

    def payment_means_node(self, ctx):
        invoice = ctx.invoice
        return {
            **super().payment_means_node(ctx),
            'cbc:PaymentMeansCode': {
                '_text': PAYMENT_MEANS_CODE.get(invoice._l10n_sa_get_payment_means_code(), PAYMENT_MEANS_CODE['unknown']),
                'listID': 'UN/ECE 4461',
            },
            'cbc:InstructionNote': {'_text': invoice._l10n_sa_get_adjustment_reason()},
        }


# -------------------------------------------------------------------------
# TAXES AND TOTALS
# -------------------------------------------------------------------------

class ZatcaAllowanceCharges(Ubl21AllowanceCharges):
    """ The early payment discounts and the global discounts (95). """

    def allowance_charge_node(self, ctx, base_line):
        if base_line['special_type'] == 'early_payment':
            return super().allowance_charge_node(ctx, base_line)
        vals = ctx.vals
        aggregated_tax_details = ctx.env['account.tax']._aggregate_base_line_tax_details(base_line, vals['tax_grouping_function'])
        return {
            'cbc:ChargeIndicator': {'_text': 'false'},
            'cbc:AllowanceChargeReasonCode': {'_text': '95'},
            'cbc:AllowanceChargeReason': {'_text': 'Discount'},
            'cbc:Amount': {
                '_text': FloatFmt(abs(base_line['tax_details']['total_excluded_currency']), 2),
                'currencyID': vals['currency_id'].name,
            },
            'cac:TaxCategory': ctx.section('taxes').category_nodes(aggregated_tax_details),
        }


class ZatcaTaxTotal(Ubl21TaxTotal):
    """ The TaxTotal in the currency of the invoice, with a TaxSubtotal per tax category, and the one in
    the company currency (BT-111), without.
    """

    def tax_total_node(self, ctx, aggregated_tax_details):
        company_currency = ctx.vals['company_currency_id']
        return [
            super().tax_total_node(ctx, aggregated_tax_details),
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


class ZatcaMonetaryTotal(Ubl21MonetaryTotal):
    """ The totals of the invoice. The prepaid amount is the total of its prepayment invoices, the payable
    amount the total with taxes without it.
    """

    def monetary_total_node(self, ctx):
        vals = ctx.vals
        AccountTax = ctx.env['account.tax']
        prepaid_amount = 0.0
        for prepayment_move_base_lines in vals['prepayment_moves_base_lines'].values():
            base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(prepayment_move_base_lines, vals['total_grouping_function'])
            aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
            for grouping_key, values in aggregated_tax_details.items():
                if grouping_key:
                    prepaid_amount += values['base_amount_currency'] + values['tax_amount_currency']

        return {
            **super().monetary_total_node(ctx),
            'cbc:AllowanceTotalAmount': amount_node(vals, vals['total_allowance_currency']),
            'cbc:PrepaidAmount': amount_node(vals, prepaid_amount),
            'cbc:PayableAmount': amount_node(vals, vals['tax_inclusive_amount_currency'] - prepaid_amount + vals['cash_rounding_base_amount_currency']),
        }


# -------------------------------------------------------------------------
# LINES
# -------------------------------------------------------------------------

class ZatcaLines(Ubl21Lines):
    """ A line per product line, then a line per prepayment invoice of a final invoice. """

    def build(self, ctx):
        super().build(ctx)
        line_nodes = ctx.document_node['cac:InvoiceLine']
        for prepayment_move, prepayment_move_base_lines in ctx.vals['prepayment_moves_base_lines'].items():
            line_idx = len(line_nodes) + 1
            line_nodes.append(ctx.add_line(
                self.prepayment_line_node(ctx, prepayment_move, prepayment_move_base_lines, line_idx),
                None,
                line_idx,
            ))

    def tax_total_node(self, ctx, vals, aggregated_tax_details):
        """ The tax amount of the line and its amount with taxes (RoundingAmount, KSA-12). No TaxSubtotal:
        only the prepayment lines have one [BR-KSA-80].
        """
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

    def add_studio_nodes(self, ctx, vals, line_node):
        """ ZATCA doesn't report the Studio fields of the lines. """

    def item_node(self, ctx, vals):
        product = vals['base_line']['product_id']
        return {
            **super().item_node(ctx, vals),
            'cac:SellersItemIdentification': {
                'cbc:ID': {'_text': product.code or product.default_code},
            },
        }

    def price_node(self, ctx, vals):
        # 10 decimals [BR-KSA-EN16931-11]
        return {
            'cbc:PriceAmount': {
                '_text': round(vals['gross_price_unit_currency'], 10),
                'currencyID': vals['currency_name'],
            },
        }

    def prepayment_line_node(self, ctx, prepayment_move, prepayment_move_base_lines, line_idx):
        """ A prepayment invoice: a line of 0, with the prepayment invoice as DocumentReference and its
        taxes as TaxSubtotal [BR-KSA-80].
        """
        vals = ctx.vals
        AccountTax = ctx.env['account.tax']
        taxes = ctx.section('taxes')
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
                        'cac:TaxCategory': taxes.category_node(grouping_key),
                    }
                    for grouping_key, values in aggregated_tax_details.items()
                    if grouping_key
                ],
            },
            'cac:Item': {
                'cbc:Description': {'_text': "Down Payment"},
                'cbc:Name': {'_text': "Down Payment"},
                'cac:ClassifiedTaxCategory': taxes.category_nodes(aggregated_tax_details),
            },
            'cac:Price': {
                'cbc:PriceAmount': {
                    '_text': '0',
                    'currencyID': vals['currency_name'],
                },
            },
        }


# -------------------------------------------------------------------------
# FORMAT
# -------------------------------------------------------------------------

ZATCA_UBL = UBL_21.derive(
    code='ubl_21_zatca',
    kinds=ZATCA_KINDS,
    preparation=ZatcaPreparation(),
    sections={
        'address': ZatcaAddress(),
        'header': ZatcaHeader(),
        'supplier_party': ZatcaParty('supplier'),
        'customer_party': ZatcaParty('customer'),
        'delivery': ZatcaDelivery(),
        'payment_means': ZatcaPaymentMeans(),
        'lines': ZatcaLines(),
        'allowance_charges': ZatcaAllowanceCharges(),
        'tax_total': ZatcaTaxTotal(),
        'monetary_total': ZatcaMonetaryTotal(),
    },
    readers={name: None for name in UBL_21.readers},
)
