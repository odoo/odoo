# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import UTC, timedelta
from odoo import api, fields, models
from odoo.fields import Domain
from odoo.exceptions import ValidationError


class HrVersion(models.Model):
    """ Write and Create:
        Special case when setting a contract as running:
        If there is already a validated time off over another contract
        with a different schedule, split the time off, before the
        _check_contracts raises an issue.
        If there are existing leaves that are spanned by this new
        contract, update their resource calendar to the current one.
    """
    # TODO BIOUTIFY ME (the whole file :)
    _inherit = 'hr.version'
    _description = 'Employee Contract'

    def _get_hr_responsible_domain(self):
        return [('share', '=', False), ('company_ids', 'in', self.env.company.ids), ('all_group_ids', 'in', self.env.ref('hr_holidays.group_hr_holidays_user').id)]
    hr_responsible_id = fields.Many2one(ui_domain=lambda self: self._get_hr_responsible_domain())
    allocation_from_working_schedule_id = fields.Many2one('hr.leave.allocation', string="Allocation from working schedule", copy=False, groups="hr.group_hr_user")

    leave_manager_id = fields.Many2one(
        'res.users', string='Time Off Approver',
        compute='_compute_leave_manager', store=True, readonly=False, index='btree_not_null',
        ui_domain="[('share', '=', False), ('company_ids', 'in', company_id)]",
        help='Select the user responsible for approving "Time Off" of this employee.\n'
             'If empty, the approval is done by an Administrator or Approver (determined in settings/users).')

    @api.depends('parent_id')
    def _compute_leave_manager(self):
        for version in self:
            previous_manager = version._origin.parent_id.user_id
            manager = version.parent_id.user_id
            if manager and version.leave_manager_id and version.leave_manager_id == previous_manager:
                version.leave_manager_id = manager
            elif not version.leave_manager_id:
                version.leave_manager_id = False

    @api.constrains('contract_date_start', 'contract_date_end')
    def _check_contracts(self):
        """Check that the time off of the versions does not span different working schedules."""
        self._get_leaves()._check_contracts()

    @api.model_create_multi
    def create(self, vals_list):
        """Create versions, moving the time off of the employees to the new working schedules.

        See the class docstring; also creates the allocation of the working schedule's accrual
        plan (:meth:`_action_trigger_accrual_plan_working_schedule`).
        """
        if self.env.context.get('salary_simulation'):
            return super().create(vals_list)
        all_new_leave_origin = []
        all_new_leave_vals = []
        leaves_state = {}
        created_versions = self.env['hr.version']
        versions_to_trigger = self.env['hr.version']
        for vals in vals_list:
            if not 'employee_id' in vals or not 'resource_calendar_id' in vals:
                created_versions |= super().create(vals)
                continue
            leaves = self._get_leaves_from_vals(vals)
            start_date = self._get_start_date_from_vals(vals)
            is_created = False
            for leave in leaves:
                refuse_leave = leave.request_date_from < start_date
                leaves_state = self._update_leave_state(leave, leaves_state, refuse_leave)
                if not is_created:
                    created_versions |= super().create([vals])
                    is_created = True
                overlapping_versions = self._check_overlapping_contract(leave)
                if len(overlapping_versions.resource_calendar_id) > 1:
                    all_new_leave_origin, all_new_leave_vals = self._populate_all_new_leave_vals_from_split_leave(
                        all_new_leave_origin, all_new_leave_vals, overlapping_versions, leave, leaves_state)
                else:
                    self._update_leave_calendar(leave, overlapping_versions)
            # TODO FIXME
            # to keep creation order, not ideal but ok for now.
            if not is_created:
                created_versions |= super().create([vals])
            versions_to_trigger |= created_versions[-1]
        versions_to_trigger._action_trigger_accrual_plan_working_schedule()
        try:
            if all_new_leave_vals:
                self._create_all_new_leave(all_new_leave_origin, all_new_leave_vals)
        except ValidationError as e:
            # In case a validation error is thrown due to holiday creation with the new resource calendar (which can
            # increase their duration), we catch this error to display a more meaningful error message.
            raise ValidationError(
                self.env._("Changing the contract on this employee changes their working schedule in a period "
                           "they already took leaves. Changing this working schedule changes the duration of "
                           "these leaves in such a way the employee no longer has the required allocation for "
                           "them. Please review these leaves and/or allocations before changing the contract.\n\n"
                           "This error has been triggered by:\n") + str(e))

        self._cut_leaves_on_versions(
            created_versions._get_leaves_windows(), self.env['hr.leave'].browse(leave.id for leave in all_new_leave_origin))

        for employee in created_versions.grouped('employee_id'):
            for version in employee.version_ids.filtered(lambda v: v.allocation_from_working_schedule_id):
                if version.allocation_from_working_schedule_id.date_to != version.date_end:
                    version.allocation_from_working_schedule_id.write({'date_to': version.date_end})

        return created_versions

    def write(self, vals):
        """Write on versions, moving the time off when the contract dates or the schedule change.

        Time off spanning versions with different schedules is split, others get the new
        schedule. Changing the schedule also preserves the hours of allocations in hours and
        recreates the working schedule's accrual allocation.
        """
        # we do not want to run this logic if these fields were not affected or if we are in a simulated contract
        if not any(field in vals for field in ['contract_date_start', 'contract_date_end', 'date_version', 'resource_calendar_id']) or self.env.context.get('salary_simulation'):
            if 'active' not in vals or self.env.context.get('salary_simulation'):
                return super().write(vals)
            # archiving or restoring a version changes the days it covers
            windows = self._get_leaves_windows()
            result = super().write(vals)
            self._cut_leaves_on_versions(self._merge_leaves_windows(windows, self._get_leaves_windows()))
            return result

        all_new_leave_origin = []
        all_new_leave_vals = []
        leaves_state = {}
        windows = self._get_leaves_windows()

        # Pre-fetch leaves per contract BEFORE write, using post-write effective dates
        # so we don't pull leaves outside the version's effective period.
        contract_leaves = {}
        for contract in self:
            resource_calendar_id = vals.get('resource_calendar_id', contract.resource_calendar_id.id)
            extra_domain = [('resource_calendar_id', '!=', resource_calendar_id)] if resource_calendar_id else None
            new_date_version = fields.Date.from_string(vals.get('date_version') or contract.date_version)
            new_contract_date_start = fields.Date.from_string(
                vals.get('contract_date_start') or contract.sudo().contract_date_start or new_date_version
            )
            min_date = max(new_contract_date_start, new_date_version)
            contract_leaves[contract.id] = contract._get_leaves(extra_domain=extra_domain, min_date=min_date)

        result = super().write(vals)

        # Process leaves now that DB reflects new contract state
        for contract in self:
            for leave in contract_leaves[contract.id]:
                overlapping_versions = self._check_overlapping_contract(leave)
                if len(overlapping_versions.resource_calendar_id) > 1:
                    leaves_state = self._update_leave_state(leave, leaves_state, True)
                    all_new_leave_origin, all_new_leave_vals = self._populate_all_new_leave_vals_from_split_leave(
                        all_new_leave_origin, all_new_leave_vals, overlapping_versions, leave, leaves_state)
                else:
                    self._update_leave_calendar(leave, overlapping_versions)

        try:
            if all_new_leave_vals:
                self._create_all_new_leave(all_new_leave_origin, all_new_leave_vals)
        except ValidationError as e:
            # In case a validation error is thrown due to holiday creation with the new resource calendar (which can
            # increase their duration), we catch this error to display a more meaningful error message.
            raise ValidationError(
                self.env._("Changing the contract on this employee changes their working schedule in a period "
                           "they already took leaves. Changing this working schedule changes the duration of "
                           "these leaves in such a way the employee no longer has the required allocation for "
                           "them. Please review these leaves and/or allocations before changing the contract.\n\n"
                           "This error has been triggered by:\n") + str(e))

        if {'contract_date_start', 'contract_date_end', 'date_version', 'active'} & vals.keys():
            self._cut_leaves_on_versions(
                self._merge_leaves_windows(windows, self._get_leaves_windows()),
                self.env['hr.leave'].browse(leave.id for leave in all_new_leave_origin))

        if 'resource_calendar_id' in vals:
            # Hour-based allocations store their duration in number_of_days, from
            # which the accrued hours (number_of_hours) are derived using
            # the employee's hours per day. When the working schedule changes
            # number_of_days is left stale: the next accrual adds to it and
            # number_of_hours is then recomputed at the new hours per day,
            # revaluing the hours accrued under the old schedule and losing part of
            # the balance. Recompute number_of_days now from the still-correct
            # number_of_hours so the accrued hours are preserved. It is set
            # explicitly rather than through the compute graph because
            # number_of_days and number_of_hours depend on each other and
            # the recomputation order is not guaranteed.
            allocations = self.env['hr.leave.allocation'].search([
                ('employee_id', 'in', self.employee_id.ids),
                '|',
                    ('date_to', '=', False),
                    ('date_to', '>=', min(self.mapped('date_start'))),
            ])
            hour_allocations = allocations.filtered(lambda a: a.type_request_unit == 'hour')
            for allocation in hour_allocations:
                hours_per_day = allocation.employee_id._get_hours_per_day(allocation.date_from)
                if hours_per_day:
                    allocation.number_of_days = allocation.number_of_hours / hours_per_day

            self._action_trigger_accrual_plan_working_schedule()

        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_cut_leaves_on_versions(self):
        """Cut the time off over the days of the deleted versions, on the versions left.

        The days are collected before the deletion; the time off is cut by the callable run once
        the versions are deleted.
        """
        windows = self._get_leaves_windows()
        return lambda: self.env['hr.version']._cut_leaves_on_versions(windows)

    def _get_leaves_windows(self):
        """Return the days the versions are in effect, per employee.

        :return: ``{employee id: (first day, last day or False)}``, over all the versions of the
            employee in ``self``
        :rtype: dict
        """
        windows = {}
        # sudo: ordinary users cannot read the dates of the versions, only dates leave it
        for version in self.sudo():
            if version.employee_id:
                windows = self._merge_leaves_windows(
                    windows, {version.employee_id.id: (version.date_start, version.date_end)})
        return windows

    @api.model
    def _merge_leaves_windows(self, windows, other_windows):
        """Return the windows of both arguments, the union of the ones of a same employee.

        :param dict windows: see :meth:`_get_leaves_windows`
        :param dict other_windows: see :meth:`_get_leaves_windows`
        :rtype: dict
        """
        merged = dict(windows)
        for employee_id, (date_start, date_end) in other_windows.items():
            if employee_id in merged:
                old_start, old_end = merged[employee_id]
                date_start = min(date_start, old_start)
                date_end = max(date_end, old_end) if date_end and old_end else False
            merged[employee_id] = (date_start, date_end)
        return merged

    @api.model
    def _cut_leaves_on_versions(self, windows, done_leaves=None):
        """Cut the time off that the dates of the versions leave partly outside.

        When a contract or a version starts or ends, a time off over its limit has days in the
        version and days outside it: it is cut so that each part is in a version or outside of
        them, and the days outside count for nothing (see ``hr.leave._get_leaves_outside_versions``).
        The time off keeps its first part, and the states are kept (:meth:`hr.leave._split_leaves`).
        A time off that is entirely inside or outside the versions only gets its duration computed
        again. A validated one that gets a duration may be to approve again
        (:meth:`hr.leave._reset_covered_by_versions`). The time off already taken (ended before
        today) is left alone, and only the time off around the days that changed (``windows``, one
        day more on each side) is searched.

        :param dict windows: the days that changed, per employee, see :meth:`_get_leaves_windows`
        :param done_leaves: ``hr.leave`` already cut by the caller
        """
        if not windows:
            return
        # sudo: the cut follows the versions whoever changes them (an HR officer may not see or write the
        # time off of the employees): the records stay in this method, which returns nothing
        Leave = self.env['hr.leave'].sudo()
        today = fields.Date.context_today(self)
        one_day = timedelta(days=1)
        domain = Domain.OR(
            Domain([
                ('employee_id', '=', employee_id),
                ('request_date_to', '>=', max(today, date_start - one_day)),
            ]) & (Domain('request_date_from', '<=', date_end + one_day) if date_end else Domain.TRUE)
            for employee_id, (date_start, date_end) in windows.items()
        )
        leaves = Leave.search(domain & Domain('state', 'not in', ['refuse', 'cancel']))
        if done_leaves:
            leaves -= done_leaves.sudo()
        without_duration = leaves._get_leaves_without_duration()
        # the durations follow the versions
        self.env.add_to_compute(Leave._fields['number_of_days'], leaves)
        for leave in leaves.filtered(lambda record: not (record.time_rule_id or record.source_leave_id)):
            request, versions = Leave._get_request_across_versions({
                'employee_id': leave.employee_id.id,
                'request_date_from': leave.request_date_from,
                'request_date_to': leave.request_date_to,
            })
            if not (request and versions):
                continue
            parts = leave._get_version_split_vals(versions)
            if leave in without_duration:
                # a missing allocation is an issue for the approval, it does not block the contract
                leave = leave.with_context(leave_skip_date_check=True, skip_check_validity=True)
            # the last cut first: the time off keeps the first part
            for _version, part_vals in reversed(parts[1:]):
                new_leaves = leave._split_leaves(part_vals['request_date_from'])
                if leave in without_duration:
                    without_duration |= new_leaves
        for leave in without_duration:
            self._update_leave_calendar(leave, leave._get_overlapping_versions())
        without_duration._reset_covered_by_versions()

    def _get_leaves(self, extra_domain=None, min_date=None):
        """Return the time off of the versions' employees ending after ``min_date``.

        :param extra_domain: domain added to the search
        :param datetime.date min_date: defaults to the earliest start of the versions
        :rtype: hr.leave
        """
        if min_date is None:
            min_date = min(
                max(c.contract_date_start or c.date_version, c.date_version)
                for c in self.sudo()
            )
        domain = [
            ('state', 'not in', ['refuse', 'cancel']),
            ('employee_id', 'in', self.employee_id.ids),
            ('date_to', '>=', min_date),
        ]
        if extra_domain:
            domain = Domain.AND([domain, extra_domain])
        return self.env['hr.leave'].search(domain)

    def _get_start_date_from_vals(self, vals):
        """Return the first day a version created with ``vals`` is in effect.

        :param dict vals: creation values of a version
        :rtype: datetime.date
        """
        today = fields.Date.context_today(self)
        contract_date_start = fields.Date.from_string(vals.get('contract_date_start') or vals.get('date_version', today))
        version_date_start = fields.Date.from_string(vals.get('date_version', today))
        return max(contract_date_start, version_date_start)

    def _get_leaves_from_vals(self, vals):
        """Return the time off a version created with ``vals`` impacts.

        The employee's requests not refused or cancelled, on another schedule, ending on or after
        the first day of the version (and starting before the end of its contract, if any). The
        ones outside the versions are left to :meth:`_cut_leaves_on_versions`.

        :param dict vals: creation values of a version
        :rtype: hr.leave
        """
        domain = [
            ('state', 'not in', ['refuse', 'cancel']),
            ('employee_id', 'in', vals['employee_id']),
            ('date_to', '>=', self._get_start_date_from_vals(vals)),
            ('resource_calendar_id', '!=', vals.get('resource_calendar_id')),
        ]
        if vals.get('contract_date_end'):
            domain = Domain.AND([domain, [('date_from', '<=', fields.Date.from_string(vals['contract_date_end']))]])
        leaves = self.env['hr.leave'].search(domain)
        return leaves - leaves._get_leaves_without_duration()._get_leaves_outside_versions()

    def _check_overlapping_contract(self, leave):
        """Return the versions overlapping ``leave``, sorted by start date.

        :rtype: hr.version
        """
        return leave._get_overlapping_versions()

    def _update_leave_calendar(self, leave, overlapping_versions):
        """Give ``leave`` the schedule of the first overlapping version and recompute its dates.

        :param leave: ``hr.leave``
        :param overlapping_versions: see :meth:`_check_overlapping_contract`
        """
        if not overlapping_versions:
            return
        first_version = overlapping_versions[0]
        if leave.resource_calendar_id == first_version.resource_calendar_id:
            return
        leave.resource_calendar_id = first_version.resource_calendar_id
        if leave.work_entry_type_request_unit != 'hour':
            leave.with_context(
                leave_fast_create=True,
                leave_skip_date_check=True,
                leave_skip_state_check=True,
            )._compute_date_from_to()
            if leave.state == 'validate':
                leave._validate_leave_request()

    def _update_leave_state(self, leave, leaves_state, refuse_leave=False):
        """Remember the state and approvers of ``leave``, then refuse it or reset it to ``'confirm'``.

        :param leave: ``hr.leave``
        :param dict leaves_state: ``{leave_id: {'state', 'first_approver_id', 'second_approver_id'}}``, updated
        :param bool refuse_leave: refuse instead of resetting
        :return: ``leaves_state``
        :rtype: dict
        """
        if leave.id not in leaves_state:
            leaves_state[leave.id] = {
                'state': leave.state,
                'first_approver_id': leave.first_approver_id.id,
                'second_approver_id': leave.second_approver_id.id,
            }
        if leave.state not in ['refuse', 'confirm']:
            if refuse_leave:
                leave.action_refuse()
            else:
                leave.action_back_to_approval()
        return leaves_state

    def _populate_all_new_leave_vals_from_split_leave(self, all_new_leave_origin, all_new_leave_vals, overlapping_versions, leave, leaves_state):
        """Prepare one request per overlapping version to replace ``leave``.

        The parts keep the original state and approvers, except the last one which is to approve
        again. The days outside the versions are parts of their own, in the original state.

        :return: ``(all_new_leave_origin, all_new_leave_vals)``, extended
        :rtype: tuple
        """
        last_version = overlapping_versions[-1]
        for version, period_vals in leave._get_version_split_vals(overlapping_versions):
            to_approve = version and version.id == last_version.id
            new_leave_vals = self.env['hr.leave']._prepare_split_leave_vals(leave.copy_data({
                **period_vals,
                **({'state': 'confirm'} if to_approve else leaves_state[leave.id]),
            })[0])
            # Could happen for part-time contract, that time off is not necessary
            # anymore.
            if new_leave_vals:
                all_new_leave_origin.append(leave)
                all_new_leave_vals.append(new_leave_vals)
        return all_new_leave_origin, all_new_leave_vals

    def _create_all_new_leave(self, all_new_leave_origin, all_new_leave_vals):
        """Create the requests prepared by :meth:`_populate_all_new_leave_vals_from_split_leave`.

        Validated ones get their resource leaves; each one gets a link to its origin.
        """
        new_leaves = self.env['hr.leave']._create_split_leaves(all_new_leave_vals)
        new_leaves.filtered(lambda l: l.state in 'validate')._validate_leave_request()
        for index, new_leave in enumerate(new_leaves):
            new_leave.message_post_with_source(
                'mail.message_origin_link',
                render_values={'self': new_leave, 'origin': all_new_leave_origin[index]},
                subtype_xmlid='mail.mt_note',
            )

    # override to add work_entry_type from leave
    def _get_leave_work_entry_type(self, leave):
        """Return the type of the time off of the leave (``holiday_id``), else the leave's type.

        :param leave: ``resource.calendar.leaves``
        :rtype: hr.work.entry.type
        """
        if leave.holiday_id:
            return leave.holiday_id.work_entry_type_id
        else:
            return leave.work_entry_type_id

    def _get_more_vals_leave_interval(self, interval, leaves):
        """Add ``('leave_ids', time off)`` for the leaves of time off containing ``interval``.

        :rtype: list
        """
        result = super()._get_more_vals_leave_interval(interval, leaves)
        holidays = self.env['hr.leave']
        for leave in leaves:
            if interval[0] >= leave[0] and interval[1] <= leave[1]:
                holidays |= leave[2].holiday_id
        if holidays:
            result.append(('leave_ids', holidays))
        return result

    def _get_interval_leave_work_entry_type(self, interval, leaves, bypassing_codes):
        """Return the type of a leave interval, arbitrating overlapping leaves.

        Priority: time off whose type code is in ``bypassing_codes``, then global leaves (public
        holidays), then other time off.

        :param tuple interval: ``(start, stop, payload)``
        :param list leaves: ``(start, stop, resource.calendar.leaves)`` tuples
        :param list bypassing_codes: codes of the types winning over public holidays
        :rtype: hr.work.entry.type
        """
        # returns the work entry time related to the leave that
        # includes the whole interval.
        # Overriden in hr_work_entry_holiday to select the
        # global time off first (eg: Public Holiday > Home Working)
        self.ensure_one()
        if 'work_entry_type_id' in interval[2]:
            work_entry_types = interval[2].work_entry_type_id
            if work_entry_types and work_entry_types[:1].code in bypassing_codes:
                return work_entry_types[:1]
            if work_entry_types and interval[2]._name == 'resource.calendar.attendance' and not any(a._is_work_period() for a in interval[2]):
                return work_entry_types[:1]

        interval_start = interval[0].astimezone(UTC).replace(tzinfo=None)
        interval_stop = interval[1].astimezone(UTC).replace(tzinfo=None)
        including_rcleaves = [
            rcleave
            for leave in leaves
            for rcleave in leave[2]
            if interval_start >= rcleave.date_from and interval_stop <= rcleave.date_to
        ]
        including_global_rcleaves = [l for l in including_rcleaves if not l.holiday_id]
        including_holiday_rcleaves = [l for l in including_rcleaves if l.holiday_id]
        rc_leave = False

        # Example: In CP200: Long term sick > Public Holidays (which is global)
        if bypassing_codes:
            bypassing_rc_leave = [l for l in including_holiday_rcleaves if l.holiday_id.work_entry_type_id.code in bypassing_codes]
        else:
            bypassing_rc_leave = []

        if bypassing_rc_leave:
            rc_leave = bypassing_rc_leave[0]
        elif including_global_rcleaves:
            rc_leave = including_global_rcleaves[0]
        elif including_holiday_rcleaves:
            # A later employee time off overlays an earlier one when both are kept.
            rc_leave = max(including_holiday_rcleaves, key=lambda leave: leave.holiday_id.id)
        if rc_leave:
            return self._get_leave_work_entry_type_dates(rc_leave, interval_start, interval_stop, self.employee_id)
        return self.env['hr.work.entry.type'].search([
            ('code', '=', 'LEAVE100'),
            ('country_id', '=', self.company_country_id.id),
        ], limit=1)

    def _get_sub_leave_domain(self):
        """Also accept the leaves of the time off of the employees, whatever their calendar.

        :rtype: odoo.fields.Domain
        """
        # see https://github.com/odoo/enterprise/pull/15091
        return super()._get_sub_leave_domain() | Domain('holiday_id.employee_id', 'in', self.employee_id.ids)

    @api.model
    def _generate_work_entries_postprocess_adapt_to_calendar(self, vals):
        """Compute the duration of time off not requested in hours from the schedule.

        Time rule outputs keep their real span, so does time off requested in hours on a
        flexible schedule.

        :param dict vals: raw work entry value
        :rtype: bool
        """
        res = super()._generate_work_entries_postprocess_adapt_to_calendar(vals)
        if 'work_entry_type_id' not in vals or not vals.get('leave_ids'):
            return res
        # time rule output leaves already carry the correct WET and span; skip calendar adaptation
        if vals['leave_ids'].source_leave_id:
            return False
        work_entry_type = vals['work_entry_type_id']
        version = vals.get('version_id')
        if version and version._is_flexible() and (
                work_entry_type.request_unit == 'hour'
                or 'hour' in vals['leave_ids'].mapped('work_entry_type_request_unit')):
            # the average day of a flexible schedule is no planning: the hours taken count
            return False
        return res or (work_entry_type.count_as == 'absence' or work_entry_type.request_unit != 'hour')

    @api.model
    def _get_work_entry_source_fields(self):
        """Add ``leave_ids`` to the keys merged when work entry values are combined.

        :rtype: list[str]
        """
        return super()._get_work_entry_source_fields() + ['leave_ids']

    def _action_trigger_accrual_plan_working_schedule(self):
        """Recreate the allocation granted by the accrual plan of the working schedule.

        Working schedules with a work time rate above 100% and a ``leave_accrual_plan_id`` give
        the employee an accrual allocation over the version's period
        (``allocation_from_working_schedule_id``), replacing the previous one.

        :raise ValidationError: when the previous allocation was already used
        """

        for version in self:
            previous_allocation = version.allocation_from_working_schedule_id
            working_schedule = version.resource_calendar_id

            if previous_allocation:
                try:
                    previous_allocation.with_context(allocation_skip_state_check=True).unlink()
                except ValidationError as e:
                    raise ValidationError(
                        self.env._("Can't change current working schedule while there are already validated leaves"
                                   "that were created with allocations coming from the working schedule"
                                   "Please review these leaves and/or allocations before changing anything\n\n"
                                   "This error has been triggered by:\n") + str(e))

            if not version.employee_id or not working_schedule or (working_schedule.work_time_rate <= 1.0 or not working_schedule.leave_accrual_plan_id):
                continue

            version.allocation_from_working_schedule_id = self.env['hr.leave.allocation'].with_context(allocation_skip_auto_approve=True).create({
                'name': 'Compensatory Allocations for the difference in working schedules',
                'accrual_plan_id': working_schedule.leave_accrual_plan_id.id,
                'employee_id': version.employee_id.id,
                'work_entry_type_id': working_schedule.leave_accrual_plan_id.work_entry_type_id.id,
                'date_from': version.date_start,
                'date_to': version.date_end,
                'state': 'confirm',
            })
            version.allocation_from_working_schedule_id._update_accrual()
            version.allocation_from_working_schedule_id.action_approve()
