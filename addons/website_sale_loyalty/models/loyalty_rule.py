# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.fields import Domain


class LoyaltyRule(models.Model):
    _inherit = "loyalty.rule"

    website_id = fields.Many2one(related="program_id.website_id", store=True)

    def _get_code_clash_domain(self):
        """Override of `loyalty` to allow the same code on rules of different websites."""
        domain = super()._get_code_clash_domain()
        if self.website_id:
            domain &= Domain("website_id", "in", [False, self.website_id.id])
        return domain

    @api.constrains("code", "website_id", "active")
    def _constrains_code(self):
        """Override of `loyalty` to also check the code when the website changes."""
        super()._constrains_code()
