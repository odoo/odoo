"""CIUS HR, the Croatian CIUS of EN 16931 and its HR extension (fiscalization 2.0, eRačun)."""
from odoo import fields
from odoo.tools import html2plaintext

from odoo.addons.account_edi_ubl_cii.tools import CreditNote, Invoice
from odoo.addons.account_edi_ubl_cii.ubl_format import reading
from odoo.addons.account_edi_ubl_cii.ubl_format.core import RulePack, Section
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import REQUIRED_FIELDS
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    EN16931_UBL,
    BillingReference,
    CustomerParty,
    En16931Preparation,
    Header,
    Lines,
    ProfileId,
    SupplierParty,
    TaxCategories,
    TaxTotal,
)

CIUS_HR_ID = 'urn:cen.eu:en16931:2017#compliant#urn:mfin.gov.hr:cius-2025:1.0#conformant#urn:mfin.gov.hr:ext-2025:1.0'

HR_EXTENSIONS = {
    'ext:UBLExtension': {
        'ext:ExtensionContent': {
            'hrextac:HRFISK20Data': {
                'hrextac:HRObracunPDVPoNaplati': {},
                'hrextac:HRTaxTotal': {
                    'cbc:TaxAmount': {},
                    'hrextac:HRTaxSubtotal': {
                        'cbc:TaxableAmount': {},
                        'cbc:TaxAmount': {},
                        'hrextac:HRTaxCategory': {
                            'cbc:ID': {},
                            'cbc:Name': {},
                            'cbc:Percent': {},
                            'cbc:TaxExemptionReasonCode': {},
                            'cbc:TaxExemptionReason': {},
                            'hrextac:HRTaxScheme': {
                                'cbc:ID': {},
                            },
                        },
                    },
                },
                'hrextac:HRLegalMonetaryTotal': {
                    'cbc:TaxExclusiveAmount': {},
                    'hrextac:OutOfScopeOfVATAmount': {},
                },
            },
        },
    },
}


def hr_template(template):
    """ A copy of `template` with the HR extension as UBLExtensions. """
    return {**template, 'ext:UBLExtensions': HR_EXTENSIONS}


def hr_party_identifier(commercial_partner):
    """ The OIB of the partner: its personal OIB, else its VAT without the HR prefix. """
    return commercial_partner.l10n_hr_personal_oib or commercial_partner.vat.strip('HR')


class HrPreparation(En16931Preparation):
    """ The KPD category of each line, read by the item classification (BT-158, list 'CG'). """

    def prepare(self, builder, invoice):
        vals = super().prepare(builder, invoice)
        for base_line in vals['base_lines']:
            if base_line.get('record') and 'l10n_hr_kpd_category_id' in base_line['record']._fields:
                base_line['cg_item_classification_code'] = base_line['record'].l10n_hr_kpd_category_id
        return vals


class HrHeader(Header):
    """ The fiscalization number as invoice number, the issue time (HR-BT-2), the copy indicator
    (HR-BT-1), and the type codes of the business processes (HR-TB-4).
    """

    def _document_id(self, ctx):
        return ctx.invoice.l10n_hr_fiscalization_number

    def build(self, ctx):
        super().build(ctx)
        invoice = ctx.invoice
        node = ctx.document_node

        # HR-BT-1: not supported, 'false' like the TR localization using a similar format.
        node['cbc:CopyIndicator'] = {'_text': 'false'}

        issue_date, issue_time = fields.Datetime.to_string(invoice.l10n_hr_invoice_sending_time).split()
        node['cbc:IssueDate'] = {'_text': issue_date}
        node['cbc:IssueTime'] = {'_text': issue_time}

        process_type = invoice.l10n_hr_process_type
        if ctx.kind.is_credit_note:
            if process_type in ('P4', 'P6') and invoice.move_type == 'out_refund':
                node['cbc:CreditNoteTypeCode'] = {'_text': '386'}
            elif process_type == 'P9':
                node['cbc:CreditNoteTypeCode'] = {'_text': '381'}
            elif process_type == 'P10':
                node['cbc:CreditNoteTypeCode'] = {'_text': '384'}
        elif process_type in ('P4', 'P6') and invoice.move_type == 'out_invoice':
            node['cbc:InvoiceTypeCode'] = {'_text': '386'}


