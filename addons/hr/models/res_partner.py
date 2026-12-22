# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import RedirectWarning, UserError
from odoo.addons.mail.tools.discuss import Store


class ResPartner(models.Model):
    _inherit = 'res.partner'
    _explanation = "In the HR context, partners also represent employees."

    employee_ids = fields.One2many(
        'hr.employee', 'work_contact_id', string='Employees', groups="hr.group_hr_user",
        help="Related employees based on their private address")
    # every internal user sees the employees of a contact: their public profile is readable by all of them
    employees_count = fields.Integer(compute='_compute_employees_count', groups="base.group_user")
    employee = fields.Boolean(help="Whether this contact is an Employee.", compute='_compute_employee', store=True, readonly=False, copy=False)

    def _compute_employees_count(self):
        for partner in self:
            partner.employees_count = len(partner._get_company_employees())

    def _get_company_employees(self):
        """Return the employees of the contact in the current companies, whatever the access rights of the user.

        :rtype: hr.employee
        """
        self.ensure_one()
        # sudo: res.partner - the employees of the contact, opened on their public profile without HR access
        return self.sudo().employee_ids.filtered(lambda e: e.company_id in self.env.companies)

    def action_open_employees(self):
        """Open the employees of the contact: their employee form for HR officers, their public profile otherwise."""
        self.ensure_one()
        employees = self._get_company_employees()
        # like res.users.action_open_employees: the employee form needs HR officer fields, the users reading the
        # employees without HR access (e.g. settings administrators) get the public profile
        model = 'hr.employee' if self.env.user.has_group('hr.group_hr_user') else 'hr.employee.public'
        if len(employees) > 1:
            return {
                'name': self.env._('Related Employees'),
                'type': 'ir.actions.act_window',
                'res_model': model,
                'view_mode': 'kanban',
                'views': [(False, 'kanban')],
                'domain': [('id', 'in', employees.ids)],
            }
        return {
            'name': self.env._('Employee'),
            'type': 'ir.actions.act_window',
            'res_model': model,
            'res_id': employees.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }

    def _get_all_addr(self):
        """Prepend the private address of the partner's employee (if any) to the partner's addresses.

        :return: list of address dicts; the employee one has ``contact_type: 'employee'``
        :rtype: list[dict]
        """
        self.ensure_one()
        employee_id = self.env['hr.employee'].search(
            [('id', 'in', self.employee_ids.ids)],
            limit=1,
        )
        if not employee_id:
            return super()._get_all_addr()

        pstl_addr = {
            'contact_type': 'employee',
            'street': employee_id.private_street,
            'street2': employee_id.private_street2,
            'zip': employee_id.private_zip,
            'city': employee_id.private_city,
            'state': employee_id.private_state_id.code,
            'country': employee_id.private_country_id.code,
        }
        return [pstl_addr] + super()._get_all_addr()

    @api.depends('employee_ids')
    def _compute_employee(self):
        employee_data = self.env['hr.employee']._read_group(
            domain=[('work_contact_id', 'in', self.ids)],
            groupby=['work_contact_id'],
        )
        employees = {employee for [employee] in employee_data}
        for partner in self:
            partner.employee = partner in employees

    @api.ondelete(at_uninstall=False)
    def _unlink_contact_rel_employee(self):
        partners = self.filtered(lambda partner: partner.sudo().employee_ids)
        if len(self) == 1 and len(partners) == 1 and self.id == partners[0].id:
            raise UserError(self.env._('You cannot delete contact that are linked to an employee, please archive them instead.'))
        if partners:
            error_msg = self.env._(
                'You cannot delete contact(s) linked to employee(s).\n'
                'Please archive them instead.\n\n'
                'Affected contact(s): %(names)s', names=", ".join([u.name for u in partners]),
            )
            action_error = partners._action_show()
            raise RedirectWarning(error_msg, action_error, self.env._('Go to contact'))

    def _action_show(self):
        """If self is a singleton, directly access the form view. If it is a recordset, open a list view"""
        view_id = self.env.ref('base.view_partner_form').id
        action = {
            'type': 'ir.actions.act_window',
            'res_model': 'res.partner',
            'context': {'create': False},
        }
        if len(self) > 1:
            action.update({
                'name': self.env._('Contacts'),
                'view_mode': 'list,form',
                'views': [[None, 'list'], [view_id, 'form']],
                'domain': [('id', 'in', self.ids)],
            })
        else:
            action.update({
                'view_mode': 'form',
                'views': [[view_id, 'form']],
                'res_id': self.id,
            })
        return action

    def _store_avatar_card_fields(self, res: Store.FieldList):
        super()._store_avatar_card_fields(res)
        if res.is_for_internal_users():
            # sudo: res.partner - internal users can access employee information of accessible partner
            res.many("employee_ids", "_store_avatar_card_fields", sudo=True)
