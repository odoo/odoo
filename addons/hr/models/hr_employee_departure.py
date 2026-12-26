# Part of Odoo. See LICENSE file for full copyright and licensing details.
from dateutil.relativedelta import relativedelta
from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import format_date


class HrEmployeeDeparture(models.Model):
    _name = "hr.employee.departure"
    _description = "Employee Departure"

    def _get_default_employee_id(self):
        active_id = self.env.context.get('active_id', [])
        if active_id:
            return self.env['hr.employee'].browse(active_id)
        return self.env['hr.employee']

    def _get_domain_employee_id(self):
        return [('active', '=', True), ('company_id', 'in', self.env.companies.ids)]

    def _get_departure_reason_domain(self):
        return []

    def _get_default_departure_reason(self):
        return self.env['hr.departure.reason'].search(self._get_departure_reason_domain(), limit=1)

    employee_id = fields.Many2one(
        'hr.employee', string='Employee', required=True,
        default=_get_default_employee_id,
        domain=lambda self: self._get_domain_employee_id(),
        index=True,
        ondelete="cascade",
    )
    country_code = fields.Char(related="employee_id.company_id.partner_id.country_id.code")
    departure_reason_id = fields.Many2one(
        "hr.departure.reason",
        string="End Reason",
        domain=lambda self: self._get_departure_reason_domain(),
        default=lambda self: self._get_default_departure_reason(),
        required=True, index=True, ondelete='restrict')
    departure_description = fields.Html(string="Additional Information")
    dismissal_date = fields.Date(string="Dismissal Date", default=fields.Date.today, required=True,
        help="Date at which the departure process starts. Differs from the actual departure date in case of a notice period.")
    departure_date = fields.Date(string="Departure Date", compute="_compute_departure_date",
        store=True, readonly=False, help="Date at which the departure actually takes place.")
    action_date = fields.Date(string="Archive Employee On", help="Date at which the employee (and their user, if they have no"
        " other active employee) is archived, by default the day after the departure. If it is today or earlier, the"
        " departure is applied on confirmation; otherwise it is scheduled for that date.")
    is_user_employee = fields.Boolean(
        compute='_compute_is_user_employee',
        export_string_translation=False,
    )
    apply_immediately = fields.Boolean(compute="_compute_apply_immediately")
    apply_date = fields.Date(readonly=True)
    last_contract_date_end = fields.Date()
    first_contract_id = fields.Many2one('hr.version', string="First Contract", compute="_compute_first_contract_id",
        store=True, index='btree_not_null',
        help="First contract of the employee's current employment, used to compute their seniority.")
    activity_plan_ids = fields.Many2many("mail.activity.plan", string="Activity Plans")

    @api.depends('dismissal_date')
    def _compute_departure_date(self):
        """Compute the departure date, equal to the dismissal date by default.

        Override point for localizations with a notice period.
        """
        # meant to be overriden in case of notice period
        for departure in self:
            departure.departure_date = departure.dismissal_date

    @api.depends('employee_id.user_id')
    def _compute_is_user_employee(self):
        for departure in self:
            departure.is_user_employee = bool(departure.employee_id.user_id)

    @api.depends('departure_date', 'action_date')
    def _compute_apply_immediately(self):
        today = fields.Date.context_today(self)
        for departure in self:
            if not departure.departure_date:
                departure.apply_immediately = False
            elif departure.action_date:
                departure.apply_immediately = departure.action_date <= today
            else:
                departure.apply_immediately = departure.departure_date < today

    @api.depends('employee_id.name', 'departure_date')
    @api.depends_context('lang')
    def _compute_display_name(self):
        for departure in self:
            departure.display_name = self.env._(
                "%(employee)s (%(date)s)",
                employee=departure.employee_id.name or "",
                date=format_date(self.env, departure.departure_date),
            )

    @api.depends('employee_id')
    def _compute_first_contract_id(self):
        for departure in self:
            departure.first_contract_id = departure.employee_id._get_first_contract() if departure.employee_id else False

    @api.constrains('employee_id')
    def _check_departure_validity(self):
        emps_with_contract_conflict = self.env['hr.employee']
        emps_with_version_conflict = self.env['hr.employee']
        for departure in self:
            active_version_sudo = departure.employee_id.sudo().current_version_id
            if active_version_sudo.contract_date_start and active_version_sudo.contract_date_start > departure.departure_date:
                emps_with_contract_conflict += departure.employee_id
            no_previous_version = not departure.employee_id.version_ids.filtered(
                lambda v: v.date_version < departure.departure_date,
            )
            if no_previous_version:
                emps_with_version_conflict += departure.employee_id
        if emps_with_contract_conflict:
            raise ValidationError(self.env._(
                "Departure date is earlier than the start date of the current contract(s) of %s.",
                ', '.join(emps_with_contract_conflict.mapped('name')),
            ))
        if emps_with_version_conflict:
            raise ValidationError(self.env._(
                "There is no valid version starting before the departure date for %s.",
                ', '.join(emps_with_version_conflict.mapped('name')),
            ))

    @api.constrains('departure_date', 'dismissal_date', 'action_date')
    def _check_dates(self):
        for departure in self:
            if departure.departure_date and departure.dismissal_date \
                    and departure.departure_date < departure.dismissal_date:
                raise ValidationError(self.env._(
                    "The departure date cannot be earlier than the dismissal date for %s.",
                    departure.employee_id.name,
                ))
            if departure.action_date and departure.departure_date \
                    and departure.action_date < departure.departure_date:
                raise ValidationError(self.env._(
                    "The archive date must be no earlier than the departure date for %s.",
                    departure.employee_id.name,
                ))

    @api.model_create_multi
    def create(self, vals_list):
        """Create departures and end the employee's contract on the departure date.

        On all versions of the contract in effect on ``departure_date``,
        ``departure_id`` is set and ``contract_date_end`` becomes the departure
        date (only if the version has a contract). The previous contract end
        date is saved in ``last_contract_date_end`` (restored by
        ``hr.employee.action_cancel_departure``). The employee is archived
        later, by :meth:`action_register`.
        """
        for vals in vals_list:
            # the dismissal date defaults to today, which would be after a past departure date
            if vals.get('departure_date') and 'dismissal_date' not in vals \
                    and 'default_dismissal_date' not in self.env.context:
                vals['dismissal_date'] = vals['departure_date']
        res = super().create(vals_list)
        for departure in res:
            version = departure.employee_id._get_version(departure.departure_date)
            departure.last_contract_date_end = version.contract_date_end
            vals = {
                "departure_id": departure.id,
            }
            if version.contract_date_start:
                vals.update({
                    "contract_date_end": departure.departure_date,
                })
            departure._track_in_employee_chatter()
            departure.employee_id.version_ids.filtered(
                lambda v: v.contract_date_start == version.contract_date_start
                and v.contract_date_end == version.contract_date_end,
            ).with_context(sync_contract_dates=True).write(vals)
            val_list = []
            for plan in departure.activity_plan_ids:
                val_list.append({
                    'plan_id': plan.id,
                    'plan_date': fields.Date.today(),
                })
            wizards = self.env['mail.activity.schedule'].with_context(
                plan_mode=True,
                active_model='hr.employee',
                active_ids=departure.employee_id.ids,
            ).create(val_list)
            for wiz in wizards:
                wiz.action_schedule_plan()
        return res

    def _track_in_employee_chatter(self, is_cancellation=False):
        """ Log the departure fields in the employee chatter. The values are taken
        from the departure, as it may be linked to versions other than the current
        one, whose departure fields are the ones shown on the employee.

        :param bool is_cancellation: log the departures as cancelled instead of planned
        """

        if self.employee_id._track_disabled():
            return
        tracked_fields = ['departure_reason_id', 'dismissal_date', 'departure_date']
        empty_values = dict.fromkeys(tracked_fields, False)
        if is_cancellation:
            title = self.env._("End of Collaboration cancelled")
        else:
            title = self.env._("End of Collaboration planned")
        for departure in self:
            employee = departure.employee_id
            departure_values = {fname: departure[fname] for fname in tracked_fields}
            before, after = (departure_values, empty_values) if is_cancellation else (empty_values, departure_values)
            employee._track_add(
                initial_values={employee.id: before},
                end_values={employee.id: after},
                body=Markup("<strong>%s</strong>") % title,
            )

    def _cron_apply_departure(self):
        """Apply the pending departures whose date is reached (daily cron).

        Targets departures not applied yet whose ``action_date`` is today or
        earlier, or, without ``action_date``, whose ``departure_date`` is
        before today; see :meth:`action_register`.
        """
        today = fields.Date.today()
        departures = self.search([
            ('apply_date', '=', False),
            '|',
                ('action_date', '<=', today),
                '&',
                    ('action_date', '=', False),
                    ('departure_date', '<', today),
        ])
        departures.action_register()

    def action_schedule(self):
        return {'type': 'ir.actions.act_window_close'}

    def action_register(self):
        """Apply the departures: archive the employees (and their users) and delete later versions.

        For the departures returned by :meth:`_get_departures_to_archive`:
        versions with ``date_version`` after the departure date are deleted,
        employees are archived (``hr.employee.action_archive``) and
        ``apply_date`` is set to today. A user is archived only if all its
        active employees are departing.

        :return: a notification action listing archived / kept users, or a
            window close action
        :rtype: dict
        :raise ValidationError: if a departure's apply date is in the future
        """
        def _get_user_archive_notification_action(message, message_type, next_action):
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': self.env._("User Archive Notification"),
                    'type': message_type,
                    'message': message,
                    'next': next_action,
                },
            }

        departures_to_archive = self._get_departures_to_archive()
        departures_per_user = departures_to_archive.grouped(lambda departure: departure.employee_id.user_id)
        users_to_archive = self.env['res.users']
        users_to_keep_active = self.env['res.users']
        for user, departures in departures_per_user.items():
            if not user:
                continue
            active_user_employees = user.employee_ids.filtered('active')
            if not user.active or (active_user_employees - departures.employee_id):
                # We don't archive the user if all related active employees are not departing
                users_to_keep_active += user
                continue
            users_to_archive += user
        if users_to_archive:
            users_to_archive.sudo().action_archive()

        emp_to_archive = self.env['hr.employee']
        for departure in departures_to_archive:
            employee = departure.employee_id
            apply_date = departure.action_date or departure.departure_date + relativedelta(days=1) or fields.Date.today()
            if apply_date > fields.Date.today():
                raise ValidationError(self.env._(
                    "The apply date isn't reached yet for the departure of %(emp)s.",
                    emp=departure.employee_id.name))

            if departure.employee_id.active:
                emp_to_archive += employee

            employee.version_ids.filtered(lambda v: v.date_version > departure.departure_date).unlink()

        emp_to_archive.action_archive()
        departures_to_archive.apply_date = fields.Date.context_today(self)

        next_action = {'type': 'ir.actions.act_window_close'}
        if users_to_archive:
            message = self.env._(
                "The following users have been archived: %s",
                ', '.join(users_to_archive.mapped('name')),
            )
            next_action = _get_user_archive_notification_action(message, 'success', next_action)
        if users_to_keep_active:
            message = self.env._(
                "The following users have not been archived as they are still linked to another active employees: %s",
                ', '.join(users_to_keep_active.mapped('name')),
            )
            next_action = _get_user_archive_notification_action(message, 'danger', next_action)

        return next_action

    def _get_departures_to_archive(self):
        """Return the departures that :meth:`action_register` should apply (all of ``self`` by default).

        Override to exclude departures from archival, e.g. per country rules
        (see ``l10n_be_hr_payroll``).

        :rtype: hr.employee.departure
        """
        return self
