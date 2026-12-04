"""National rules of Peppol BIS Billing 3.0 (https://docs.peppol.eu/poacc/billing/3.0/bis/#national_rules).

They are triggered by the seller's country and belong to BIS 3.0 itself: a format includes a pack
only when its specification embeds these rules (BIS 3.0 and its derivatives, the NLCIUS for NL-R).
A section a rule needs to hold (NlBillingReference for NL-R-001) lives next to its pack.
"""
from stdnum.no import mva

from odoo.addons.account.tools import dict_to_xml
from odoo.addons.account_edi_ubl_cii.ubl_format.core import RulePack
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import BillingReference


class NlRules(RulePack):
    """ NL-R-001 to NL-R-007, for suppliers in the Netherlands. """
    name = 'NL-R'

    def applies(self, ctx):
        kind = ctx.kind
        return (
            kind is not None
            and not kind.is_self_billing
            and self._country(ctx.document_node['cac:AccountingSupplierParty']) == 'NL'
        )

    @staticmethod
    def _country(party_node):
        return party_node['cac:Party']['cac:PostalAddress']['cac:Country']['cbc:IdentificationCode']['_text']

    @staticmethod
    def _has_kvk_or_oin(party_node):
        return any(
            (node.get('cbc:CompanyID') or {}).get('schemeID') in ('0106', '0190')
            for node in party_node['cac:Party']['cac:PartyLegalEntity']
        )

    def check(self, ctx):
        builder = ctx.builder
        document_node = ctx.document_node
        supplier_node = document_node['cac:AccountingSupplierParty']
        customer_node = document_node['cac:AccountingCustomerParty']
        constraints = {
            # [NL-R-002] The supplier's address has a street name, a city and a post code.
            'nl_r_002_street': builder._check_required_fields(ctx.supplier, 'street'),
            'nl_r_002_zip': builder._check_required_fields(ctx.supplier, 'zip'),
            'nl_r_002_city': builder._check_required_fields(ctx.supplier, 'city'),
            # [NL-R-003] The supplier's legal entity identifier is a KVK or OIN number (0106 or 0190).
            'nl_r_003': not self._has_kvk_or_oin(supplier_node) and ctx.env._("%s should have a KVK or OIN number set.", ctx.supplier.display_name),
            # [NL-R-007] The supplier provides a means of payment.
            'nl_r_007': not document_node['cac:PaymentMeans'] and builder._check_required_fields(ctx.invoice, 'partner_bank_id'),
        }

        if self._country(customer_node) == 'NL':
            constraints.update({
                # [NL-R-004] The customer's address has a street name, a city and a post code.
                'nl_r_004_street': builder._check_required_fields(ctx.customer, 'street'),
                'nl_r_004_city': builder._check_required_fields(ctx.customer, 'city'),
                'nl_r_004_zip': builder._check_required_fields(ctx.customer, 'zip'),
                # [NL-R-005] The customer's legal entity identifier is a KVK or OIN number (0106 or 0190).
                'nl_r_005': not self._has_kvk_or_oin(customer_node) and ctx.env._("%s should have a KVK or OIN number set.", ctx.customer.display_name),
            })

        # [NL-R-001] A credit note references the invoice it credits.
        if ctx.kind.is_credit_note and all(
            dict_to_xml(node['cac:InvoiceDocumentReference']['cbc:ID'], nsmap=document_node['_nsmap'], tag='cbc:ID') is None
            for node in document_node['cac:BillingReference']
        ):
            constraints['nl_r_001'] = builder._check_required_fields(ctx.invoice, 'ref')

        return constraints


class NlBillingReference(BillingReference):
    """ [NL-R-001] A credit note of a Dutch supplier references the invoice it credits: its reference,
    when it is reconciled with no invoice.
    """

    def build(self, ctx):
        super().build(ctx)
        kind = ctx.kind
        nodes = ctx.document_node['cac:BillingReference']
        credit_note = ctx.invoice
        if (
            kind.is_credit_note
            and not kind.is_self_billing
            and ctx.supplier.country_code == 'NL'
            and credit_note.ref
            and not nodes
        ):
            nodes.append(self._invoice_reference_node(credit_note.ref))


class NoRules(RulePack):
    """ NO-R-001, for suppliers in Norway. """
    name = 'NO-R'

    def applies(self, ctx):
        return ctx.supplier.country_id.code == 'NO'

    def check(self, ctx):
        # [NO-R-001] The VAT number of a Norwegian supplier is the prefix NO, a valid organization number
        # (nine digits), then MVA. mva.is_valid("179728982MVA") is True although it lacks the prefix.
        tax_scheme_nodes = ctx.document_node['cac:AccountingSupplierParty']['cac:Party']['cac:PartyTaxScheme']
        vat = tax_scheme_nodes[0]['cbc:CompanyID']['_text'] if tax_scheme_nodes else None
        is_valid = vat and mva.is_valid(vat) and len(vat) == 14 and vat[:2] == 'NO' and vat[-3:] == 'MVA'
        return {
            'no_r_001': not is_valid and ctx.env._("The VAT number of the supplier does not seem to be valid. It should be of the form: NO179728982MVA."),
        }


NL_RULES = NlRules()
NO_RULES = NoRules()
