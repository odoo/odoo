from markupsafe import Markup

from odoo import models


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _get_document_partner_ident_line(self):
        line = super()._get_document_partner_ident_line()
        partner = self.partner_id.commercial_partner_id
        # Without a VAT number, the standard line already shows the fiscal number (or the personal number of a person),
        # so the fiscal number is only added below the VAT number.
        if (
            self.company_id.account_fiscal_country_id.code == 'XK'
            and partner
            and partner._get_preferred_tax_identifier_vals()
            and (fiscal_number := partner._get_additional_identifier('XK_FN'))
        ):
            line = Markup("<br/>").join([line, self.env._("Fiscal Number: %s", fiscal_number)])
        return line
