"""France e-invoicing: the UBL invoice exchanged through the approved platforms (PDP), the French
CIUS of EN 16931 ("EXTENDED-CTC-FR").

* DGFiP, Spécifications externes v3.2 and its Annexe 7, Règles de gestion (G1.xx):
  https://www.impots.gouv.fr/sites/default/files/media/1_metier/2_professionnel/EV/2_gestion/290_facturation_electronique/specification_externes_b2b/specifications-externes-v3.2.zip
* XP Z12-012, Annexe A V1.4 (semantic model and UBL mapping, BR-FR-xx):
  https://fnfe-mpe.org/wp-content/uploads/2026/07/FR_and_ENG_XP_Z12-012_Annexes_A_et_B_EXEMPLES_V1.4.zip
* FNFE-MPE schematrons of EXTENDED-CTC-FR, V1.4.0.04:
  https://fnfe-mpe.org/wp-content/uploads/2026/09/2026_09_04_FNFE_SCHEMATRONS_FR_CTC_V1.4.0.04.zip

It is a CIUS of EN 16931 of its own, not Peppol BIS Billing 3.0: it derives from EN16931_UBL, without
the Peppol and national rules of BIS 3.0. The invoices sent through Peppol to Chorus Pro
(l10n_fr_facturx_chorus_pro) are a BIS 3.0 variant, unrelated to this format.
"""
from odoo.tools.misc import formatLang

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.ubl_format import reading
from odoo.addons.account_edi_ubl_cii.ubl_format.core import RulePack
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    EN16931_UBL,
    BillingReference,
    BuyerReference,
    CustomerParty,
    Header,
    Lines,
    Notes,
    OrderReference,
    PaymentMeans,
    ProfileId,
    SupplierParty,
)

PDP_CUSTOMIZATION_ID = 'urn:cen.eu:en16931:2017#conformant#urn.cpro.gouv.fr:1p0:extended-ctc-fr'  # Not accepted by SuperPDP due to missing validator
CPRO_CUSTOMIZATION_ID = PDP_CUSTOMIZATION_ID
EN16931_CUSTOMIZATION_ID = 'urn:cen.eu:en16931:2017'
CPRO_INVOICE_IDENTIFIER = f'busdox-docid-qns::urn:oasis:names:specification:ubl:schema:xsd:Invoice-2::Invoice##{CPRO_CUSTOMIZATION_ID}::2.1'

# Cadres de facturation (BT-23) of an invoice already paid, and of a final invoice after prepayments.
PAID_PROFILE_IDS = frozenset({'B2', 'S2', 'M2'})
FINAL_PROFILE_IDS = frozenset({'B4', 'S4', 'M4'})

# [BR-FR-CPRO-42] The invoice note (BT-22) of a B2G invoice.
B2G_NOTE_MAX_LENGTH = 1024


def profile_id(ctx):
    """ The cadre de facturation (BT-23) of the invoice, computed once per export. """
    return ctx.memo('l10n_fr_pdp_profile_id', lambda: ctx.builder._l10n_fr_pdp_get_profile_id(ctx.vals))


def payment_date(ctx):
    """ [BR-FR-CO-09] The payment date of an invoice already paid. """
    invoice = ctx.invoice
    return invoice._pdp_get_payment_date() or invoice.invoice_date


def needs_b2g_fields(ctx):
    """ The customer is a public entity, behind Chorus Pro, and the fields of Chorus Pro are installed. """
    # FIXME: the B2G mapping doesn't follow BR-FR-CPRO: the service code goes in a buyer identifier
    # (BT-46, scheme 0224), not in the buyer reference (BT-10) [BR-FR-CPRO-11/13]; the seller and buyer
    # identifiers are their SIRET (scheme 0009) [BR-FR-CPRO-09/10]; a B2G invoice has the note ADN = B2G
    # [BR-FR-CPRO-00]. Annexe A still describes BT-10 as the "service exécutant" (informative column).
    return ctx.builder._pdp_needs_b2g_fields(ctx.customer.commercial_partner_id)


# -------------------------------------------------------------------------
# HEADER
# -------------------------------------------------------------------------

class CadreDeFacturation(ProfileId):
    """ Business process type (BT-23): the cadre de facturation (B1, S1, M1, B2, ...). """

    def build(self, ctx):
        ctx.document_node['cbc:ProfileID'] = {'_text': profile_id(ctx)}


