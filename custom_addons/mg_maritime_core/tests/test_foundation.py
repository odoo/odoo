from psycopg2 import IntegrityError

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged, new_test_user
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestMaritimeFoundation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other_company = cls.env['res.company'].create({'name': 'Foundation Isolation Fixture'})
        cls.manager = new_test_user(cls.env, login='mms_foundation_manager',
            groups='mg_logistics_core.group_logistics_manager',
            company_id=cls.company.id, company_ids=[Command.set(cls.company.ids)])
        cls.operator = new_test_user(cls.env, login='mms_foundation_reader',
            groups='mg_logistics_core.group_logistics_user',
            company_id=cls.company.id, company_ids=[Command.set(cls.company.ids)])
        cls.vessel_type = cls.env['mg.vessel.type'].create({'name': 'General Cargo Test Type'})
        cls.vessel = cls.env['mg.vessel'].create({
            'name': 'Foundation Test Vessel', 'code': 'MMS-FOUNDATION',
            'vessel_type_id': cls.vessel_type.id,
        })
        cls.other_type = cls.env['mg.vessel.type'].with_company(cls.other_company).create({'name': 'Foreign Test Type'})
        cls.foreign_vessel = cls.env['mg.vessel'].with_company(cls.other_company).create({
            'name': 'Foreign Foundation Test Vessel', 'code': 'MMS-FOREIGN',
            'vessel_type_id': cls.other_type.id,
        })

    def _hold_values(self, **extra):
        return dict({'name': 'Hold One', 'code': 'H1', 'vessel_id': self.vessel.id,
                     'source_reference': 'TEST approved vessel plan reference',
                     'volume_m3': 1500, 'maximum_weight_t': 1200, 'tank_top_t_m2': 10}, **extra)

    def _hold(self, **extra):
        return self.env['mg.vessel.hold'].with_user(self.manager).create(self._hold_values(**extra))

    def test_company_profile_and_standard_identity(self):
        self.company.write({'mg_maritime_enabled': True, 'mg_maritime_role': 'group_management'})
        self.assertEqual(self.company.mg_maritime_role, 'group_management')
        self.assertFalse(self.other_company.mg_maritime_enabled)
        contact = self.env['res.partner'].create({
            'name': 'Technical Service Fixture', 'mg_is_technical_manager': True, 'mg_is_port_agent': True})
        self.vessel.write({'technical_manager_id': contact.id, 'ism_company_id': contact.id})
        self.assertEqual(self.vessel.ism_company_id, contact)
        self.assertEqual(self.vessel.technical_manager_id._name, 'res.partner')
        self.assertEqual(self.env.ref('mg_vessel.vessel_form').model, 'mg.vessel')
        self.assertEqual(self.env.ref('mg_voyage.action_voyages').res_model, 'mg.voyage')

    def test_unlocode_and_terminal_consistency(self):
        port = self.env['mg.location'].create({
            'name': 'Port Fixture', 'code': 'MMS-PORT', 'country_id': self.env.ref('base.tr').id,
            'kind': 'port', 'unlocode': 'tr ist', 'maritime_timezone': 'Europe/Istanbul'})
        self.assertEqual(port.unlocode, 'TRIST')
        terminal = self.env['mg.location'].create({
            'name': 'Terminal Fixture', 'code': 'MMS-TERMINAL', 'country_id': port.country_id.id,
            'kind': 'terminal', 'parent_port_id': port.id})
        self.assertEqual(terminal.parent_port_id, port)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            port.write({'unlocode': 'MYKUL'})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            port.write({'unlocode': 'TRI01'})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            terminal.write({'kind': 'city'})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            port.write({'kind': 'city'})

    def test_unique_master_identifiers(self):
        self._hold()
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self._hold(name='Duplicate Hold')
        values = {'name': 'First Port Fixture', 'code': 'MMS-P1',
                  'country_id': self.env.ref('base.tr').id, 'unlocode': 'TRIST'}
        self.env['mg.location'].create(values)
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self.env['mg.location'].create(dict(values, name='Second Port Fixture', code='MMS-P2'))

    def test_vessel_cargo_equipment_and_smart_buttons(self):
        hold = self._hold()
        hatch = self.env['mg.vessel.hatch'].with_user(self.manager).create({
            'name': 'Hatch One', 'code': 'HT1', 'vessel_id': self.vessel.id, 'hold_id': hold.id,
            'source_reference': 'TEST hatch plan', 'length_m': 15, 'width_m': 10})
        crane = self.env['mg.vessel.crane'].with_user(self.manager).create({
            'name': 'Crane One', 'code': 'CR1', 'vessel_id': self.vessel.id,
            'source_reference': 'TEST crane manual', 'safe_working_load_t': 30, 'maximum_outreach_m': 20})
        self.assertEqual(hold.company_id, self.vessel.company_id)
        self.assertEqual(hatch.company_id, self.vessel.company_id)
        self.assertEqual(crane.company_id, self.vessel.company_id)
        self.assertEqual((self.vessel.hold_count, self.vessel.hatch_count, self.vessel.crane_count), (1, 1, 1))
        self.assertEqual(self.vessel.action_holds()['domain'], [('vessel_id', '=', self.vessel.id)])
        self.assertEqual(self.vessel.action_hatches()['res_model'], 'mg.vessel.hatch')
        self.assertEqual(self.vessel.action_cranes()['res_model'], 'mg.vessel.crane')
        with self.assertRaises(UserError):
            self.vessel.unlink()

    def test_nonfinite_and_negative_capacities_rejected(self):
        hold = self._hold()
        for invalid in (-1, float('nan'), float('inf')):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValidationError), self.cr.savepoint():
                    hold.write({'maximum_weight_t': invalid})
                with self.assertRaises(ValidationError), self.cr.savepoint():
                    self.vessel.write({'bale_capacity_m3': invalid})

    def test_company_isolation_and_context_forgery(self):
        foreign = self.env['mg.vessel.hold'].create(self._hold_values(vessel_id=self.foreign_vessel.id))
        with self.assertRaises(AccessError):
            foreign.with_user(self.manager).read(['name'])
        with self.assertRaises(AccessError):
            self.env['mg.vessel.hold'].with_user(self.manager).with_context(
                default_vessel_id=self.foreign_vessel.id).create({
                    'name': 'Forged Foreign Hold', 'code': 'FORGED', 'source_reference': 'TEST'})
        with self.assertRaises(AccessError):
            self._hold(company_id=self.other_company.id)
        hold = self.env['mg.vessel.hold'].with_user(self.manager).with_context(
            default_vessel_id=self.vessel.id, default_company_id=self.other_company.id).create({
                'name': 'Safe Context Hold', 'code': 'CTX', 'source_reference': 'TEST'})
        self.assertEqual(hold.company_id, self.company)
        with self.assertRaises(AccessError):
            hold.write({'company_id': self.other_company.id})
        with self.assertRaises(UserError):
            hold.write({'vessel_id': self.foreign_vessel.id})
        with self.assertRaises(AccessError):
            hold.with_user(self.operator).write({'volume_m3': 500})

    def test_hatch_hold_and_crane_equipment_vessel_consistency(self):
        hold = self._hold()
        second_vessel = self.env['mg.vessel'].create({
            'name': 'Second Test Vessel', 'code': 'MMS-SECOND', 'vessel_type_id': self.vessel_type.id})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env['mg.vessel.hatch'].create({
                'name': 'Wrong Hold', 'code': 'WRONG', 'vessel_id': second_vessel.id,
                'hold_id': hold.id, 'source_reference': 'TEST'})
        equipment = self.env['maintenance.equipment'].create({
            'name': 'Other Vessel Equipment', 'mg_vessel_id': second_vessel.id})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env['mg.vessel.crane'].create({
                'name': 'Wrong Equipment', 'code': 'WRONG', 'vessel_id': self.vessel.id,
                'equipment_id': equipment.id, 'source_reference': 'TEST'})
        equipment.write({'mg_vessel_id': self.vessel.id})
        self.env['mg.vessel.crane'].create({
            'name': 'Linked Crane', 'code': 'LINKED', 'vessel_id': self.vessel.id,
            'equipment_id': equipment.id, 'source_reference': 'TEST'})
        with self.assertRaises(UserError):
            equipment.write({'mg_vessel_id': second_vessel.id})
        with self.assertRaises(UserError):
            equipment.write({'company_id': self.other_company.id})
        with self.assertRaises(AccessError):
            equipment.write({'mg_mms_crane_revision': 99})

    def test_reference_version_dates(self):
        reference = self.env['mg.reference.type'].create({
            'name': 'Package Type Fixture', 'code': 'TEST-PKG', 'kind': 'cargo_package',
            'source_reference': 'Internal Controlled Taxonomy', 'source_version': '1',
            'effective_from': '2026-01-01', 'effective_until': '2026-12-31'})
        self.assertEqual(reference.source_version, '1')
        with self.assertRaises(ValidationError), self.cr.savepoint():
            reference.write({'effective_until': '2025-12-31'})
