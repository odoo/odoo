from odoo import fields, models


class ResDevice(models.Model):
    _inherit = 'res.device'

    mfa_method = fields.Selection(selection_add=[
        ('totp', 'Authenticator App'),
        ('trusted_device_cookie', 'Trusted Device Cookie'),
    ])
