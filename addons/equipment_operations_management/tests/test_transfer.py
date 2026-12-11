from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from .test_dispatch import TestEquipmentDispatch


@tagged("post_install", "-at_install")
class TestEquipmentTransfer(TestEquipmentDispatch):
    def test_independent_handover_and_transit_block(self):
        destination = self.env["equipment.operation.location"].create(
            {"name": "Project Yard", "code": "TRANSFER"}
        )
        transfer = self.env["equipment.operation.transfer"].create(
            {
                "equipment_id": self.equipment.id,
                "location_id": self.location.id,
                "destination_id": destination.id,
            }
        )
        transfer.action_dispatch()
        with self.assertRaises(ValidationError):
            self.equipment.action_mark_available()
        with self.assertRaises(UserError):
            transfer.action_receive()
        self.requester.group_ids = [
            Command.link(
                self.env.ref("equipment_operations_management.group_manager").id
            )
        ]
        self.env.invalidate_all()
        transfer.with_user(self.requester).action_receive()
        self.assertEqual(self.equipment.operation_location_id, destination)
        self.assertEqual(self.equipment.operation_state, "available")
        self.assertEqual(transfer.received_by_id, self.requester)
