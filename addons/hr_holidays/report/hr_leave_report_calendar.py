# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models, tools
from odoo.fields import Domain
from odoo.tools.sql import SQL

from odoo.addons.base.models.res_partner import _tz_get
from odoo.exceptions import ValidationError


class HrLeaveReportCalendar(models.Model):
    _name = 'hr.leave.report.calendar'
    _description = 'Time Off Calendar'
    _inherit = 'hr.leave.display.name.mixin'
    _auto = False
    _order = "request_date_from DESC, employee_id"

    name = fields.Char(string='Name', readonly=True, compute="_compute_name")
    request_date_from = fields.Date(string='Request Start Date', readonly=True)
    request_date_to = fields.Date(string='Request End Date', readonly=True)
    # what the views draw: see hr.leave request_date_hour_from
    request_date_hour_from = fields.Datetime(
        compute='_compute_request_date_hours', compute_sudo=True,
        search='_search_request_date_hour_from')
    request_date_hour_to = fields.Datetime(
        compute='_compute_request_date_hours', compute_sudo=True,
        search='_search_request_date_hour_to')
    duration_display = fields.Char(related='leave_id.duration_display', readonly=True)
    tz = fields.Selection(_tz_get, string="Timezone", readonly=True)
    duration = fields.Float(string='Duration', readonly=True)
    employee_id = fields.Many2one('hr.employee', readonly=True, required=True)
    user_id = fields.Many2one('res.users', readonly=True)
    department_id = fields.Many2one('hr.department', readonly=True)
    job_id = fields.Many2one('hr.job', readonly=True)
    company_id = fields.Many2one('res.company', readonly=True)
    state = fields.Selection([
        ('cancel', 'Cancelled'),
        ('confirm', 'To Approve'),
        ('refuse', 'Refused'),
        ('validate1', 'Second Approval'),
        ('validate', 'Approved')
    ], readonly=True)
    description = fields.Char("Description", readonly=True, groups='hr_holidays.group_hr_holidays_user')
    work_entry_type_id = fields.Many2one('hr.work.entry.type', readonly=True, string="Time Type",
        groups='hr_holidays.group_hr_holidays_user')
    # the time type, to the users who may see it (see _can_see_work_entry_type)
    visible_work_entry_type_id = fields.Many2one('hr.work.entry.type', string="Visible Time Type",
        compute='_compute_visible_work_entry_type_id')

    is_hatched = fields.Boolean('Hatched', readonly=True)
    is_striked = fields.Boolean('Striked', readonly=True)

    is_absent = fields.Boolean(related='employee_id.is_absent')
    member_of_department = fields.Boolean(related='employee_id.member_of_department')
    leave_manager_id = fields.Many2one(related='employee_id.leave_manager_id')
    leave_id = fields.Many2one(comodel_name='hr.leave', readonly=True, groups='hr_holidays.group_hr_holidays_user')
    is_manager = fields.Boolean("Manager", compute="_compute_is_manager")

    def init(self):
        tools.drop_view_if_exists(self.env.cr, 'hr_leave_report_calendar')
        self.env.cr.execute("""CREATE OR REPLACE VIEW hr_leave_report_calendar AS
        (SELECT
            hl.id AS id,
            hl.id AS leave_id,
            hl.request_date_from AS request_date_from,
            hl.request_date_to AS request_date_to,
            hl.employee_id AS employee_id,
            hl.state AS state,
            hl.department_id AS department_id,
            hl.number_of_days as duration,
            hl.private_name AS description,
            hl.work_entry_type_id AS work_entry_type_id,
            em.company_id AS company_id,
            v.job_id AS job_id,
            em.user_id AS user_id,
            COALESCE(
                rr.tz,
                p.tz,
                'UTC'
            ) AS tz,
            hl.state = 'refuse' as is_striked,
            hl.state not in ('validate', 'refuse') as is_hatched
        FROM hr_leave hl
            LEFT JOIN hr_employee em
                ON em.id = hl.employee_id
            LEFT JOIN hr_version v ON v.id = em.current_version_id
            LEFT JOIN resource_resource rr
                ON rr.id = em.resource_id
            LEFT JOIN res_users u
                ON u.id = em.user_id
            LEFT JOIN res_partner p
                ON p.id = u.partner_id
        WHERE
            hl.state IN ('confirm', 'validate', 'validate1', 'refuse')
            AND hl.time_rule_id IS NULL
        );
        """)

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None, *, bypass_access=False, **kwargs):
        query = super()._search(domain, offset=offset, limit=limit, order=order, bypass_access=bypass_access, **kwargs)
        if not (self.env.su or bypass_access or self.env.user.has_group('hr_holidays.group_hr_holidays_user')):
            absence_types = self.env['hr.work.entry.type'].sudo()._search([('count_as', '=', 'absence')], active_test=False)
            query.add_where(SQL("%s IN %s", query.table._sudo().work_entry_type_id, absence_types.subselect()))
        return query

    def _can_see_work_entry_type(self):
        """ Whether the current user may see the time type of this time off: time off
        officers see it for everyone, other users for their own time off and for the time
        off they approve. """
        self.ensure_one()
        user = self.env.user
        employee = self.sudo().employee_id
        return (
            user.has_group('hr_holidays.group_hr_holidays_user')
            or user in employee.user_id
            or user in employee.leave_manager_id
        )

    @api.depends('employee_id.user_id', 'employee_id.leave_manager_id', 'leave_id.work_entry_type_id')
    @api.depends_context('uid')
    def _compute_visible_work_entry_type_id(self):
        for record in self:
            record.visible_work_entry_type_id = (
                record._can_see_work_entry_type() and record.sudo().leave_id.work_entry_type_id
            )

    @api.depends(
        'tz', 'leave_id.date_from', 'leave_id.date_to', 'employee_id',
        'employee_id.user_id', 'employee_id.leave_manager_id',
        'leave_id.work_entry_type_id', 'leave_id.number_of_hours',
        'leave_id.work_entry_type_request_unit', 'leave_id.number_of_days',
    )
    @api.depends_context('uid', 'short_name', 'hide_employee_name', 'group_by', 'scale')
    def _compute_display_name(self):
        for record in self:
            leave = record.sudo().leave_id
            work_entry_type_display = ''
            if record._can_see_work_entry_type():
                work_entry_type_display = (
                    leave.work_entry_type_id.display_code
                    or leave.work_entry_type_id.name
                )

            record.display_name = self._build_leave_display_name(
                tz=record.tz,
                leave=leave,
                employee_name=record.employee_id.name or "",
                work_entry_type_display=work_entry_type_display,
                duration_display=record.duration_display,
            )

    @api.model
    def get_unusual_days(self, date_from, date_to=None):
        return self.env.user.employee_id._get_unusual_days(date_from, date_to)

    @api.depends('leave_id.request_date_hour_from', 'leave_id.request_date_hour_to')
    @api.depends_context('uid', 'tz')
    def _compute_request_date_hours(self):
        for report in self:
            report.request_date_hour_from = report.leave_id.request_date_hour_from
            report.request_date_hour_to = report.leave_id.request_date_hour_to

    def _search_request_date_hour_from(self, operator, value):
        return self._search_on_request('request_date_hour_from', operator, value)

    def _search_request_date_hour_to(self, operator, value):
        return self._search_on_request('request_date_hour_to', operator, value)

    @api.model
    def _search_on_request(self, field_name, operator, value):
        """ Asked of the request as superuser: this report says on its own which of its
        rows the reader may see. """
        return Domain('id', 'in', self.env['hr.leave'].sudo()._search(
            Domain(field_name, operator, value)))

    @api.depends('employee_id.name', 'employee_id.user_id', 'employee_id.leave_manager_id', 'leave_id')
    @api.depends_context('uid')
    def _compute_name(self):
        for leave in self:
            leave.name = leave.employee_id.name
            if leave._can_see_work_entry_type():
                # Include the time type name
                work_entry_type = leave.sudo().leave_id.work_entry_type_id
                leave.name += f" {work_entry_type.display_code or work_entry_type.name}"
            # Include the time off duration.
            leave.name += f": {leave.sudo().leave_id.duration_display}"

    @api.depends('leave_manager_id')
    def _compute_is_manager(self):
        for leave in self:
            leave.is_manager = self.env.user.has_group('hr_holidays.group_hr_holidays_user') or leave.leave_manager_id == self.env.user

    def action_approve(self):
        current_user = self.env.user
        if current_user.has_group('hr_holidays.group_hr_holidays_user'):
            # If the user is a leave manager, approve the leave
            self.leave_id.action_approve()
        elif self.leave_manager_id == current_user and self.sudo().work_entry_type_id.leave_validation_type in ('manager', 'both'):
            # If the user is the employee's time off approver, approve the leave
            self.sudo().leave_id.sudo(False).action_approve()
        else:
            # If the user is not a leave manager, raise an error
            raise ValidationError(self.env._("You are not allowed to approve this leave request."))

    def action_refuse(self):
        current_user = self.env.user
        if current_user.has_group('hr_holidays.group_hr_holidays_user'):
            # If the user is a leave manager, refuse the leave
            self.leave_id.action_refuse()
        elif self.leave_manager_id == current_user and self.sudo().work_entry_type_id.leave_validation_type in ('manager', 'both'):
            # If the user is the employee's time off approver, refuse the leave
            self.sudo().leave_id.sudo(False).action_refuse()
        else:
            # If the user is not a leave manager, raise an error
            raise ValidationError(self.env._("You are not allowed to refuse this leave request."))
