from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.addons.equipment_operations_management.tests.test_dispatch import (
    TestEquipmentDispatch,
)


@tagged("post_install", "-at_install")
class TestEquipmentInspection(TestEquipmentDispatch):
    def _inspection(self):
        template = self.env["equipment.operation.inspection.template"].create(
            {
                "name": "Forklift Prestart",
                "category_id": self.category.id,
                "line_ids": [
                    Command.create({"name": "Braking system", "critical": True})
                ],
            }
        )
        return self.env["equipment.operation.inspection"].create(
            {
                "equipment_id": self.equipment.id,
                "template_id": template.id,
                "location_id": self.location.id,
                "inspector_id": self.requester.id,
            }
        )

    def test_critical_defect_blocks_dispatch_and_requires_maintenance_release(self):
        inspection = self._inspection()
        inspection.line_ids.result = "fail"
        self.assertEqual(self.equipment.operation_state, "inspection")
        order = self._order()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._assign(order)
        with self.assertRaises(ValidationError):
            self.equipment.action_mark_available()
        inspection.action_submit()
        inspection.action_approve()
        first = inspection.action_create_maintenance()
        self.assertEqual(
            first["res_id"], inspection.action_create_maintenance()["res_id"]
        )
        inspection.corrective_action = "Replaced brake assembly and function tested."
        with self.assertRaises(UserError):
            inspection.action_resolve()
        stage = self.env["maintenance.stage"].search([("done", "=", True)], limit=1)
        inspection.maintenance_id.stage_id = stage
        inspection.action_resolve()
        self.assertEqual(self.equipment.operation_state, "available")
        self._assign(order)

    def test_checklist_cannot_be_bypassed_or_forged(self):
        inspection = self._inspection()
        with self.assertRaises(UserError):
            inspection.action_submit()
        with self.assertRaises(AccessError):
            inspection.line_ids.write({"critical": False})
        inspection.line_ids.result = "pass"
        inspection.action_submit()
        with self.assertRaises(AccessError):
            inspection.line_ids.write({"result": "fail"})
