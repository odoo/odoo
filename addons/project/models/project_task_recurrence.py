# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, Command, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.intervals import Intervals

from datetime import datetime, time, timezone, UTC
from dateutil.relativedelta import relativedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ProjectTaskRecurrence(models.Model):
    _name = 'project.task.recurrence'
    _description = 'Task Recurrence'

    task_ids = fields.One2many('project.task', 'recurrence_id', copy=False)

    repeat_interval = fields.Integer(string='Repeat Every', default=1)
    repeat_unit = fields.Selection([
        ('day', 'Days'),
        ('week', 'Weeks'),
        ('month', 'Months'),
        ('year', 'Years'),
    ], default='week', export_string_translation=False)
    repeat_type = fields.Selection([
        ('forever', 'Forever'),
        ('until', 'Until'),
    ], default="forever", string="Until")
    repeat_until = fields.Date(string="End Date")

    @api.constrains('repeat_interval')
    def _check_repeat_interval(self):
        if self.filtered(lambda t: t.repeat_interval <= 0):
            raise ValidationError(_('The interval should be greater than 0'))

    @api.constrains('repeat_type', 'repeat_until')
    def _check_repeat_until_date(self):
        today = fields.Date.context_today(self)
        if self.filtered(lambda t: t.repeat_type == 'until' and t.repeat_until < today):
            raise ValidationError(_('The end date should be in the future'))

    @api.model
    def _get_recurring_fields_to_copy(self):
        return [
            'recurrence_id',
        ]

    @api.model
    def _get_recurring_fields_to_postpone(self):
        return [
            'date_deadline',
        ]

    def _get_last_task_id_per_recurrence_id(self):
        return {} if not self else {
            recurrence.id: max_task_id
            for recurrence, max_task_id in self.env['project.task'].sudo()._read_group(
                [('recurrence_id', 'in', self.ids)],
                ['recurrence_id'],
                ['id:max'],
            )
        }

    def _get_first_task_id_per_recurrence_id(self):
        return {} if not self else {
            recurrence.id: min_task_id
            for recurrence, min_task_id in self.env['project.task'].sudo().with_context(active_test=False)._read_group(
                [('recurrence_id', 'in', self.ids)],
                ['recurrence_id'],
                ['id:min'],
            )
        }

    def _get_first_tasks_per_recurrence_id(self):
        ''' Return, for each recurrence, its first task followed by all its subtasks, even the archived ones. '''
        first_tasks = self.env['project.task'].sudo().browse(self._get_first_task_id_per_recurrence_id().values())
        return {
            task.recurrence_id.id: task | task.with_context(active_test=False)._get_subtasks_recursively()
            for task in first_tasks
        }

    def _get_recurrence_delta(self):
        return relativedelta(**{
            f"{self.repeat_unit}s": self.repeat_interval
        })

    def _get_tz(self, task):
        return (
            self.env.user.tz
            or self.env.context.get('tz')
            or (task.company_id or self.env.company).tz
            or 'UTC'
        )

    def _postpone_value(self, value, task):
        delta = self._get_recurrence_delta()
        if not isinstance(value, datetime):
            return value + delta
        try:
            tz = ZoneInfo(self._get_tz(task))
        except ZoneInfoNotFoundError:
            tz = timezone.utc
        local_value = value.replace(tzinfo=timezone.utc).astimezone(tz).replace(tzinfo=None)
        return (local_value + delta).replace(tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)

    @api.model
    def _create_next_occurrences(self, occurrences_from):
        tasks_copy = self.env['project.task']

        def should_create_occurrence(task):
            rec = task.recurrence_id.sudo()
            return (
                rec.repeat_type != 'until' or
                not task.date_deadline or
                rec.repeat_until and
                (task.date_deadline + rec._get_recurrence_delta()).date() <= rec.repeat_until
            )

        occurrences_from = occurrences_from.filtered(should_create_occurrence)

        if occurrences_from:
            recurrence_by_task = {task: task.recurrence_id.sudo() for task in occurrences_from}
            first_tasks_per_recurrence_id = occurrences_from.recurrence_id._get_first_tasks_per_recurrence_id()

            # the time off and contracts are fetched once, for the assignees of all the tasks and their subtasks
            tasks_to_check = occurrences_from | occurrences_from._get_subtasks_recursively()
            first_tasks = self.env['project.task'].sudo().union(first_tasks_per_recurrence_id.values())
            deadlines = tasks_to_check.filtered('date_deadline').mapped('date_deadline')
            # no next deadline is later than the last one postponed by the longest recurrence
            deadlines += [max(deadlines) + recurrence._get_recurrence_delta() for recurrence in recurrence_by_task.values() if deadlines]
            leaves_per_resource, calendars_per_resource = self._get_time_off_and_contracts(
                tasks_to_check.user_ids | first_tasks.user_ids, deadlines)

            tasks_copy = self.env['project.task'].sudo().create(
                self._create_next_occurrences_values(
                    recurrence_by_task, first_tasks_per_recurrence_id, leaves_per_resource, calendars_per_resource)
            ).sudo(False)
            occurrences_from._resolve_copied_dependencies(tasks_copy)
        return tasks_copy

    @api.model
    def _create_next_occurrences_values(self, recurrence_by_task, first_tasks_per_recurrence_id, leaves_per_resource, calendars_per_resource, parent_deadline=False):
        tasks = self.env['project.task'].concat(recurrence_by_task.keys())
        list_create_values = []
        list_copy_data = tasks.with_context(copy_project=True, active_test=False).sudo().copy_data()
        list_fields_to_copy = tasks._read_format(self._get_recurring_fields_to_copy())
        list_fields_to_postpone = tasks._read_format(self._get_recurring_fields_to_postpone())

        for task, copy_data, fields_to_copy, fields_to_postpone in zip(
            tasks,
            list_copy_data,
            list_fields_to_copy,
            list_fields_to_postpone
        ):
            recurrence = recurrence_by_task[task]
            fields_to_postpone.pop('id', None)
            deadline = task.date_deadline or parent_deadline
            create_values = {
                'priority': '0',
                'stage_id': task.sudo().project_id.type_ids[0].id if task.sudo().project_id.type_ids else task.stage_id.id,
                'child_ids': [Command.create(vals) for vals in self._create_next_occurrences_values(
                    {child: recurrence for child in task.child_ids}, first_tasks_per_recurrence_id, leaves_per_resource, calendars_per_resource, deadline)]
            }
            create_values.update({
                field: value[0] if isinstance(value, tuple) else value
                for field, value in fields_to_copy.items()
            })
            create_values.update({
                field: value and recurrence._postpone_value(value, task)
                for field, value in fields_to_postpone.items()
            })

            if deadline:
                # the recurring task is compared to the first one, a subtask to the first subtask with the same name
                first_tasks = first_tasks_per_recurrence_id[recurrence.id]
                original_task = first_tasks[0] if task.recurrence_id else first_tasks[1:].filtered(lambda t: t.name == task.name)[:1]
                copy_data = self._filter_non_working_employees(
                    copy_data,
                    original_task,
                    task,
                    [deadline, recurrence._postpone_value(deadline, task)],
                    leaves_per_resource,
                    calendars_per_resource)

            copy_data.update(create_values)
            list_create_values.append(copy_data)

        return list_create_values

    def _filter_non_working_employees(self, data, original_task, last_task, deadlines, leaves_per_resource, calendars_per_resource):
        '''
        Filters out all users that should not be assigned to this particular recurrent task
        and adds back in the users that should be assigned, if they weren't in the previous task.

        :param data: the data used to create this recurrent task

        :param original_task: the task that originally started the recurrence, or its subtask with the same name

        :param last_task: the previous task that triggered the creation of this task

        :param deadlines: the deadlines of the previous task and of this task

        :param leaves_per_resource: the time off of the users, see `_get_time_off_and_contracts`

        :param calendars_per_resource: the contracts of the users, see `_get_time_off_and_contracts`

        :return: the updated data with the correct users.
        '''
        last_unavailable, next_unavailable = self._get_unavailable_users(
            original_task.user_ids | last_task.user_ids,
            deadlines,
            leaves_per_resource,
            calendars_per_resource)

        # add back unavailable users from last task, not the ones removed by hand
        removed_users = (original_task.user_ids - last_task.user_ids) & last_unavailable
        users_to_add = (removed_users - next_unavailable).filtered('active')

        # filter out users
        users_to_remove = last_task.user_ids & next_unavailable

        data.setdefault('user_ids', [])
        data['user_ids'] += [Command.link(user_id) for user_id in users_to_add.ids]
        data['user_ids'] += [Command.unlink(user_id) for user_id in users_to_remove.ids]
        return data

    def _get_unavailable_users(self, users, deadlines, leaves_per_resource, calendars_per_resource):
        '''
        Return, for each deadline, the users on time off or out of contract on its day, in their
        timezone. Working schedules and public holidays are not taken into account.

        :param leaves_per_resource: the time off of the users, see `_get_time_off_and_contracts`
        :param calendars_per_resource: the contracts of the users, see `_get_time_off_and_contracts`
        '''
        resources = users.sudo().resource_ids

        def is_unavailable(resource, deadline):
            tz = ZoneInfo(resource.tz)
            day = deadline.replace(tzinfo=UTC).astimezone(tz).date()
            day = Intervals([(datetime.combine(day, time.min, tzinfo=tz), datetime.combine(day, time.max, tzinfo=tz), resource)])
            return leaves_per_resource[resource.id] & day or not any(validity & day for validity in calendars_per_resource[resource.id].values())

        return [resources.filtered(lambda r: is_unavailable(r, deadline)).user_id for deadline in deadlines]

    def _get_time_off_and_contracts(self, users, deadlines):
        '''
        Return the time off and the contracts of the users around the deadlines, as
        ({resource id: Intervals}, {resource id: {calendar: Intervals}}).
        Public holidays are not taken into account.
        '''
        resources = users.sudo().resource_ids
        if not resources or not deadlines:
            return {}, {}
        # with a day of margin to cover the day of each timezone
        start = datetime.combine(min(deadlines).date(), time.min, tzinfo=UTC) - relativedelta(days=1)
        end = datetime.combine(max(deadlines).date(), time.max, tzinfo=UTC) + relativedelta(days=1)
        # time off of the resources, without the public holidays
        leaves = self.env['resource.calendar'].sudo()._leave_intervals_batch(
            start, end, resources._get_resources_per_tz(), [('count_as', '=', 'absence'), ('resource_id', '!=', False)])
        # no calendar to a resource out of contract
        calendars = resources._get_calendars_validity_within_period(start, end)
        return leaves, calendars
