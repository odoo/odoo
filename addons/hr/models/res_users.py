# Part of Odoo. See LICENSE file for full copyright and licensing details.

import ast

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import AccessError
from odoo.fields import Command, Domain
from odoo.tools import format_date
from odoo.tools.misc import clean_context
from odoo.addons.mail.tools.discuss import Store

from .hr_employee_location import DAYS


def related_employee_field(name: str, *, field_name: str | None = None, string: str = '__default__'):
    """Return the field parameters simulating a related field ``employee_id.<name>`` on ``res.users``.

    Used as ``fields.Char(**related_employee_field('work_phone'), user_writeable=True)``
    to expose employee data on the user (e.g. in the preferences form).
    Differences with a plain related field:

    - the current user always reads their own employee in sudo (other users
      are read with the normal access rights);
    - the current user writes their own employee in sudo only if the field is
      declared with ``user_writeable=True``;
    - searching uses ``employee_id`` when the user can read the employee
      field, otherwise only matches the current user (negative operators are
      not supported).

    Label and help default to the employee field's (set in
    ``ResUsers._post_model_setup__``).

    :param str name: name of the ``hr.employee`` field
    :param field_name: name of the field on ``res.users``, if different from ``name``
    :type field_name: str or None
    :param str string: label override
    :return: keyword arguments for the field constructor
    :rtype: dict
    """
    # simulating a related field which bypasses access only for the current user
    if field_name is None:
        field_name = name

    @api.depends(f'employee_id.{name}')
    @api.depends_context('uid')
    def compute_employee_field(self):
        current_user = self.env.user
        for user in self:
            if user == current_user:
                employee = user.sudo().employee_id.with_prefetch()
            else:
                employee = user.employee_id
            user[field_name] = employee[name]

    def inverse_employee_field(self):
        current_user = self.env.user
        user_writeable = getattr(self._fields[field_name], 'user_writeable', False)
        for user in self:
            if user_writeable and user == current_user:
                employee = user.sudo().employee_id.with_prefetch()
            else:
                employee = user.employee_id
            employee[name] = user[field_name]

    def search_employee_field(self, operator, value):
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        subdomain = Domain(name, operator, value)
        Employee = self.env['hr.employee']
        if Employee.has_access('read') and Employee.has_field_access(Employee._fields[name], 'read'):
            return Domain('employee_id', 'any', subdomain)
        else:
            user = self.env.user.employee_id.filtered_domain(subdomain).user_id
            return Domain('id', 'in', user.ids)

    # mark the compute function for identification later
    compute_employee_field.employee_field_name = name
    return {
        'string': string,
        'compute': compute_employee_field,
        'inverse': inverse_employee_field,
        'search': search_employee_field,
         # make it not shareable since we update the field in _post_model_setup__
        '_shareable': False,
    }


