from odoo.tests import tagged
from odoo.addons.equipment_operations_management.tests.test_foundation import (
    TestEquipmentFoundation,
)


@tagged("post_install", "-at_install")
class TestNativeFleet(TestEquipmentFoundation):
    def test_canonical_vehicle_link(self):
        brand = self.env["fleet.vehicle.model.brand"].create(
            {"name": "Industrial Equipment Brand"}
        )
        model = self.env["fleet.vehicle.model"].create(
            {"name": "Road Crane Model", "brand_id": brand.id}
        )
        vehicle = self.env["fleet.vehicle"].create(
            {"model_id": model.id, "company_id": self.company.id}
        )
        self.equipment.operation_vehicle_id = vehicle
        self.assertEqual(vehicle.operation_equipment_ids, self.equipment)
