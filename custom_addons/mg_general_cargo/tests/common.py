"""Synthetic customer cargo on retained native shipment/voyage identities."""
from odoo import fields
from odoo.addons.mg_voyage_control.tests.common import VoyageFixture


class CargoFixture(VoyageFixture):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.hold, cls.hold_b = cls.env['mg.vessel.hold'].create([
            {'vessel_id': cls.vessel.id, 'name': 'SP06 hold A', 'code': 'SP06-HOLD-A',
             'source_reference': 'Synthetic SP06 approved technical plan A',
             'maximum_weight_t': 1000, 'volume_m3': 2000, 'tank_top_t_m2': 20},
            {'vessel_id': cls.vessel_b.id, 'name': 'SP06 hold B', 'code': 'SP06-HOLD-B',
             'source_reference': 'Synthetic SP06 approved technical plan B',
             'maximum_weight_t': 1000, 'volume_m3': 2000, 'tank_top_t_m2': 20},
        ])

    def _cargo_shipment(self, user=None, **extra):
        values = {'company_id': self.company.id, 'partner_id': self.customer.id,
                  'shipper_id': self.customer.id, 'consignee_id': self.customer.id,
                  'origin_id': self.origin.id, 'destination_id': self.destination.id,
                  'maritime_cargo': True, 'stowage_plan_reference': 'SP06 synthetic approved cargo plan'}
        values.update(extra)
        shipment = self._as(self.env['mg.shipment'], user).create(values)
        self._as(self.env['mg.shipment.line'], user).create({
            'shipment_id': shipment.id, 'name': 'SP06 customer-owned general cargo',
            'quantity': 20, 'uom_id': self.env.ref('uom.product_uom_unit').id,
            'gross_weight': 100000, 'net_weight_kg': 98000,
            'volume': 120, 'package_count': 20})
        return shipment

    def _allocation(self, voyage, shipment=None, user=None, **extra):
        shipment = self._cargo_shipment(user=user) if shipment is None else shipment
        values = {'voyage_id': voyage.id, 'company_id': voyage.company_id.id,
                  'shipment_id': shipment.id, 'shipment_line_id': shipment.line_ids[:1].id,
                  'description': 'SP06 customer cargo stowage allocation',
                  'weight_tonnes': 100, 'volume_m3': 120, 'planned_package_count': 20,
                  'hold_id': (self.hold if voyage.vessel_id == self.vessel else self.hold_b).id,
                  'stowage_reference': 'SP06 explicit approved stowage plan'}
        values.update(extra)
        return self._as(self.env['mg.voyage.cargo'], user).create(values)

    def _cargo_voyage(self, shipment=None, user=None, **extra):
        voyage = self._voyage(with_cargo=False, user=user, **extra)
        self._allocation(voyage, shipment=shipment, user=user)
        return voyage

    def _package(self, shipment, user=None, **extra):
        values = {'shipment_line_id': shipment.line_ids[:1].id, 'reference': 'SP06-PACKAGE-1',
                  'piece_count': 1, 'gross_weight_kg': 5000, 'net_weight_kg': 4900,
                  'volume_m3': 6}
        values.update(extra)
        return self._as(self.env['mg.cargo.package'], user).create(values)

    def _tally(self, cargo, user=None, **extra):
        values = {'cargo_id': cargo.id, 'occurred_at': fields.Datetime.now(),
                  'event_type': 'loading', 'weight_tonnes': 25, 'package_count': 5,
                  'remarks': 'Synthetic SP06 cargo observation'}
        values.update(extra)
        return self._as(self.env['mg.cargo.tally'], user).create(values)

    def _survey(self, cargo, user=None, **extra):
        values = {'cargo_id': cargo.id, 'occurred_at': fields.Datetime.now(),
                  'survey_type': 'condition', 'reference': 'SP06 survey reference',
                  'description': 'Synthetic cargo condition observation'}
        values.update(extra)
        return self._as(self.env['mg.cargo.survey'], user).create(values)
