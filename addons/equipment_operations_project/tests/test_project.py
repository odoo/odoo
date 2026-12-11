from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.addons.equipment_operations_management.tests.test_dispatch import (
    TestEquipmentDispatch,
)


@tagged("post_install", "-at_install")
class TestOperationProject(TestEquipmentDispatch):
    def test_task_must_belong_to_project(self):
        request = self._request()
        project = self.env["project.project"].create(
            {"name": "Warehouse Expansion", "company_id": self.company.id}
        )
        other = self.env["project.project"].create(
            {"name": "Other Project", "company_id": self.company.id}
        )
        task = self.env["project.task"].create(
            {"name": "Foundation Excavation", "project_id": other.id}
        )
        with self.assertRaises(ValidationError), self.cr.savepoint():
            request.write({"project_id": project.id, "task_id": task.id})
        request.project_id = project
        self.assertFalse(
            self.env["account.analytic.line"].search(
                [("equipment_operation_order_id", "!=", False)]
            )
        )
