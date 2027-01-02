# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields
from odoo.tests import TransactionCase, common, freeze_time, new_test_user, tagged


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestFleet(common.TransactionCase):

    @freeze_time('2026-01-15 23:30:00')
    def test_search_renewal(self):
        """
            Should find the car with overdue contract or renewal due soon
        """
        # At the frozen time, it is already the next day in Brussels: the
        # contract states must follow the user's day, not the UTC one.
        self.env = self.env(context=dict(self.env.context, tz='Europe/Brussels'))
        user = new_test_user(self.env, "test base user", groups="base.group_user")
        brand = self.env["fleet.vehicle.model.brand"].create({
            "name": "Audi",
        })
        model = self.env["fleet.vehicle.model"].create({
            "brand_id": brand.id,
            "name": "A3",
        })
        car_1 = self.env["fleet.vehicle"].create({
            "model_id": model.id,
            "driver_id": user.partner_id.id,
            "plan_to_change_vehicle": False
        })

        car_2 = self.env["fleet.vehicle"].create({
            "model_id": model.id,
            "driver_id": user.partner_id.id,
            "plan_to_change_vehicle": False
        })
        Log = self.env['fleet.vehicle.log.contract']
        Log.create({
            'vehicle_id': car_2.id,
            'expiration_date': fields.Date.add(fields.Date.today(), days=10)
        })
        res = self.env["fleet.vehicle"].search([('contract_renewal_due_soon', '=', True), ('id', '=', car_2.id)])
        self.assertEqual(res, car_2)

        Log.create({
            'vehicle_id': car_1.id,
            'expiration_date': fields.Date.add(fields.Date.today(), days=-10)
        })
        res = self.env["fleet.vehicle"].search([('contract_renewal_overdue', '=', True), ('id', '=', car_1.id)])
        self.assertEqual(res, car_1)

    def test_exclude_resolved_vehicles_from_overdue(self):
        """
            if there is an expired contract for the car, but it also has an open contract
            it should not be considered overdue
        """
        user = new_test_user(self.env, "test base user", groups="base.group_user")
        brand = self.env["fleet.vehicle.model.brand"].create({
            "name": "Audi",
        })
        model = self.env["fleet.vehicle.model"].create({
            "brand_id": brand.id,
            "name": "A3",
        })
        car_1 = self.env["fleet.vehicle"].create({
            "model_id": model.id,
            "driver_id": user.partner_id.id,
            "plan_to_change_vehicle": False
        })

        Log = self.env['fleet.vehicle.log.contract']
        Log.create({
            'vehicle_id': car_1.id,
            'expiration_date': fields.Date.add(fields.Date.today(), days=-2)
        })
        Log.create({
            'vehicle_id': car_1.id,
            'expiration_date': fields.Date.add(fields.Date.today(), days=365)
        })

        res = self.env["fleet.vehicle"].search([('contract_renewal_overdue', '=', True), ('id', '=', car_1.id)])
        self.assertFalse(res)

    def test_done_contract_not_overdue(self):
        """ Ensure that a contract marked as done stops flagging its vehicle as overdue. """
        user = new_test_user(self.env, "test done user", groups="base.group_user")
        brand = self.env["fleet.vehicle.model.brand"].create({"name": "Audi"})
        model = self.env["fleet.vehicle.model"].create({"brand_id": brand.id, "name": "A3"})
        car_1 = self.env["fleet.vehicle"].create({
            "model_id": model.id,
            "driver_id": user.partner_id.id,
            "plan_to_change_vehicle": False
        })
        # The contract ended 10 days ago, so the car should ask for an action.
        contract = self.env['fleet.vehicle.log.contract'].create({
            'vehicle_id': car_1.id,
            'expiration_date': fields.Date.add(fields.Date.today(), days=-10)
        })
        res = self.env["fleet.vehicle"].search([('contract_renewal_overdue', '=', True), ('id', '=', car_1.id)])
        self.assertEqual(res, car_1, "The expired contract should make the car overdue.")

        contract.action_done()
        self.assertEqual(contract.state, 'done', "The contract should be marked as done.")
        # A done contract carries no warning, so no day is left to count.
        self.assertEqual(contract.days_left, -1, "A done contract should not count remaining days.")

        res = self.env["fleet.vehicle"].search([('contract_renewal_overdue', '=', True), ('id', '=', car_1.id)])
        self.assertFalse(res, "The car should not be overdue once the contract is done.")
        self.assertEqual(car_1.contract_state, 'done', "The car should show the done contract state.")

        # The daily cron must leave done contracts alone instead of expiring them again.
        self.env['fleet.vehicle.log.contract'].scheduler_manage_contract_expiration()
        self.assertEqual(contract.state, 'done', "The cron should not reopen a done contract.")


@tagged('post_install', '-at_install')
class TestContractDriver(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.abigail, cls.anita, cls.marc = cls.env['res.partner'].create([
            {'name': 'Abigail'},
            {'name': 'Anita'},
            {'name': 'Marc'},
        ])
        brand = cls.env['fleet.vehicle.model.brand'].create({'name': 'Audi'})
        cls.model = cls.env['fleet.vehicle.model'].create({'brand_id': brand.id, 'name': 'A3'})

    @freeze_time('2025-06-15')
    def test_drivers_history_of_contract_period(self):
        vehicle = self.env['fleet.vehicle'].create({
            'model_id': self.model.id,
            'plan_to_change_vehicle': False,
        })
        Log = self.env['fleet.vehicle.assignation.log']
        log_abigail, log_anita, _log_marc = Log.create([
            {'vehicle_id': vehicle.id, 'driver_id': self.abigail.id, 'date_start': '2024-01-01', 'date_end': '2024-12-31'},
            {'vehicle_id': vehicle.id, 'driver_id': self.anita.id, 'date_start': '2025-01-01', 'date_end': '2025-06-15'},
            {'vehicle_id': vehicle.id, 'driver_id': self.marc.id, 'date_start': '2025-06-16'},
        ])
        contract_2024, contract_spanning, contract_open_ended, contract_closed = self.env['fleet.vehicle.log.contract'].create([
            {'vehicle_id': vehicle.id, 'start_date': '2024-01-01', 'expiration_date': '2024-12-31'},
            {'vehicle_id': vehicle.id, 'start_date': '2024-12-31', 'expiration_date': '2025-01-01'},
            {'vehicle_id': vehicle.id, 'start_date': '2025-01-01', 'expiration_date': False},
            {'vehicle_id': vehicle.id, 'start_date': '2024-01-01', 'expiration_date': '2024-12-31'},
        ])
        contract_closed.action_close()

        for contract, expected_logs in [
            (contract_2024, log_abigail),
            (contract_spanning, log_abigail | log_anita),
            (contract_open_ended, log_anita),
            (contract_closed, log_abigail),
        ]:
            action = contract.open_assignation_logs()
            self.assertEqual(contract.history_count, len(expected_logs))
            self.assertEqual(action['res_model'], 'fleet.vehicle.assignation.log')
            self.assertEqual(Log.search(action['domain']), expected_logs)
