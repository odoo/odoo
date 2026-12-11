"""Additive cargo approval terms, readiness and completion boundaries."""
from odoo import models, _
from odoo.exceptions import UserError
from odoo.tools.float_utils import float_compare


CARGO_TERMS = frozenset({'shipment_line_id', 'hold_id', 'hatch_id',
                         'planned_package_count', 'stowage_reference'})


def _values(record, names):
    if not record:
        return False
    record.check_access('read')
    return {name: (record[name].id or False if record._fields[name].type == 'many2one'
                   else record[name]) for name in names}


class Voyage(models.Model):
    _inherit = 'mg.voyage'

    def _approval_child_fields(self, field_name):
        result = super()._approval_child_fields(field_name)
        return result | CARGO_TERMS if field_name == 'cargo_ids' else result

    def _mg_cargo_plan_payload(self):
        self.ensure_one()
        result = []
        for cargo in self.cargo_ids.sorted('id'):
            if not (cargo.shipment_id.maritime_cargo or any(cargo[name] for name in CARGO_TERMS)):
                continue
            shipment, line = cargo.shipment_id, cargo.shipment_line_id
            result.append({
                'allocation_id': cargo.id,
                'allocation_terms': _values(cargo, ('weight_tonnes', 'volume_m3',
                    'planned_package_count', 'stowage_reference', 'shipment_line_id',
                    'hold_id', 'hatch_id')),
                'source_shipment': _values(shipment, ('name', 'reference', 'maritime_cargo',
                    'partner_id', 'shipper_id', 'consignee_id', 'notify_party_id', 'fixture_id',
                    'origin_id', 'destination_id', 'freight_basis', 'freight_terms',
                    'customs_reference', 'stowage_plan_reference')),
                'source_line': _values(line, ('name', 'product_id', 'quantity', 'uom_id',
                    'gross_weight', 'net_weight_kg', 'volume', 'hazardous', 'un_number',
                    'dg_class', 'package_type_id', 'package_count', 'length_m', 'width_m',
                    'height_m', 'stowage_factor', 'handling_instructions', 'condition_notes')),
                'packages': [dict(id=package.id, **_values(package, ('reference',
                    'piece_count', 'gross_weight_kg', 'net_weight_kg', 'volume_m3',
                    'length_m', 'width_m', 'height_m')))
                    for package in line.package_ids.sorted('id')] if line else [],
                'technical_hold': _values(cargo.hold_id, ('code', 'vessel_id',
                    'source_reference', 'maximum_weight_t', 'volume_m3', 'tank_top_t_m2',
                    'length_m', 'width_m', 'height_m')),
                'technical_hatch': _values(cargo.hatch_id, ('code', 'hold_id',
                    'source_reference', 'length_m', 'width_m', 'maximum_load_t')),
            })
        return result

    def _approval_material_payload(self):
        payload = super()._approval_material_payload()
        sources = {cargo.id: cargo for cargo in self.cargo_ids}
        for item in payload.get('cargo_ids', []):
            cargo = sources[item['id']]
            # Preserve real pre-SP06 live authority when none of the newly
            # optional allocation terms existed. Never manufacture stowage.
            if not any(cargo[name] for name in CARGO_TERMS):
                for name in CARGO_TERMS:
                    item.pop(name, None)
        plan = self._mg_cargo_plan_payload()
        if plan:
            payload['mg_cargo_plan'] = plan
        return payload

    def _readiness_errors(self):
        errors = super()._readiness_errors()
        for cargo in self.cargo_ids:
            errors.extend(cargo._mg_cargo_readiness_errors())
        return errors

    def _mg_readiness_payload(self):
        payload = super()._mg_readiness_payload()
        plan = self._mg_cargo_plan_payload()
        if plan:
            payload['cargo_plan'] = plan
            payload['cargo_assessment_scope'] = (
                'Configured quantity/capacity/reference checks only; no stability, '
                'stress, lifting or statutory technical certification.')
        return payload

    def action_complete(self):
        self._mg_touch_operations()
        for voyage in self:
            for cargo in voyage.cargo_ids.filtered(lambda row: row.shipment_id.maritime_cargo):
                if (not cargo.has_filed_tally
                        or float_compare(cargo.onboard_weight_tonnes, 0, precision_digits=6) > 0
                        or cargo.onboard_package_count > 0):
                    raise UserError(_('Record loading and discharge for managed cargo before completing the voyage.'))
        # Operational completion does not mark a shipment delivered, invoice
        # its customer, recognize a claim or close native Accounting.
        return super().action_complete()
