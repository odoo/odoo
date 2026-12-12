# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models

from odoo.addons.account.models.product_template import ACCOUNT_DOMAIN


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    delivery_account_id = fields.Many2one(
        related="company_id.delivery_account_id",
        readonly=False,
        check_company=True,
        ui_domain=ACCOUNT_DOMAIN,
    )
    delivery_account_active = fields.Boolean(
        string="Delivery Account Active", related="delivery_account_id.active"
    )

    def action_install_more_provider(self):
        return self.env["delivery.carrier"].install_more_provider()
