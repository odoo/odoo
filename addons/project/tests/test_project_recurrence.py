# -*- coding: utf-8 -*-

from odoo import Command, fields
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, users

from datetime import datetime, time
from dateutil.relativedelta import relativedelta
from freezegun import freeze_time


class TestProjectRecurrence(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super(TestProjectRecurrence, cls).setUpClass()

        user_group_employee = cls.env.ref('base.group_user')
        user_group_project_user = cls.env.ref('project.group_project_user')
        user_group_project_recurring_task = cls.env.ref('project.group_project_recurring_tasks')
        Users = cls.env['res.users'].with_context({'no_reset_password': True})

        cls.env.user.group_ids += user_group_project_recurring_task
        cls.user_projectuser = Users.create({
            'name': 'Armande ProjectUser',
            'login': 'armandel',
            'password': 'armandel',
            'email': 'armande.projectuser@example.com',
            'group_ids': [(6, 0, [user_group_employee.id, user_group_project_user.id, user_group_project_recurring_task.id])]
        })

        cls.stage_a = cls.env['project.task.type'].create({'name': 'a'})
        cls.stage_b = cls.env['project.task.type'].create({'name': 'b'})
        cls.project_recurring = cls.env['project.project'].with_context({'mail_create_nolog': True}).create({
            'name': 'Recurring',
            'type_ids': [
                (4, cls.stage_a.id),
                (4, cls.stage_b.id),
            ],
            'allow_recurring_tasks': True,
        })
        cls.user = cls.env['res.users'].create({
            'name': 'Recurring Project User',
            'login': 'RPU',
            'email': 'rp.u@example.com',
        })

        cls.classPatch(cls.env.cr, 'now', fields.Datetime.now)

        cls.date_01_01 = datetime.combine(datetime.now() + relativedelta(years=-1, month=1, day=1), time(0, 0))

    def test_recurrence_simple(self):
        with freeze_time(self.date_01_01):
            task = self.env['project.task'].create({
                'name': 'test recurring task',
                'project_id': self.project_recurring.id,
                'recurring_task': True,
                'interval': 5,
                'rrule_type': 'monthly',
                'end_type': 'forever',
            })

            self.assertTrue(bool(task.recurrence_id), 'should create a recurrence')

            # "forever" stays forever (its rrule, serialized with a count limit, is not parsed back)
            self.env.flush_all()
            self.env.invalidate_all()
            self.assertEqual(task.recurrence_id.end_type, 'forever')
            self.assertEqual(task.end_type, 'forever')

            with self.assertRaises(ValidationError):
                task.recurrence_id.interval = 0
            with self.assertRaises(ValidationError):
                task.recurrence_id.write({'end_type': 'end_date', 'until': fields.Date.today() - relativedelta(days=1)})

            task.write(dict(interval=2))
            self.assertEqual(task.recurrence_id.interval, 2, 'recurrence should be updated')

            task.recurring_task = False
            self.assertFalse(bool(task.recurrence_id), 'the recurrence should be deleted')

    def test_recurrent_tasks_fields(self):
        self.env['project.tags'].create({
            'name': 'Test Tag',
        })

        with freeze_time(self.date_01_01):
            task = self.env['project.task'].create({
                'project_id': self.project_recurring.id,
                'name': 'name',
                'description': 'description',
                'priority': '1',
                'stage_id': self.stage_b.id,
                'tag_ids': [Command.link(self.env['project.tags'].search([], limit=1).id)],
                'date_deadline': self.date_01_01 + relativedelta(weeks=1),
                'user_ids': [Command.set(self.user.ids)],
                'recurring_task': True,
                'interval': 2,
                'rrule_type': 'monthly',
                'end_type': 'forever',
            })

        with freeze_time(self.date_01_01 + relativedelta(months=1)):
            task.state = '1_done'
        other_task = task.recurrence_id.task_ids - task

        self.assertEqual(
            other_task.date_deadline, task.date_deadline + relativedelta(months=2),
            "Next occurrence should have previous deadline + interval * unit",
        )
        for copied_field in ['project_id', 'name', 'description', 'tag_ids', 'user_ids']:
            self.assertEqual(other_task[copied_field], task[copied_field], f"Next occurrence's {copied_field} should have been copied")

        for reset_field in ['priority', 'stage_id', 'state']:
            self.assertNotEqual(other_task[reset_field], task[reset_field], f"Next occurrence's {reset_field} should have been reset")

    def test_recurrence_end(self):
        """ A recurrence stops at its end date, also for the tasks without deadline, or after its
        number of tasks: the archived tasks are counted, and the deleted ones lower that number. """
        # end date
        with freeze_time(self.date_01_01):
            task = self.env['project.task'].create({
                'name': 'test recurring task',
                'project_id': self.project_recurring.id,
                'recurring_task': True,
                'interval': 1,
                'rrule_type': 'monthly',
                'end_type': 'end_date',
                'until': self.date_01_01 + relativedelta(months=1, days=1),
                'date_deadline': self.date_01_01,
            })

        with freeze_time(self.date_01_01 + relativedelta(days=30)):
            task.state = '1_done'
        self.assertEqual(len(task.recurrence_id.task_ids), 2, "Since this is before the end date, next occurrence should have been created")

        last_recurring_task = task.recurrence_id.task_ids.filtered(lambda t: t != task)
        with freeze_time(self.date_01_01 + relativedelta(days=32)):
            last_recurring_task.state = '1_done'
        self.assertEqual(len(task.recurrence_id.task_ids), 2, "Since this is after the end date, next occurrence shouldn't have been created")

        # end date, without deadline: the tasks repeat until it is past
        with freeze_time(self.date_01_01):
            task = self.env['project.task'].create({
                'name': 'test recurring task without deadline',
                'project_id': self.project_recurring.id,
                'recurring_task': True,
                'rrule_type': 'daily',
                'end_type': 'end_date',
                'until': self.date_01_01 + relativedelta(days=5),
            })
            task.state = '1_done'
        self.assertEqual(len(task.recurrence_id.task_ids), 2, "Before the end date, the next occurrence should be created")

        last_recurring_task = task.recurrence_id.task_ids.filtered(lambda t: t != task)
        self.assertFalse(last_recurring_task.date_deadline)
        with freeze_time(self.date_01_01 + relativedelta(days=6)):
            last_recurring_task.state = '1_done'
        self.assertEqual(len(task.recurrence_id.task_ids), 2, "After the end date, no occurrence should be created")

        # number of tasks
        Recurrence = self.env['project.task.recurrence']
        three_times, five_times = self.env['project.task'].create([{
            'name': f'{count} times',
            'project_id': self.project_recurring.id,
            'date_deadline': datetime(2030, 1, 1, 10, 0),
            'recurring_task': True,
            'rrule_type': 'daily',
            'end_type': 'count',
            'count': count,
        } for count in (3, 5)])

        # the archived tasks are counted
        second_task = Recurrence._create_next_occurrences(three_times)
        three_times.action_archive()
        third_task = Recurrence._create_next_occurrences(second_task)
        self.assertTrue(third_task)
        self.assertFalse(Recurrence._create_next_occurrences(third_task))

        # 5 tasks, 3 created, 1 deleted: the count becomes 4, so 5 tasks are still created in total
        third_task = Recurrence._create_next_occurrences(Recurrence._create_next_occurrences(five_times))
        recurrence = five_times.recurrence_id
        five_times.unlink()
        self.assertEqual(recurrence.count, 4)
        fifth_task = Recurrence._create_next_occurrences(Recurrence._create_next_occurrences(third_task))
        self.assertTrue(fifth_task)
        self.assertFalse(Recurrence._create_next_occurrences(fifth_task))

    def test_recurrence_days_from_deadline(self):
        """ By default, the recurrence repeats on the day of the deadline, so that the next deadline
        is the current one plus the interval, but this day is never added to the days of the rule. """
        # without explicit days: the next deadline is the current one plus the interval, for the
        # task and its sub-tasks
        weekly_task, monthly_task = self.env['project.task'].create([{
            'name': 'weekly',
            'project_id': self.project_recurring.id,
            'recurring_task': True,
            'rrule_type': 'weekly',
            'date_deadline': datetime(2023, 1, 4, 10, 0),  # Wednesday
            'child_ids': [Command.create({
                'name': 'weekly sub-task',
                'project_id': self.project_recurring.id,
                'date_deadline': datetime(2023, 1, 2, 10, 0),  # Monday
            })],
        }, {
            'name': 'monthly',
            'project_id': self.project_recurring.id,
            'recurring_task': True,
            'rrule_type': 'monthly',
            'date_deadline': datetime(2023, 1, 15, 10, 0),
        }])
        weekly_copy, monthly_copy = self.env['project.task.recurrence']._create_next_occurrences(weekly_task + monthly_task)
        self.assertEqual(weekly_copy.date_deadline, datetime(2023, 1, 11, 10, 0))
        self.assertEqual(weekly_copy.child_ids.date_deadline, datetime(2023, 1, 9, 10, 0))
        self.assertEqual(monthly_copy.date_deadline, datetime(2023, 2, 15, 10, 0))

        # a rule created from a task that is not recurring yet gets the default values
        task = self.env['project.task'].create({
            'name': 'not recurring yet',
            'project_id': self.project_recurring.id,
            'date_deadline': datetime(2023, 1, 4, 10, 0),  # Wednesday
        })
        recurrence = task._create_recurrence_rule(task_ids=[Command.set(task.ids)])
        self.assertRecordValues(recurrence, [{
            'rrule_type': 'weekly',
            'interval': 1,
            'end_type': 'forever',
            'wed': True,
            'mon': False,
            'day': 4,
        }])

        # the weekday of the deadline is only a default, never added to the days of the rule
        Task = self.env['project.task'].with_context(default_project_id=self.project_recurring.id)
        week_days = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']

        # moving the deadline does not tick its weekday
        task = Task.create({
            'name': 'every Tuesday',
            'date_deadline': datetime(2023, 1, 3, 10, 0),  # Tuesday
            'recurring_task': True,
            'rrule_type': 'weekly',
            'tue': True,
        })
        task.date_deadline = datetime(2023, 1, 6, 10, 0)  # Friday
        self.env.invalidate_all()
        self.assertEqual([day for day in week_days if task[day]], ['tue'])

        # the days given on creation are the only days of the rule
        task = Task.create({
            'name': 'every Monday',
            'date_deadline': datetime(2023, 1, 1, 10, 0),  # Sunday
            'recurring_task': True,
            'rrule_type': 'weekly',
            'mon': True,
        })
        self.assertEqual([day for day in week_days if task.recurrence_id[day]], ['mon'])

        # same when a task becomes recurring
        task = Task.create({
            'name': 'every Tuesday later',
            'date_deadline': datetime(2023, 1, 4, 10, 0),  # Wednesday
        })
        task.write({'recurring_task': True, 'rrule_type': 'weekly', 'tue': True})
        self.assertEqual([day for day in week_days if task.recurrence_id[day]], ['tue'])

    def test_recurrence_timezone(self):
        """ The rule is evaluated in its timezone: the default days are those of the deadline as the
        user sees it, and the next deadline keeps the same local time. """
        Task = self.env['project.task'].with_context(default_project_id=self.project_recurring.id)
        # Monday 2023-01-09 03:00 in Kolkata (UTC+05:30)
        task = Task.with_context(tz='Asia/Kolkata').create({
            'name': 'Kolkata',
            'date_deadline': datetime(2023, 1, 8, 21, 30),
            'recurring_task': True,
            'rrule_type': 'weekly',
        })
        self.assertRecordValues(task.recurrence_id, [{
            'recurrence_tz': 'Asia/Kolkata', 'mon': True, 'sun': False, 'day': 9, 'weekday': 'MON',
        }])
        next_task = self.env['project.task.recurrence']._create_next_occurrences(task)
        self.assertEqual(next_task.date_deadline, datetime(2023, 1, 15, 21, 30), "Monday 03:00 in Kolkata")

        # across a DST change (2023-03-26 in Brussels), the local time is kept
        task = Task.create({
            'name': 'Brussels',
            'date_deadline': datetime(2023, 3, 20, 8, 0),  # Monday 09:00 CET
            'recurring_task': True,
            'rrule_type': 'weekly',
            'recurrence_tz': 'Europe/Brussels',
        })
        next_task = self.env['project.task.recurrence']._create_next_occurrences(task)
        self.assertEqual(next_task.date_deadline, datetime(2023, 3, 27, 7, 0), "Monday 09:00 CEST")

        # without timezone, the rule is evaluated in UTC, whoever closes the task
        task = Task.with_context(tz='Asia/Kolkata').create({
            'name': 'UTC',
            'date_deadline': datetime(2023, 1, 8, 21, 30),  # Sunday in UTC
            'recurring_task': True,
            'rrule_type': 'weekly',
            'recurrence_tz': False,
        })
        self.assertRecordValues(task.recurrence_id, [{'mon': False, 'sun': True, 'day': 8}])
        next_task = self.env['project.task.recurrence'].with_context(tz='Asia/Kolkata')._create_next_occurrences(task)
        self.assertEqual(next_task.date_deadline, datetime(2023, 1, 15, 21, 30))

    def test_recurring_settings_change(self):
        test_task = self.env['project.task'].create({
            'name': "Recurring Task",
            'project_id': self.project_recurring.id,
            'recurring_task': True,
        })
        self.assertTrue(test_task.recurring_task, 'The "Recurring" feature of the task should be enabled.')
        self.project_recurring.allow_recurring_tasks = False
        self.assertFalse(test_task.recurring_task, 'The "Recurring" feature of the task should be disabled when the project is not recurring anymore.')

    def test_disabling_recurrence(self):
        """
        Disabling the recurrence of one task in a recurrence suite should disable *all*
        recurrences option on the tasks linked to that recurrence
        """
        with freeze_time(self.date_01_01):
            task = self.env['project.task'].create({
                'name': 'test recurring task',
                'project_id': self.project_recurring.id,
                'recurring_task': True,
                'interval': 5,
                'rrule_type': 'daily',
                'end_type': 'forever',
            })

        with freeze_time(self.date_01_01 + relativedelta(day=1)):
            task.state = '1_done'
            other_task = self.project_recurring.task_ids - task

        with freeze_time(self.date_01_01 + relativedelta(day=2)):
            other_task.state = '1_done'

        task_c, task_b, task_a = self.env['project.task'].search([('project_id', '=', self.project_recurring.id)])

        task_b.recurring_task = False

        self.assertFalse(any((task_a + task_b + task_c).mapped('recurring_task')),
                         "All tasks in the recurrence should have their recurrence disabled")

    def test_deleting_last_recurring_task(self):
        """
        Deleting the last task of a recurrence suite should disable the recurrence
        option on the tasks remaining in that suite
        """
        with freeze_time(self.date_01_01):
            task = self.env['project.task'].create({
                'name': 'test recurring task',
                'project_id': self.project_recurring.id,
                'recurring_task': True,
                'interval': 5,
                'rrule_type': 'daily',
                'end_type': 'forever',
            })

        with freeze_time(self.date_01_01 + relativedelta(day=1)):
            task.state = '1_done'
            other_task = self.project_recurring.task_ids - task

        with freeze_time(self.date_01_01 + relativedelta(day=2)):
            other_task.state = '1_done'

        task_c, task_b, task_a = self.env['project.task'].search([('project_id', '=', self.project_recurring.id)])

        task_c.unlink()

        self.assertFalse(any((task_a + task_b).mapped('recurring_task')),
                         "The tasks left in the recurrence should have their recurrence disabled")

    @users('armandel')
    def test_closed_recurring_task(self):
        """
        When an active user closes a recurring task, the next occurrence should be created
        """
        task = self.env['project.task'].create({
            'name': 'test recurring task',
            'project_id': self.project_recurring.id,
            'recurring_task': True,
            'interval': 1,
            'rrule_type': 'daily',
            'end_type': 'forever',
        })

        self.assertEqual(len(task.recurrence_id.task_ids), 1, "recurrence should have a single task")
        task.state = '1_done'
        self.assertEqual(len(task.recurrence_id.task_ids), 2, "a new occurrence should have been created")

    def test_recurrence_copy_task_dependency(self):
        self.project_recurring.allow_task_dependencies = True
        parent_task = self.env['project.task'].with_context({'mail_create_nolog': True}).create({
            'name': 'Recurring Parent Task',
            'project_id': self.project_recurring.id,
            'recurring_task': True,
            'interval': 2,
            'rrule_type': 'monthly',
            'end_type': 'forever',
            'child_ids': [
                Command.create({
                    'name': 'Node 1',
                    'project_id': self.project_recurring.id,
                }),
                Command.create({
                    'name': 'SuperNode 2',
                    'project_id': self.project_recurring.id,
                    'child_ids': [
                        Command.create({
                            'name': 'Node 2',
                            'project_id': self.project_recurring.id,
                        })
                    ],
                }),
                Command.create({
                    'name': 'Node 3',
                    'project_id': self.project_recurring.id,
                }),
            ],
        })

        side_task1, side_task2 = self.env['project.task'].with_context({'mail_create_nolog': True}).create([{
            'name': f"Side Task {i + 1}",
            'project_id': self.project_recurring.id,
        } for i in range(2)])

        node1 = parent_task.child_ids[0]
        node2 = parent_task.child_ids[1].child_ids
        node3 = parent_task.child_ids[2]

        # Dependencies
        node1.dependent_ids = node2
        node2.dependent_ids = node3
        side_task1.dependent_ids = node2
        node3.dependent_ids = side_task2

        # Task recurrence trigger
        parent_task.state = '1_done'
        parent_task_copy = self.env['project.task'].browse(parent_task.recurrence_id._get_last_task_id_per_recurrence_id().get(parent_task.recurrence_id.id))
        self.assertNotEqual(parent_task.id, parent_task_copy.id, 'The generated recurring task should be different than the original one')

        # Newly created nodes from recurrence
        copied_children = parent_task_copy.child_ids.sorted('id')
        parent_copy_node1 = copied_children[0]
        parent_copy_node2 = copied_children[1].child_ids
        parent_copy_node3 = copied_children[2]

        # The nodes and dependencies ids of the orginal and newly created nodes should be different
        self.assertNotEqual(node1.id, parent_copy_node1.id, 'The original and copied node1 should be different')
        self.assertNotEqual(node2.id, parent_copy_node2.id, 'The original and copied node2 should be different')
        self.assertNotEqual(node3.id, parent_copy_node3.id, 'The original and copied node3 should be different')

        self.assertNotEqual(node1.dependent_ids.ids, parent_copy_node1.dependent_ids.ids, 'The dependencies of the original and copied node1 should be different')
        self.assertEqual(node1.depend_on_ids.ids, parent_copy_node1.depend_on_ids.ids, 'The dependencies of the original and copied node1 should be different')
        self.assertNotEqual(node2.dependent_ids.ids, parent_copy_node2.dependent_ids.ids, 'The dependencies of the original and copied node2 should be different')
        self.assertNotEqual(node2.depend_on_ids.ids, parent_copy_node2.depend_on_ids.ids, 'The dependencies of the original and copied node2 should be different')
        self.assertEqual(node3.dependent_ids.ids, parent_copy_node3.dependent_ids.ids, 'The dependencies of the original and copied node3 should be different')
        self.assertNotEqual(node3.depend_on_ids.ids, parent_copy_node3.depend_on_ids.ids, 'The dependencies of the original and copied node3 should be different')

        # However, the dependency structure of the orginal and newly created nodes should be the same
        self.assertEqual(parent_copy_node1.dependent_ids.ids, parent_copy_node2.ids, 'Node1copy - Node2copy relation should be present')
        self.assertEqual(parent_copy_node2.dependent_ids.ids, parent_copy_node3.ids, 'Node2copy - Node3copy relation should be present')
        self.assertEqual(parent_copy_node3.dependent_ids.ids, side_task2.ids, 'Node3 - SideTask2 relation should be present')

        self.assertEqual(len(parent_copy_node1.depend_on_ids), 0)
        self.assertCountEqual(parent_copy_node2.depend_on_ids.ids, [parent_copy_node1.id, side_task1.id], 'Node2copy - Node1copy and Node2copy - SideTask1 relations should be present')
        self.assertEqual(parent_copy_node3.depend_on_ids.ids, parent_copy_node2.ids, 'Node3copy - Node2copy relation should be present')

        # The original nodes dependencies should remain untouched by the creation of the new nodes
        self.assertEqual(node1.dependent_ids.ids, node2.ids, 'Node1 - Node2 relation should be present')
        self.assertEqual(node2.dependent_ids.ids, node3.ids, 'Node2 - Node3 relation should be present')
        self.assertEqual(node3.dependent_ids.ids, side_task2.ids, 'Node3 - SideTask2 relation should be present')

        self.assertEqual(len(node1.depend_on_ids), 0)
        self.assertCountEqual(node2.depend_on_ids.ids, [node1.id, side_task1.id], 'Node2 - Node1 and Node2 - SideTask1 relations should be present')
        self.assertEqual(node3.depend_on_ids.ids, node2.ids, 'Node3 - Node2 relation should be present')

        # The side tasks should now have dependencies from both the original and copied tasks
        self.assertCountEqual(side_task1.dependent_ids.ids, [node2.id, parent_copy_node2.id], 'SideTask1 - Node2 and SideTask1 - Node2copy relations should be present')
        self.assertEqual(len(side_task2.dependent_ids), 0)

        self.assertEqual(len(side_task1.depend_on_ids), 0)
        self.assertCountEqual(side_task2.depend_on_ids.ids, [node3.id, parent_copy_node3.id], 'SideTask2 - Node3 and SideTask2 - Node3copy relations should be present')

    def test_next_occurrence_batch_call(self):
        tasks = self.env['project.task'].with_context({'mail_create_nolog': True}).create([
            {
                'name': 'Recurring Task 1',
                'project_id': self.project_recurring.id,
                'recurring_task': True,
                'rrule_type': 'weekly',
                'end_type': 'forever',
                'date_deadline': "2023-01-01 00:00:00",
                'child_ids': [
                    Command.create({
                        'name': 'R1 Sub Task 1',
                        'project_id': self.project_recurring.id,
                        'date_deadline': "2023-01-02 00:00:00",
                        'child_ids': [
                            Command.create({
                                'name': 'R1 Sub Task 2',
                                'project_id': self.project_recurring.id,
                                'date_deadline': "2023-01-03 00:00:00",
                            })
                        ],
                    }),
                ],
            },
            {
                'name': 'Recurring Task 2',
                'project_id': self.project_recurring.id,
                'recurring_task': True,
                'rrule_type': 'weekly',
                'end_type': 'forever',
                'date_deadline': "2023-01-04 00:00:00",
                'child_ids': [
                    Command.create({
                        'name': 'R2 Sub Task',
                        'project_id': self.project_recurring.id,
                        'date_deadline': "2023-01-05 00:00:00",
                    }),
                ],
            },
        ])
        tasks_copy = self.env['project.task.recurrence']._create_next_occurrences(tasks)
        # Every date should be 1 week later
        self.assertEqual(datetime(2023, 1, 8, 0, 0), tasks_copy[0].date_deadline)
        self.assertEqual(datetime(2023, 1, 9, 0, 0), tasks_copy[0].child_ids.date_deadline)
        self.assertEqual(datetime(2023, 1, 10, 0, 0), tasks_copy[0].child_ids.child_ids.date_deadline)
        self.assertEqual(datetime(2023, 1, 11, 0, 0), tasks_copy[1].date_deadline)
        self.assertEqual(datetime(2023, 1, 12, 0, 0), tasks_copy[1].child_ids.date_deadline)

    def test_recurrent_tasks_without_archive_user(self):
        task = self.env['project.task'].create({
            'project_id': self.project_recurring.id,
            'name': 'Test task',
            'stage_id': self.stage_b.id,
            'user_ids': [Command.set([self.user.id, self.user_projectuser.id])],
            'recurring_task': True,
            'end_type': 'forever',
        })
        self.user_projectuser.action_archive()
        task.write({'state': '1_done'})
        self.assertEqual((task.recurrence_id.task_ids - task).user_ids, self.user)

    def test_recurrent_sub_tasks_without_archive_user(self):
        """
        Test the behavior of recurring tasks when a user assigned to a child task is archived.
        Steps:
        1. Create a parent task with a recurring rule.
        2. Add a child task with assigned users.
        3. Archive one of the users assigned to the child task.
        4. Complete the parent task to generate a recurring task.
        5. Verify the new task excludes archived users.
        """
        parent_task = self.env['project.task'].create({
            'project_id': self.project_recurring.id,
            'name': 'Task A',
            'stage_id': self.stage_b.id,
            'recurring_task': True,
            'end_type': 'forever',
            'child_ids': [Command.create({
                'project_id': self.project_recurring.id,
                'name': 'Sub task A',
                'stage_id': self.stage_b.id,
                'user_ids': [Command.set([self.user.id, self.user_projectuser.id])],
            })],
        })
        self.user_projectuser.action_archive()
        parent_task.write({'state': '1_done'})
        self.assertEqual((parent_task.recurrence_id.task_ids - parent_task).child_ids.user_ids, self.user)

    def test_close_recurring_task_private_project(self):
        """
            Test that an assigned employee to a recurrent task can close it
            even when they don't have access to the project.

            Test Case:
            ==========
            1) Create a private project with a parent task and a recurrent subtask.
            2) assign an employee to the subtask.
            3) Ensure the employee can close the subtask even if they don't have
               access to the project.
        """
        employee = self.env['res.users'].create({
            'name': 'Employee',
            'login': 'employee',
            'email': 'employee@odoo.com',
            'group_ids': [(6, 0, [self.env.ref('project.group_project_user').id])],
        })
        private_project = self.env['project.project'].create({
            'name': 'Private Project',
            'privacy_visibility': 'followers',
        })
        task = self.env['project.task'].create({
            'name': 'Parent Task',
            'project_id': private_project.id,
            'user_ids': [(4, employee.id)],
            'recurring_task': True,
            'end_type': 'forever',
            'state': '01_in_progress',
        })

        self.env.invalidate_all()
        task.with_user(employee).write({'state': '1_done'})
        self.assertEqual(task.state, '1_done', "The employee should be able to mark the task as done.")
