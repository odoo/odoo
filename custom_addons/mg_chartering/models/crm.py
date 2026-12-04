"""Optional maritime scope on native CRM; ordinary CRM behavior stays native."""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError

GROUP = 'mg_logistics_core.group_logistics_user'


class Lead(models.Model):
    _inherit = 'crm.lead'
    mg_maritime_inquiry = fields.Boolean(string='Maritime Inquiry', groups=GROUP)
    mg_vessel_ids = fields.Many2many('mg.vessel', 'mg_crm_lead_vessel_rel',
        'lead_id', 'vessel_id', string='Maritime Vessel Scope', check_company=True, groups=GROUP)
    mg_charter_fixture_ids = fields.One2many('mg.charter.fixture', 'lead_id', groups=GROUP)
    fixture_count = fields.Integer(compute='_compute_mg_fixture_count', groups=GROUP)

    @api.depends('mg_charter_fixture_ids')
    @api.depends_context('uid', 'company')
    def _compute_mg_fixture_count(self):
        for lead in self:
            lead.fixture_count = self.env['mg.charter.fixture'].search_count([('lead_id', '=', lead.id)])

    def _mg_check_vessel_commands(self, commands):
        ids = set()
        for command in commands or []:
            if not isinstance(command, (list, tuple)) or not command or command[0] not in (3, 4, 5, 6):
                raise ValidationError(_('Link existing vessels maintained in the vessel register.'))
            if command[0] == 6: ids.update(command[2])
            elif command[0] == 4: ids.add(command[1])
        vessels = self.env['mg.vessel'].browse(ids).exists()
        if len(vessels) != len(ids): raise ValidationError(_('Select existing vessels.'))
        vessels.check_access('read')

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if 'mg_charter_fixture_ids' in values or 'fixture_count' in values:
                raise AccessError(_('Create maritime fixtures through the chartering desk.'))
            commands = values.get('mg_vessel_ids', self.env.context.get('default_mg_vessel_ids', []))
            marker = values.get('mg_maritime_inquiry', self.env.context.get('default_mg_maritime_inquiry', False))
            if commands: self._mg_check_vessel_commands(commands)
            if commands or marker:
                values['company_id'] = values.get('company_id') or self.env.company.id
        return super().create(vals_list)

    def write(self, values):
        if {'mg_charter_fixture_ids', 'fixture_count'} & values.keys():
            raise AccessError(_('Maintain fixture links through the chartering desk.'))
        if {'mg_vessel_ids', 'company_id', 'mg_maritime_inquiry'} & values.keys():
            self.check_access('write')
            self.lock_for_update()
            if 'mg_vessel_ids' in values: self._mg_check_vessel_commands(values['mg_vessel_ids'])
            if 'company_id' in values:
                # Existence metadata only: a native CRM user never receives
                # fixture names/terms through this classification query.
                bound = self.env['mg.charter.fixture'].sudo().search_count([('lead_id', 'in', self.ids)], limit=1)
                if bound and any(lead.company_id.id != values['company_id'] for lead in self):
                    raise ValidationError(_('An opportunity with maritime fixtures must remain in its legal entity.'))
        return super().write(values)

    @api.constrains('mg_vessel_ids', 'company_id', 'mg_maritime_inquiry')
    def _check_mg_company_scope(self):
        # Fixed scope/company IDs only: ordinary native CRM users need no
        # maritime field grants to preserve this server-side invariant.
        for lead in self.sudo().with_context(prefetch_fields=False):
            if (lead.mg_maritime_inquiry or lead.mg_vessel_ids) and not lead.company_id:
                raise ValidationError(_('A maritime opportunity requires an explicit legal entity.'))
            if any(vessel.company_id != lead.company_id for vessel in lead.mg_vessel_ids):
                raise ValidationError(_('Opportunity vessels must belong to its legal entity.'))

    def action_mg_charter_fixtures(self):
        self.ensure_one()
        self.check_access('read')
        self.env['mg.charter.fixture'].check_access('read')
        return {'type': 'ir.actions.act_window', 'name': _('Maritime Fixtures'),
            'res_model': 'mg.charter.fixture', 'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('lead_id', '=', self.id)], 'context': {'default_lead_id': self.id}}
