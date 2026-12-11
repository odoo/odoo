from datetime import datetime
from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestEquipmentFoundation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(su=True)
        cls.env.user.group_ids = [
            Command.link(
                cls.env.ref("equipment_operations_management.group_manager").id
            )
        ]
        cls.company = cls.env.company
        cls.location = cls.env["equipment.operation.location"].create(
            {"name": "Main Yard", "code": "Y01"}
        )
        cls.category = cls.env["maintenance.equipment.category"].create(
            {"name": "Forklift", "company_id": cls.company.id}
        )
        cls.equipment = cls.env["maintenance.equipment"].create(
            {
                "name": "Forklift 01",
                "operation_code": "FL-001",
                "operation_enabled": True,
                "operation_location_id": cls.location.id,
                "category_id": cls.category.id,
                "company_id": cls.company.id,
            }
        )
        cls.meter = cls.env["equipment.operation.meter"].create(
            {
                "name": "Engine",
                "equipment_id": cls.equipment.id,
                "uom_id": cls.env.ref("uom.product_uom_hour").id,
            }
        )
        cls.requester = cls.env["res.users"].create(
            {
                "name": "Requester",
                "login": "eq-requester",
                "company_id": cls.company.id,
                "company_ids": [Command.set(cls.company.ids)],
                "group_ids": [
                    Command.set(
                        cls.env.ref(
                            "equipment_operations_management.group_requester"
                        ).ids
                    )
                ],
            }
        )

    def test_register_and_controlled_status(self):
        self.assertEqual(self.equipment.operation_state, "available")
        with self.assertRaises(AccessError):
            self.equipment.write({"operation_state": "broken"})
        self.equipment.action_mark_broken()
        self.assertEqual(self.equipment.operation_state, "broken")
        self.equipment.action_mark_available()
        self.assertEqual(self.equipment.operation_state, "available")
        with self.assertRaises(UserError):
            self.equipment.unlink()

    def test_managed_equipment_requires_setup(self):
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env["maintenance.equipment"].create(
                {"name": "Incomplete", "operation_enabled": True}
            )

    def test_meter_neighbors_and_immutability(self):
        Reading = self.env["equipment.operation.meter.reading"]
        first = Reading.create(
            {"meter_id": self.meter.id, "date": datetime(2026, 1, 1), "value": 100}
        )
        Reading.create(
            {"meter_id": self.meter.id, "date": datetime(2026, 1, 3), "value": 120}
        )
        with self.assertRaises(ValidationError), self.cr.savepoint():
            Reading.create(
                {"meter_id": self.meter.id, "date": datetime(2026, 1, 2), "value": 125}
            )
        with self.assertRaises(ValidationError), self.cr.savepoint():
            Reading.create(
                {"meter_id": self.meter.id, "date": datetime(2026, 1, 4), "value": 90}
            )
        with self.assertRaises(AccessError):
            first.write({"value": 50})
        with self.assertRaises(UserError):
            first.unlink()
        self.assertEqual(self.meter.current_value, 120)

    def test_requester_cannot_change_status(self):
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self.equipment.with_user(self.requester).action_mark_broken()

    def test_company_and_site_isolation(self):
        other = self.env["res.company"].create({"name": "Other Equipment Company"})
        site = self.env["equipment.operation.location"].create(
            {"name": "Other Yard", "code": "Y02", "company_id": other.id}
        )
        hidden = self.env["maintenance.equipment"].create(
            {
                "name": "Other",
                "company_id": other.id,
                "operation_code": "OTHER",
                "category_id": False,
                "operation_location_id": site.id,
            }
        )
        self.env.invalidate_all()
        self.assertNotIn(
            hidden,
            self.env["maintenance.equipment"].with_user(self.requester).search([]),
        )
        second_site = self.env["equipment.operation.location"].create(
            {"name": "Restricted", "code": "Y03"}
        )
        self.requester.equipment_location_ids = second_site
        self.env.invalidate_all()
        self.assertNotIn(
            self.equipment,
            self.env["maintenance.equipment"].with_user(self.requester).search([]),
        )
