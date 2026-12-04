"""PINT AE, the United Arab Emirates specialisation of Peppol International Billing.

* PINT: https://docs.peppol.eu/poac/pint/pint/
* PINT AE: https://docs.peppol.eu/poac/ae/pint-ae/
* MoF e-invoicing guidelines: https://mof.gov.ae/wp-content/uploads/2026/10/UAE-Electronic-Invoicing-Guidelines_En.pdf
"""
import re

from odoo import Command

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.ubl_format import reading
from odoo.addons.account_edi_ubl_cii.ubl_format.core import RulePack, Section
from odoo.addons.account_edi_ubl_cii.ubl_format.pint import (
    PINT_UBL,
    PintCustomerParty,
    PintDelivery,
    PintLines,
    PintSupplierParty,
    PintTaxTotal,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import IBR_RULES
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    BillingReference,
    Header,
    InvoicePeriod,
    LegalMonetaryTotal,
    OrderReference,
    PaymentMeans,
    PintPreparation,
)

# ibr-128-ae: CountrySubentity is the 3-letter emirate code, not Odoo's state code or name.
AE_COUNTRY_SUBENTITY_CODES = {
    'AZ': 'AUH',  # Abu Dhabi
    'AJ': 'AJM',  # Ajman
    'DU': 'DXB',  # Dubai
    'FU': 'FUJ',  # Fujairah
    'RK': 'RAK',  # Ras al-Khaimah
    'SH': 'SHJ',  # Sharjah
    'UQ': 'UAQ',  # Umm al-Quwain
}


def base_line_record(base_line):
    """ The journal item of a base line. A line of a collapsed section is built from its first
    line's base line (account.tax._reduce_base_lines_with_grouping_function), its record then
    being that base line.
    """
    record = base_line['record']
    while isinstance(record, dict):
        record = record['record']
    return record


def address_node(node, partner):
    """ ibr-128-ae: the emirate code as CountrySubentity. """
    if partner.country_id.code == 'AE' and partner.state_id:
        node['cbc:CountrySubentity']['_text'] = AE_COUNTRY_SUBENTITY_CODES.get(partner.state_id.code, partner.state_id.name)
    return node


class AePreparation(PintPreparation):
    """ The transaction type flags (BTAE-02), exported as cbc:ProfileExecutionID. """

    def prepare(self, builder, invoice):
        vals = super().prepare(builder, invoice)
        vals['l10n_ae_transaction_type_code'] = vals['invoice'].l10n_ae_transaction_type_ids._get_flags_code()
        return vals


class AeHeader(Header):
    """ The type codes, the UUID (BTAE-07) and the transaction type (BTAE-02, ibr-154-ae).

    480 / 81 for a commercial invoice / credit note, 389 / 261 for a self-billed one (ibr-cl-01 of
    self-billing).
    https://docs.peppol.eu/poac/ae/pint-ae/bis/#_tax_invoice
    https://docs.peppol.eu/poac/ae/pint-ae-sb/trn-invoice/rule/ibr-cl-01/
    https://docs.peppol.eu/poac/ae/pint-ae/bis/#_invoice_transaction_type_code
    """

    def build(self, ctx):
        super().build(ctx)
        invoice = ctx.invoice
        node = ctx.document_node
        is_commercial = invoice.l10n_ae_invoice_type == 'commercial'
        if ctx.kind.is_credit_note:
            if is_commercial:
                node['cbc:CreditNoteTypeCode'] = {'_text': 81}
        elif ctx.kind.code == 'invoice' and is_commercial:
            node['cbc:InvoiceTypeCode'] = {'_text': 480}
        node['cbc:UUID'] = {'_text': invoice._l10n_ae_get_uuid()}
        node['cbc:ProfileExecutionID'] = {'_text': ctx.vals['l10n_ae_transaction_type_code'] or '00000000'}


