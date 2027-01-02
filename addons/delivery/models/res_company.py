# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models

from odoo.addons.account.models.product_template import ACCOUNT_DOMAIN


class ResCompany(models.Model):
    _inherit = "res.company"

    delivery_account_id = fields.Many2one(
        string="Delivery Account",
        comodel_name="account.account",
        domain=ACCOUNT_DOMAIN,
        check_company=True,
        help="Account used on the invoice lines of the delivery charges of sales orders. Changing"
        " it only affects the invoice lines created afterwards.",
    )