class HrProfileId(ProfileId):
    """ [HR-BR-34] The process label: P1 to P12, or P99:<customer defined process> (HR-TB-4). """

    def build(self, ctx):
        invoice = ctx.invoice
        if invoice.l10n_hr_process_type == 'P99':
            profile_id = f"P99:{invoice.l10n_hr_customer_defined_process_name}"
        else:
            profile_id = invoice.l10n_hr_process_type
        ctx.document_node['cbc:ProfileID'] = {'_text': profile_id}


class HrBillingReference(BillingReference):
    """ [HR-BT-3]/[HR-BR-6] The preceding invoice of a credit note, with its issue date (BT-26). """

    def build(self, ctx):
        super().build(ctx)
        invoice = ctx.invoice
        if 'refund' in invoice.move_type and invoice.reversed_entry_id:
            ctx.document_node['cac:BillingReference'] = [{
                'cac:InvoiceDocumentReference': {
                    'cbc:ID': {'_text': invoice.ref},
                    'cbc:IssueDate': {'_text': invoice.reversed_entry_id.invoice_date},
                },
            }]


class HrPartyMixin:
    """ A party is identified by its OIB (scheme 9934), with its business unit (HR99). """

    def _endpoint_node(self, ctx, partner):
        node = super()._endpoint_node(ctx, partner)
        node['_text'] = hr_party_identifier(partner.commercial_partner_id)
        node['schemeID'] = '9934'
        return node

    def _identification_nodes(self, ctx, partner):
        commercial_partner = partner.commercial_partner_id
        business_unit = f'::HR99:{code}' if (code := commercial_partner.l10n_hr_business_unit_code) else ''
        return [{
            'cbc:ID': {'_text': f'9934:{hr_party_identifier(commercial_partner)}{business_unit}', 'schemeID': None},
        }]


class HrSupplierParty(HrPartyMixin, SupplierParty):
    """ [HR-BR-37]/[HR-BR-9] The operator code (HR-BT-4) and OIB (HR-BT-5), per the Fiscalization Act. """

    def build(self, ctx):
        super().build(ctx)
        invoice = ctx.invoice
        ctx.document_node['cac:AccountingSupplierParty']['cac:SellerContact'] = {
            'cbc:ID': {'_text': invoice.l10n_hr_operator_oib},
            'cbc:Name': {'_text': invoice.l10n_hr_operator_name},
        }


class HrCustomerParty(HrPartyMixin, CustomerParty):
    pass


class HrTaxCategories(TaxCategories):
    """ The HR VAT categories (HR-TB-2) of the taxes, and the cash accounting note (HR-BT-15).

    A line without tax has no tax category.
    """

    def key(self, ctx, base_line, tax_data, currency):
        key = super().key(ctx, base_line, tax_data, currency)
        if not key or not tax_data:
            return None

        tax = tax_data['tax']
        hr_category = tax.l10n_hr_tax_category_id
        # [HR-BR-11] A tax not subject to VAT or exempt from it has the code of its HR VAT category.
        if hr_category and tax.amount_type == 'percent' and not tax.amount:
            key['tax_category_code'] = hr_category.code_untdid
            # The exemption reason code of account_edi_ubl_cii_tax_extension, else the HR category's.
            if not ('ubl_cii_tax_exemption_reason_code' in tax._fields and tax.ubl_cii_tax_exemption_reason_code):
                key['tax_exemption_reason'] = hr_category.description

        if tax.tax_exigibility == 'on_payment':
            invoice_legal_notes = html2plaintext(tax.invoice_legal_notes or '') or "Obračun po naplaćenoj naknadi"
        else:
            invoice_legal_notes = None
        key['hr_category_name'] = hr_category.name
        key['invoice_legal_notes_str'] = invoice_legal_notes
        return key


