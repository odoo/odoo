from datetime import datetime

from odoo import Command
from odoo.addons.base.tests.common import BaseCommon


class TestProjectRecurrenceAvailability(BaseCommon):
    _test_user_groups = ('project.group_project_user', 'project.group_project_recurring_tasks')

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.alice, cls.bob = cls.env['res.users'].create([
            {'name': 'Alice', 'login': 'alice'},
            {'name': 'Bob', 'login': 'bob'},
        ])
        cls.resource_alice, cls.resource_bob = cls.env['resource.resource'].create([
            {'name': user.name, 'user_id': user.id, 'tz': 'UTC'}
            for user in (cls.alice, cls.bob)
        ])
        cls.task = cls.env['project.task'].create({
            'name': 'Daily task',
            'project_id': cls.env['project.project'].create({'name': 'Recurring', 'allow_recurring_tasks': True}).id,
            'user_ids': [Command.set((cls.alice | cls.bob).ids)],
            'date_deadline': datetime(2026, 1, 5, 12),  # Monday
            'recurring_task': True,
            'repeat_interval': 1,
            'repeat_unit': 'day',
            'repeat_type': 'forever',
            'child_ids': [Command.create({
                'name': 'Day after',
                'user_ids': [Command.set(cls.bob.ids)],
                'date_deadline': datetime(2026, 1, 6, 12),
            })],
        })

    def _close_occurrences(self, count):
        """Close the last occurrence ``count`` times, return all the occurrences."""
        for _i in range(count):
            self.task.recurrence_id.task_ids.sorted('id')[-1].state = '1_done'
        return self.task.recurrence_id.task_ids.sorted('id')

    def test_time_off(self):
        self.env['resource.calendar.leaves'].sudo().create([{
            'name': 'Public holiday',
            'calendar_id': self.env.company.resource_calendar_id.id,
            'date_from': datetime(2026, 1, 6, 0),
            'date_to': datetime(2026, 1, 6, 23, 59, 59),
        }, {
            'name': 'Time off Alice',
            'resource_id': self.resource_alice.id,
            'date_from': datetime(2026, 1, 7, 8),
            'date_to': datetime(2026, 1, 8, 17),
        }, {
            'name': 'Time off Bob',
            'resource_id': self.resource_bob.id,
            'date_from': datetime(2026, 1, 8, 8),
            'date_to': datetime(2026, 1, 8, 17),
        }])
        occurrences = self._close_occurrences(4)
        self.assertEqual(
            [sorted(occurrence.user_ids.mapped('name')) for occurrence in occurrences],
            [['Alice', 'Bob'], ['Alice', 'Bob'], ['Bob'], [], ['Alice', 'Bob']],
            "An assignee on time off is left out (Alice on Wed-Thu, Bob on Thu), the occurrence is "
            "unassigned when they all are (Thu), and they are assigned again once back (Fri). "
            "The public holiday (Tue) changes nothing.",
        )
        self.assertEqual(
            [sorted(occurrence.child_ids.user_ids.mapped('name')) for occurrence in occurrences],
            [['Bob'], ['Bob'], [], ['Bob'], ['Bob']],
            "The subtask keeps its own assignees and is checked on its own deadline, the day after "
            "its parent: Bob is left out on Thu, while still on the parent due Wed, and assigned "
            "again on Fri, while the parent due Thu has nobody",
        )

        occurrences[-1].user_ids = self.alice
        occurrences = self._close_occurrences(1)
        self.assertEqual(
            occurrences[-1].user_ids, self.alice,
            "Bob was removed by hand while available: he is not assigned again",
        )
        self.assertEqual(
            occurrences.mapped('date_deadline'),
            [datetime(2026, 1, day, 12) for day in range(5, 11)],
            "An occurrence is due every day, the public holiday and the weekend included",
        )