class AeDocumentParties(Section):
    """ BTAE-01 Beneficiary ID of a Free Trade Zone supply, in its BuyerCustomerParty, BTAE-14
    Principal ID of a Disclosed Agent Billing (ibr-137-ae, ibr-176-ae), in its SellerSupplierParty,
    and BTAE-03 the reason of a credit note.

    https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/semantic-model/btae-01/
    https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/semantic-model/btae-14/
    https://docs.peppol.eu/poac/ae/pint-ae/trn-creditnote/semantic-model/btae-03/
    """

    def build(self, ctx):
        invoice = ctx.invoice
        node = ctx.document_node
        if ctx.kind.is_credit_note:
            node['cac:DiscrepancyResponse'] = {'cbc:ResponseCode': {'_text': invoice.l10n_ae_credit_note_reason}}
        if beneficiary_id := invoice.l10n_ae_beneficiary_id:
            node['cac:BuyerCustomerParty'] = {'cac:Party': {'cac:PartyIdentification': {'cbc:ID': {'_text': beneficiary_id}}}}
        if principal_id := invoice.l10n_ae_principal_id:
            node['cac:SellerSupplierParty'] = {'cac:Party': {'cac:PartyIdentification': {'cbc:ID': {'_text': principal_id}}}}


class AeTaxExchangeRate(Section):
    """ BTAE-04 exchange rate, and the AED total with VAT next to the AED TaxTotal.

    The rate is the inverse of invoice_currency_rate (company -> document), rounded to the 6 decimal
    places ibr-002-ae allows (1 / (1 / 3.67) is 3.6699999999999995).
    https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/semantic-model/btae-04/
    https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/rule/ibr-002-ae/
    """

    def build(self, ctx):
        invoice = ctx.invoice
        document_currency = ctx.currency
        tax_currency = ctx.company.currency_id
        if document_currency == tax_currency:
            return
        ctx.document_node['cac:TaxExchangeRate'] = {
            'cbc:SourceCurrencyCode': {'_text': document_currency.name},
            'cbc:TargetCurrencyCode': {'_text': tax_currency.name},
            'cbc:CalculationRate': {'_text': invoice.invoice_currency_rate and round(1 / invoice.invoice_currency_rate, 6)},
            'cbc:Date': {'_text': invoice.invoice_date},
        }
        # The total as booked in AED: the same rate as the journal items, no conversion of its own.
        ctx.document_node['cac:AdditionalDocumentReference'] = [{
            'cbc:ID': {'_text': 'aedtotal-incl-vat'},
            'cbc:DocumentTypeCode': {'_text': 'aedtotal-incl-vat'},
            'cbc:DocumentDescription': {'_text': f'{abs(invoice.amount_total_signed):.2f}'},
        }]


class AeInvoicePeriod(InvoicePeriod):
    """ Invoicing period (IBG-14), with the frequency of billing (BTAE-06, ibr-005-ae).

    - ibr-138-ae: mandatory on a Summary invoice.
    - ibr-co-19: needs a start or end date.

    Like the CII export: when every line has a start and an end date (account_accountant, optional),
    the period goes from the earliest start to the latest end, so it contains every line period.
    Otherwise, it is the delivery date, else the invoice date. The due date is never used: it is a
    payment deadline, not a period end.

    https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/semantic-model/ibg-14/
    """

    def build(self, ctx):
        super().build(ctx)
        invoice = ctx.invoice
        billing_frequency = invoice.invoice_payment_term_id.l10n_ae_billing_frequency
        if not invoice._l10n_ae_has_transaction_type('00010000') and not billing_frequency:
            return

        line_periods = [
            (base_line.get('deferred_start_date'), base_line.get('deferred_end_date'))
            for base_line in ctx.section('lines')._base_lines(ctx)
        ]
        if line_periods and all(start_date and end_date for start_date, end_date in line_periods):
            start_dates, end_dates = zip(*line_periods)
            start_date, end_date = min(start_dates), max(end_dates)
        else:
            start_date = end_date = invoice.delivery_date or invoice.invoice_date
        ctx.document_node['cac:InvoicePeriod'].update({
            'cbc:StartDate': {'_text': start_date},
            'cbc:EndDate': {'_text': end_date},
            'cbc:DescriptionCode': {'_text': billing_frequency or None},
        })


