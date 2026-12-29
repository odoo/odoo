# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import freeze_time, tagged

from .test_project_base import TestProjectCommon


@tagged('post_install', '-at_install')
@freeze_time('2026-12-29 10:00:00')
class TestTaskDeadlineStatus(TestProjectCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Task = cls.env['project.task'].with_context(mail_create_nolog=True)
        cls.tasks = Task.create([{
            'name': name,
            'project_id': cls.project_pigs.id,
            'date_deadline': deadline,
            'state': state,
        } for name, deadline, state in [
            ('no_deadline', False, '01_in_progress'),
            ('yesterday', '2026-12-28 12:00:00', '01_in_progress'),
            ('today_early', '2026-12-29 00:30:00', '01_in_progress'),
            ('today_late', '2026-12-29 23:00:00', '01_in_progress'),
            ('tomorrow', '2026-12-30 08:00:00', '01_in_progress'),
            ('done_past', '2026-12-01 08:00:00', '1_done'),
            ('canceled_past', '2026-12-01 08:00:00', '1_canceled'),
        ]])

    def _assert_statuses(self, tasks, expected):
        """ Check the Python compute, the SQL search and the SQL group by all agree with ``expected``. """
        self.assertEqual(dict(zip(tasks.mapped('name'), tasks.mapped('deadline_status'))), expected)
        domain = [('id', 'in', tasks.ids)]
        for status in ('pending', 'late', 'done'):
            expected_names = {name for name, value in expected.items() if value == status}
            found = tasks.search(domain + [('deadline_status', '=', status)])
            self.assertEqual(set(found.mapped('name')), expected_names, f"search on {status!r}")
        groups = dict(tasks._read_group(domain, ['deadline_status'], ['__count']))
        self.assertEqual(groups, {
            status: list(expected.values()).count(status) for status in set(expected.values())
        })

    def test_deadline_status_utc(self):
        self._assert_statuses(self.tasks.with_context(tz='UTC'), {
            'no_deadline': 'pending',
            'yesterday': 'late',
            'today_early': 'pending',
            'today_late': 'pending',
            'tomorrow': 'pending',
            'done_past': 'done',
            'canceled_past': 'done',
        })

    def test_deadline_status_user_timezone(self):
        # 2026-12-29 10:00 UTC is 23:00 on the 29th in Auckland (UTC+13): 'yesterday' (28th 12:00 UTC)
        # is the 29th 01:00 local, so due today and not late yet.
        self._assert_statuses(self.tasks.with_context(tz='Pacific/Auckland'), {
            'no_deadline': 'pending',
            'yesterday': 'pending',
            'today_early': 'pending',
            'today_late': 'pending',
            'tomorrow': 'pending',
            'done_past': 'done',
            'canceled_past': 'done',
        })

    def test_deadline_status_follows_changes(self):
        task = self.tasks.filtered(lambda t: t.name == 'done_past').with_context(tz='UTC')
        task.state = '01_in_progress'
        self.assertEqual(task.deadline_status, 'late')
        task.date_deadline = False
        self.assertEqual(task.deadline_status, 'pending')

    def test_deadline_status_cache_per_timezone(self):
        # Reading the same record in two timezones must not reuse the first cached value.
        task = self.tasks.filtered(lambda t: t.name == 'yesterday')
        self.assertEqual(task.with_context(tz='UTC').deadline_status, 'late')
        self.assertEqual(task.with_context(tz='Pacific/Auckland').deadline_status, 'pending')

    def test_deadline_status_reports(self):
        domain = [('task_id', 'in', self.tasks.ids)]
        groups = dict(self.env['report.project.task.user'].with_context(tz='UTC')._read_group(
            domain, ['deadline_status'], ['__count'],
        ))
        self.assertEqual(groups, {'pending': 4, 'late': 1, 'done': 2})
        late = self.env['project.task.stage.report'].with_context(tz='UTC').search(domain + [('deadline_status', '=', 'late')])
        self.assertEqual(late.task_id.mapped('name'), ['yesterday'])
