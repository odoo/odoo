# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.addons.html_editor.tools import handle_history_divergence


class HrJob(models.Model):
    _name = 'hr.job'
    _description = "Job Position"
    _inherit = ['mail.thread']
    _order = 'sequence'

    def _recruiter_domain(self):
        return [
            ("user_id", "!=", False),
            ("user_id.share", "=", False),
        ]

    active = fields.Boolean(default=True)
    name = fields.Char(string='Job Position', required=True, index='trigram', translate=True)
    sequence = fields.Integer(default=10)
    expected_employees = fields.Integer(compute='_compute_employees', string='Total Forecasted Employees',
        help='Expected number of employees for this job position after new recruitment.', groups="hr.group_hr_user")
    no_of_employee = fields.Integer(compute='_compute_employees', string="Current Number of Employees",
        help='Number of employees currently occupying this job position.', groups="hr.group_hr_user")
    no_of_recruitment = fields.Integer(string='Target', copy=False,
        help='Number of new employees you expect to recruit.', default=1)
    employee_ids = fields.One2many('hr.employee', 'job_id', string='Employees', groups='base.group_user')
    description = fields.Html(string='Job Description', sanitize_attributes=False)
    requirements = fields.Text('Requirements', groups="hr.group_hr_user")
    recruiter_id = fields.Many2one(
        'hr.employee',
        "Recruiter",
        domain=_recruiter_domain,
        check_company=True,
        compute='_compute_recruiter_id', store=True, readonly=False, precompute=True,
        tracking=True,
        index=True,
        help="The Recruiter will be the default value for all Applicants in this job \
            position. The Recruiter is automatically added to all meetings with the Applicant.",
    )
    department_id = fields.Many2one('hr.department', string='Department', compute='_compute_department_id', store=True, readonly=False, check_company=True, tracking=True, index='btree_not_null')
    company_id = fields.Many2one('res.company', string='Company', default=lambda self: self.env.company, tracking=True, required=True, index=True, domain=lambda self: [('id', 'in', self.env.companies.ids)])
    employee_type_id = fields.Many2one('hr.employee.type', string='Employee Type', tracking=True)
    company_country_code = fields.Char(related='company_id.country_id.code', depends=["company_id.country_id"])

    _name_company_uniq = models.Constraint(
        'unique(name, company_id, department_id)',
        'The name of the job position must be unique per department in company!',
    )
    _no_of_recruitment_positive = models.Constraint(
        'CHECK(no_of_recruitment >= 0)',
        'The expected number of new employees must be positive.',
    )

    @api.depends('company_id')
    def _compute_recruiter_id(self):
        for job in self:
            recruiter = job.recruiter_id or (not job._origin and self.env.user.employee_id)
            if recruiter and job.company_id and recruiter.company_id and recruiter.company_id != job.company_id:
                recruiter = recruiter.user_id.sudo().all_employee_ids.filtered(
                    lambda employee: employee.company_id == job.company_id)[:1]
            job.recruiter_id = recruiter

    @api.depends('company_id')
    def _compute_department_id(self):
        for job in self:
            department = job.department_id
            if job.company_id and department.company_id and department.company_id != job.company_id:
                department = False
            job.department_id = department

    @api.depends('no_of_recruitment', 'employee_ids.job_id', 'employee_ids.active')
    def _compute_employees(self):
        employee_data = self.env['hr.employee']._read_group([('job_id', 'in', self.ids)], ['job_id'], ['__count'])
        result = {job.id: count for job, count in employee_data}
        for job in self:
            job.no_of_employee = result.get(job.id, 0)
            job.expected_employees = result.get(job.id, 0) + job.no_of_recruitment

    @api.model_create_multi
    def create(self, vals_list):
        """ We don't want the current user to be follower of all created job """
        return super(HrJob, self.with_context(mail_create_nosubscribe=True)).create(vals_list)

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)
        return [dict(vals, name=self.env._("%s (copy)", job.name)) for job, vals in zip(self, vals_list)]

    def write(self, vals):
        if len(self) == 1:
            handle_history_divergence(self, 'description', vals)
        return super().write(vals)