class AeOrderReference(OrderReference):
    """ The order reference only with a Customer Reference.

    cac:OrderReference is optional, but when present its cbc:ID (IBT-013, the buyer's purchase order
    number) is mandatory. Without a Customer Reference, the ID would be the invoice number, which is
    not a purchase order number.
    https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/syntax/cac-OrderReference/
    """

    def build(self, ctx):
        super().build(ctx)
        if not ctx.invoice.ref:
            ctx.document_node['cac:OrderReference'] = None


class AeBillingReference(BillingReference):
    """ ibr-055-ae: a credit note references the invoice it credits, except a Volume Discount one.

    The reconciled invoices, else the reversed invoice. A Volume Discount credit note has no
    reference, even when it reverses an invoice.
    https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/rule/ibr-055-ae/
    """

    def build(self, ctx):
        super().build(ctx)
        if not ctx.kind.is_credit_note:
            return
        credit_note = ctx.invoice
        if credit_note.l10n_ae_credit_note_reason == 'VD':
            ctx.document_node['cac:BillingReference'] = []
            return
        nodes = ctx.document_node['cac:BillingReference']
        reversed_entry = credit_note.reversed_entry_id
        if not nodes and reversed_entry and reversed_entry.name and reversed_entry.name != '/':
            nodes.append(self._invoice_reference_node(reversed_entry.name))


class AePartyMixin:

    def _address_node(self, ctx, partner):
        return address_node(super()._address_node(ctx, partner), partner)

    def _legal_entity_nodes(self, ctx, partner):
        """ Always one legal entity: its registration name (IBT-027/IBT-044) is mandatory. Its CompanyID
        is the AE legal registration identifier with its type (BTAE-15/BTAE-16), not the VAT number
        (the TRN goes in PartyTaxScheme), and only when set.

        https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/syntax/cac-AccountingSupplierParty/cac-Party/cac-PartyLegalEntity/cbc-CompanyID/
        """
        commercial_partner = partner.commercial_partner_id
        company_id_node = {'_text': None}
        if registration_identifier := commercial_partner.l10n_ae_registration_identifier:
            registration_identifier_type = commercial_partner.l10n_ae_registration_identifier_type
            company_id_node = {
                '_text': registration_identifier,
                'schemeAgencyID': registration_identifier_type,
            }
            if registration_identifier_type == 'TL':
                company_id_node['schemeAgencyName'] = commercial_partner.l10n_ae_authority_name
            elif registration_identifier_type == 'PAS':
                company_id_node['schemeAgencyName'] = commercial_partner.l10n_ae_passport_issuing_country_id.code
        return [{
            'cbc:RegistrationName': {'_text': commercial_partner.name},
            'cbc:CompanyID': company_id_node,
        }]


class AeSupplierParty(AePartyMixin, PintSupplierParty):
    """ Seller tax registration identifier (IBT-032): the TIN of a seller without TRN, the vendor on
    a self-billed invoice included (MoF e-invoicing guidelines, 18.1.1).
    """

    @staticmethod
    def _tin(partner):
        seller = partner.commercial_partner_id
        if not seller.vat and seller.routing_scheme == '0235' and seller.routing_endpoint:
            return seller.routing_endpoint
        return None

    def _tax_scheme_nodes(self, ctx, partner):
        if tin := self._tin(partner):
            return [{
                'cbc:CompanyID': {'_text': tin},
                'cac:TaxScheme': {'cbc:ID': {'_text': 'TIN'}},
            }]
        return super()._tax_scheme_nodes(ctx, partner)

    def _national_tax_scheme_nodes(self, ctx, partner):
        if self._tin(partner):
            return []
        return super()._national_tax_scheme_nodes(ctx, partner)


