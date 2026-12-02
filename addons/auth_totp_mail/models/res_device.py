from odoo import fields, models


class ResDevice(models.Model):
    _inherit = 'res.device'

    mfa_method = fields.Selection(selection_add=[('totp_mail', 'Email Code')])
