from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError

from .accounting import PNL_TYPES


class LogisticsProfitability(models.TransientModel):
    _name = 'mg.logistics.profitability'
    _description = 'Posted Logistics Profitability Selection'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id', readonly=True)
    date_from = fields.Date()
    date_to = fields.Date()
    shipment_id = fields.Many2one('mg.shipment', check_company=True)
    voyage_id = fields.Many2one('mg.voyage', check_company=True)
    trip_id = fields.Many2one('mg.transport.trip', check_company=True)

    @api.constrains('company_id', 'date_from', 'date_to', 'shipment_id', 'voyage_id', 'trip_id')
    def _check_selection(self):
        for wizard in self:
            if wizard.company_id not in self.env.companies:
                raise AccessError(_('Choose a company enabled for your user session.'))
            if wizard.date_from and wizard.date_to and wizard.date_from > wizard.date_to:
                raise ValidationError(_('The start date must precede the end date.'))
            for field_name in ('shipment_id', 'voyage_id', 'trip_id'):
                target = wizard[field_name]
                if target:
                    target.check_access('read')
                    if target.company_id != wizard.company_id:
                        raise ValidationError(_('The selected operation belongs to a different company.'))

    def action_open_report(self):
        self.ensure_one()
        self.check_access('read')
        self._check_selection()
        self.env['account.move.line'].check_access('read')
        domain = [
            ('company_id', '=', self.company_id.id),
            ('parent_state', '=', 'posted'),
            ('account_id.account_type', 'in', PNL_TYPES),
            '|', '|', ('mg_shipment_id', '!=', False),
            ('mg_voyage_id', '!=', False), ('mg_trip_id', '!=', False),
        ]
        for field_name in ('shipment_id', 'voyage_id', 'trip_id'):
            if self[field_name]:
                domain.append(('mg_' + field_name, '=', self[field_name].id))
        if self.date_from:
            domain.append(('date', '>=', self.date_from))
        if self.date_to:
            domain.append(('date', '<=', self.date_to))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Posted Logistics Profitability — %s', self.company_id.name),
            'res_model': 'account.move.line',
            'view_mode': 'pivot,list,graph',
            'views': [(self.env.ref('mg_logistics_accounting.view_profitability_pivot').id, 'pivot'),
                      (self.env.ref('mg_logistics_accounting.view_profitability_list').id, 'list'),
                      (self.env.ref('mg_logistics_accounting.view_profitability_graph').id, 'graph')],
            'domain': domain,
            'context': {'create': False, 'edit': False, 'delete': False},
        }
