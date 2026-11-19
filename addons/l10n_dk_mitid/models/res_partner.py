from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    mitid_company_verified = fields.Boolean(compute='_compute_mitid_company_verified')

    @api.depends('ref_company_ids.mitid_kyc_status')
    def _compute_mitid_company_verified(self):
        for partner in self:
            # The data of the partner of a company authenticated with MitID Erhverv can't be changed anymore
            partner.mitid_company_verified = any(
                company.mitid_kyc_status == 'success' for company in partner.sudo().ref_company_ids
            )