class FrHeader(Header):
    """ [BR-FR-04] A prepayment invoice is typed 386 (500 when self-billed), a prepayment credit note 503.

    [BR-FR-CO-09] The due date (BT-9) of an invoice already paid is its payment date.
    """

    def build(self, ctx):
        super().build(ctx)
        kind = ctx.kind
        node = ctx.document_node
        # FIXME: no test covers the self-billed prepayment invoice (500).
        if ctx.invoice._is_downpayment():
            if kind.code == 'invoice':
                node['cbc:InvoiceTypeCode'] = {'_text': 386}
            elif kind.code == 'self_invoice':
                node['cbc:InvoiceTypeCode'] = {'_text': 500}
            elif kind.code == 'credit_note':
                node['cbc:CreditNoteTypeCode'] = {'_text': 503}
        # A credit note has no due date: see FrPaymentMeans.
        if not kind.is_credit_note and profile_id(ctx) in PAID_PROFILE_IDS:
            node['cbc:DueDate'] = {'_text': payment_date(ctx)}


class FrNotes(Notes):
    """ Invoice notes (BG-1): the note of the invoice, then the mandatory notes [BR-FR-05] (PMT, PMD,
    AAB), each one prefixed by its subject code (BT-21).

    Only a B2G note is capped [BR-FR-CPRO-42]. [BR-FR-MAP-18] caps the notes of the extract sent to
    the PPF (flux 1), not the invoice.
    """

    def build(self, ctx):
        super().build(ctx)
        note = ctx.document_node['cbc:Note']
        notes = [note] if note['_text'] else []
        # FIXME: [BR-FR-06] PMT, PMD, AAB and TXD appear at most once: a narration starting with #PMT#
        # duplicates the PMT note.
        notes += [
            {'_text': f"#{code}#{content}"}
            for code, content in ctx.builder._get_default_notes(ctx.vals).items()
        ]
        if needs_b2g_fields(ctx):
            for note in notes:
                if isinstance(note['_text'], str):
                    note['_text'] = note['_text'][:B2G_NOTE_MAX_LENGTH]
        ctx.document_node['cbc:Note'] = notes


class FrBuyerReference(BuyerReference):
    """ B2G: the buyer reference (BT-10) is the service code of the public entity. """

    def build(self, ctx):
        super().build(ctx)
        if needs_b2g_fields(ctx) and ctx.invoice.buyer_reference:
            ctx.document_node['cbc:BuyerReference'] = {'_text': ctx.invoice.buyer_reference}


class FrOrderReference(OrderReference):
    """ B2G: the purchase order reference (BT-13) is the commitment number of the public entity. """

    def build(self, ctx):
        super().build(ctx)
        if needs_b2g_fields(ctx) and ctx.invoice.purchase_order_reference:
            ctx.document_node['cac:OrderReference'] = {
                'cbc:ID': {'_text': ctx.invoice.purchase_order_reference},
            }


class FrBillingReference(BillingReference):
    """ Preceding invoice references (BG-3).

    * [BR-FR-CO-05] A credit note, self-billed or not, references the invoice it reverses, with its
      issue date (BT-26).
    * A final invoice after prepayments references the prepayment invoices.
    """

    def build(self, ctx):
        super().build(ctx)
        invoice = ctx.invoice
        if ctx.kind.is_credit_note:
            reversed_entry = invoice.reversed_entry_id
            ctx.document_node['cac:BillingReference'] = [self._invoice_reference_node(reversed_entry)]
        if profile_id(ctx) in FINAL_PROFILE_IDS:
            downpayment_moves = invoice.invoice_line_ids._get_downpayment_lines().move_id.filtered(lambda move: move != invoice)
            ctx.document_node['cac:BillingReference'] = [self._invoice_reference_node(move) for move in downpayment_moves]

    @staticmethod
    def _invoice_reference_node(move):
        return {
            'cac:InvoiceDocumentReference': {
                'cbc:ID': {'_text': move.name},
                'cbc:IssueDate': {'_text': move.invoice_date},
            },
        }


# -------------------------------------------------------------------------
# PARTIES
# -------------------------------------------------------------------------