class HrLines(Lines):

    def _classified_tax_category_node(self, ctx, tax_category):
        node = super()._classified_tax_category_node(ctx, tax_category)
        node['cbc:Name']['_text'] = tax_category['hr_category_name']
        node['cbc:TaxExemptionReasonCode']['_text'] = tax_category.get('tax_exemption_reason_code')
        node['cbc:TaxExemptionReason']['_text'] = tax_category.get('tax_exemption_reason')
        return node


class HrTaxTotal(TaxTotal):
    """ The HR category name and cash accounting note of each category, which HrExtension moves to
    the HR extension.
    """

    def _tax_category_node(self, ctx, tax_category):
        node = super()._tax_category_node(ctx, tax_category)
        node['cbc:Name']['_text'] = tax_category['hr_category_name']
        node['hrextac:HRObracunPDVPoNaplati'] = {'_text': tax_category['invoice_legal_notes_str']}
        return node


class HrExtension(Section):
    """ The HRFISK20Data extension: the VAT breakdown and the amount excluding VAT, as in the
    TaxTotal and LegalMonetaryTotal, with the HR category names and the cash accounting note.

    Built from the rendered TaxTotal, then removes from its categories what only the extension has.
    """

    def build(self, ctx):
        document_node = ctx.document_node
        cash_basis = False
        hr_tax_totals = []
        for total in document_node['cac:TaxTotal']:
            hr_tax_subtotals = []
            for subtotal in total['cac:TaxSubtotal']:
                hr_tax_categories = []
                for category in subtotal['cac:TaxCategory']:
                    # The cash accounting note is document-wide.
                    cash_basis = cash_basis or category.pop('hrextac:HRObracunPDVPoNaplati')
                    hr_tax_name = category.pop('cbc:Name')
                    hr_tax_categories.append({
                        'cbc:ID': category['cbc:ID'],
                        'cbc:Name': hr_tax_name,
                        'cbc:Percent': category['cbc:Percent'],
                        'cbc:TaxExemptionReasonCode': category['cbc:TaxExemptionReasonCode'],
                        'cbc:TaxExemptionReason': category['cbc:TaxExemptionReason'],
                        'hrextac:HRTaxScheme': category['cac:TaxScheme'] if hr_tax_name['_text'] != "HR:POVNAK" else {'_text': "OTH"},
                    })
                hr_tax_subtotals.append({
                    'cbc:TaxableAmount': subtotal['cbc:TaxableAmount'],
                    'cbc:TaxAmount': subtotal['cbc:TaxAmount'],
                    'hrextac:HRTaxCategory': hr_tax_categories,
                })
            hr_tax_totals.append({
                'cbc:TaxAmount': total['cbc:TaxAmount'],
                'hrextac:HRTaxSubtotal': hr_tax_subtotals,
            })
        tax_exclusive_amount = document_node['cac:LegalMonetaryTotal']['cbc:TaxExclusiveAmount']
        document_node['ext:UBLExtensions'] = {
            'ext:UBLExtension': {
                'ext:ExtensionContent': {
                    'hrextac:HRFISK20Data': {
                        'hrextac:HRObracunPDVPoNaplati': cash_basis,
                        'hrextac:HRTaxTotal': hr_tax_totals,
                        'hrextac:HRLegalMonetaryTotal': {
                            'cbc:TaxExclusiveAmount': tax_exclusive_amount,
                            # Not supported yet.
                            'hrextac:OutOfScopeOfVATAmount': {'currencyID': tax_exclusive_amount.get('currencyID'), '_text': '0.00'},
                        },
                    },
                },
            },
        }


