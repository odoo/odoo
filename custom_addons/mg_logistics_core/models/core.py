from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError


class CompanyMixin(models.AbstractModel):
    _name = 'mg.company.mixin'
    _description = 'MG Company Boundary'
    _check_company_auto = True

    company_id = fields.Many2one('res.company', required=True, index=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id')

    def _log_event(self, event, detail=''):
        """Narrow elevation: append metadata only, after caller's access check.

        Audit is intentionally not user-creatable and never stores medical,
        banking or document payloads. This is not a tamper-proof external log.
        """
        self.check_access('read')
        for rec in self:
            self.env['mg.audit.event'].sudo().create({
                'company_id': rec.company_id.id, 'res_model': rec._name,
                'res_id': rec.id, 'actor_id': self.env.uid,
                'event': event, 'detail': detail,
            })


class Location(models.Model):
    _name = 'mg.location'
    _inherit = ['mg.company.mixin']
    _description = 'Logistics Location'
    _order = 'name, id'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True, index=True)
    kind = fields.Selection([('port', 'Port'), ('warehouse', 'Warehouse'),
        ('border', 'Border Crossing'), ('terminal', 'Terminal'), ('city', 'City')],
        required=True, default='port')
    country_id = fields.Many2one('res.country', required=True)
    partner_id = fields.Many2one('res.partner', check_company=True)
    active = fields.Boolean(default=True)
    _code_unique = models.Constraint('unique(company_id, code)',
                                      'Location code must be unique per company.')


class ReferenceType(models.Model):
    _name = 'mg.reference.type'
    _inherit = ['mg.company.mixin']
    _description = 'Configurable Logistics Classification'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    kind = fields.Selection([(x, x.replace('_', ' ').title()) for x in
        ('vessel', 'cargo', 'container', 'equipment', 'rank', 'certificate',
         'permit', 'contract', 'service', 'cost', 'delay', 'cancellation', 'risk', 'incident')], required=True)
    active = fields.Boolean(default=True)
    _code_unique = models.Constraint('unique(company_id, kind, code)',
                                      'Classification code must be unique per company and kind.')


class AuditEvent(models.Model):
    _name = 'mg.audit.event'
    _inherit = ['mg.company.mixin']
    _description = 'Append-only Logistics Audit Event'
    _order = 'create_date desc, id desc'

    res_model = fields.Char(required=True, index=True)
    res_id = fields.Integer(required=True, index=True)
    actor_id = fields.Many2one('res.users', required=True, ondelete='restrict')
    event = fields.Char(required=True)
    detail = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(_('Audit events can only be appended by server workflows.'))
        return super().create(vals_list)

    def write(self, vals):
        raise AccessError(_('Audit events cannot be edited.'))

    @api.ondelete(at_uninstall=False)
    def _protect_audit(self):
        raise AccessError(_('Audit events cannot be deleted.'))
