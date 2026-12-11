from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.addons.equipment_operations_management.tests.test_dispatch import (
    TestEquipmentDispatch,
)


@tagged("post_install", "-at_install")
class TestOperatorEmployee(TestEquipmentDispatch):
    def test_employee_policy_and_user_identity(self):
        self.category.operation_employee_required = True
        order = self._order()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._assign(order)
        employee = self.env["hr.employee"].create(
            {
                "name": "Qualified Forklift Operator",
                "user_id": self.operator.id,
                "company_id": self.company.id,
            }
        )
        assignment = self._assign(order, operation_employee_id=employee.id)
        self.assertEqual(assignment.operation_employee_id.user_id, self.operator)