class HrRules(RulePack):
    """ The eRačun rules (HR-BR-*). """
    name = 'HR-BR'

    def check(self, ctx):
        _ = ctx.env._
        invoice = ctx.invoice
        document_node = ctx.document_node
        supplier_node = document_node['cac:AccountingSupplierParty']
        customer_party_node = document_node['cac:AccountingCustomerParty']['cac:Party']
        constraints = {}
        for node in document_node['cac:PaymentMeans']:
            payee_account = node.get('cac:PayeeFinancialAccount')
            if payee_account and any(char.isspace() for char in payee_account['cbc:ID']['_text']):
                constraints['ubl_hr_br_1'] = _("HR-BR-1: The account number must not contain whitespace characters.")
        if invoice.amount_residual > 0 and not invoice.invoice_date_due:
            constraints['ubl_hr_br_4'] = _("HR-BT-4: In the case of a positive amount due for payment (BT-115), the payment due date (BT-9) must be specified.")
        constraints.update({
            'ubl_hr_br_7_seller_email_required': (
                _("The Seller's e-mail must be provided.")
            ) if not supplier_node['cac:Party']['cac:Contact']['cbc:ElectronicMail'].get('_text') else None,
            'ubl_hr_br_10_buyer_email_required': (
                _("The Buyer's e-mail must be provided.")
            ) if not customer_party_node['cac:Contact']['cbc:ElectronicMail'].get('_text') else None,
            'ubl_hr_br_s_buyer_vat_required': (
                _("The invoice must contain the Customer's VAT identification number (BT-48).")
            ) if any(not item['cbc:CompanyID'].get('_text') for item in customer_party_node['cac:PartyTaxScheme']) else None,
            'ubl_hr_br_37_operator_label_required': (
                _("The invoice must contain the Operator Label (HR-BT-4).")
            ) if not supplier_node['cac:SellerContact']['cbc:Name'].get('_text') else None,
            'ubl_hr_br_9_operator_oib_required': (
                _("The invoice must contain the Operator OIB (HR-BT-5).")
            ) if not supplier_node['cac:SellerContact']['cbc:ID'].get('_text') else None,
        })
        return constraints


# -------------------------------------------------------------------------
# IMPORT
# -------------------------------------------------------------------------

class HrTaxCategoryValues(reading.TaxCategoryValues):
    """ A tax on payment when the category has the HR extension HRObracunPDVPoNaplati. """

    def tax_values(self, ictx, values, tax_category_tree):
        tax_values = super().tax_values(ictx, values, tax_category_tree)
        if tax_values:
            tax_values['tax_exigibility'] = 'on_payment' if tax_category_tree.find('.//{*}HRObracunPDVPoNaplati') is not None else 'on_invoice'
        return tax_values


class HrDocumentReader(reading.Reader):
    """ The business process (ProfileID, P99 for a process defined by the customer) and the fiscalization
    number (the document number) of the invoice.
    """

    def read(self, ictx):
        profile_id = ictx.tree.findtext('./{*}ProfileID')
        to_write = ictx.to_write
        if profile_id:
            if (l10n_hr_process_type := profile_id[:3]) == 'P99':
                to_write['l10n_hr_process_type'] = l10n_hr_process_type
                to_write['l10n_hr_customer_defined_process_name'] = profile_id[4:]
            else:
                to_write['l10n_hr_process_type'] = profile_id
                to_write['l10n_hr_customer_defined_process_name'] = None

    def post_process(self, ictx):
        ictx.invoice.l10n_hr_edi_addendum_id.write({'fiscalization_number': ictx.tree.findtext('./{*}ID')})


# Only the required fields and the HR rules are checked, not the EN 16931 and Peppol ones.
CIUS_HR = EN16931_UBL.derive(
    code='ubl_hr',
    customization_ids={'billing': CIUS_HR_ID, 'selfbilling': CIUS_HR_ID},
    sections={
        'profile_id': HrProfileId(),
        'header': HrHeader(),
        'billing_reference': HrBillingReference(),
        'supplier_party': HrSupplierParty(),
        'customer_party': HrCustomerParty(),
        'lines': HrLines(),
        'tax_category': HrTaxCategories(),
        'tax_total': HrTaxTotal(),
        'hr_extension': HrExtension(),
    },
    rule_packs=(REQUIRED_FIELDS, HrRules()),
    preparation=HrPreparation(),
    templates={'invoice': hr_template(Invoice), 'credit_note': hr_template(CreditNote)},
    namespaces={'hrextac': "urn:mfin.gov.hr:schema:xsd:HRExtensionAggregateComponents-1"},
    readers={
        'tax_category': HrTaxCategoryValues(),
        'hr_document': HrDocumentReader(),
    },
)
