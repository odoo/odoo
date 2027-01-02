from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    l10n_mt_exo_number = fields.Char(string='EXO Number')
