# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class L10nThSubdistrict(models.Model):
    _name = 'l10n_th.subdistrict'
    _description = "Sub-district"
    _order = 'code'
    _rec_names_search = ['name', 'district']

    code = fields.Char(required=True)
    name = fields.Char(required=True)
    district = fields.Char(required=True)
    state_id = fields.Many2one(comodel_name='res.country.state', string="Province", required=True)

    @api.depends('name', 'district')
    def _compute_display_name(self):
        # Many sub-districts share a name; the district tells them apart.
        for subdistrict in self:
            subdistrict.display_name = f"{subdistrict.name}, {subdistrict.district}"
