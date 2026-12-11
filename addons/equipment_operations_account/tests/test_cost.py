from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.equipment_operations_management.tests.test_foundation import (
    TestEquipmentFoundation,
)


@tagged("post_install", "-at_install")
class TestEquipmentCost(TestEquipmentFoundation, AccountTestInvoicingCommon):
    def _expense(self):
        move = self.env["account.move"].create(
            {
                "journal_id": self.company_data["default_journal_misc"].id,
                "line_ids": [
                    Command.create(
                        {
                            "name": "Rental Expense",
                            "account_id": self.company_data[
                                "default_account_expense"
                            ].id,
                            "debit": 100,
                        }
                    ),
                    Command.create(
                        {
                            "name": "Counterpart",
                            "account_id": self.company_data[
                                "default_account_assets"
                            ].id,
                            "credit": 100,
                        }
                    ),
                ],
            }
        )
        return move, move.line_ids.filtered(lambda line: line.debit)

    def _cost(self, source, ratio=1, equipment=None):
        return self.env["equipment.operation.cost"].create(
            {
                "equipment_id": (equipment or self.equipment).id,
                "location_id": self.location.id,
                "basis": "actual",
                "source_line_id": source.id,
                "allocation_ratio": ratio,
            }
        )

    def test_posted_source_allocation_and_no_duplicate_journals(self):
        move, source = self._expense()
        cost = self._cost(source, 0.6)
        with self.assertRaises(UserError):
            cost.action_approve()
        move.action_post()
        count = self.env["account.move"].search_count([])
        cost.action_approve()
        self.assertEqual(cost.actual_amount, 60)
        self.assertEqual(self.env["account.move"].search_count([]), count)
        other = self.equipment.copy(
            {"operation_code": "COST-OTHER", "serial_no": False}
        )
        excessive = self._cost(source, 0.5, other)
        with self.assertRaises(ValidationError):
            excessive.action_approve()
        with self.assertRaises(UserError):
            cost.estimated_amount = 5
        cost.reversal_reason = "Correct allocation key after review"
        cost.action_reverse()
        self.assertEqual(cost.state, "reversed")
        excessive.action_approve()
        self.assertEqual(excessive.actual_amount, 50)

    def test_financial_data_is_not_available_to_operators(self):
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self.env["equipment.operation.cost"].with_user(self.requester).search([])
