# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    l10n_cn_edi_yunshui_username = fields.Char(
        string="Yunshui Username",
        user_writeable=True,
        help="Your user in Aisino Yunshui, bound there to your e-tax account (电子税务局账号): "
             "you log in to the tax bureau and issue e-Fapiao with it.",
    )
