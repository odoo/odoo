# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from zoneinfo import ZoneInfo

from odoo import _, api, Command, fields, models
from odoo.exceptions import ValidationError


class ProjectTaskRecurrence(models.Model):
    _name = 'project.task.recurrence'
    _inherit = ['mail.recurrence.rule.mixin']
    _description = 'Task Recurrence'

    task_ids = fields.One2many('project.task', 'recurrence_id', copy=False)

    def _inverse_rrule(self):
        # The rule is only built from the recurrence fields, never set from an rrule string.
        # Parsing it back would turn 'forever' into 'count' (forever is serialized with a count limit).
        pass

    @api.constrains('interval')
    def _check_repeat_interval(self):
        if self.filtered(lambda t: t.interval <= 0):
            raise ValidationError(_('The interval should be greater than 0'))

    @api.constrains('end_type', 'until')
    def _check_repeat_until_date(self):
        today = fields.Date.context_today(self)
        if self.filtered(lambda t: t.end_type == 'end_date' and t.until < today):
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

    def _get_timezone(self):
        # The next dates must not depend on the user who closes the task: without a timezone,
        # the rule is evaluated in UTC, not in the timezone of the user.
        return ZoneInfo(self.recurrence_tz or 'UTC')

    def _get_next_date(self, current_date):
        """ Return the date of the recurrence following `current_date`, as naive UTC datetimes. """
        self.ensure_one()
        return next((date for date in self._get_utc_occurrences(current_date) if date > current_date), None)

    @api.model
    def _get_anchor_date(self, task):
        """ Return the date the next occurrence of `task` is computed from: its deadline, else its
        first date to postpone (e.g. its planned date), else False. """
        task = task.sudo()
        return task.date_deadline or next(
            (task[field] for field in self._get_recurring_fields_to_postpone() if task[field]), False,
        )

    def _get_postpone_delta(self, task):
        """ Return how much the dates of the next occurrence of `task` must be postponed:
        the gap between its anchor date and the next date of the recurrence, so that all of
        its dates, and those of its sub-tasks, keep the same gaps.
        """
        self.ensure_one()
        anchor = self._get_anchor_date(task)
        next_date = anchor and self._get_next_date(anchor)
        return next_date and next_date - anchor

    @api.model
    def _create_next_occurrences(self, occurrences_from):
        tasks_copy = self.env['project.task']

        # the archived tasks are counted too, the deleted ones are removed from the count (see `project.task`)
        count_recurrences = occurrences_from.recurrence_id.sudo().filtered(lambda rec: rec.end_type == 'count')
        task_count_per_recurrence = dict(self.env['project.task'].sudo().with_context(active_test=False)._read_group(
            [('recurrence_id', 'in', count_recurrences.ids)], ['recurrence_id'], ['__count'],
        )) if count_recurrences else {}

        now = fields.Datetime.now()

        def should_create_occurrence(task):
            rec = task.recurrence_id.sudo()
            if rec.end_type == 'count' and task_count_per_recurrence.get(rec, 0) >= rec.count:
                return False
            # a task without any date repeats while the recurrence has occurrences left from now,
            # e.g. until its end date
            return bool(rec._get_next_date(self._get_anchor_date(task) or now))

        occurrences_from = occurrences_from.filtered(should_create_occurrence)

        if occurrences_from:
            recurrence_by_task = {task: task.recurrence_id.sudo() for task in occurrences_from}
            tasks_copy = self.env['project.task'].sudo().create(
                self._create_next_occurrences_values(recurrence_by_task)
            ).sudo(False)
            occurrences_from._resolve_copied_dependencies(tasks_copy)
        return tasks_copy

    @api.model
    def _create_next_occurrences_values(self, recurrence_by_task, postpone_delta_by_task=None):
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
            # sub-tasks are postponed as much as their parent task
            if postpone_delta_by_task and postpone_delta_by_task.get(task):
                postpone_delta = postpone_delta_by_task[task]
            else:
                postpone_delta = recurrence._get_postpone_delta(task)
            create_values = {
                'priority': '0',
                'stage_id': task.sudo().project_id.type_ids[0].id if task.sudo().project_id.type_ids else task.stage_id.id,
                'child_ids': [Command.create(vals) for vals in self._create_next_occurrences_values(
                    {child: recurrence for child in task.child_ids},
                    {child: postpone_delta for child in task.child_ids},
                )],
            }
            create_values.update({
                field: value[0] if isinstance(value, tuple) else value
                for field, value in fields_to_copy.items()
            })
            create_values.update({
                field: value + postpone_delta if value and postpone_delta else value
                for field, value in fields_to_postpone.items()
            })
            copy_data.update(create_values)
            list_create_values.append(copy_data)

        return list_create_values
