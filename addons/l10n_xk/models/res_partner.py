from odoo import models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    def _l10n_xk_get_fiscal_number(self):
        """ Fiscal number, or else the personal number (VAT books). """
        self.ensure_one()
        partner = self.commercial_partner_id
        return partner._get_additional_identifier('XK_FN') or partner._get_additional_identifier('XK_PN')
