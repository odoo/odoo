from odoo import fields, models


class ResDevice(models.Model):
    _inherit = 'res.device'

    auth_method = fields.Selection(selection_add=[('passkey', 'Passkey')])
