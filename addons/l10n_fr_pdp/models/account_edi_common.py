from odoo import models
from odoo.tools import html2plaintext

from odoo.addons.l10n_fr.models.res_partner import VAT_SIREN_RE

PAID_STATES = frozenset({'paid', 'in_payment', 'reversed'})


class AccountEdiCommon(models.AbstractModel):
    _inherit = "account.edi.common"

    def _l10n_fr_pdp_add_downpayment_lines(self, invoice, downpayments):
        """ Deduct the downpayments from an imported final invoice by copying their lines on it,
        with an opposite quantity for the downpayment invoices. The downpayments are left untouched.

        :param invoice: the imported final invoice.
        :param downpayments: the downpayment invoices and credit notes to deduct.
        """
        container = {'records': invoice}
        with (
            invoice._check_balanced(container),
            invoice._disable_discount_precision(),
            invoice._sync_dynamic_lines(container),
        ):
            for line in downpayments.invoice_line_ids:
                line.copy({
                    'move_id': invoice.id,
                    'quantity': -line.quantity if line.move_id.move_type == 'in_invoice' else line.quantity,
                })

    def _l10n_fr_pdp_get_company_tax_unit(self, company):
        if 'account_tax_unit_ids' in company._fields:
            return company.account_tax_unit_ids.filtered(lambda unit: unit.country_id.code == 'FR')
        return False

    def _l10n_fr_pdp_get_siren_from_vat(self, vat):
        vat = (vat or '').replace(' ', '')
        match = VAT_SIREN_RE.fullmatch(vat)
        return match and match.group(1)

    def _get_default_notes(self, vals):
        invoice = vals['invoice']
        company = vals['company']
        # Mandatory / default notes for French e-invoicing [BR-FR-05]
        # Only add them when using PDP
        if not company._peppol_is_french_company():
            return {}
        payment_term = invoice.invoice_payment_term_id
        notes = {
            'PMT': self.env._
                ("In the event of late payment, a flat-rate fee of €40 for collection costs will be charged (Articles L.441-10 and D.441-5 of the Code de commerce)."),
            'PMD': self.env._
                ("Late payment penalties at an annual rate of 10% are applied if the payment is made after the due date."),
            'AAB': html2plaintext(payment_term.note) if payment_term.early_discount else self.env._
                ("No discount for early payment."),
        }
        # [BR-FR-CO-14] Add MEMBRE_ASSUJETTI_UNIQUE note for Single Taxpayer Groups
        if self._l10n_fr_pdp_get_company_tax_unit(company):
            notes['TXD'] = 'MEMBRE_ASSUJETTI_UNIQUE'
        return notes

    def _l10n_fr_pdp_get_profile_id(self, vals):
        invoice = vals['invoice']
        # Les valeurs autorisées pour le Cadre (Mode de Facturation) sont:
        # B1 : Dépôt d'une facture de bien
        # S1 : Dépôt d'une facture de prestation de service
        # M1 : Dépôt d'une facture double (livraison de bien et services qui ne sont pas accessoires l'une de l'autre)
        # B2 : Dépôt d'une facture de bien déjà payée
        # S2 : Dépôt d'une facture de prestation de service déjà payée
        # M2 : Dépôt d'une facture double déjà payée
        # B4 : Dépôt d'une facture définitive (après acompte) de bien
        # S4 : Dépôt d'une facture définitive (après acompte) de service
        # M4 : Dépôt d'une facture définitive (après acompte) double
        # S5 : Dépôt par un sous-traitant d'une facture de prestation de service
        # S6 : Dépôt par un cotraitant d'une facture de prestation de service
        # B7 : Dépôt d'une facture de bien ayant fait l'objet d'un e-reporting (TVA déjà collectée)
        # S7 : Dépôt d'une facture de prestation de service ayant fait l'objet d'un e-reporting (TVA déjà collectée)

        tax_scopes = set(invoice.invoice_line_ids.tax_ids.mapped('tax_scope'))
        profile_scope = "B"
        if {'service', 'consu'}.issubset(tax_scopes):
            profile_scope = "M"
        elif 'service' in tax_scopes:
            profile_scope = "S"

        profile_number = "1"
        if vals['currency_id'].is_zero(invoice.amount_residual) and invoice.payment_state in PAID_STATES:
            # Already paid
            profile_number = "2"
        elif not invoice._is_downpayment() and invoice.invoice_line_ids._get_downpayment_lines():
            # After downpayment
            profile_number = "4"

        profile_id = f"{profile_scope}{profile_number}"
        return profile_id
