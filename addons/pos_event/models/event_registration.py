# Part of Odoo. See LICENSE file for full copyright and licensing details.
from uuid import uuid4
from odoo import fields, models, api
from odoo.tools import float_is_zero


class EventRegistration(models.Model):
    _name = 'event.registration'
    _inherit = ['event.registration', 'pos.load.mixin']

    pos_order_id = fields.Many2one(related='pos_order_line_id.order_id', string='PoS Order')
    pos_order_line_id = fields.Many2one('pos.order.line', string='PoS Order Line', ondelete='cascade', copy=False, index='btree_not_null')
    uuid = fields.Char(string='Uuid', readonly=True, default=lambda self: str(uuid4()), copy=False)

    def _has_order(self):
        return super()._has_order() or self.pos_order_id

    @api.depends('pos_order_id.state', 'pos_order_id.currency_id', 'pos_order_id.amount_total')
    def _compute_registration_status(self):
<<<<<<< 7dca6d506b8f32628f0539836e4534ba10ac40f5
        for registration in self.filtered("pos_order_id.id"):
            if registration.pos_order_id.state == 'cancel':
                registration.state = 'cancel'
            elif float_is_zero(registration.pos_order_id.amount_total, precision_rounding=registration.pos_order_id.currency_id.rounding):
                registration.sale_status = 'free'
                registration.state = 'open'
            else:
                registration.sale_status = 'sold'
                registration.state = 'open'
||||||| 864a830e84bc67bcb25171336cadf6e0dab8b3ea
        if self.pos_order_id:
            for registration in self:
                if registration.pos_order_id.state == 'cancel':
                    registration.state = 'cancel'
                elif float_is_zero(registration.pos_order_id.amount_total, precision_rounding=registration.pos_order_id.currency_id.rounding):
                    registration.sale_status = 'free'
                    registration.state = 'open'
                else:
                    registration.sale_status = 'sold'
                    registration.state = 'open'
=======
        if self.pos_order_id:
            for registration in self:
                if registration.pos_order_id.state == 'cancel':
                    registration.state = 'cancel'
                elif float_is_zero(registration.pos_order_id.amount_total, precision_rounding=registration.pos_order_id.currency_id.rounding):
                    registration.sale_status = 'free'
                    if registration.state != 'cancel':
                        registration.state = 'open'  # noqa: OLS03019
                else:
                    registration.sale_status = 'sold'
                    if registration.state != 'cancel':
                        registration.state = 'open'  # noqa: OLS03019
>>>>>>> 1e7d4f02721a4c0981139900eabc1336a54b34b6

        super()._compute_registration_status()

    @api.model
    def _load_pos_data_domain(self, data):
        return False

    @api.model
    def _load_pos_data_fields(self, config):
        return ['id', 'event_id', 'event_ticket_id', 'event_slot_id', 'pos_order_line_id', 'pos_order_id', 'phone', 'uuid',
                'company_name', 'email', 'name', 'registration_answer_ids', 'write_date']

    @api.model_create_multi
    def create(self, vals_list):
        self._populate_creation_vals(vals_list)
        result = super().create(vals_list)
        result._update_available_seat()
        return result

    def write(self, vals):
        result = super().write(vals)
        self._update_available_seat()
        return result

    def _populate_creation_vals(self, vals_list):
        for vals in vals_list:
            if 'pos_order_line_id' in vals:
                if 'partner_id' not in vals:
                    pol = self.env['pos.order.line'].browse(vals['pos_order_line_id']).exists()
                    if pol and pol.order_id.partner_id:
                        vals['partner_id'] = pol.order_id.partner_id.id
                for field in ["name", "email", "phone", "company_name"]:
                    if field in vals and not vals[field]:
                        vals.pop(field)

    def _update_available_seat(self):
        # Here sudo is used in order for pos_event to update the available seats to all open pos session when a ticket is sold in website for example
        session_ids = self.env['pos.session'].sudo().search([("state", "!=", "closed")])
        if len(session_ids) > 0:
            session_ids.config_id._update_events_seats(self.event_id)

    def action_view_pos_order(self):
        action = self.env["ir.actions.actions"]._for_xml_id("point_of_sale.action_pos_pos_form")
        action['views'] = [(False, 'form')]
        action['res_id'] = self.pos_order_id.id
        return action

    @api.model
    def _load_data_relations(self, fields):
        relations = super()._load_data_relations(fields)
        # Force compute to False otherwise the frontend will not send the data
        relations['email']['compute'] = False
        relations['phone']['compute'] = False
        relations['name']['compute'] = False
        relations['company_name']['compute'] = False
        relations['event_slot_id']['compute'] = False
        return relations