class AeCustomerParty(AePartyMixin, PintCustomerParty):
    """ MoF e-invoicing guidelines, 18.2.2 and 18.2.3. """

    def _endpoint_node(self, ctx, partner):
        """ A document only reported to the FTA (C5) is routed to a predefined endpoint, not the
        buyer's (see account.move._l10n_ae_get_predefined_buyer_endpoint).

        https://docs.peppol.eu/poac/ae/pint-ae/bis/#_predefined_endpoint
        """
        if predefined_endpoint := ctx.invoice._l10n_ae_get_predefined_buyer_endpoint():
            return {'_text': predefined_endpoint, 'schemeID': '0235'}
        return super()._endpoint_node(ctx, partner)

    def _identification_nodes(self, ctx, partner):
        """ Buyer identifier (IBT-046): the TIN of a UAE buyer without TRN (scheme 0235), or the
        identifier of a foreign buyer.

        ibr-cl-10: the scheme is an ISO/IEC 6523 ICD code (0xxx), unlike Peppol's own 99xx and
        letter schemes.
        """
        buyer = partner.commercial_partner_id
        if (
            buyer.routing_endpoint
            and buyer.routing_scheme
            and buyer.routing_scheme.startswith('0')
            and (buyer.country_code != 'AE' or not buyer.vat)
        ):
            return [{'cbc:ID': {'_text': buyer.routing_endpoint, 'schemeID': buyer.routing_scheme}}]
        return super()._identification_nodes(ctx, partner)

    def _tax_scheme_nodes(self, ctx, partner):
        """ Buyer VAT identifier (IBT-048): only the buyer's VAT, never its identifier. """
        if not partner.commercial_partner_id.vat:
            return []
        return super()._tax_scheme_nodes(ctx, partner)


class AeDelivery(PintDelivery):
    """ BTAE-22 Incoterms, only when set: ibr-196-ae rejects a DeliveryTerms without an ID.

    https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/semantic-model/btae-22/
    """

    def build(self, ctx):
        super().build(ctx)
        node = ctx.document_node['cac:Delivery']
        if node and (incoterm_code := ctx.invoice.invoice_incoterm_id.code):
            node['cac:DeliveryTerms'] = {'cbc:ID': {'_text': incoterm_code}}

    def _address_node(self, ctx, partner):
        return address_node(super()._address_node(ctx, partner), partner)


class AePaymentMeans(PaymentMeans):
    """ Codes 30 (credit transfer), 10 (cash) and 1 (not defined), cards (48, 54, 55) unsupported.

    ibr-191-ae: no PaymentMeans on credit notes and Deemed Supply, mandatory otherwise.
    https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/syntax/cac-PaymentMeans/
    """

    def build(self, ctx):
        invoice = ctx.invoice
        if ctx.kind.is_credit_note or invoice._l10n_ae_has_transaction_type('01000000'):
            ctx.document_node['cac:PaymentMeans'] = []
            return
        code, name = invoice.l10n_ae_get_payment_means_details()
        node = {
            'cbc:PaymentMeansCode': {'_text': code, 'name': name},
            'cbc:PaymentID': {'_text': invoice.payment_reference or invoice.name},
        }
        if code == 30 and invoice.partner_bank_id:
            node['cac:PayeeFinancialAccount'] = self._payee_financial_account_node(ctx, invoice.partner_bank_id)
        ctx.document_node['cac:PaymentMeans'] = [node]


