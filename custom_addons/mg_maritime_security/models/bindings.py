"""Authorize destination parents before changing a scoped relationship.

Odoo checks a record's write rule before writing it. That authorizes the old
parent, not a supplied destination parent. Company checks intentionally inspect
relations under sudo, so they do not establish destination vessel authority.
"""
from odoo import api, models


def check_targets(records, values_list, bindings, creating=False):
    """Check only explicitly changed/defaulted parent relations, without sudo."""
    bindings = {name: model for name, model in bindings.items() if name in records._fields}
    defaults = records.default_get(list(bindings)) if creating else {}
    for name, model in bindings.items():
        targets = records.env[model]
        for values in values_list:
            target_id = values.get(name, defaults.get(name))
            if target_id:
                targets |= records.env[model].browse(target_id)
        if targets:
            if model == 'maintenance.equipment':
                # Standard requests may refer to equipment the actor can read
                # without granting authority to edit that equipment. Add only
                # the maritime vessel authorization when the asset is marine.
                targets.check_access('read')
                vessels = targets.mapped('mg_vessel_id')
                if vessels:
                    vessels.check_access('write')
            else:
                targets.check_access('write')


class ApprovalSource(models.AbstractModel):
    _inherit = 'mg.approval.mixin'

    @api.model_create_multi
    def create(self, vals_list):
        check_targets(self, vals_list, {'vessel_id': 'mg.vessel', 'approval_voyage_id': 'mg.voyage'}, creating=True)
        return super().create(vals_list)

    def write(self, values):
        check_targets(self, [values], {'vessel_id': 'mg.vessel', 'approval_voyage_id': 'mg.voyage'})
        return super().write(values)


class Policy(models.Model):
    _inherit = 'mg.approval.policy'

    @api.model_create_multi
    def create(self, vals_list):
        check_targets(self, vals_list, {'vessel_id': 'mg.vessel', 'voyage_id': 'mg.voyage'}, creating=True)
        return super().create(vals_list)

    def write(self, values):
        check_targets(self, [values], {'vessel_id': 'mg.vessel', 'voyage_id': 'mg.voyage'})
        return super().write(values)


class Certificate(models.Model):
    _inherit = 'mg.vessel.certificate'

    @api.model_create_multi
    def create(self, vals_list):
        check_targets(self, vals_list, {'vessel_id': 'mg.vessel'}, creating=True)
        return super().create(vals_list)

    def write(self, values):
        check_targets(self, [values], {'vessel_id': 'mg.vessel'})
        return super().write(values)


class CrewAssignment(models.Model):
    _inherit = 'mg.vessel.crew.assignment'

    @api.model_create_multi
    def create(self, vals_list):
        check_targets(self, vals_list, {'vessel_id': 'mg.vessel'}, creating=True)
        return super().create(vals_list)

    def write(self, values):
        check_targets(self, [values], {'vessel_id': 'mg.vessel'})
        return super().write(values)


class CargoMaster(models.AbstractModel):
    _inherit = 'mg.vessel.cargo.master.mixin'

    @api.model_create_multi
    def create(self, vals_list):
        check_targets(self, vals_list, {'vessel_id': 'mg.vessel', 'hold_id': 'mg.vessel.hold',
            'equipment_id': 'maintenance.equipment'}, creating=True)
        return super().create(vals_list)

    def write(self, values):
        check_targets(self, [values], {'vessel_id': 'mg.vessel', 'hold_id': 'mg.vessel.hold',
            'equipment_id': 'maintenance.equipment'})
        return super().write(values)


class VoyageChild(models.AbstractModel):
    _inherit = 'mg.voyage.child.mixin'

    @api.model_create_multi
    def create(self, vals_list):
        check_targets(self, vals_list, {'voyage_id': 'mg.voyage'}, creating=True)
        return super().create(vals_list)

    def write(self, values):
        check_targets(self, [values], {'voyage_id': 'mg.voyage'})
        return super().write(values)


class Equipment(models.Model):
    _inherit = 'maintenance.equipment'

    @api.model_create_multi
    def create(self, vals_list):
        check_targets(self, vals_list, {'mg_vessel_id': 'mg.vessel'}, creating=True)
        return super().create(vals_list)

    def write(self, values):
        check_targets(self, [values], {'mg_vessel_id': 'mg.vessel'})
        return super().write(values)


class MaintenanceRequest(models.Model):
    _inherit = 'maintenance.request'

    @api.model_create_multi
    def create(self, vals_list):
        check_targets(self, vals_list, {'equipment_id': 'maintenance.equipment'}, creating=True)
        return super().create(vals_list)

    def write(self, values):
        check_targets(self, [values], {'equipment_id': 'maintenance.equipment'})
        return super().write(values)
