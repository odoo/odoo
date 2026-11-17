# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models, api


class EventRegistration(models.Model):
    _inherit = ['event.registration']
    _name = 'event.registration'

    @api.depends('pos_order_id.state')
    def _compute_registration_status(self):
        super()._compute_registration_status()
        for record in self.filtered("pos_order_id.id"):
            if record.pos_order_id.state in ['paid', 'done', 'invoiced']:
                record.sale_status = 'sold'
                if record.state != 'cancel':
                    record.state = 'open'  # noqa: OLS03019
            else:
                record.sale_status = 'to_pay'
                if record.state != 'cancel':
                    record.state = 'draft'  # noqa: OLS03019
