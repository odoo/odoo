from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import api, models
from odoo.fields import Domain

from odoo.addons.hr_work_entry.models.hr_time_rule_source_mixin import _to_local_date


class ResourceCalendarLeaves(models.Model):
    _inherit = 'resource.calendar.leaves'

    def _get_time_rule_affected(self):
        """Return the employees affected by the public holidays of ``self``.

        A public holiday (leave without resource) affects the employees of its schedule, or
        else of its company.

        :return: ``[(employee, date_from, date_to)]``, aware UTC datetimes
        :rtype: list
        """
        ph_leaves = self.filtered(lambda l: not l.resource_id and l.date_from and l.date_to)
        if not ph_leaves:
            return []

        global_leaves = ph_leaves.filtered(lambda l: not l.calendar_id)
        calendar_leaves = ph_leaves.filtered('calendar_id')

        domains = []
        if global_leaves:
            company_ids = global_leaves.company_id.ids
            domains.append(Domain('company_id', 'in', company_ids) if company_ids else Domain.TRUE)
        if calendar_leaves:
            domains.append(Domain('resource_calendar_id', 'in', calendar_leaves.calendar_id.ids))
        if not domains:
            return []

        all_employees = self.env['hr.employee'].sudo().search(Domain.OR(domains))
        if not all_employees:
            return []

        affected = []
        for leave in ph_leaves:
            df = leave.date_from.replace(tzinfo=UTC)
            dt = leave.date_to.replace(tzinfo=UTC)
            if leave.calendar_id:
                emps = all_employees.filtered(lambda e, c=leave.calendar_id: e.resource_calendar_id == c)
            elif leave.company_id:
                emps = all_employees.filtered(lambda e, cid=leave.company_id.id: e.company_id.id == cid)
            else:
                emps = all_employees
            affected.extend((emp, df, dt) for emp in emps)
        return affected

    def _get_counted_absence_affected(self):
        """Return the past weeks of the employees whose time off of ``self`` is counted toward the
        threshold of an active weekly rule (``hr.time.rule._get_threshold_work_entry_types``).

        The attendances of a week are evaluated by the weekly rules once the week is over: a time
        off validated, refused or moved afterwards changes the hours counted for that week. Only
        the part before the current week is returned (started on the earliest ``week_start`` of the
        active weekly rules): the current week is evaluated when it ends.

        :return: ``(affected, week_rules)``: ``[(employee, date_from, date_to)]`` with dates in the
            employee's timezone, and the weekly rules counting the types of the time off
        :rtype: tuple
        """
        week_rules = self.env['hr.time.rule']
        leaves = self.filtered(lambda leave: leave.resource_id and leave.date_from and leave.date_to and leave.work_entry_type_id)
        if not leaves:
            return [], week_rules
        leave_types = leaves.sudo().work_entry_type_id
        week_rules = week_rules.sudo().search([
            ('active', '=', True),
            ('quantity_period', '=', 'week'),
            '|', ('company_id', '=', False), ('company_id', 'in', self.env.companies.ids),
        ]).filtered(lambda rule: rule._get_threshold_work_entry_types() & leave_types)
        if not week_rules:
            return [], week_rules
        counted_types = self.env['hr.work.entry.type']
        for rule in week_rules:
            counted_types |= rule._get_threshold_work_entry_types()
        today = date.today()
        current_week_start = min(
            today - timedelta(days=(today.weekday() - int(rule.week_start or '0')) % 7)
            for rule in week_rules
        )
        leaves = leaves.filtered(lambda leave: leave.sudo().work_entry_type_id & counted_types)
        employees = self.env['hr.employee'].sudo().search([('resource_id', 'in', leaves.resource_id.ids)])
        employee_by_resource = {employee.resource_id: employee for employee in employees}
        affected = []
        for leave in leaves:
            employee = employee_by_resource.get(leave.resource_id)
            if not employee:
                continue
            date_from = _to_local_date(employee, leave.date_from)
            date_to = min(_to_local_date(employee, leave.date_to), current_week_start - timedelta(days=1))
            if date_from <= date_to:
                affected.append((employee, date_from, date_to))
        return affected, week_rules

    def _retrigger_counted_absences(self, affected):
        """Re-run the weekly ``exceed`` rules on the attendances of the past weeks of a time off
        counted toward their threshold (see :meth:`_get_counted_absence_affected`): more hours
        counted move more worked hours to the outputs of the rules."""
        if affected:
            self.env['hr.attendance']._process_time_rules_for(affected, rule_period='week', rule_operator='exceed')

    def _flag_counted_absence_outputs(self, affected, week_rules):
        """Flag ``source_stale`` the outputs of ``week_rules`` in the weeks of ``affected``.

        Fewer hours counted (a time off refused, cancelled or moved after the evaluation of its
        week) cannot give back the outputs already written (the rules split and reclassify their
        sources), like a removed attendance: the outputs are flagged for review instead.
        """
        outputs = self.env['hr.attendance']
        for employee, date_from, date_to in affected:
            tz = ZoneInfo(employee.sudo()._get_tz())
            for rule in week_rules:
                week_start = int(rule.week_start or '0')
                start = date_from - timedelta(days=(date_from.weekday() - week_start) % 7)
                stop = date_to + timedelta(days=(week_start - 1 - date_to.weekday()) % 7 + 1)
                outputs |= self.env['hr.attendance'].sudo().search([
                    ('employee_id', '=', employee.id),
                    ('time_rule_id', 'in', week_rules.ids),
                    ('check_in', '>=', datetime.combine(start, time.min, tzinfo=tz).astimezone(UTC).replace(tzinfo=None)),
                    ('check_in', '<', datetime.combine(stop, time.min, tzinfo=tz).astimezone(UTC).replace(tzinfo=None)),
                ])
        if outputs:
            outputs.with_context(skip_time_rules=True).write({'source_stale': True})

    def _retrigger_time_rules(self):
        """Re-run the time rules on the attendances of the employees affected by the public
        holidays of ``self``, and the weekly rules of the past weeks of the time off counted
        toward their threshold; called on create, write (old and new values) and unlink."""
        affected = self._get_time_rule_affected()
        if affected:
            self.env['hr.attendance']._process_time_rules_for(affected)
        self._retrigger_counted_absences(self._get_counted_absence_affected()[0])

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        res._retrigger_time_rules()
        return res

    def write(self, vals):
        affects_time_rules = bool({'date_from', 'date_to', 'resource_id', 'calendar_id', 'work_entry_type_id'} & set(vals.keys()))
        old_affected = self._get_time_rule_affected() if affects_time_rules else []
        old_counted = self._get_counted_absence_affected() if affects_time_rules else ([], None)
        res = super().write(vals)
        if affects_time_rules:
            if old_affected:
                self.env['hr.attendance']._process_time_rules_for(old_affected)
            if old_counted[0]:
                self._flag_counted_absence_outputs(*old_counted)
            self._retrigger_time_rules()
        return res

    def unlink(self):
        affected = self._get_time_rule_affected()
        counted = self._get_counted_absence_affected()
        res = super().unlink()
        if affected:
            self.env['hr.attendance']._process_time_rules_for(affected)
        if counted[0]:
            self._flag_counted_absence_outputs(*counted)
        return res
