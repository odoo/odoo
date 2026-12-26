from odoo import api, fields, models


class EventRegistration(models.Model):
    _inherit = 'event.registration'

    sale_status = fields.Selection(string="Sale Status", selection=[
            ('to_pay', 'Not Sold'),
            ('sold', 'Sold'),
            ('free', 'Free'),
        ], compute="_compute_registration_status", compute_sudo=True, store=True, readonly=True, precompute=True)

    @api.constrains('active', 'state', 'event_id', 'registration_answer_ids')
    def _check_answer_quantities_availability(self):
        """ Like seats, the maximum quantity of the answers is checked on confirmed registrations. """
        to_check = self.filtered(lambda registration: registration.state in ('open', 'done') and registration.active)
        for event, registrations in to_check.grouped('event_id').items():
            registrations.registration_answer_ids.value_answer_id._verify_quantities_availability(event)

    def _has_order(self):
        return False

    # sale_status can be computed in pos_event and event_sale. We need to make it
    # available in both modules, so its now in event module.
    def _compute_registration_status(self):
        if not self._has_order():
            for reg in self:
                if not reg.sale_status:
                    reg.sale_status = 'free'
                if not reg.state:
                    reg.state = 'open'
