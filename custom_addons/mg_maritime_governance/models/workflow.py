from math import isfinite

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class ApprovalContext(models.AbstractModel):
    _inherit = 'mg.approval.mixin'

    approval_department_id = fields.Many2one('hr.department', check_company=True, tracking=True)
    approval_risk_level = fields.Selection([('low', 'Low'), ('normal', 'Normal'), ('high', 'High')],
                                            default='normal', required=True, tracking=True)
    approval_budget_reference = fields.Char(tracking=True,
        help='Scope identifier only. A budget balance/control engine belongs to the treasury phase.')
    approval_voyage_id = fields.Many2one('mg.voyage', check_company=True, ondelete='restrict')

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {'approval_department_id',
            'approval_risk_level', 'approval_budget_reference', 'approval_voyage_id'}


class Voyage(models.Model):
    _inherit = 'mg.voyage'

    def action_financial_review(self):
        self._require_approved()
        return super().action_financial_review()

    def action_close(self):
        self._require_approved()
        return super().action_close()

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {'analytic_account_id', 'leg_ids', 'cargo_ids'}

    def _approval_child_fields(self, field_name):
        if field_name == 'leg_ids':
            return {'sequence', 'origin_id', 'destination_id', 'planned_start', 'planned_end', 'distance_nm', 'company_id'}
        if field_name == 'cargo_ids':
            return {'shipment_id', 'description', 'weight_tonnes', 'volume_m3', 'company_id'}
        return super()._approval_child_fields(field_name)


class VoyageChild(models.AbstractModel):
    _inherit = 'mg.voyage.child.mixin'

    @api.model_create_multi
    def create(self, vals_list):
        if self._mg_configuration:
            parents = self.env['mg.voyage']
            for values in vals_list:
                parent_id = values.get('voyage_id') or self.env.context.get('default_voyage_id')
                if parent_id:
                    parents |= self.env['mg.voyage'].browse(parent_id)
            parents._approval_touch_content()
        return super().create(vals_list)

    def write(self, values):
        if self._mg_touches_configuration(values):
            self.voyage_id._approval_touch_content()
        return super().write(values)

    def unlink(self):
        if self._mg_configuration:
            self.voyage_id._approval_touch_content()
        return super().unlink()


class VoyageLeg(models.Model):
    _inherit = 'mg.voyage.leg'

    @api.constrains('distance_nm')
    def _check_finite_distance(self):
        if any(not isfinite(leg.distance_nm) for leg in self):
            raise ValidationError(_('Leg distance must be finite.'))


class VoyageCargo(models.Model):
    _inherit = 'mg.voyage.cargo'

    @api.constrains('weight_tonnes', 'volume_m3')
    def _check_finite_cargo(self):
        if any(not isfinite(cargo.weight_tonnes) or not isfinite(cargo.volume_m3) for cargo in self):
            raise ValidationError(_('Cargo quantities must be finite.'))
