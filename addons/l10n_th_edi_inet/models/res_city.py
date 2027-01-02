# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class ResCity(models.Model):
    _inherit = 'res.city'

    l10n_th_edi_code = fields.Char(string="Sub-district Code")