class ResUsers(models.Model):
    _inherit = 'res.users'

    def _employee_ids_domain(self):
        # employee_ids is considered a safe field and as such will be fetched as sudo.
        # So try to enforce the security rules on the field to make sure we do not load employees outside of active companies
        return [('company_id', 'in', self.env.companies.ids)]

    def _post_model_setup__(self):  # noqa: PLW3201
        for field in self._fields.values():
            if callable(field.compute) and hasattr(field.compute, 'employee_field_name'):
                related_field = self.env.registry['hr.employee']._fields[field.compute.employee_field_name]
                if field.string == '__default__':
                    field.string = related_field.string
                if field.help is None:
                    field.help = related_field.help

        return super()._post_model_setup__()

    # note: a user can only be linked to one employee per company (see sql constraint in `hr.employee`)
    employee_ids = fields.One2many('hr.employee', 'user_id', string='Related employee', domain=_employee_ids_domain)
    all_employee_ids = fields.One2many("hr.employee", "user_id", string="Related employees from all companies")
    employee_public_ids = fields.One2many('hr.employee.public', 'user_id', string='Related employee (public)', domain=_employee_ids_domain, readonly=True)
    employee_id = fields.Many2one('hr.employee', string="Company employee",
        compute='_compute_company_employee', search='_search_company_employee', readonly=True)
    department_id = fields.Many2one(related='employee_id.department_id', string='Department')

    job_id = fields.Many2one('hr.job', **related_employee_field('job_id'))
    work_phone = fields.Char(**related_employee_field('work_phone'), user_writeable=True)
    mobile_phone = fields.Char(**related_employee_field('mobile_phone'), user_writeable=True)
    work_email = fields.Char(**related_employee_field('work_email'), user_writeable=True)
    category_ids = fields.Many2many('hr.employee.category', **related_employee_field('category_ids', string="Employee Tags"), user_writeable=True)
    work_contact_id = fields.Many2one('res.partner', **related_employee_field('work_contact_id'))
    work_location_id = fields.Many2one('hr.work.location', **related_employee_field('work_location_id'), user_writeable=True)
    work_location_name = fields.Char(related="employee_id.work_location_name")
    work_location_type = fields.Selection(related="employee_id.work_location_type")
    private_street = fields.Char(**related_employee_field('private_street'), user_writeable=True)
    private_street2 = fields.Char(**related_employee_field('private_street2'), user_writeable=True)
    private_city = fields.Char(**related_employee_field('private_city'), user_writeable=True)
    private_state_id = fields.Many2one(
        'res.country.state',
        ui_domain="[('country_id', '=?', private_country_id)]",
        **related_employee_field('private_state_id'),
        user_writeable=True,
    )
    private_zip = fields.Char(**related_employee_field('private_zip'), user_writeable=True)
    private_country_id = fields.Many2one('res.country', **related_employee_field('private_country_id'), user_writeable=True)
    private_phone = fields.Char(**related_employee_field('private_phone'), user_writeable=True)
    private_email = fields.Char(**related_employee_field('private_email'), user_writeable=True)
    km_home_work = fields.Integer(**related_employee_field('km_home_work'), user_writeable=True)
    # res.users already have a field bank_account_id and country_id from the res.partner inheritance: don't redefine them
    # This field no longer appears to be in use. To avoid breaking anything it must only be removed after the freeze of v19.
    employee_bank_account_ids = fields.Many2many(
        'res.partner.bank',
        **related_employee_field('bank_account_ids', field_name='employee_bank_account_ids', string="Employee's Bank Accounts"),
        user_writeable=True,
    )
    emergency_contact = fields.Char(**related_employee_field('emergency_contact'), user_writeable=True)
    emergency_phone = fields.Char(**related_employee_field('emergency_phone'), user_writeable=True)
    visa_expire = fields.Date(**related_employee_field('visa_expire'), user_writeable=True)
    additional_note = fields.Text(**related_employee_field('additional_note'), user_writeable=True)
    barcode = fields.Char(**related_employee_field('barcode'), user_writeable=True)
    pin = fields.Char(**related_employee_field('pin'), user_writeable=True)
    employee_count = fields.Integer(compute='_compute_employee_count')
    employee_resource_calendar_id = fields.Many2one(related='employee_id.resource_calendar_id', string="Employee's Working Hours", readonly=True)
    bank_account_ids = fields.Many2many('res.partner.bank', **related_employee_field('bank_account_ids'))
    birthday = fields.Date(**related_employee_field('birthday'), user_writeable=True)
    birthday_public_display = fields.Boolean(**related_employee_field('birthday_public_display'), user_writeable=True)

    current_employee_skill_ids = fields.One2many('hr.employee.skill', compute='_compute_current_employee_skill_ids',
        readonly=False, user_writeable=True)
    can_edit_skills = fields.Boolean(compute='_compute_can_edit_skills')

    create_employee = fields.Boolean(store=False, default=False, copy=False, string="Technical field, whether to create an employee")
    create_employee_id = fields.Many2one('hr.employee', store=False, copy=False, string="Technical field, bind user to this employee on create")

    is_system = fields.Boolean(compute="_compute_is_system")
    is_hr_user = fields.Boolean(compute='_compute_is_hr_user')

    monday_location_id = fields.Many2one('hr.work.location', **related_employee_field('monday_location_id', string='Mondays'), user_writeable=True)
    tuesday_location_id = fields.Many2one('hr.work.location', **related_employee_field('tuesday_location_id', string='Tuesdays'), user_writeable=True)
    wednesday_location_id = fields.Many2one('hr.work.location', **related_employee_field('wednesday_location_id', string='Wednesdays'), user_writeable=True)
    thursday_location_id = fields.Many2one('hr.work.location', **related_employee_field('thursday_location_id', string='Thursdays'), user_writeable=True)
    friday_location_id = fields.Many2one('hr.work.location', **related_employee_field('friday_location_id', string='Fridays'), user_writeable=True)
    saturday_location_id = fields.Many2one('hr.work.location', **related_employee_field('saturday_location_id', string='Saturdays'), user_writeable=True)
    sunday_location_id = fields.Many2one('hr.work.location', **related_employee_field('sunday_location_id', string='Sundays'), user_writeable=True)
    approval_backup_ids = fields.Many2many('res.users', **{
        **related_employee_field('approval_backup_ids'),
        # searched in sudo: the access rules of the approvers' records rely on it
        'search': '_search_approval_backup_ids',
    }, user_writeable=True, ui_domain="[('id', '!=', id), ('share', '=', False)]")
    is_approver = fields.Boolean(**{**related_employee_field('is_approver'), 'inverse': None})

    def _search_approval_backup_ids(self, operator, value):
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        # sudo: used in the access rules of the records of the employees that the users approve,
        # which must not depend on the access to the employees of the approvers
        employees = self.env['hr.employee'].sudo().search([('approval_backup_ids', operator, value)])
        return Domain('id', 'in', employees.user_id.ids)

    @api.depends_context('uid')
    def _compute_is_system(self):
        self.is_system = self.env.user._is_system()

    @api.depends_context('uid')
    def _compute_is_hr_user(self):
        is_hr_user = self.env.user.has_group('hr.group_hr_user')
        self.is_hr_user = is_hr_user

    @api.depends('employee_id.current_employee_skill_ids')
    @api.depends_context('uid')
    def _compute_current_employee_skill_ids(self):
        for user in self:
            # sudo: hr.employee - the current user can read their own skills
            employee = user.sudo().employee_id if user == self.env.user else user.employee_id
            user.current_employee_skill_ids = employee.current_employee_skill_ids

    @api.depends('employee_id.company_id.hr_skills_self_edit')
    @api.depends_context('uid')
    def _compute_can_edit_skills(self):
        for user in self:
            # sudo: hr.employee - the current user can read the company of their own employee
            user.can_edit_skills = user == self.env.user and user.sudo().employee_id.company_id.hr_skills_self_edit

    @api.depends('employee_ids')
    def _compute_employee_count(self):
        for user in self.with_context(active_test=False):
            user.employee_count = len(user.employee_ids)

    @api.onchange("private_state_id")
    def _onchange_private_state_id(self):
        if self.private_state_id:
            self.private_country_id = self.private_state_id.country_id

    @api.model_create_multi
    def create(self, vals_list):
        """Create users, optionally creating or binding their employee.

        With ``create_employee=True`` in the values, an employee is created in
        the current company (:meth:`hr.employee._sync_user`); with
        ``create_employee_id``, that existing employee is linked to the user.
        """
        res = super().create(vals_list)
        employee_create_vals = []
        for user, vals in zip(res, vals_list):
            if not vals.get('create_employee') and not vals.get('create_employee_id'):
                continue
            if vals.get('create_employee_id'):
                self.env['hr.employee'].browse(vals.get('create_employee_id')).user_id = user
            else:
                employee_create_vals.append(dict(
                    name=user.name,
                    company_id=user.env.company.id,
                    **self.env['hr.employee']._sync_user(user)
                ))
        if employee_create_vals:
            self.env['hr.employee'].with_context(clean_context(self.env.context)).create(employee_create_vals)
        return res

    def _get_employee_fields_to_sync(self):
        """Return the ``res.users`` fields copied to the related employees when written on the user.

        ``email`` is copied to ``work_email``; ``image_1920`` only to employees
        without image. Only employees of the current company are updated.

        :rtype: list[str]
        """
        return ['name', 'email', 'image_1920', 'tz'] + DAYS

    def _get_personal_info_partner_ids_to_notify(self, employee):
        """Return who to notify when a user updates the employee data exposed on their user.

        :param employee: the employee whose data is modified
        :type employee: hr.employee
        :return: ``(reason_message, partner_ids)``; by default the employee's HR
            responsible, ``('', [])`` if none
        :rtype: tuple[str, list[int]]
        """
        if employee.version_id.hr_responsible_id:
            return (
                _("You are receiving this message because you are the HR Responsible of this employee."),
                employee.version_id.hr_responsible_id.partner_id.ids,
            )
        return ('', [])

    def _get_personal_info_version_fields(self):
        """Return the employee-related ``res.users`` fields whose changes create a version starting today.

        These fields are stored on ``hr.version``: writing them on the user
        does not change the past, see :meth:`hr.employee._write_version_values_from_today`.
        The other employee-related fields are written directly on the employee.

        :rtype: list[str]
        """
        return [
            'private_street', 'private_street2', 'private_city', 'private_state_id', 'private_zip',
            'private_country_id', 'km_home_work',
        ]

    def write(self, vals):
        """Write on users and synchronize their employees in the current company.

        Writing employee-related fields (see :func:`related_employee_field`)
        notifies the partners given by :meth:`_get_personal_info_partner_ids_to_notify`.
        The fields of :meth:`_get_personal_info_version_fields` are written
        from today on, in a version starting today (see
        :meth:`hr.employee._write_version_values_from_today`); the notification
        then gives the start date of the new version.
        The fields of :meth:`_get_employee_fields_to_sync` are then written (in
        sudo) on the users' employees of the current company.
        """
        if skill_commands := vals.pop('current_employee_skill_ids', None):
            self._write_employee_skills(skill_commands)
            if not vals:
                return True
        hr_fields = {
            field_name: field
            for field_name, field in self._fields.items()
            if field_name in vals
            if callable(field.compute) and hasattr(field.compute, 'employee_field_name')
        }
        version_field_names = [fname for fname in self._get_personal_info_version_fields() if fname in vals]
        version_values = {}
        if version_field_names:
            for fname in version_field_names:
                self.check_field_access(self._fields[fname], 'write')
            vals = dict(vals)
            version_values = {
                self._fields[fname].compute.employee_field_name: vals.pop(fname)
                for fname in version_field_names
            }

        employee_domain = [
            *self.env['hr.employee']._check_company_domain(self.env.company),
            ('user_id', 'in', self.ids),
        ]
        result = super().write(vals)

        new_versions = {}
        if version_values:
            for user in self:
                if user == self.env.user:
                    employee = user.sudo().employee_id.with_prefetch()
                else:
                    employee = user.employee_id
                if employee:
                    new_versions[employee.id] = employee._write_version_values_from_today(version_values)
            self.invalidate_recordset(version_field_names)

        if hr_fields:
            employees = self.env['hr.employee'].sudo().search(employee_domain)
            get_field = self.env['ir.model.fields']._get
            field_names = Markup().join([
                 Markup("<li>%s</li>") % get_field("res.users", fname).field_description for fname in hr_fields
            ])
            for employee in employees:
                reason_message, partner_ids = self._get_personal_info_partner_ids_to_notify(employee)
                if partner_ids:
                    new_version = new_versions.get(employee.id)
                    version_message = Markup("<p>%s</p>") % _(
                        "A new version starting on %s was created.",
                        format_date(self.env, new_version.date_version),
                    ) if new_version else ''
                    employee.message_notify(
                        body=Markup("<p>%s</p><p>%s</p><ul>%s</ul>%s<p><em>%s</em></p>") % (
                            _('Personal information update.'),
                            _("The following fields were modified by %s", employee.name),
                            field_names,
                            version_message,
                            reason_message,
                        ),
                        partner_ids=partner_ids,
                    )

        employee_values = {}
        for fname in [f for f in self._get_employee_fields_to_sync() if f in vals]:
            employee_values[fname] = vals[fname]

        if employee_values:
            if 'email' in employee_values:
                employee_values['work_email'] = employee_values.pop('email')
            if 'image_1920' in vals:
                without_image = self.env['hr.employee'].sudo().search(employee_domain + [('image_1920', '=', False)])
                with_image = self.env['hr.employee'].sudo().search(employee_domain + [('image_1920', '!=', False)])
                without_image.write(employee_values)
                employee_values.pop('image_1920')
                if employee_values:
                    with_image.write(employee_values)
            else:
                employees = self.env['hr.employee'].sudo().search(employee_domain)
                if employees:
                    employees.write(employee_values)
        return result

    @api.model
    def action_open_my_profile(self):
        """Return the action opening My Profile (the preferences of the current user) as the main page.

        Used by the ``/odoo/my-profile`` link of the personal information review e-mail.
        """
        action = self.action_get()
        action.update(res_id=self.env.uid, target='current')
        return action

    def _write_employee_skills(self, commands):
        """ Write the skill commands on the employee of the user. Users without access to
        `hr.employee` can only edit their own skills, through the record rules on `hr.employee.skill`. """
        self.ensure_one()
        if not self.can_edit_skills:
            raise AccessError(_("You are not allowed to edit the skills of this employee."))
        employee = self.employee_id
        if employee.has_access('write'):
            employee.write({'current_employee_skill_ids': commands})
            return
        # sudo: hr.employee - the current user can read their own skills
        previous_skills_summary = employee.sudo()._get_current_skills_summary()
        EmployeeSkill = self.env['hr.employee.skill']
        transformed_commands = EmployeeSkill._get_transformed_commands(commands, employee)
        # the same skill may be expired by several commands
        to_delete = EmployeeSkill.browse({command[1] for command in transformed_commands if command[0] == Command.DELETE})
        to_delete.unlink()
        for command in transformed_commands:
            if command[0] == Command.UPDATE and command[1] not in to_delete.ids:
                EmployeeSkill.browse(command[1]).write(command[2])
        EmployeeSkill.create([command[2] for command in transformed_commands if command[0] == Command.CREATE])
        # sudo: hr.employee - log the changes in the chatter of the employee of the current user
        employee.sudo()._log_skill_changes(previous_skills_summary)

    @api.model
    def action_get(self):
        if self.env.user.employee_id:
            action = self.env['ir.actions.act_window']._for_xml_id('hr.res_users_action_my')
            groups = {
                group_xml_id[0]: True
                for group_xml_id in self.env.user.all_group_ids._get_external_ids().values()
                if group_xml_id
            }
            action_context = ast.literal_eval(action['context']) if action['context'] else {}
            action_context.update(groups)
            action['context'] = str(action_context)
            return action
        return super().action_get()

    @api.depends('employee_ids')
    @api.depends_context('company', 'uid')
    def _compute_company_employee(self):
        """Compute ``employee_id``: the user's employee in the current company (``env.company``).

        A user has at most one employee per company. For users other than the
        current one, the employee is only set if readable by the current user.
        """
        employee_per_user = dict(self.env['hr.employee'].sudo()._read_group(
            domain=[('user_id', 'in', self.ids), ('company_id', '=', self.env.company.id)],
            groupby=['user_id'],
            aggregates=['id:recordset'],
        ))

        for user in self:
            employee = employee_per_user.get(user, self.env['hr.employee'])
            if user != self.env.user and not self.env.su:
                # since the search is done in sudo to avoid cache issues, apply access rules
                employee = employee.filtered(lambda e: e.has_access('read'))
            user.employee_id = employee

    def _search_company_employee(self, operator, value):
        # Equivalent to `[('employee_ids', operator, value)]`,
        # but we inline the ids directly to simplify final queries and improve performance,
        # as it's part of a few ir.rules.
        # If we're going to inject too many `ids`, we fall back on the default behavior
        # to avoid a performance regression.
        IN_MAX = 10_000
        # HACK: search directly on public ids to avoid optimization on employee
        # where we may not have access to all fields.
        employee_field = 'employee_ids' if self.env['hr.employee'].has_access('read') else 'employee_public_ids'
        if isinstance(value, models.Query):
            value._model = None  # we use another model
        domain = Domain(employee_field, operator, value)
        user_ids = self.env['res.users'].with_context(active_test=False)._search(domain, limit=IN_MAX).get_result_ids()
        if len(user_ids) < IN_MAX:
            return Domain('id', 'in', user_ids)

        return domain

    def action_create_employee(self):
        """Create an employee for the user in the current company and return it.

        :rtype: hr.employee
        :raise AccessError: if the user is not allowed in the current company
        """
        self.ensure_one()
        if self.env.company not in self.company_ids:
            raise AccessError(_("You are not allowed to create an employee because the user does not have access rights for %s", self.env.company.name))
        return self.env['hr.employee'].create(dict(
            name=self.name,
            company_id=self.env.company.id,
            **self.env['hr.employee']._sync_user(self)
        ))

    def action_open_employees(self):
        self.ensure_one()
        employees = self.employee_ids
        model = 'hr.employee' if self.env.user.has_group('hr.group_hr_user') else 'hr.employee.public'
        if len(employees) > 1:
            return {
                'name': _('Related Employees'),
                'type': 'ir.actions.act_window',
                'res_model': model,
                'view_mode': 'kanban,list,form',
                'domain': [('id', 'in', employees.ids)],
            }
        return {
            'name': _('Employee'),
            'type': 'ir.actions.act_window',
            'res_model': model,
            'res_id': employees.id,
            'view_mode': 'form',
        }

    def action_related_contact(self):
        return {
            'name': _("Related Contact"),
            'res_id': self.partner_id.id,
            'type': 'ir.actions.act_window',
            'res_model': 'res.partner',
            'view_mode': 'form',
        }

    def get_record_default_action(self, access_uid=None):
        """ Override this method in order to redirect many2one towards the full user form view
        incase the user is ERP manager and the request coming from employee form."""

        res = super().get_record_default_action(access_uid=access_uid)
        user = self.env.user
        if access_uid:
            user = self.env['res.users'].browse(access_uid).sudo()

        if self.env.context.get('default_create_employee_id') and user.has_group('base.group_erp_manager'):
            res['views'] = [(self.env.ref('base.view_users_form').id, 'form')]

        return res

    def _store_im_status_fields(self, res: Store.FieldList):
        super()._store_im_status_fields(res)
        # sudo: res.users - internal users can access employee information for the IM status
        res.many("all_employee_ids", "_store_im_status_fields", sudo=True)
