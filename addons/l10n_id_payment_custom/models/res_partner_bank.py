# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class ResPartnerBank(models.Model):
    _inherit = 'res.partner.bank'

    @api.depends('country_code')
    @api.depends_context('allowed_company_ids')
    def _compute_company_qr_code(self):
        # EXTENDS account: the QRIS settings are needed even without QR codes on invoices
        super()._compute_company_qr_code()
        for bank in self:
            if bank.country_code == 'ID' and bank.partner_id in self.env.companies.partner_id:
                bank.company_qr_code = True
