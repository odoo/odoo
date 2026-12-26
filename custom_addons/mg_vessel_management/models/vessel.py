"""Vessel 360 reads existing operations through the original user's rights."""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError


class Vessel(models.Model):
    _inherit = 'mg.vessel'

    agreement_ids = fields.Many2many('mg.vessel.agreement', compute='_compute_360',
                                      string='Management Agreement Versions')
    agreement_count = fields.Integer(compute='_compute_360')
    voyage_count = fields.Integer(compute='_compute_360')
    cargo_allocation_count = fields.Integer(compute='_compute_360')
    marine_equipment_count = fields.Integer(compute='_compute_360')
    maintenance_request_count = fields.Integer(compute='_compute_360')
    current_crew_count = fields.Integer(compute='_compute_360')
    stock_location_count = fields.Integer(compute='_compute_360')
    can_read_agreements = fields.Boolean(compute='_compute_360')
    can_read_voyages = fields.Boolean(compute='_compute_360')
    can_read_cargo = fields.Boolean(compute='_compute_360')
    can_read_equipment = fields.Boolean(compute='_compute_360')
    can_read_maintenance = fields.Boolean(compute='_compute_360')
    can_read_crew = fields.Boolean(compute='_compute_360')
    can_read_stock = fields.Boolean(compute='_compute_360')
    can_read_analytic = fields.Boolean(compute='_compute_360')
    _mmsi_unique = models.Constraint('UNIQUE(mmsi)', 'This MMSI is already assigned to a vessel.')

    @api.depends_context('uid', 'company')
    @api.depends('stock_location_id', 'analytic_account_id')
    def _compute_360(self):
        models_by_flag = {
            'agreements': 'mg.vessel.agreement', 'voyages': 'mg.voyage',
            'cargo': 'mg.voyage.cargo', 'equipment': 'maintenance.equipment',
            'maintenance': 'maintenance.request', 'crew': 'mg.vessel.crew.assignment',
            'stock': 'stock.location', 'analytic': 'account.analytic.line',
        }
        readable = {key: self.env[model].has_access('read') for key, model in models_by_flag.items()}
        today = fields.Date.today()
        for vessel in self:
            vessel.check_access('read')
            for key, value in readable.items():
                vessel['can_read_' + key] = value
            agreements = self.env['mg.vessel.agreement'].search([
                ('vessel_ids', 'in', vessel.ids), ('company_id', '=', vessel.company_id.id)
            ]) if readable['agreements'] else self.env['mg.vessel.agreement']
            vessel.agreement_ids = agreements
            vessel.agreement_count = len(agreements)
            for flag, model, field, relation in (
                ('voyages', 'mg.voyage', 'voyage_count', 'vessel_id'),
                ('cargo', 'mg.voyage.cargo', 'cargo_allocation_count', 'voyage_id.vessel_id'),
                ('equipment', 'maintenance.equipment', 'marine_equipment_count', 'mg_vessel_id'),
                ('maintenance', 'maintenance.request', 'maintenance_request_count', 'equipment_id.mg_vessel_id'),
            ):
                vessel[field] = self.env[model].search_count([
                    (relation, '=', vessel.id), ('company_id', '=', vessel.company_id.id)
                ]) if readable[flag] else 0
            vessel.current_crew_count = self.env['mg.vessel.crew.assignment'].search_count([
                ('vessel_id', '=', vessel.id), ('date_start', '<=', today),
                '|', ('date_end', '=', False), ('date_end', '>=', today)
            ]) if readable['crew'] else 0
            vessel.stock_location_count = self.env['stock.location'].search_count([
                ('id', 'child_of', vessel.stock_location_id.id),
                ('company_id', 'in', [False, vessel.company_id.id])
            ]) if readable['stock'] and vessel.stock_location_id else 0

    def _vessel_360_action(self, model, title, domain, defaults=None):
        self.ensure_one()
        self.check_access('read')
        if not self.env[model].has_access('read'):
            raise AccessError(_('You need the standard application permissions to open this register.'))
        return {'type': 'ir.actions.act_window', 'name': title, 'res_model': model,
                'view_mode': 'list,form', 'views': [(False, 'list'), (False, 'form')],
                'domain': domain,
                'context': dict(defaults or {}, default_company_id=self.company_id.id)}

    def action_agreements(self):
        return self._vessel_360_action('mg.vessel.agreement', _('Vessel Management Agreements'),
            [('vessel_ids', 'in', self.ids), ('company_id', '=', self.company_id.id)],
            {'default_vessel_ids': [(6, 0, self.ids)]})

    def action_voyages(self):
        return self._vessel_360_action('mg.voyage', _('Vessel Voyages'),
            [('vessel_id', '=', self.id)], {'default_vessel_id': self.id})

    def action_cargo_allocations(self):
        return self._vessel_360_action('mg.voyage.cargo', _('Vessel Cargo Allocations'),
            [('voyage_id.vessel_id', '=', self.id)])

    def action_marine_equipment(self):
        return self._vessel_360_action('maintenance.equipment', _('Vessel Equipment'),
            [('mg_vessel_id', '=', self.id)], {'default_mg_vessel_id': self.id})

    def action_maintenance_requests(self):
        return self._vessel_360_action('maintenance.request', _('Vessel Maintenance'),
            [('equipment_id.mg_vessel_id', '=', self.id)])

    def action_current_crew(self):
        today = fields.Date.today()
        return self._vessel_360_action('mg.vessel.crew.assignment', _('Current Crew Assignments'),
            [('vessel_id', '=', self.id), ('date_start', '<=', today),
             '|', ('date_end', '=', False), ('date_end', '>=', today)], {'default_vessel_id': self.id})

    def action_stock_locations(self):
        self.ensure_one()
        self.check_access('read')
        if not self.stock_location_id:
            raise UserError(_('Configure the vessel store root location first.'))
        self.stock_location_id.check_access('read')
        return self._vessel_360_action('stock.location', _('Vessel Store Locations'),
            [('id', 'child_of', self.stock_location_id.id),
             ('company_id', 'in', [False, self.company_id.id])])

    def action_analytic_entries(self):
        self.ensure_one()
        self.check_access('read')
        if not self.analytic_account_id:
            raise UserError(_('Configure the vessel analytic account first.'))
        self.analytic_account_id.check_access('read')
        # Odoo19's native search field covers every analytic plan, including
        # generated plan columns; it does not assume the primary account_id.
        return self._vessel_360_action('account.analytic.line', _('Vessel Analytic Entries'),
            [('auto_account_id', '=', self.analytic_account_id.id), ('company_id', '=', self.company_id.id)],
            {'analytic_plan_id': self.analytic_account_id.plan_id.id})

    def action_operating_history(self):
        return self._vessel_360_action('mg.vessel.history', _('Vessel Operating History'),
                                      [('vessel_id', '=', self.id)])

    def _history_tracked_fields(self):
        return super()._history_tracked_fields() | {
            'beneficial_owner_id', 'ism_company_id', 'technical_condition',
            'technical_reference', 'classification_society_id', 'registry_port_id',
        }

    def write(self, values):
        result = super().write(values)
        if self._history_tracked_fields() & values.keys():
            # The inverse cache can append new history after older rows. Reload
            # the native descending chronology before a same-request web_read.
            self.invalidate_recordset(['history_ids'])
        return result

    @api.ondelete(at_uninstall=False)
    def _protect_agreement_vessels(self):
        # Existence-only check, fixed IDs, across hidden/archived agreement
        # versions. No contract payload or party is exposed by this guard.
        if self.env['mg.vessel.agreement'].sudo().with_context(active_test=False).search_count([
            ('vessel_ids', 'in', self.ids)], limit=1):
            raise UserError(_('Archive vessels referenced by management agreements.'))


class VesselHistory(models.Model):
    _inherit = 'mg.vessel.history'

    owner_id = fields.Many2one('res.partner', ondelete='restrict')
    operator_id = fields.Many2one('res.partner', ondelete='restrict')
    technical_manager_id = fields.Many2one('res.partner', ondelete='restrict')
    commercial_manager_id = fields.Many2one('res.partner', ondelete='restrict')
    flag_id = fields.Many2one('res.country', ondelete='restrict')
    beneficial_owner_id = fields.Many2one('res.partner', ondelete='restrict')
    ism_company_id = fields.Many2one('res.partner', ondelete='restrict')
    classification_society_id = fields.Many2one('res.partner', ondelete='restrict')
    registry_port_id = fields.Many2one('mg.location', ondelete='restrict')
    technical_condition = fields.Char()
    technical_reference = fields.Char()
