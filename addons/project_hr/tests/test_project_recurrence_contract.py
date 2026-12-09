from datetime import date

from odoo.addons.project.tests.test_project_recurrence_availability import TestProjectRecurrenceAvailability


class TestProjectRecurrenceContract(TestProjectRecurrenceAvailability):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Alice is out of contract on Wednesday 2026-01-07 only, Bob has no contract
        employee_alice = cls.env['hr.employee'].create({
            'name': 'Alice',
            'user_id': cls.alice.id,
            'tz': 'UTC',
            'date_version': date(2025, 1, 1),
            'contract_date_start': date(2025, 1, 1),
            'contract_date_end': date(2026, 1, 6),
        })
        employee_alice.create_version({
            'date_version': date(2026, 1, 8),
            'contract_date_start': date(2026, 1, 8),
            'contract_date_end': False,
        })
        cls.env['hr.employee'].create({'name': 'Bob', 'user_id': cls.bob.id, 'tz': 'UTC'})

    def test_contract(self):
        # closed by a project user, who cannot read the contracts
        occurrences = self._close_occurrences(3)
        self.assertEqual(
            [sorted(occurrence.user_ids.mapped('name')) for occurrence in occurrences],
            [['Alice', 'Bob'], ['Alice', 'Bob'], ['Bob'], ['Alice', 'Bob']],
            "Alice is left out on the day outside her contracts (Wed) and assigned again with her "
            "next contract (Thu); Bob, without contract, stays assigned",
        )