class AeLines(PintLines):

    def _line_node(self, ctx, base_line, index):
        line_node = super()._line_node(ctx, base_line, index)
        # Invoice line identifier (IBT-126): the journal item's. A line of a collapsed section carries
        # its first journal item.
        record = base_line_record(base_line)
        if record and record._name == 'account.move.line':
            line_node['cbc:ID'] = {'_text': record.id}
        line_node['cac:ItemPriceExtension'] = self._item_price_extension_node(ctx, base_line, line_node)
        return line_node

    def _item_price_extension_node(self, ctx, base_line, line_node):
        """ BTAE-10, the line amount with VAT, and BTAE-08, its VAT, always in AED like the AED
        TaxTotal (IBT-111).

        ibr-163-ae: no BTAE-08 on an exempt line. The category is read off ClassifiedTaxCategory,
        which the rule checks: untaxed lines and uncategorized 0% taxes are 'E' too.
        https://docs.peppol.eu/poac/ae/pint-ae/bis/#_vat_line_amount_btae_08_and_amount_payable_btae_10
        """
        currency = ctx.company.currency_id
        tax_details = base_line['tax_details']
        tax_amount = sum(tax_data['tax_amount'] for tax_data in tax_details['taxes_data'])
        node = {
            'cbc:Amount': {
                '_text': FloatFmt(tax_details['total_excluded'] + tax_amount, min_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
        }
        if 'E' not in {category['cbc:ID']['_text'] for category in line_node['cac:Item']['cac:ClassifiedTaxCategory']}:
            node['cac:TaxTotal'] = {
                'cbc:TaxAmount': {
                    '_text': FloatFmt(tax_amount, min_dp=currency.decimal_places),
                    'currencyID': currency.name,
                },
            }
        return node

    def _price_node(self, ctx, base_line):
        """ ibr-126-ae: Item price base quantity (IBT-149) and gross price (IBT-148) are mandatory.

        Without a line discount, the gross price is the net price with a zero allowance.
        https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/rule/ibr-126-ae/
        """
        node = super()._price_node(ctx, base_line)
        currency = base_line['currency_id']
        node['cbc:BaseQuantity'] = {'_text': 1, 'unitCode': base_line['product_uom_id']._get_unece_code()}
        node['cac:AllowanceCharge'] = {
            'cbc:ChargeIndicator': {'_text': 'false'},
            'cbc:Amount': {'_text': FloatFmt(0, min_dp=currency.decimal_places), 'currencyID': currency.name},
            'cbc:BaseAmount': {'_text': node['cbc:PriceAmount']['_text'], 'currencyID': currency.name},
        }
        return node

    def _item_node(self, ctx, base_line):
        node = super()._item_node(ctx, base_line)
        line = base_line_record(base_line)
        if (
            line and line._name == 'account.move.line'
            and line.l10n_ae_item_type in ('S', 'B') and line.l10n_ae_service_accounting_code
        ):
            node['cac:AdditionalItemIdentification'] = {
                'cbc:ID': {'_text': line.l10n_ae_service_accounting_code, 'schemeID': 'SAC'},
            }
        return node

    def _item_name_description_nodes(self, ctx, base_line):
        """ ibr-125-ae: Item description (IBT-154) is mandatory, fall back to the item name.

        https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/rule/ibr-125-ae/
        """
        nodes = super()._item_name_description_nodes(ctx, base_line)
        if not nodes['cbc:Description']:
            nodes['cbc:Description'] = nodes['cbc:Name']
        return nodes

    def _item_commodity_classification_nodes(self, ctx, base_line):
        """ The item type (BTAE-13), goods type (BTAE-09) and HS code (IBT-158). """
        nodes = super()._item_commodity_classification_nodes(ctx, base_line)
        line = base_line_record(base_line)
        if not line or line._name != 'account.move.line' or not line.l10n_ae_item_type:
            return nodes
        commodity_classification = {'cbc:CommodityCode': {'_text': line.l10n_ae_item_type}}
        if goods_type := line.l10n_ae_goods_service_type:
            commodity_classification['cbc:NatureCode'] = {'_text': goods_type}
        nodes.append(commodity_classification)
        if line.l10n_ae_item_type in ('G', 'B') and line.l10n_ae_hs_code:
            nodes.append({'cbc:ItemClassificationCode': {'_text': line.l10n_ae_hs_code, 'listID': 'HS'}})
        return nodes

    def _classified_tax_category_node(self, ctx, tax_category):
        """ The exemption reason, and no VAT rate on category 'E' (aligned-ibrp-e-05).

        The rate is dropped per node rather than in the tax category, which the document level
        allowances/charges share and need the rate in (aligned-ibrp-e-06/07).
        https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/rule/aligned-ibrp-e-05/
        """
        node = super()._classified_tax_category_node(ctx, tax_category)
        if exemption_reason_code := tax_category.get('tax_exemption_reason_code'):
            node['cbc:TaxExemptionReasonCode']['_text'] = exemption_reason_code
            node['cbc:TaxExemptionReason']['_text'] = tax_category.get('tax_exemption_reason')
        if tax_category.get('tax_category_code') == 'E':
            node['cbc:Percent']['_text'] = None
        return node


class AeTaxTotal(PintTaxTotal):
    """ ibr-121-ae: no VAT rate on category 'E' in the breakdown.

    https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/rule/aligned-ibrp-e-05/
    """

    def _tax_category_node(self, ctx, tax_category):
        node = super()._tax_category_node(ctx, tax_category)
        if tax_category.get('tax_category_code') == 'E':
            node['cbc:Percent']['_text'] = None
        return node


class AeLegalMonetaryTotal(LegalMonetaryTotal):
    """ The full amount due (IBT-115): the payments already reconciled are not deducted as a paid
    amount (IBT-113).
    """

    def build(self, ctx):
        super().build(ctx)
        node = ctx.document_node['cac:LegalMonetaryTotal']
        payable_rounding_amount = (node['cbc:PayableRoundingAmount'] or {}).get('_text') or 0.0
        node['cbc:PrepaidAmount'] = None
        node['cbc:PayableAmount']['_text'] = FloatFmt(
            node['cbc:TaxInclusiveAmount']['_text'] + payable_rounding_amount,
            min_dp=ctx.currency.decimal_places,
        )


class AeRules(RulePack):
    """ https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/rule/ """
    name = 'PINT AE'

    def check(self, ctx):
        _ = ctx.env._
        document_node = ctx.document_node
        is_invoice = not ctx.kind.is_credit_note
        transaction_type_code = document_node['cbc:ProfileExecutionID']['_text'] or ''
        constraints = {}

        # 1. Transaction Type (BTAE-02)
        # [IBR-007-AE] When the Invoice transaction type code (BTAE-02) is 1XXXXXXX (Free trade zone),
        # the Beneficiary ID (BTAE-01) MUST be provided.
        if transaction_type_code[:1] == '1' and not (document_node.get('cac:BuyerCustomerParty') or {}).get('cac:Party'):
            constraints['ibr_007_ae_beneficiary_id_required'] = _("Beneficiary ID is missing for a Free Trade Zone supply [IBR-007-AE].")

        # [IBR-137-AE] When the Invoice transaction type code (BTAE-02) is XXXXX1XX (Disclosed agent
        # billing), the Principal ID (BTAE-14) MUST be provided.
        if transaction_type_code[5:6] == '1' and not (document_node.get('cac:SellerSupplierParty') or {}).get('cac:Party'):
            constraints['ibr_137_ae_principal_id_required'] = _("Principal ID is missing for a Disclosed Agent Billing supply [IBR-137-AE].")

        # [IBR-160-AE] When the Frequency of billing (BTAE-06) is 'Others', the Invoice note (IBT-022)
        # MUST be provided.
        invoice_period = document_node.get('cac:InvoicePeriod') or {}
        if (
            (invoice_period.get('cbc:DescriptionCode') or {}).get('_text') == 'OTH'
            and not (document_node.get('cbc:Note') or {}).get('_text')
        ):
            constraints['ibr_160_ae_billing_frequency_note_required'] = _(
                "When using billing frequency \"Others\", it must be explained in the Terms & Conditions [IBR-160-AE].",
            )

        # 2. Credit Note (BTAE-03, IBG-03)
        if not is_invoice:
            reason_code = document_node['cac:DiscrepancyResponse']['cbc:ResponseCode']['_text']

            # [IBR-158-AE] A Credit note (381) MUST have a Credit note reason code (BTAE-03).
            if document_node['cbc:CreditNoteTypeCode']['_text'] == 381 and not reason_code:
                constraints['ibr_158_ae_credit_note_reason_required'] = _("Credit Note Reason is missing [IBR-158-AE].")

            # [IBR-055-AE] A Credit note MUST have a Preceding invoice reference (IBG-03), except when
            # the Credit note reason code (BTAE-03) is 'VD'.
            if reason_code and reason_code != 'VD' and not document_node['cac:BillingReference']:
                constraints['ibr_055_ae_preceding_invoice_required'] = _(
                    "The credited invoice is missing: set it in \"Reversal Of\", or use the Volume Discount reason [IBR-055-AE].",
                )

        # 3. Legal Registration Identifier (BTAE-15, BTAE-16)
        for party_key, passport_rule, authority_rule in (
            ('cac:AccountingSupplierParty', 'IBR-012-AE', 'IBR-172-AE'),
            ('cac:AccountingCustomerParty', 'IBR-010-AE', 'IBR-101-AE'),
        ):
            party = document_node[party_key]['cac:Party']
            party_name = party['cac:PartyName']['cbc:Name']['_text']
            for legal_entity in party.get('cac:PartyLegalEntity') or []:
                company_id_node = legal_entity['cbc:CompanyID']
                if company_id_node.get('schemeAgencyName'):
                    continue
                # [IBR-010-AE/IBR-012-AE] The Passport issuing country code (BTAE-18/19) MUST be provided
                # when the legal registration identifier type is 'Passport'.
                if company_id_node.get('schemeAgencyID') == 'PAS':
                    constraints[f'{passport_rule.lower().replace("-", "_")}_passport_country_required'] = _(
                        "%(partner)s: Passport Issuing Country is missing [%(rule)s].", partner=party_name, rule=passport_rule,
                    )
                # [IBR-101-AE/IBR-172-AE] The Authority name (BTAE-11/12) MUST be provided when the legal
                # registration identifier type is 'Commercial/Trade license'.
                elif company_id_node.get('schemeAgencyID') == 'TL':
                    constraints[f'{authority_rule.lower().replace("-", "_")}_authority_name_required'] = _(
                        "%(partner)s: Authority Name is missing [%(rule)s].", partner=party_name, rule=authority_rule,
                    )

        # 4. Invoice Lines (IBG-25)
        line_key = 'cac:InvoiceLine' if is_invoice else 'cac:CreditNoteLine'
        for line_idx, line in enumerate(document_node[line_key], start=1):
            line_item = line['cac:Item']
            classifications = line_item.get('cac:CommodityClassification') or []
            item_type = next(
                (node['cbc:CommodityCode']['_text'] for node in classifications if node.get('cbc:CommodityCode')),
                None,
            )
            has_hs_code = any(node.get('cbc:ItemClassificationCode') for node in classifications)
            has_sac = bool(((line_item.get('cac:AdditionalItemIdentification') or {}).get('cbc:ID') or {}).get('_text'))

            # [IBR-184-AE/IBR-186-AE] Goods (G) or Both (B) MUST have an Item classification identifier (IBT-158).
            if item_type in ('G', 'B') and not has_hs_code:
                constraints[f'ibr_184_ae_line_hs_code_required_{line_idx}'] = _("Line %s: HS Code is missing for goods [IBR-184-AE].", line_idx)

            # [IBR-185-AE/IBR-186-AE] Services (S) or Both (B) MUST have a Service accounting code (BTAE-17).
            if item_type in ('S', 'B') and not has_sac:
                constraints[f'ibr_185_ae_line_service_accounting_code_required_{line_idx}'] = _(
                    "Line %s: Service Accounting Code is missing for services [IBR-185-AE].", line_idx,
                )
        return constraints


# -------------------------------------------------------------------------
# IMPORT
# -------------------------------------------------------------------------

class AeIncotermReader(reading.Incoterm):

    def _codes(self, ictx):
        """ Read BTAE-22 under cac:Delivery, base only reads cac:TransportExecutionTerms.

        https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/semantic-model/btae-22/
        """
        codes = super()._codes(ictx)
        codes.update(node.text for node in ictx.tree.findall('./{*}Delivery/{*}DeliveryTerms/{*}ID') if node.text)
        return codes


class AeDocumentReader(reading.Reader):

    def read(self, ictx):
        """ Decode the AE specific business terms the export writes.

        Only 'commercial' can be read back from the type code, 'simplified' and 'tax' are both 380/381.
        https://docs.peppol.eu/poac/ae/pint-ae/bis/#_invoice_transaction_type_code
        """
        tree = ictx.tree
        to_write = ictx.to_write

        # BTAE-07 UUID
        if document_uuid := tree.findtext('./{*}UUID'):
            to_write['l10n_ae_uuid'] = document_uuid

        # BTAE-02 transaction type flags (ibr-154-ae)
        transaction_type_code = tree.findtext('./{*}ProfileExecutionID')
        if transaction_type_code and transaction_type_code != '00000000':
            if re.fullmatch(r'[01]{8}', transaction_type_code):
                to_write['l10n_ae_transaction_type_ids'] = [
                    Command.set(ictx.env['l10n_ae.transaction.type']._get_from_flags_code(transaction_type_code).ids),
                ]
            else:
                ictx.logs.append(ictx.env._(
                    "The %(term)s code %(code)s is not supported and was ignored.",
                    term=ictx.env._("invoice transaction type"), code=transaction_type_code,
                ))

        type_code = tree.findtext('./{*}InvoiceTypeCode') or tree.findtext('./{*}CreditNoteTypeCode')
        if type_code in ('480', '81'):
            to_write['l10n_ae_invoice_type'] = 'commercial'

        # BTAE-03 Credit note reason code, ignored when unknown: writing it would abort the import.
        if reason := tree.findtext('./{*}DiscrepancyResponse/{*}ResponseCode'):
            if reason in ictx.env['account.move']._fields['l10n_ae_credit_note_reason'].get_values(ictx.env):
                to_write['l10n_ae_credit_note_reason'] = reason
            else:
                ictx.logs.append(ictx.env._(
                    "The %(term)s code %(code)s is not supported and was ignored.",
                    term=ictx.env._("credit note reason"), code=reason,
                ))

        # BTAE-01 Beneficiary ID
        if beneficiary_id := tree.findtext('./{*}BuyerCustomerParty/{*}Party/{*}PartyIdentification/{*}ID'):
            to_write['l10n_ae_beneficiary_id'] = beneficiary_id

        # BTAE-14 Principal ID
        if principal_id := tree.findtext('./{*}SellerSupplierParty/{*}Party/{*}PartyIdentification/{*}ID'):
            to_write['l10n_ae_principal_id'] = principal_id


PINT_AE = PINT_UBL.derive(
    code='pint_ae',
    customization_ids={
        'billing': 'urn:peppol:pint:billing-1@ae-1',
        'selfbilling': 'urn:peppol:pint:selfbilling-1@ae-1',
    },
    sections={
        'header': AeHeader(),
        'invoice_period': AeInvoicePeriod(),
        'order_reference': AeOrderReference(),
        'billing_reference': AeBillingReference(),
        'supplier_party': AeSupplierParty(),
        'customer_party': AeCustomerParty(),
        'delivery': AeDelivery(),
        'payment_means': AePaymentMeans(),
        'lines': AeLines(),
        'tax_total': AeTaxTotal(),
        'monetary_total': AeLegalMonetaryTotal(),
        'document_parties': AeDocumentParties(),
        'tax_exchange_rate': AeTaxExchangeRate(),
    },
    rule_packs=(IBR_RULES, AeRules()),
    preparation=AePreparation(),
    readers={
        'incoterm': AeIncotermReader(),
        'ae_document': AeDocumentReader(),
    },
)
