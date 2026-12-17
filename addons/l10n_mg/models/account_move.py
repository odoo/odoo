from markupsafe import Markup

from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _get_document_partner_ident_line(self) -> str:
        # EXTENDS 'account'
        # CPF art. IV-21: invoices show the NIF (Tax ID) and the statistical number (STAT) of the customer
        line = super()._get_document_partner_ident_line()
        if self.company_id.account_fiscal_country_id.code != "MG":
            return line
        partner = self.partner_id
        stat = partner.commercial_partner_id._get_additional_identifier("MG_STAT")
        if not stat or (
            # Without a Tax ID, the line shows the preferred legal identifier, which may be the STAT already
            not partner._get_preferred_tax_identifier_vals()
            and partner._get_preferred_legal_entity_identifier_vals().get("key")
            == "MG_STAT"
        ):
            return line
        return Markup("<br/>").join(filter(None, [line, f"STAT: {stat}"]))
