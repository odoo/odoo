from odoo import models, _
from odoo.exceptions import AccessError, UserError

from .accounting import PNL_TYPES


def require_financial_review_access(records):
    records.check_access('write')
    if not records.env.user.has_group('account.group_account_readonly'):
        raise AccessError(_('Financial closure requires standard accounting read access as well as operational authorization.'))


class Voyage(models.Model):
    _inherit = 'mg.voyage'

    def action_close(self):
        require_financial_review_access(self)
        for voyage in self:
            if self.env['account.move'].search_count([
                ('company_id', '=', voyage.company_id.id), ('state', '=', 'draft'),
                '|', ('mg_voyage_id', '=', voyage.id), ('line_ids.mg_voyage_id', '=', voyage.id),
            ]):
                raise UserError(_('Resolve linked draft journal entries before closing the voyage.'))
            if not self.env['account.move.line'].search_count([
                ('company_id', '=', voyage.company_id.id), ('parent_state', '=', 'posted'),
                ('mg_voyage_id', '=', voyage.id), ('account_id.account_type', 'in', PNL_TYPES),
            ]):
                raise UserError(_('A voyage requires linked posted income or expense evidence before financial closure.'))
        return super().action_close()


class TransportTrip(models.Model):
    _inherit = 'mg.transport.trip'

    def action_close(self):
        require_financial_review_access(self)
        for trip in self:
            settlement = trip.settlement_move_id
            if not settlement or not (settlement.mg_trip_id == trip or trip in settlement.line_ids.mg_trip_id):
                raise UserError(_('Link the settlement journal entry to this land trip using its logistics dimensions.'))
            for order in trip.load_ids.order_line_id.order_id:
                invoice = order.invoice_id
                trip_matches = invoice.mg_trip_id == trip or trip in invoice.line_ids.mg_trip_id
                shipment_matches = order.shipment_id and (
                    invoice.mg_shipment_id == order.shipment_id
                    or order.shipment_id in invoice.line_ids.mg_shipment_id)
                if not invoice or not (trip_matches or shipment_matches):
                    raise UserError(_('Each transport order invoice must reference its shipment or this land trip.'))
            if self.env['account.move'].search_count([
                ('company_id', '=', trip.company_id.id), ('state', '=', 'draft'),
                '|', ('mg_trip_id', '=', trip.id), ('line_ids.mg_trip_id', '=', trip.id),
            ]):
                raise UserError(_('Resolve linked draft journal entries before closing the land trip.'))
        return super().action_close()
