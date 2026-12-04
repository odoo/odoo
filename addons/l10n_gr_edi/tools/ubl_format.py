"""CIUS GR, the Greek CIUS of EN 16931 for B2G invoices, on Peppol BIS Billing 3.0."""
from stdnum.gr import vat

from odoo.addons.account_edi_ubl_cii.ubl_format.core import RulePack, Section
from odoo.addons.account_edi_ubl_cii.ubl_format.peppol_bis3 import BIS3
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import PEPPOL_RULES
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    EN16931_UBL,
    BillingReference,
    BuyerReference,
    CustomerParty,
    Header,
    Lines,
    SupplierParty,
)


def format_greek_invoice_number(invoice):
    """ [GR-R-001] The invoice number: "VAT|Issue date|Installation sn.|Invoice type|Series|Serial number". """
    company_vat = vat.compact(invoice.company_id.vat or '')  # GR-R-001-2: the VAT, without the EL prefix
    issue_date = invoice.invoice_date.strftime('%d/%m/%Y')  # GR-R-001-3
    installation_sn = str(invoice.company_id.l10n_gr_edi_branch_number)  # GR-R-001-4: the branch number
    invoice_type = invoice.l10n_gr_edi_inv_type  # GR-R-001-5: a valid Greek document type
    invoice_name = invoice.name.split('/')
    series, serial_number = invoice_name[0], invoice_name[-1]  # GR-R-001-6, GR-R-001-7
    return f"{company_vat}|{issue_date}|{installation_sn}|{invoice_type}|{series}|{serial_number}"


class GrHeader(Header):

    def _document_id(self, ctx):
        return format_greek_invoice_number(ctx.invoice)


class GrBuyerReference(BuyerReference):
    """ [BT-10] The name of the contracting authority. """

    def build(self, ctx):
        super().build(ctx)
        if name := ctx.invoice.partner_id.commercial_partner_id.l10n_gr_edi_contracting_authority_name:
            ctx.document_node['cbc:BuyerReference'] = {'_text': name}


class GrBillingReference(BillingReference):
    """ [BT-25] A credit note references the invoice it reverses, by its Greek invoice number. """

    def build(self, ctx):
        super().build(ctx)
        if not ctx.kind.is_credit_note:
            return
        reversed_entry = ctx.invoice.reversed_entry_id
        ctx.document_node['cac:BillingReference'] = {
            'cac:InvoiceDocumentReference': {
                'cbc:ID': {'_text': format_greek_invoice_number(reversed_entry) if reversed_entry else ''},
            },
        }


class GrDocumentReferences(Section):
    """ The M.AR.K number of the invoice, and for an invoice the project (BT-11) and contract (BT-12)
    references.
    """

    def build(self, ctx):
        invoice = ctx.invoice
        ctx.document_node['cac:AdditionalDocumentReference'] = [{
            'cbc:ID': {'_text': str(invoice.l10n_gr_edi_mark)},
            'cbc:DocumentDescription': {'_text': '##M.AR.K##'},
        }]
        if not ctx.kind.is_credit_note:
            ctx.document_node['cac:ProjectReference'] = {
                'cbc:ID': {'_text': f"{invoice.l10n_gr_edi_budget_type}|{invoice.l10n_gr_edi_project_reference}"},
            }
            ctx.document_node['cac:ContractDocumentReference'] = {
                'cbc:ID': {'_text': invoice.l10n_gr_edi_contract_reference},
            }


class GrPartyMixin:
    """ The electronic address of a Greek VAT (scheme 9933) has no EL prefix. """

    def _endpoint_node(self, ctx, partner):
        node = super()._endpoint_node(ctx, partner)
        if node.get('schemeID') == '9933':
            node['_text'] = vat.compact(node.get('_text') or '')
        return node


class GrSupplierParty(GrPartyMixin, SupplierParty):
    pass


class GrCustomerParty(GrPartyMixin, CustomerParty):
    """ [BT-46] The buyer identifier is the code of the contracting authority. """

    def _identification_nodes(self, ctx, partner):
        nodes = super()._identification_nodes(ctx, partner)
        if code := ctx.customer.commercial_partner_id.l10n_gr_edi_contracting_authority_code:
            nodes.append({'cbc:ID': {'_text': code}})
        return nodes


class GrLines(Lines):
    """ [BT-158] The CPV (Common Procurement Vocabulary) code of the line. """

    def _item_commodity_classification_nodes(self, ctx, base_line):
        nodes = super()._item_commodity_classification_nodes(ctx, base_line)
        line = base_line['record']
        if line and line.l10n_gr_edi_cpv_code:
            nodes.append({'cbc:ItemClassificationCode': {'_text': line.l10n_gr_edi_cpv_code, 'listID': 'STI'}})
        return nodes


class GrRules(RulePack):
    name = 'GR-R'

    def check(self, ctx):
        _ = ctx.env._
        invoice = ctx.invoice
        supplier_vat = invoice.company_id.vat or ''
        buyer = invoice.partner_id.commercial_partner_id
        buyer_vat = buyer.vat or ''
        checks = (
            ('gr_r_001_5', not invoice.l10n_gr_edi_inv_type, _("Missing Greek Invoice type")),
            ('gr_r_003', not supplier_vat.upper().startswith('EL'), _("Supplier VAT must start with 'EL'")),
            ('gr_r_004_1', not invoice.l10n_gr_edi_mark, _("M.AR.K number is required for Suppliers")),
            ('gr_r_006', not buyer_vat or not buyer_vat.upper().startswith('EL'), _("Buyer VAT must start with prefix 'EL'")),
            ('gr_bt_10', not buyer.l10n_gr_edi_contracting_authority_name, _("Contracting authority name is required for Greek buyer")),
            ('gr_bt_46', not buyer.l10n_gr_edi_contracting_authority_code, _("Contracting authority code is required for Greek buyer")),
            ('gr_r_007', invoice.move_type != 'out_refund' and not (invoice.l10n_gr_edi_budget_type and invoice.l10n_gr_edi_project_reference), _("Budget Type and Project reference is required for B2G invoicing")),
            ('gr_bt_25', invoice.move_type == 'out_refund' and not invoice.reversed_entry_id, _("A Greek CIUS credit note must reference the original invoice.")),
        )
        constraints = {code: message for code, condition, message in checks if condition}
        # [BT-158] The CPV code is mandatory (KED).
        if any(line.product_id and not line.l10n_gr_edi_cpv_code for line in invoice.invoice_line_ids):
            constraints['gr_bt_158'] = _(
                "Each invoice line with a product must have a CPV code for Greek B2G invoicing."
                "Set CPV code on the product or on the line.",
            )
        return constraints


CIUS_GR = EN16931_UBL.derive(
    code='ubl_gr',
    customization_ids=BIS3.customization_ids,
    sections={
        'header': GrHeader(),
        'buyer_reference': GrBuyerReference(),
        'billing_reference': GrBillingReference(),
        'supplier_party': GrSupplierParty(),
        'customer_party': GrCustomerParty(),
        'lines': GrLines(),
        'document_references': GrDocumentReferences(),
    },
    rule_packs=(*EN16931_UBL.rule_packs, PEPPOL_RULES, GrRules()),
)
