from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_au_trading_name = fields.Char(string="Trading Name", help="The trading name of the company.")
