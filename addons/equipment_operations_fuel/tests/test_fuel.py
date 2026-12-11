from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.addons.equipment_operations_management.tests.test_dispatch import (
    TestEquipmentDispatch,
)


@tagged("post_install", "-at_install")
class TestEquipmentFuel(TestEquipmentDispatch):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env["product.product"].create(
            {
                "name": "Diesel",
                "type": "consu",
                "is_storable": True,
                "uom_id": cls.env.ref("uom.product_uom_litre").id,
            }
        )
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.company.id)], limit=1
        )
        cls.tank = cls.env["stock.location"].create(
            {
                "name": "Equipment Fuel Tank",
                "usage": "internal",
                "company_id": cls.company.id,
            }
        )

    def _fuel_request(self):
        order = self._order()
        self._assign(order)
        return self.env["equipment.operation.fuel.request"].create(
            {
                "order_id": order.id,
                "equipment_id": self.equipment.id,
                "location_id": self.location.id,
                "product_id": self.product.id,
                "quantity": 20,
                "requester_id": self.requester.id,
                "picking_type_id": self.warehouse.int_type_id.id,
                "source_location_id": self.warehouse.lot_stock_id.id,
                "destination_location_id": self.tank.id,
            }
        )

    def test_approved_fuel_issue_is_idempotent(self):
        request = self._fuel_request()
        with self.assertRaises(UserError):
            request.action_create_transfer()
        request.action_submit()
        request.action_approve()
        first = request.action_create_transfer()
        second = request.action_create_transfer()
        self.assertEqual(first["res_id"], second["res_id"])
        self.assertEqual(request.issued_quantity, 0)
        self.env["stock.quant"]._update_available_quantity(
            self.product, self.warehouse.lot_stock_id, 100
        )
        move = request.picking_id.move_ids
        move._action_assign()
        move.quantity = 20
        move.picked = True
        move._action_done()
        self.assertEqual(request.issued_quantity, 20)
        self.assertEqual(move.location_dest_id, self.tank)
        self.assertFalse(self.env["equipment.operation.fuel.log"].search([]))
        with self.assertRaises(AccessError):
            request.write({"picking_id": False})

    def test_fuel_requires_operational_reference(self):
        request = self._fuel_request()
        other = self.equipment.copy(
            {"operation_code": "UNASSIGNED", "serial_no": False}
        )
        with self.assertRaises(ValidationError), self.cr.savepoint():
            request.equipment_id = other
