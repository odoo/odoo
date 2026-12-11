from datetime import timedelta
from freezegun import freeze_time
from odoo.tests import tagged
from odoo.addons.equipment_operations_management.tests.test_execution import (
    TestEquipmentExecution,
)


@tagged("post_install", "-at_install")
class TestEquipmentDashboard(TestEquipmentExecution):
    def test_live_capacity_based_utilization_and_drill_down(self):
        order, log = self._running_order_log()
        with freeze_time(self.start):
            log.action_start()
        with freeze_time(self.start + timedelta(hours=2)):
            log.action_finish()
            log.action_submit()
        log.with_user(self.env.user).action_approve()
        dashboard = self.env["equipment.operation.dashboard"].create(
            {
                "equipment_id": self.equipment.id,
                "date_from": self.start.date(),
                "date_to": self.start.date(),
            }
        )
        self.assertEqual(dashboard.operating_hours, 2)
        self.assertFalse(dashboard.utilization_defined)
        capacity = self.env["equipment.operation.capacity"].create(
            {
                "equipment_id": self.equipment.id,
                "location_id": self.location.id,
                "date": self.start.date(),
                "planned_hours": 8,
                "available_hours": 4,
            }
        )
        capacity.action_approve()
        dashboard.invalidate_recordset()
        self.assertTrue(dashboard.capacity_complete)
        self.assertEqual(dashboard.utilization, 50)
        self.assertEqual(dashboard.availability, 50)
        action = dashboard.action_open_logs()
        self.assertIn(log, self.env[action["res_model"]].search(action["domain"]))