class FrPartyMixin:

    def _identification_nodes(self, ctx, partner):
        """ Seller and buyer identifier (BT-29, BT-46): the SIRET. [UBL-SR-16] At most one buyer identifier. """
        if identifier_vals := partner.commercial_partner_id._get_preferred_legal_entity_identifier_vals():
            return [{'cbc:ID': {'_text': identifier_vals['value'], 'schemeID': identifier_vals['scheme']}}]
        return super()._identification_nodes(ctx, partner)

    def _legal_entity_nodes(self, ctx, partner):
        """ Seller and buyer legal registration identifier (BT-30, BT-47): the SIREN (0002). """
        commercial_partner = partner.commercial_partner_id
        return [{
            'cbc:RegistrationName': {'_text': commercial_partner.name},
            'cbc:CompanyID': {'_text': commercial_partner._l10n_fr_pdp_get_siren(), 'schemeID': '0002'},
        }]


class FrSupplierParty(FrPartyMixin, SupplierParty):

    def _tax_scheme_nodes(self, ctx, partner):
        """ [BR-FR-CO-16] A seller without VAT identifier repeats its SIREN as tax registration
        identifier (BT-32).
        """
        commercial_partner = partner.commercial_partner_id
        siren = commercial_partner._l10n_fr_pdp_get_siren()
        if (not commercial_partner.vat or commercial_partner.vat == '/') and siren:
            return [{
                'cbc:CompanyID': {'_text': siren},
                'cac:TaxScheme': {'cbc:ID': {'_text': 'TAX'}},
            }]
        return super()._tax_scheme_nodes(ctx, partner)

    def _national_tax_scheme_nodes(self, ctx, partner):
        # The Norwegian and Swedish registrations of BIS 3.0.
        return []


class FrCustomerParty(FrPartyMixin, CustomerParty):
    pass


# -------------------------------------------------------------------------
# PAYMENT MEANS
# -------------------------------------------------------------------------

class FrPaymentMeans(PaymentMeans):
    """ [BR-FR-CO-09] A credit note already paid gives its payment date as payment due date. """

    def build(self, ctx):
        super().build(ctx)
        if ctx.kind.is_credit_note and profile_id(ctx) in PAID_PROFILE_IDS:
            for node in ctx.document_node['cac:PaymentMeans']:
                node['cbc:PaymentDueDate'] = {'_text': payment_date(ctx)}


# -------------------------------------------------------------------------
# LINES
# -------------------------------------------------------------------------

class FrLines(Lines):

    def _price_node(self, ctx, base_line):
        """ Item net price (BT-146), at most 6 decimals, with the item gross price (BT-148) and a price
        discount (BT-147) of 0: the line discount is a line allowance (BG-27).
        """
        currency = base_line['currency_id']
        price_amount = base_line['tax_details']['raw_gross_price_unit_currency']
        return {
            'cbc:PriceAmount': {
                '_text': FloatFmt(price_amount, min_dp=1, max_dp=6),
                'currencyID': currency.name,
            },
            'cac:AllowanceCharge': {
                'cbc:ChargeIndicator': {'_text': 'false'},
                'cbc:Amount': {
                    '_text': FloatFmt(0, min_dp=1, max_dp=6),
                    'currencyID': currency.name,
                },
                'cbc:BaseAmount': {
                    '_text': FloatFmt(price_amount, min_dp=1, max_dp=6),
                    'currencyID': currency.name,
                },
            },
        }


# -------------------------------------------------------------------------
# RULES
# -------------------------------------------------------------------------

class FrRules(RulePack):
    name = 'BR-FR'

    def check(self, ctx):
        _ = ctx.env._
        builder = ctx.builder
        constraints = {}

        for role in ('supplier', 'customer'):
            commercial_partner = ctx.vals[role].commercial_partner_id
            # FIXME: [BR-FR-21/BR-FR-22] the buyer's electronic address (BT-49) starts with the buyer's
            # SIREN (the seller's for self-billing): not checked.
            # [BR-FR-12/BR-FR-13] The electronic address (BT-34, BT-49) is registered in the directory (0225).
            if commercial_partner.routing_scheme != '0225' or not commercial_partner.routing_endpoint:
                constraints[f"ubl_21_fr_{role}_pdp_identifier_required"] = _("The following partner's French e-invoicing identifier is missing: %s", commercial_partner.display_name)
            identifier_vals = commercial_partner._get_preferred_routing_identifier_vals()
            if not identifier_vals.get('scheme') or not identifier_vals.get('value'):
                constraints[f"ubl_21_fr_{role}_siret_required"] = _("The following partner's SIREN or SIRET is missing: %s", commercial_partner.display_name)

        reversed_entry = ctx.invoice.reversed_entry_id
        # [BR-FR-CO-05] The preceding invoice reference (BG-3) of a credit note.
        if ctx.kind.is_credit_note and not (reversed_entry.name or reversed_entry.invoice_date):
            constraints["ubl_21_fr_refund_invoice_reference"] = _("You cannot create a Credit Note without an original invoice: %s", ctx.invoice.name)

        customer = ctx.customer.commercial_partner_id
        if builder._pdp_is_b2g(customer) and not builder._pdp_can_invoice_b2g(customer):
            cpro_module_name = ctx.env['ir.module.module'].sudo()._get('l10n_fr_facturx_chorus_pro').display_name
            constraints["ubl_21_fr_cpro_module_missing"] = _("This partner is behind Chorus PRO. Please install the module '%s'", cpro_module_name)

        return constraints


