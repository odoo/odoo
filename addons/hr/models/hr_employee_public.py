# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta, UTC
from zoneinfo import ZoneInfo

from odoo import api, fields, models, tools
from odoo.tools import SQL, format_time
from odoo.addons.mail.tools.discuss import Store


class HrEmployeePublic(models.Model):
    _name = 'hr.employee.public'
    _description = 'Public Employee'
    _order = 'name, id'
    _auto = False
    _log_access = True  # Include magic fields

    # Fields coming from hr.employee
    create_date = fields.Datetime(readonly=True)
    name = fields.Char(readonly=True)
    active = fields.Boolean(readonly=True)
    department_id = fields.Many2one('hr.department', readonly=True)
    member_of_department = fields.Boolean(compute='_compute_member_of_department', search='_search_part_of_department')
    job_id = fields.Many2one('hr.job', readonly=True)
    company_id = fields.Many2one('res.company', readonly=True)
    version_company_ids = fields.Many2many('res.company', compute='_compute_version_company_ids', search='_search_version_company_ids')
    address_id = fields.Many2one('res.partner', readonly=True)
    mobile_phone = fields.Char(readonly=True)
    work_phone = fields.Char(readonly=True)
    phone_sanitized = fields.Char(readonly=True)
    phone_formatted = fields.Char(related='employee_id.phone_formatted')
    work_phone_sanitized = fields.Char(related='employee_id.work_phone_sanitized')
    work_phone_formatted = fields.Char(related='employee_id.work_phone_formatted')
    mobile_phone_sanitized = fields.Char(related='employee_id.mobile_phone_sanitized')
    mobile_phone_formatted = fields.Char(related='employee_id.mobile_phone_formatted')
    work_email = fields.Char(readonly=True)
    share = fields.Boolean(related='employee_id.share')
    phone = fields.Char(related='employee_id.phone')
    email = fields.Char(related='employee_id.email')
    work_contact_id = fields.Many2one('res.partner', readonly=True)
    work_location_id = fields.Many2one('hr.work.location', readonly=True)
    work_location_name = fields.Char(related='employee_id.work_location_name')
    work_location_type = fields.Selection(related='employee_id.work_location_type')
    user_id = fields.Many2one('res.users', readonly=True)
    resource_id = fields.Many2one('resource.resource', readonly=True)
    tz = fields.Selection(related='resource_id.tz')
    color = fields.Integer(readonly=True)
    hr_presence_state = fields.Selection([
        ('present', 'Present'),
        ('absent', 'Absent'),
        ('out_of_working_hour', 'Off-Hours')], compute='_compute_presence_state', default='out_of_working_hour')
    hr_icon_display = fields.Selection(
        selection='_get_selection_hr_icon_display',
        compute='_compute_presence_icon')
    show_hr_icon_display = fields.Boolean(compute='_compute_presence_icon')
    last_activity = fields.Date(compute="_compute_last_activity")
    last_activity_time = fields.Char(compute="_compute_last_activity")
    resource_calendar_id = fields.Many2one('resource.calendar', readonly=True)
    hours_per_week = fields.Float(compute="_compute_hours_per_week")
    hours_per_day = fields.Float(compute="_compute_hours_per_day")

    country_code = fields.Char(compute='_compute_country_code')

    # Manager-only fields
    is_manager = fields.Boolean(compute='_compute_is_manager')
    is_user = fields.Boolean(compute='_compute_is_user')

    employee_id = fields.Many2one('hr.employee', 'Employee', readonly=True)
    # hr.employee.public specific fields
    child_ids = fields.One2many('hr.employee.public', 'parent_id', string='Direct subordinates', readonly=True)
    child_count = fields.Integer(compute='_compute_child_count')
    subordinate_ids = fields.One2many('hr.employee.public', string='Subordinates', compute='_compute_subordinate_ids')
    is_subordinate = fields.Boolean(related='employee_id.is_subordinate')
    child_all_count = fields.Integer(compute='_compute_child_all_count')
    department_color = fields.Integer(compute='_compute_department_color')
    image_1920 = fields.Image("Image", related='employee_id.image_1920', compute_sudo=True)
    image_1024 = fields.Image("Image 1024", related='employee_id.image_1024', compute_sudo=True)
    image_512 = fields.Image("Image 512", related='employee_id.image_512', compute_sudo=True)
    image_256 = fields.Image("Image 256", related='employee_id.image_256', compute_sudo=True)
    image_128 = fields.Image("Image 128", related='employee_id.image_128', compute_sudo=True)
    avatar_1920 = fields.Image("Avatar", related='employee_id.avatar_1920', compute_sudo=True)
    avatar_1024 = fields.Image("Avatar 1024", related='employee_id.avatar_1024', compute_sudo=True)
    avatar_512 = fields.Image("Avatar 512", related='employee_id.avatar_512', compute_sudo=True)
    avatar_256 = fields.Image("Avatar 256", related='employee_id.avatar_256', compute_sudo=True)
    avatar_128 = fields.Image("Avatar 128", related='employee_id.avatar_128', compute_sudo=True)
    parent_id = fields.Many2one('hr.employee.public', 'Manager', readonly=True)
    coach_id = fields.Many2one('hr.employee.public', 'Coach', readonly=True)
    user_partner_id = fields.Many2one(related='user_id.partner_id', related_sudo=False, string="User's partner")
    birthday_public_display_string = fields.Char("Public Date of Birth", related='employee_id.birthday_public_display_string')

    newly_hired = fields.Boolean('Newly Hired', compute='_compute_newly_hired', search='_search_newly_hired')

    resume_line_ids = fields.One2many('hr.resume.line', 'employee_id', string="Resume lines")  # noqa: OLS03023
    employee_skill_ids = fields.One2many('hr.employee.skill', 'employee_id', string="Skills",  # noqa: OLS03023
        domain=[('skill_type_id.active', '=', True), ('is_company_visible', '=', True)])
    current_employee_skill_ids = fields.One2many('hr.employee.skill', related='employee_id.current_employee_skill_ids')
    certification_ids = fields.One2many('hr.employee.skill', related='employee_id.certification_ids')
    display_certification_page = fields.Boolean(related="employee_id.display_certification_page")

    monday_location_id = fields.Many2one('hr.work.location', string='Monday')
    tuesday_location_id = fields.Many2one('hr.work.location', string='Tuesday')
    wednesday_location_id = fields.Many2one('hr.work.location', string='Wednesday')
    thursday_location_id = fields.Many2one('hr.work.location', string='Thursday')
    friday_location_id = fields.Many2one('hr.work.location', string='Friday')
    saturday_location_id = fields.Many2one('hr.work.location', string='Saturday')
    sunday_location_id = fields.Many2one('hr.work.location', string='Sunday')
    today_location_name = fields.Char()

    def _get_selection_hr_icon_display(self):
        return self.env['hr.employee']._fields['hr_icon_display']._description_selection(self.env)

    def _compute_from_employee(self, field_names):
        """Copy the values of ``field_names`` from the corresponding ``hr.employee`` records (read in sudo).

        Helper for computed fields of the public employee that mirror a
        non-stored employee field.

        :param field_names: field name(s), identical on both models
        :type field_names: str or list[str]
        """
        if isinstance(field_names, str):
            field_names = [field_names]
        employees_sudo = self.sudo().env['hr.employee'].browse(self.ids)
        employee_per_id = {emp.id: emp for emp in employees_sudo}
        for public_employee in self:
            employee = employee_per_id[public_employee.id]
            for field_name in field_names:
                public_employee[field_name] = employee[field_name]

    @api.depends('user_id')
    def _compute_last_activity(self):
        for employee in self:
            today = fields.Date.context_today(self)
            tz = employee.tz
            # sudo: res.users - can access presence of accessible user
            if last_presence := employee.user_id.sudo().presence_ids.last_presence:
                last_activity_datetime = last_presence.replace(tzinfo=UTC).astimezone(ZoneInfo(tz)).replace(tzinfo=None)
                employee.last_activity = last_activity_datetime.date()
                if employee.last_activity == today:
                    employee.last_activity_time = format_time(self.env, last_presence, time_format='short')
                else:
                    employee.last_activity_time = False
            else:
                employee.last_activity = False
                employee.last_activity_time = False

    def _compute_country_code(self):
        self._compute_from_employee('country_code')

    @api.depends('employee_id.subordinate_ids')
    def _compute_subordinate_ids(self):
        # Public records: most users cannot read hr.employee, so the ORM would filter them all out.
        for employee in self:
            employee.subordinate_ids = self.browse(employee.employee_id.sudo().subordinate_ids.ids)

    def _compute_child_all_count(self):
        self._compute_from_employee('child_all_count')

    def _compute_department_color(self):
        self._compute_from_employee('department_color')

    def _compute_child_count(self):
        self._compute_from_employee('child_count')

    @api.depends_context('uid')
    @api.depends('parent_id')
    def _compute_is_manager(self):
        all_reports = self.env['hr.employee.public'].search([('id', 'child_of', self.env.user.employee_id.id)]).ids
        for employee in self:
            employee.is_manager = employee.id in all_reports

    @api.depends_context('uid')
    def _compute_is_user(self):
        user_employee_id = self.env.user.employee_id.id
        for employee in self:
            employee.is_user = employee.id == user_employee_id

    def _compute_presence_state(self):
        self._compute_from_employee('hr_presence_state')

    def _compute_presence_icon(self):
        self._compute_from_employee('hr_icon_display')
        self._compute_from_employee('show_hr_icon_display')

    def _compute_member_of_department(self):
        self._compute_from_employee('member_of_department')

    def _get_manager_only_fields(self):
        """Return the fields only visible on public employees managed by the current user.

        Hook for modules (e.g. ``hr_appraisal``): such fields must be computed
        by :meth:`_compute_manager_only_fields`, which reads them in sudo on the
        employee when ``is_manager`` is set (``False`` otherwise).

        :rtype: list[str]
        """
        return []

    def _compute_version_company_ids(self):
        for employee in self:
            employee.version_company_ids = employee.company_id

    def _search_version_company_ids(self, operator, value):
        if operator != 'in':
            return NotImplemented
        return [('company_id', 'in', value)]

    def _search_part_of_department(self, operator, value):
        if operator != 'in':
            return NotImplemented

        user_employee = self._get_valid_employee_for_user()
        if not user_employee.department_id:
            return [('id', 'in', user_employee.ids)]
        return [('department_id', 'child_of', user_employee.department_id.ids)]

    def _get_valid_employee_for_user(self):
        """Return the employee of the current user, preferably in the current company.

        Same as ``hr.version._get_valid_employee_for_user``.

        :rtype: hr.employee
        """
        user = self.env.user
        # retrieve the employee of the current active company for the user
        employee = user.employee_id
        if not employee:
            # search for all employees as superadmin to not get blocked by multi-company rules
            user_employees = user.employee_id.sudo().search([
                ('user_id', '=', user.id)
            ])
            # the default company employee is most likely the correct one, but fallback to the first if not available
            employee = user_employees.filtered(lambda r: r.company_id == user.company_id) or user_employees[:1]
        return employee

    @api.depends_context('uid')
    def _compute_manager_only_fields(self):
        """Compute the :meth:`_get_manager_only_fields` from the employee, for managers only.

        ``is_manager`` is set on the current user's own employee and all
        employees below it in the ``parent_id`` hierarchy.
        """
        manager_fields = self._get_manager_only_fields()
        for employee in self:
            if employee.is_manager:
                employee_sudo = employee.employee_id.sudo()
                for f in manager_fields:
                    employee[f] = employee_sudo[f]
            else:
                for f in manager_fields:
                    employee[f] = False

    def _compute_newly_hired(self):
        self._compute_from_employee('newly_hired')

    def _search_newly_hired(self, operator, value):
        if operator not in ('in', 'not in'):
            return NotImplemented
        new_hire_field = self.env['hr.employee']._get_new_hire_field()
        new_hires = self.env['hr.employee'].sudo().search([
            (new_hire_field, '>', fields.Datetime.now() - timedelta(days=90))
        ])
        return [('id', operator, new_hires.ids)]

    def _compute_hours_per_week(self):
        for employee in self:
            employee.hours_per_week = employee.sudo().resource_calendar_id.hours_per_week

    def _compute_hours_per_day(self):
        for employee in self:
            employee.hours_per_day = employee.sudo().resource_calendar_id.hours_per_day

    @api.model
    def _get_fields(self):
        """Yield the SQL column expressions of the ``hr_employee_public`` view.

        Every stored field declared on this model becomes a column of the view,
        taken from the current version (alias ``v``) if it is a stored
        ``hr.version`` field, from the employee (alias ``e``) otherwise. To
        expose a new stored field publicly, declare it on ``hr.employee.public``
        with the same name; no SQL is needed.

        :rtype: Iterator[SQL]
        """
        yield SQL('e.id')
        yield SQL("e.id AS employee_id")
        yield SQL("e.name")
        yield SQL("e.active")
        base_fields = ('id', 'employee_id', 'name', 'active')
        for name, field in self._fields.items():
            if field.store and field.column_type and name not in base_fields:
                alias = 'v' if name in self.env['hr.version']._fields and self.env['hr.version']._fields[name].store else 'e'
                yield SQL.identifier(alias, name)

    def init(self):
        """(Re)create the SQL view: ``hr_employee`` joined with its current ``hr_version``.

        ``hr.employee.public`` is a read-only view exposing the non-sensitive
        employee data to all internal users (``hr.employee`` itself is
        restricted to HR officers). Its ids are the employee ids. Archived
        employees are included (filtered by the ``active`` column).
        """
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(SQL("""CREATE or REPLACE VIEW %s as (
            SELECT
                %s
            FROM hr_employee e
            JOIN hr_version v
              ON v.id = e.current_version_id
        )""", SQL.identifier(self._table), SQL(", ").join(self._get_fields())))

    def _store_avatar_card_fields(self, res: Store.FieldList):
        # sudo: hr.public.employee - reading _store_avatar_card_fields of accessible public employee is acceptable
        res.one("employee_id", "_store_avatar_card_fields", sudo=True)
