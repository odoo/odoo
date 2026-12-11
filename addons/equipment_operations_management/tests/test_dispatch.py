from datetime import datetime, timedelta
from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from .test_foundation import TestEquipmentFoundation
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestEquipmentDispatch(TestEquipmentFoundation):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.operation_type = cls.env["equipment.operation.type"].create(
            {"name": "Loading"}
        )
        cls.start = datetime(2027, 1, 1, 8)
        cls.end = cls.start + timedelta(hours=4)
        cls.operator = cls.env["res.users"].create(
            {
                "name": "Operator",
                "login": "eq-operator",
                "company_id": cls.company.id,
                "company_ids": [Command.set(cls.company.ids)],
                "group_ids": [
                    Command.set(
                        cls.env.ref(
                            "equipment_operations_management.group_operator"
                        ).ids
                    )
                ],
            }
        )
        cls.env["equipment.operation.operator.qualification"].create(
            {
                "operator_id": cls.operator.id,
                "category_id": cls.category.id,
                "certificate": "Forklift License",
                "valid_from": "2026-01-01",
                "valid_until": "2028-12-31",
            }
        )

    def _request(self):
        return self.env["equipment.operation.request"].create(
            {
                "requester_id": self.requester.id,
                "location_id": self.location.id,
                "operation_type_id": self.operation_type.id,
                "category_id": self.category.id,
                "purpose": "Unload incoming delivery",
                "planned_start": self.start,
                "planned_end": self.end,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
            }
        )

    def _order(self):
        request = self._request()
        request.action_submit()
        request.action_approve()
        action = request.action_create_order()
        return self.env["equipment.operation.order"].browse(action["res_id"])

    def _assign(self, order, **kwargs):
        vals = {
            "order_id": order.id,
            "equipment_id": self.equipment.id,
            "operator_id": self.operator.id,
            "planned_start": self.start,
            "planned_end": self.end,
        }
        vals.update(kwargs)
        return self.env["equipment.operation.assignment"].create(vals)

    def test_approval_dispatch_workflow(self):
        order = self._order()
        self._assign(order)
        order.action_schedule()
        self.assertEqual(order.request_id.state, "scheduled")
        order.action_start()
        self.assertEqual(order.state, "running")
        with self.assertRaises(AccessError):
            order.write({"state": "completed"})
        with self.assertRaises(UserError):
            order.write({"note": "Change approved scope"})

    def test_prevent_self_approval_and_context_injection(self):
        request = self._request()
        request.action_submit()
        manager_group = self.env.ref("equipment_operations_management.group_manager")
        self.requester.group_ids = [Command.link(manager_group.id)]
        self.env.invalidate_all()
        with self.assertRaises(UserError):
            request.with_user(self.requester).action_approve()
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.env["equipment.operation.request"].with_context(
                default_state="approved"
            ).create(
                {
                    "location_id": self.location.id,
                    "operation_type_id": self.operation_type.id,
                    "category_id": self.category.id,
                    "purpose": "Injected approval",
                    "planned_start": self.start,
                    "planned_end": self.end,
                    "uom_id": self.env.ref("uom.product_uom_unit").id,
                }
            )

    def test_equipment_and_operator_conflicts(self):
        first = self._order()
        self._assign(first)
        second = self._order()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._assign(second)
        other_equipment = self.equipment.copy(
            {"operation_code": "FL-002", "serial_no": False}
        )
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._assign(second, equipment_id=other_equipment.id)
        first.action_cancel()
        self._assign(second)
        self.assertEqual(second.assignment_ids.state, "reserved")

    def test_maintenance_and_invalid_qualification(self):
        order = self._order()
        self.equipment.action_mark_broken()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._assign(order)
        self.equipment.action_mark_available()
        maintenance = self.env["maintenance.request"].create(
            {
                "name": "Hydraulic leak",
                "equipment_id": self.equipment.id,
                "maintenance_type": "corrective",
            }
        )
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._assign(order)
        maintenance.archive = True
        qualification = self.env["equipment.operation.operator.qualification"].search(
            [("operator_id", "=", self.operator.id)]
        )
        qualification.valid_until = "2026-12-31"
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._assign(order)

    def test_assignment_edit_and_server_role(self):
        order = self._order()
        assignment = self._assign(order)
        with self.assertRaises(UserError):
            assignment.write({"planned_end": self.end + timedelta(hours=1)})
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            order.with_user(self.requester).action_start()
