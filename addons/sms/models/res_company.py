from odoo import fields, models

from odoo.addons.sms.tools.sms_api import SmsApi


class ResCompany(models.Model):
    _inherit = 'res.company'

    sms_provider = fields.Selection(
        string='SMS Provider',
        selection=[
            ('iap', 'Send via Odoo'),
        ],
        default='iap',
    )

    def _get_sms_api_class(self):
        self.ensure_one()
        return SmsApi
