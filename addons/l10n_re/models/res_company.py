from odoo import api, models
from odoo.fields import Domain


class ResCompany(models.Model):
    _inherit = "res.company"

    @api.depends('country_id')
    def _compute_domestic_fiscal_position_id(self):
        super()._compute_domestic_fiscal_position_id()
        for company in self:
            if company.country_id.code == 'RE':
                re_fps = company.fiscal_position_ids.filtered_domain(
                    Domain('country_id', '=', company.country_id.id) |
                    Domain([('country_id', '=', False),
                            ('country_group_id', 'in', company.country_id.country_group_ids.ids),
                    ])).sorted('sequence')
                company.domestic_fiscal_position_id = re_fps[0] if re_fps else False
