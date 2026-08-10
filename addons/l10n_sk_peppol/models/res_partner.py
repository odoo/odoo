from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    l10n_sk_dic = fields.Char(string="DIČ")  # Unused field since 19.3, removed in master post 20
