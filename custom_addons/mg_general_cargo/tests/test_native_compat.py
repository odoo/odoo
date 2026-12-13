"""Native creation clocks and unrelated standard attachment operations."""
from datetime import timedelta

from odoo import Command, fields
from odoo.tests import tagged, TransactionCase, new_test_user
from odoo.exceptions import UserError, ValidationError

from .common import CargoFixture


@tagged('post_install', '-at_install')
class TestCargoNativeCompatibility(CargoFixture, TransactionCase):
    def test_new_native_forms_accept_only_an_empty_evidence_collection(self):
        voyage = self._start(self._cargo_voyage())
        for create in (self._tally, self._survey):
            observation = create(voyage.cargo_ids, attachment_ids=[])
            self.assertEqual(observation.state, 'draft')
            self.assertTrue(observation.name)
            self.assertTrue(observation.received_at)
            self.assertFalse(observation.attachment_ids)
            with self.assertRaises(ValidationError), self.cr.savepoint():
                create(voyage.cargo_ids, attachment_ids=[Command.create({
                    'name': 'Forbidden unsaved evidence', 'raw': b'not accepted'})])

    def test_later_loading_cannot_mask_an_earlier_negative_physical_balance(self):
        voyage = self._start(self._cargo_voyage())
        cargo = voyage.cargo_ids
        now = fields.Datetime.now()
        later_load = self._tally(cargo, occurred_at=now - timedelta(hours=1))
        later_load.action_file()
        earlier_discharge = self._tally(cargo, event_type='discharging',
            occurred_at=now - timedelta(hours=2))
        with self.assertRaises(ValidationError), self.cr.savepoint():
            earlier_discharge.action_file()
        self.assertEqual(earlier_discharge.state, 'draft')

    def test_same_clock_batch_does_not_invent_registration_order_as_event_order(self):
        voyage = self._start(self._cargo_voyage())
        clock = fields.Datetime.now() - timedelta(hours=1)
        discharge = self._tally(voyage.cargo_ids, event_type='discharging', occurred_at=clock)
        load = self._tally(voyage.cargo_ids, occurred_at=clock)
        (discharge | load).action_file()
        self.assertEqual(voyage.cargo_ids.onboard_weight_tonnes, 0)
        self.assertEqual(voyage.cargo_ids.onboard_package_count, 0)

    def test_known_tally_balance_still_guards_an_unclassified_legacy_allocation(self):
        voyage = self._start(self._voyage())
        cargo = voyage.cargo_ids
        self.assertFalse(cargo.shipment_id.maritime_cargo)
        load = self._tally(cargo, package_count=0)
        load.action_file()
        with self.assertRaises(UserError), self.cr.savepoint():
            voyage.action_complete()
        self._tally(cargo, event_type='discharging', package_count=0).action_file()
        voyage.action_complete()
        self.assertEqual(voyage.state, 'completed')
        self.assertFalse(cargo.shipment_id.maritime_cargo)

    def test_observation_recorded_clock_is_the_actual_native_create_date(self):
        voyage = self._start(self._cargo_voyage())
        for observation in (self._tally(voyage.cargo_ids), self._survey(voyage.cargo_ids)):
            with self.subTest(model=observation._name):
                self.assertTrue(observation.create_date)
                self.assertEqual(observation.recorded_at, observation.create_date)
                original = observation.recorded_at
                observation.action_file()
                self.assertEqual(observation.recorded_at, original)

    def test_internal_users_can_manage_unrelated_private_attachment_bytes(self):
        user = new_test_user(self.env, login='sp06_unrelated_native_user',
            groups='base.group_user', company_id=self.company.id,
            company_ids=[Command.set(self.company.ids)])
        self.assertFalse(user.has_group('mg_logistics_core.group_logistics_user'))
        files = self.env['ir.attachment'].with_user(user).with_context(
            allowed_company_ids=self.company.ids)
        attachment = files.create({'name': 'Unrelated personal draft', 'raw': b'native draft'})
        self.assertEqual(attachment.raw, b'native draft')
        attachment.write({'raw': b'native revised draft'})
        self.assertEqual(attachment.raw, b'native revised draft')
        attachment.unlink()
        self.assertFalse(attachment.exists())
