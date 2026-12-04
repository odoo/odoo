"""PINT SG, the Singapore specialisation of Peppol International Billing.

* PINT: https://docs.peppol.eu/poac/pint/pint/
* PINT SG: https://docs.peppol.eu/poac/sg/2024-Q2/pint-sg/
"""
from odoo.addons.account_edi_ubl_cii.ubl_format.core import Section
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import PEPPOL_RULES
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import EN16931_UBL


class PintSgUuid(Section):
    """ Document UUID: https://docs.peppol.eu/poac/sg/2024-Q2/pint-sg/bis/#_bis_identifiers """

    def build(self, ctx):
        ctx.document_node['cbc:UUID'] = {'_text': ctx.invoice._l10n_sg_get_uuid()}


class PintSgAccountingCurrencyTotals(Section):
    """ [BR-53-GST-SG] With a GST accounting currency (BT-6-GST), the totals excluding and including GST
    in that currency, as additional document references.
    """

    def build(self, ctx):
        invoice = ctx.invoice
        if invoice.currency_id == invoice.company_id.currency_id:
            return
        ctx.document_node['cac:AdditionalDocumentReference'] = [
            {
                'cbc:ID': {'_text': invoice.company_id.currency_id.name},
                'cbc:DocumentTypeCode': {'_text': code},
                'cbc:DocumentDescription': {'_text': amount},
            }
            for code, amount in (
                ('sgdtotal-excl-gst', invoice.amount_untaxed_signed),
                ('sgdtotal-incl-gst', invoice.amount_total_signed),
            )
        ]


PINT_SG = EN16931_UBL.derive(
    code='pint_sg',
    customization_ids={'billing': 'urn:peppol:pint:billing-1@sg-1'},
    profile_ids={'billing': 'urn:peppol:bis:billing', 'selfbilling': 'urn:peppol:bis:billing'},
    sections={
        'uuid': PintSgUuid(),
        'accounting_currency_totals': PintSgAccountingCurrencyTotals(),
    },
    rule_packs=(*EN16931_UBL.rule_packs, PEPPOL_RULES),
)
