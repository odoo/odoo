"""France e-invoicing: the Factur-X invoice of a company exchanging through an approved platform (PDP).

Only a PDP company changes the document: the cadre de facturation (BT-23), the type code of a prepayment
invoice (BT-3), the prepayment invoices a final invoice refers to (BG-3), and the checks of the notes and
of the electronic addresses. See tools/ubl_format.py for the specifications.
"""
from odoo.tools.misc import formatLang

from odoo.addons.account_edi_ubl_cii.ubl_format.cii import (
    CiiDocumentContext,
    CiiExchangedDocument,
    CiiHeaderTradeSettlement,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.cii_reading import (
    DEFAULT_CII_DATE_FORMAT,
    CiiPrepaidAmount,
    CiiUntaxedAmount,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.core import RulePack
from odoo.addons.l10n_fr_pdp.tools.ubl_format import FINAL_PROFILE_IDS, profile_id


def is_pdp(ctx):
    """ The company exchanges its invoices through an approved platform. """
    return ctx.company._get_peppol_proxy_type() == 'pdp'


# -------------------------------------------------------------------------
# EXPORT
# -------------------------------------------------------------------------

class PdpCiiDocumentContext(CiiDocumentContext):
    """ The cadre de facturation (BT-23). """

    def build(self, ctx):
        if is_pdp(ctx):
            node = ctx.document_node.setdefault('rsm:ExchangedDocumentContext', {})
            node['ram:BusinessProcessSpecifiedDocumentContextParameter'] = {
                'ram:ID': {'_text': profile_id(ctx)},
            }
        super().build(ctx)


class PdpCiiExchangedDocument(CiiExchangedDocument):
    """ [BR-FR-04] A prepayment invoice is typed 386, a prepayment credit note 503. """

    def _type_code(self, ctx):
        invoice = ctx.invoice
        if invoice._is_downpayment() and is_pdp(ctx):
            return '386' if invoice.move_type == 'out_invoice' else '503'
        return super()._type_code(ctx)


class PdpCiiHeaderTradeSettlement(CiiHeaderTradeSettlement):
    """ A final invoice after prepayments (cadre 4) refers to the prepayment invoices (BG-3). """

    def _settlement_node(self, ctx, tax_details):
        node = super()._settlement_node(ctx, tax_details)
        if profile_id(ctx) in FINAL_PROFILE_IDS and is_pdp(ctx):
            invoice = ctx.invoice
            downpayment_moves = invoice.invoice_line_ids._get_downpayment_lines().move_id.filtered(lambda m: m != invoice)
            node['ram:InvoiceReferencedDocument'] = [
                {
                    'ram:IssuerAssignedID': {'_text': downpayment_move.name},
                    'ram:FormattedIssueDateTime': {
                        'qdt:DateTimeString': {
                            '_text': downpayment_move.invoice_date.strftime(DEFAULT_CII_DATE_FORMAT),
                            'format': "102",
                        },
                    },
                    # downpayment invoice or downpayment credit note
                    'ram:TypeCode': {'_text': 386 if downpayment_move.move_type == 'out_invoice' else 503},
                }
                for downpayment_move in downpayment_moves
            ]
        return node


class PdpCiiRules(RulePack):
    """ The note of the invoice, and the electronic addresses of the seller and the buyer.

    [BR-FR-12] - Since the electronic invoice must be sent and is awaiting lifecycle status updates in
    return, the Buyer's email address (BT-34) is REQUIRED.
    [BR-FR-13] - Since the electronic invoice must be sent and is awaiting lifecycle status updates in
    return, the Seller's email address (BT-34) is REQUIRED.
    """
    name = 'BR-FR'

    def applies(self, ctx):
        return is_pdp(ctx)

    def check(self, ctx):
        builder = ctx.builder
        customer = ctx.customer.commercial_partner_id
        supplier = ctx.supplier.commercial_partner_id
        return {
            'narration': builder._check_required_fields(ctx.invoice, 'narration'),
            'buyer_peppol_eas': builder._check_required_fields(customer, 'routing_scheme'),
            'buyer_peppol_endpoint': builder._check_required_fields(customer, 'routing_endpoint'),
            'seller_peppol_eas': builder._check_required_fields(supplier, 'routing_scheme'),
            'seller_peppol_endpoint': builder._check_required_fields(supplier, 'routing_endpoint'),
        }


PDP_CII_RULES = PdpCiiRules()

PDP_CII_SECTIONS = {
    'document_context': PdpCiiDocumentContext(),
    'exchanged_document': PdpCiiExchangedDocument(),
    'settlement': PdpCiiHeaderTradeSettlement(),
}


# -------------------------------------------------------------------------
# IMPORT
# -------------------------------------------------------------------------

class PdpCiiPrepaidAmount(CiiPrepaidAmount):
    """ The prepaid amount of a final invoice after prepayments (cadre 4): the down payments it refers to
    (InvoiceReferencedDocument) are deducted from it, as lines of the invoice (see PdpCiiUntaxedAmount).
    """

    def read(self, ictx):
        # imported invoice is a final invoice following downpayments.
        # We assume all billing references are references to downpayments.
        env = ictx.env
        tree = ictx.tree
        settlement = './{*}SupplyChainTradeTransaction/{*}ApplicableHeaderTradeSettlement'
        if tree.findtext('./{*}ExchangedDocumentContext/{*}BusinessProcessSpecifiedDocumentContextParameter/{*}ID') in FINAL_PROFILE_IDS:
            prepaid_amount = float(tree.findtext(f'{settlement}/{{*}}SpecifiedTradeSettlementHeaderMonetarySummation/{{*}}TotalPrepaidAmount') or 0)
            ictx.values['prepaid_amount'] = prepaid_amount
            if not ictx.invoice.currency_id.is_zero(prepaid_amount):
                downpayments_names = tree.findall(f'{settlement}/{{*}}InvoiceReferencedDocument/{{*}}IssuerAssignedID')
                # groups downpayments by ref to avoid a downpayment being duplicated in the db being substracted multiple times
                grouped_downpayments = env['account.move'].search([
                    ('ref', 'in', [downpayment.text for downpayment in downpayments_names]),
                    ('company_id', '=', ictx.company.id),
                    ('commercial_partner_id', '=', ictx.values['customer_values']['customer'].id),
                ]).grouped('ref')
                downpayment_lines = env['account.move.line']
                for downpayments in grouped_downpayments.values():
                    downpayment = downpayments[0]
                    for line in downpayment.invoice_line_ids:
                        downpayment_lines |= line.copy({'quantity': -line.quantity if downpayment.move_type == 'in_invoice' else line.quantity})
                ictx.values['downpayment_lines'] = downpayment_lines

                # logging
                formatted_amount = formatLang(env, prepaid_amount, currency_obj=ictx.currency)
                ictx.logs.append(env._("A downpayment of %s was detected.", formatted_amount))
                for downpayment_name in downpayments_names:
                    if downpayment_name.text not in grouped_downpayments:
                        ictx.logs.append(env._("Downpayment %s not found. Imported amounts will probably be incorrect.", downpayment_name.text))
        super().read(ictx)


class PdpCiiUntaxedAmount(CiiUntaxedAmount):
    """ The down payments of a final invoice are negative lines of it: its untaxed, tax and total amounts
    are the ones without any down payment, and the down payments are already accounted for.
    """

    def read(self, ictx):
        super().read(ictx)
        invoice = ictx.invoice
        if downpayment_lines := ictx.values.get('downpayment_lines'):
            container = {'records': invoice}
            with (
                invoice._check_balanced(container),
                invoice._disable_discount_precision(),
                invoice._sync_dynamic_lines(container),
            ):
                downpayment_lines.move_id = invoice.id


PDP_CII_READERS = {
    'prepaid_amount': PdpCiiPrepaidAmount(),
    'untaxed_amount': PdpCiiUntaxedAmount(),
}
