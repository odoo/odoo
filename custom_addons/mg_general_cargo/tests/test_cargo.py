"""Source identity, physical planning limits and reverse-reference integrity."""
from datetime import timedelta
from unittest.mock import patch

from psycopg2 import IntegrityError
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

from .common import CargoFixture


@tagged('post_install', '-at_install')
class TestGeneralCargoPlanning(CargoFixture, TransactionCase):
    def test_retained_shipment_line_and_allocation_are_customer_cargo_not_stock_assets(self):
        stock_before = self.env['stock.move'].search_count([('company_id', '=', self.company.id)])
        accounting_before = self.env['account.move'].search_count([('company_id', '=', self.company.id)])
        shipment = self._cargo_shipment()
        package = self._package(shipment)
        voyage = self._cargo_voyage(shipment=shipment)
        cargo = voyage.cargo_ids
        self.assertEqual(cargo._name, 'mg.voyage.cargo')
        self.assertEqual(cargo.shipment_id, shipment)
        self.assertEqual(cargo.shipment_line_id, shipment.line_ids)
        self.assertEqual(package.shipment_id, shipment)
        self.assertEqual(package.company_id, shipment.company_id)
        self.assertEqual(cargo.vessel_id, voyage.vessel_id)
        self.assertEqual(shipment.total_weight, 100000)
        self.assertEqual(cargo.weight_tonnes, 100)
        self.assertEqual(cargo.display_name, cargo.description)
        self.assertEqual(package.display_name, package.reference)
        self.assertEqual(self.env['stock.move'].search_count([('company_id', '=', self.company.id)]), stock_before)
        self.assertEqual(self.env['account.move'].search_count([('company_id', '=', self.company.id)]), accounting_before)

    def test_new_detailed_cargo_does_not_reclassify_unmanaged_legacy_shipments(self):
        legacy = self.shipment
        voyage = self._voyage()
        self.assertFalse(legacy.maritime_cargo)
        self.assertFalse(voyage.cargo_ids.shipment_line_id)
        self.assertFalse(voyage.cargo_ids.hold_id)
        self.assertEqual(voyage.cargo_ids._mg_cargo_readiness_errors(), [])
        self._ready(voyage)
        self.assertFalse(legacy.maritime_cargo)

    def test_native_package_type_reuses_company_consistent_reference(self):
        shipment = self._cargo_shipment()
        package_type = self.env['stock.package.type'].create({
            'name': 'SP06 native reusable package type', 'company_id': self.company.id})
        shipment.line_ids.write({'package_type_id': package_type.id})
        self.assertEqual(shipment.line_ids.package_type_id, package_type)
        foreign = self.env['stock.package.type'].create({
            'name': 'SP06 other legal entity package type', 'company_id': self.foreign_company.id})
        with self.assertRaises(UserError), self.cr.savepoint():
            shipment.line_ids.write({'package_type_id': foreign.id})

    def test_cargo_measurements_reject_nonfinite_and_net_above_gross(self):
        line = self._cargo_shipment().line_ids
        for field in ('gross_weight', 'net_weight_kg', 'volume', 'length_m', 'width_m', 'height_m', 'stowage_factor'):
            for invalid in (float('nan'), float('inf'), -1):
                with self.subTest(field=field, invalid=invalid):
                    with self.assertRaises(ValidationError), self.cr.savepoint():
                        line.write({field: invalid})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            line.write({'net_weight_kg': 100001})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            line.write({'package_count': -1})

    def test_packages_are_bounded_by_their_source_line_and_keep_bindings(self):
        shipment = self._cargo_shipment()
        package = self._package(shipment)
        for values in ({'gross_weight_kg': 100001}, {'volume_m3': 121},
                       {'piece_count': 21}, {'net_weight_kg': 5001}):
            with self.subTest(values=values):
                with self.assertRaises(ValidationError), self.cr.savepoint():
                    package.write(values)
        for field in ('shipment_line_id', 'shipment_id', 'company_id'):
            with self.assertRaises(AccessError), self.cr.savepoint():
                package.write({field: package[field].id})
        with self.assertRaises(IntegrityError), self.cr.savepoint(), mute_logger('odoo.sql_db'):
            self._package(shipment)

    def test_package_and_allocation_sources_must_match_company_and_parent(self):
        shipment = self._cargo_shipment()
        other = self._cargo_shipment()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._package(shipment, shipment_id=other.id)
        voyage = self._voyage(with_cargo=False)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._allocation(voyage, shipment=shipment, shipment_line_id=other.line_ids.id)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._allocation(voyage, shipment=shipment, hold_id=self.hold_b.id)
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._allocation(voyage, shipment=shipment, company_id=self.foreign_company.id)

    def test_line_plan_limits_use_kilograms_to_tonnes_without_double_allocation(self):
        shipment = self._cargo_shipment()
        voyage = self._voyage(with_cargo=False)
        first = self._allocation(voyage, shipment=shipment, weight_tonnes=60,
            volume_m3=72, planned_package_count=12)
        second = self._allocation(voyage, shipment=shipment, weight_tonnes=40,
            volume_m3=48, planned_package_count=8)
        self.assertEqual(sum(voyage.cargo_ids.mapped('weight_tonnes')), 100)
        self.assertEqual(sum(voyage.cargo_ids.mapped('planned_package_count')), 20)
        for values in ({'weight_tonnes': 40.01}, {'volume_m3': 48.01}, {'planned_package_count': 9}):
            with self.subTest(values=values):
                with self.assertRaises(ValidationError), self.cr.savepoint():
                    second.write(values)
        self.assertEqual(first.weight_tonnes + second.weight_tonnes, 100)
        self.assertEqual(shipment.line_ids.gross_weight, 100000)

    def test_sequential_voyages_may_carry_the_same_cargo_without_global_double_counting(self):
        shipment = self._cargo_shipment()
        first = self._cargo_voyage(shipment=shipment)
        second = self._cargo_voyage(shipment=shipment,
            planned_start=first.planned_end,
            planned_end=first.planned_end + timedelta(days=2))
        self.assertEqual(first.cargo_ids.shipment_line_id, second.cargo_ids.shipment_line_id)
        self.assertEqual(first.cargo_ids.weight_tonnes, 100)
        self.assertEqual(second.cargo_ids.weight_tonnes, 100)
        self.assertEqual(shipment.total_weight, 100000)

    def test_hold_capacity_applies_across_distinct_source_shipments(self):
        self._as(self.hold, self.manager).write({'maximum_weight_t': 150, 'volume_m3': 200})
        voyage = self._cargo_voyage()
        other_shipment = self._cargo_shipment()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._allocation(voyage, shipment=other_shipment, weight_tonnes=51,
                volume_m3=40, planned_package_count=10)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._allocation(voyage, shipment=other_shipment, weight_tonnes=40,
                volume_m3=81, planned_package_count=10)
        self._allocation(voyage, shipment=other_shipment, weight_tonnes=40,
            volume_m3=40, planned_package_count=10)
        self.assertEqual(sum(voyage.cargo_ids.mapped('weight_tonnes')), 140)

    def test_reverse_source_edits_revalidate_existing_allocation_limits(self):
        voyage = self._cargo_voyage()
        line = voyage.cargo_ids.shipment_line_id
        with self.assertRaises(ValidationError), self.cr.savepoint():
            line.write({'gross_weight': 99000})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            line.write({'package_count': 19})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._as(self.hold, self.manager).write({'maximum_weight_t': 99})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._as(self.hold, self.manager).write({'volume_m3': 119})
        self.assertEqual(self.hold.maximum_weight_t, 1000)
        self.assertEqual(self.hold.volume_m3, 2000)

    def test_technical_hatch_binding_and_reverse_capacity_are_retained(self):
        hatch = self.env['mg.vessel.hatch'].create({'vessel_id': self.vessel.id,
            'hold_id': self.hold.id, 'name': 'SP06 hatch', 'code': 'SP06-HATCH',
            'source_reference': 'SP06 synthetic hatch plan', 'length_m': 12, 'width_m': 8})
        second_hold = self.env['mg.vessel.hold'].create({'vessel_id': self.vessel.id,
            'name': 'SP06 second hold', 'code': 'SP06-SECOND-HOLD',
            'source_reference': 'SP06 synthetic second hold plan', 'maximum_weight_t': 1000})
        voyage = self._cargo_voyage()
        voyage.cargo_ids.write({'hatch_id': hatch.id})
        with self.assertRaises(UserError), self.cr.savepoint():
            hatch.write({'hold_id': second_hold.id})
        self._approve(voyage)
        with self.assertRaises(UserError), self.cr.savepoint():
            hatch.write({'length_m': 10})
        with self.assertRaises(UserError), self.cr.savepoint():
            self._as(self.hold, self.manager).write({'maximum_weight_t': 900})

    def test_managed_readiness_requires_explicit_source_hold_and_known_limits(self):
        shipment = self._cargo_shipment(stowage_plan_reference=False)
        voyage = self._voyage(with_cargo=False)
        cargo = self._allocation(voyage, shipment=shipment,
            shipment_line_id=False, hold_id=False, stowage_reference=False)
        self.assertTrue(cargo._mg_cargo_readiness_errors())
        cargo.write({'shipment_line_id': shipment.line_ids.id, 'hold_id': self.hold.id,
            'stowage_reference': 'SP06 authorized plan reference'})
        self._as(self.hold, self.manager).write({'maximum_weight_t': 0, 'volume_m3': 0})
        self.assertTrue(any('weight' in text for text in cargo._mg_cargo_readiness_errors()))
        self._as(self.hold, self.manager).write({'maximum_weight_t': 1000, 'volume_m3': 2000})
        self.assertEqual(cargo._mg_cargo_readiness_errors(), [])
        self._ready(voyage)

    def test_committed_voyage_freezes_reverse_cargo_terms_packages_and_reference(self):
        shipment = self._cargo_shipment()
        package = self._package(shipment)
        voyage = self._cargo_voyage(shipment=shipment)
        self.assertFalse(shipment.maritime_planning_locked)
        self._approve(voyage)
        self.assertTrue(shipment.maritime_planning_locked)
        for record, values in ((shipment, {'reference': 'Altered reference'}),
                (shipment, {'freight_terms': 'Altered freight terms'}),
                (shipment.line_ids, {'handling_instructions': 'Altered handling'}),
                (package, {'marks': 'Altered package marks'})):
            with self.subTest(model=record._name):
                with self.assertRaises(UserError), self.cr.savepoint():
                    record.write(values)
        self.assertTrue(voyage.approval_valid)

    def test_new_allocation_on_another_voyage_does_not_edit_committed_source_terms(self):
        shipment = self._cargo_shipment()
        first = self._approve(self._cargo_voyage(shipment=shipment))
        digest = first.approval_snapshot_hash
        second = self._cargo_voyage(shipment=shipment,
            planned_start=first.planned_end,
            planned_end=first.planned_end + timedelta(days=2))
        self.assertEqual(second.cargo_ids.shipment_id, shipment)
        self.assertEqual(first.approval_snapshot_hash, digest)
        self.assertTrue(first.approval_valid)

    def test_observation_relations_and_computed_actuals_cannot_be_user_payload(self):
        voyage = self._cargo_voyage()
        cargo = voyage.cargo_ids
        for field in ('tally_ids', 'survey_ids', 'has_filed_tally', 'loaded_weight_tonnes',
                'discharged_weight_tonnes', 'onboard_weight_tonnes',
                'loaded_package_count', 'discharged_package_count', 'onboard_package_count'):
            value = [] if field.endswith('_ids') else 1
            with self.subTest(field=field):
                with self.assertRaises(AccessError), self.cr.savepoint():
                    cargo.write({field: value})
                with self.assertRaises(AccessError), self.cr.savepoint():
                    self._allocation(voyage, **{field: value})
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._as(self.env['mg.voyage.cargo']).with_context(default_loaded_weight_tonnes=100).create({
                'voyage_id': voyage.id, 'shipment_id': cargo.shipment_id.id,
                'description': 'Forged context totals', 'weight_tonnes': 1})

    def test_draft_observations_retain_allocation_context_until_they_are_removed(self):
        voyage = self._cargo_voyage()
        cargo = voyage.cargo_ids
        tally = self._tally(cargo)
        with self.assertRaises(UserError), self.cr.savepoint():
            cargo.write({'stowage_reference': 'Changed after observed draft'})
        tally.unlink()
        cargo.write({'stowage_reference': 'Authorized replanned reference'})
        self.assertEqual(cargo.stowage_reference, 'Authorized replanned reference')

    def test_operational_shipment_reference_is_stable_and_sequence_fails_closed(self):
        shipment = self._cargo_shipment()
        original = shipment.name
        with self.assertRaises(UserError), self.cr.savepoint():
            shipment.write({'name': 'FORGED-IDENTITY'})
        self.assertEqual(shipment.name, original)
        with patch.object(type(self.env['ir.sequence']), 'next_by_code', return_value=False):
            with self.assertRaises(UserError), self.cr.savepoint():
                self._cargo_shipment()

    def test_native_source_drilldowns_use_real_retained_ids_and_actor_scope(self):
        shipment = self._cargo_shipment()
        self._package(shipment)
        voyage = self._cargo_voyage(shipment=shipment)
        allocations = shipment.action_cargo_allocations()
        packages = shipment.action_cargo_packages()
        self.assertEqual(allocations['res_model'], 'mg.voyage.cargo')
        self.assertEqual(packages['res_model'], 'mg.cargo.package')
        self.assertEqual(self._as(self.env['mg.voyage.cargo']).search(allocations['domain']), voyage.cargo_ids)
        self.assertEqual(self._as(self.env['mg.cargo.package']).search(packages['domain']).shipment_id, shipment)

    def test_dangerous_cargo_readiness_requires_explicit_identification_and_class(self):
        voyage = self._cargo_voyage()
        line = voyage.cargo_ids.shipment_line_id
        line.write({'hazardous': True})
        self.assertTrue(any('Dangerous' in text for text in voyage.cargo_ids._mg_cargo_readiness_errors()))
        line.write({'un_number': '1234', 'dg_class': '3'})
        self.assertEqual(voyage.cargo_ids._mg_cargo_readiness_errors(), [])

    def test_optional_cargo_fixture_is_independent_but_conflicting_voyage_anchor_fails(self):
        first_fixture = self._fixture()
        second_fixture = self._fixture()
        shipment = self._cargo_shipment(fixture_id=first_fixture.id)
        unanchored = self._cargo_voyage(shipment=shipment)
        self.assertFalse(unanchored.fixture_id)
        self.assertEqual(unanchored.cargo_ids.shipment_id.fixture_id, first_fixture)
        voyage = self._voyage(with_cargo=False, fixture_id=second_fixture.id)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._allocation(voyage, shipment=shipment)

    def test_rebinding_touches_both_sources_and_enforces_destination_bounds(self):
        source = self._cargo_shipment()
        destination = self._cargo_shipment()
        cargo = self._cargo_voyage(shipment=source).cargo_ids
        before_source = source.operation_revision
        before_destination = destination.operation_revision
        cargo.write({'shipment_id': destination.id,
                     'shipment_line_id': destination.line_ids.id})
        self.assertGreater(source.operation_revision, before_source)
        self.assertGreater(destination.operation_revision, before_destination)
        self.assertEqual(cargo.shipment_id, destination)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            destination.line_ids.write({'gross_weight': 99000})
        source.line_ids.write({'gross_weight': 99000})
        self.assertEqual(destination.line_ids.gross_weight, 100000)

    def test_unmanaged_source_cannot_bypass_detailed_cargo_readiness(self):
        shipment = self._cargo_shipment(maritime_cargo=False)
        voyage = self._voyage(with_cargo=False)
        hatch = self.env['mg.vessel.hatch'].create({'vessel_id': self.vessel.id,
            'hold_id': self.hold.id, 'name': 'Classification test hatch',
            'code': 'CLASS-HATCH', 'source_reference': 'Synthetic technical reference'})
        for detail in ({'shipment_line_id': shipment.line_ids.id},
                       {'hold_id': self.hold.id}, {'hatch_id': hatch.id},
                       {'planned_package_count': 1}, {'stowage_reference': 'Explicit plan'}):
            with self.subTest(detail=detail):
                values = {'shipment_line_id': False, 'hold_id': False,
                          'hatch_id': False, 'planned_package_count': 0,
                          'stowage_reference': False}
                values.update(detail)
                with self.assertRaises(ValidationError), self.cr.savepoint():
                    self._allocation(voyage, shipment=shipment, **values)
        legacy = self._allocation(voyage, shipment=shipment, shipment_line_id=False,
            hold_id=False, planned_package_count=0, stowage_reference=False)
        self.assertFalse(shipment.maritime_cargo)
        self.assertEqual(legacy._mg_cargo_readiness_errors(), [])

    def test_zero_planned_packages_does_not_mean_unlimited_customer_packages(self):
        shipment = self._cargo_shipment()
        shipment.line_ids.write({'package_count': 0})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._package(shipment)
        shipment.line_ids.write({'package_count': 1})
        self._package(shipment)

    def test_package_counts_reject_lossy_rpc_values_before_integer_coercion(self):
        shipment = self._cargo_shipment()
        line = shipment.line_ids
        package = self._package(shipment)
        cargo = self._cargo_voyage(shipment=shipment).cargo_ids
        for value in (1.5, True, float('nan'), float('inf'), '1.5'):
            for record, field in ((line, 'package_count'), (package, 'piece_count'),
                                  (cargo, 'planned_package_count')):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValidationError), self.cr.savepoint():
                        record.write({field: value})
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self._package(shipment, reference='LOSSY-PACKAGE', piece_count=value)
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self._allocation(cargo.voyage_id, shipment=shipment,
                    weight_tonnes=1, volume_m3=0, planned_package_count=value)
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self._as(self.env['mg.shipment.line']).create({
                    'shipment_id': shipment.id, 'name': 'Lossy count input',
                    'quantity': 1, 'uom_id': line.uom_id.id, 'package_count': value})

    def test_package_counts_accept_csv_integers_and_empty_planned_zero(self):
        shipment = self._cargo_shipment()
        line = shipment.line_ids
        line.write({'package_count': ' 20 '})
        package = self._package(shipment, piece_count='1')
        self.assertEqual(package.piece_count, 1)
        cargo = self._cargo_voyage(shipment=shipment).cargo_ids
        cargo.write({'planned_package_count': '20'})
        self.assertEqual(cargo.planned_package_count, 20)
        cargo.write({'planned_package_count': None})
        self.assertEqual(cargo.planned_package_count, 0)
        for value in (False, '', None):
            with self.subTest(value=value):
                cargo.write({'planned_package_count': value})
                self.assertEqual(cargo.planned_package_count, 0)