FR_RULES = FrRules()


# -------------------------------------------------------------------------
# IMPORT
# -------------------------------------------------------------------------

class FrCustomerReader(reading.CustomerParty):
    """ The partner, also found by its SIRET (PartyIdentification, scheme 0009). """

    def read(self, ictx):
        super().read(ictx)
        ictx.values['customer_values']['siret'] = ictx.tree.findtext(
            f"./{{*}}{self._party_tag(ictx)}/{{*}}Party/{{*}}PartyIdentification/{{*}}ID[@schemeID='0009']"
        )

    def search_plan(self, ictx):
        return [
            ictx.env['res.partner']._import_retrieve_customer_from_siret,
            *super().search_plan(ictx),
        ]


class FrPrepaidAmountReader(reading.PrepaidAmount):
    """ The prepaid amount of a final invoice after prepayments (cadre 4): the down payments it refers to
    (BillingReference) are deducted from it, as lines of the invoice (see FrUntaxedAmountReader).
    """

    def read(self, ictx):
        # imported invoice is a final invoice following downpayments.
        # We assume all billing references are references to downpayments.
        env = ictx.env
        invoice = ictx.invoice
        tree = ictx.tree
        if tree.findtext('./{*}ProfileID') in FINAL_PROFILE_IDS:
            prepaid_amount = float(tree.findtext('./{*}LegalMonetaryTotal/{*}PrepaidAmount') or 0)
            ictx.values['prepaid_amount'] = prepaid_amount
            if not invoice.currency_id.is_zero(prepaid_amount):
                downpayments_names = tree.findall('./{*}BillingReference/{*}InvoiceDocumentReference/{*}ID')
                # groups downpayments by ref to avoid a downpayment being duplicated in the db being substracted multiple times
                grouped_downpayments = env['account.move'].search([('ref', 'in', [downpayment.text for downpayment in downpayments_names])]).grouped('ref')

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


class FrUntaxedAmountReader(reading.UntaxedAmount):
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


class FrLinesReader(reading.InvoiceLines):

    def _fix_price_unit_quantity_discount(self, ictx, quantity, discount, price_unit, line_extension_amount):
        # TODO: Remove this when french enforces stricter rules
        return ictx.builder._import_fix_line_price_unit_quantity_discount(quantity, discount, price_unit, line_extension_amount, ictx.currency)


# -------------------------------------------------------------------------
# FORMAT
# -------------------------------------------------------------------------

UBL_21_FR = EN16931_UBL.derive(
    code='ubl_21_fr',
    customization_ids={
        'billing': PDP_CUSTOMIZATION_ID,
        'selfbilling': PDP_CUSTOMIZATION_ID,
    },
    profile_ids={},
    sections={
        'profile_id': CadreDeFacturation(),
        'header': FrHeader(),
        'notes': FrNotes(),
        'buyer_reference': FrBuyerReference(),
        'order_reference': FrOrderReference(),
        'billing_reference': FrBillingReference(),
        'supplier_party': FrSupplierParty(),
        'customer_party': FrCustomerParty(),
        'payment_means': FrPaymentMeans(),
        'lines': FrLines(),
    },
    rule_packs=(*EN16931_UBL.rule_packs, FR_RULES),
    readers={
        'customer': FrCustomerReader(),
        'prepaid_amount': FrPrepaidAmountReader(),
        'untaxed_amount': FrUntaxedAmountReader(),
        'lines': FrLinesReader(),
    },
)
