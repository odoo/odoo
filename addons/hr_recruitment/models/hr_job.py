# Part of Odoo. See LICENSE file for full copyright and licensing details.

import ast
from collections import defaultdict

from odoo import SUPERUSER_ID, Command, _, api, fields, models
from odoo.fields import Domain
from odoo.tools import SQL, sql
from odoo.tools.convert import convert_file


class HrJob(models.Model):
    _name = 'hr.job'
    _inherit = ["mail.alias.mixin", "hr.job", "mail.activity.mixin"]
    _order = "sequence, name asc"

    @api.model
    def _default_address_id(self):
        last_used_address = self.env['hr.job'].search([('company_id', 'in', self.env.companies.ids)], order='id desc', limit=1)
        if last_used_address:
            # Schema initialization may evaluate the default before adding the column.
            if self.env.context.get('module') and not sql.column_exists(self.env.cr, self._table, 'address_id'):
                return False
            return last_used_address.address_id
        else:
            return self.env.company.partner_id

    def _address_id_domain(self):
        return ['|', '&', '&', ('type', '!=', 'contact'), ('type', '!=', 'private'),
                ('parent_id', 'in', self.sudo().env.companies.partner_id.ids),
                ('id', 'in', self.sudo().env.companies.partner_id.ids)]

    def _get_default_favorite_recruiter_ids(self):
        employee = self.env.user.employee_id
        return [(6, 0, [employee.id])] if employee else [(6, 0, [])]

    def _recruiter_domain(self):
        recruiter_groups = [
            self.env.ref("hr_recruitment.group_hr_recruitment_manager").id,
            self.env.ref("hr_recruitment.group_hr_recruitment_user").id,
        ]
        return [
            ("user_id", "!=", False),
            ("user_id.share", "=", False),
            ("user_id.group_ids", "in", recruiter_groups)
        ]

    expected_employees = fields.Integer(groups="hr_recruitment.group_hr_recruitment_interviewer,hr.group_hr_user")
    no_of_employee = fields.Integer(groups="hr_recruitment.group_hr_recruitment_interviewer,hr.group_hr_user")
    requirements = fields.Text(groups="hr_recruitment.group_hr_recruitment_interviewer,hr.group_hr_user")
    recruiter_id = fields.Many2one(domain=_recruiter_domain, check_company=True, groups="hr_recruitment.group_hr_recruitment_interviewer,hr.group_hr_user")
    address_id = fields.Many2one(
        'res.partner', "Job Location", default=_default_address_id,
        domain=lambda self: self._address_id_domain(), tracking=True,
        help="Select the location where the applicant will work. Addresses listed here are defined on the company's contact information.")
    application_ids = fields.One2many('hr.applicant', 'job_id', "Job Applications", groups="hr_recruitment.group_hr_recruitment_interviewer")
    application_count = fields.Integer(compute='_compute_application_count', string="Application Count", groups="hr_recruitment.group_hr_recruitment_interviewer")
    open_application_count = fields.Integer(compute='_compute_open_application_count', string="Open Application Count",
        groups="hr_recruitment.group_hr_recruitment_interviewer", help="Number of applications that are still ongoing (not hired or refused)")
    all_application_count = fields.Integer(compute='_compute_all_application_count', string="All Application Count",
        groups="hr_recruitment.group_hr_recruitment_interviewer")
    new_application_count = fields.Integer(
        compute='_compute_new_application_count', string="New Application", groups="hr_recruitment.group_hr_recruitment_interviewer",
        help="Number of applications that are new in the flow (typically at first step of the flow)")
    old_application_count = fields.Integer(
        compute='_compute_old_application_count', string="Old Application", groups="hr_recruitment.group_hr_recruitment_interviewer")
    applicant_hired = fields.Integer(compute='_compute_applicant_hired', string="Applicants Hired", groups="hr_recruitment.group_hr_recruitment_interviewer")
    manager_id = fields.Many2one(
        'hr.employee', related='department_id.manager_id', string="Department Manager",
        readonly=True, store=True)
    document_ids = fields.One2many('ir.attachment', compute='_compute_document_ids', string="Documents", readonly=True, groups="hr_recruitment.group_hr_recruitment_interviewer")
    documents_count = fields.Integer(compute='_compute_document_ids', string="Document Count", groups="hr_recruitment.group_hr_recruitment_interviewer")
    employee_count = fields.Integer(compute='_compute_employee_count')
    alias_id = fields.Many2one(help="Email alias for this job position. New emails will automatically create new applicants for this job position.", groups="hr_recruitment.group_hr_recruitment_interviewer")
    color = fields.Integer("Color Index")
    is_favorite = fields.Boolean(compute='_compute_is_favorite', inverse='_inverse_is_favorite', compute_sql="_compute_sql_is_favorite", compute_sudo=True)
    favorite_recruiter_ids = fields.Many2many('hr.employee', 'job_favorite_recruiter_rel', 'job_id', 'recruiter_id')
    interviewer_ids = fields.Many2many(
        "res.users",
        ui_domain="[('share', '=', False), ('company_ids', '=?', company_id)]",
        string="Interviewers",
        groups="hr_recruitment.group_hr_recruitment_interviewer",
        help="The Interviewers set on the job position can see all Applicants in it. They have access to the information, the attachments, the meeting management and they can refuse him. You don't need to have Recruitment rights to be set as an interviewer.",
    )
    extended_interviewer_ids = fields.Many2many('res.users', 'hr_job_extended_interviewer_res_users', compute='_compute_extended_interviewer_ids', store=True, groups="hr_recruitment.group_hr_recruitment_interviewer")
    industry_id = fields.Many2one('res.partner.industry', 'Industry', tracking=True)
    expected_degree = fields.Many2one("hr.recruitment.degree", groups="hr_recruitment.group_hr_recruitment_interviewer")
    expected_experience = fields.Integer("Experience", groups="hr_recruitment.group_hr_recruitment_interviewer")

    activity_count = fields.Integer(compute='_compute_activities', groups="hr_recruitment.group_hr_recruitment_interviewer")

    job_properties = fields.Properties('Properties', definition='company_id.job_properties_definition', groups="hr_recruitment.group_hr_recruitment_interviewer")

    no_of_hired_employee = fields.Integer(
        compute='_compute_no_of_hired_employee',
        string='Hired', copy=False, groups="hr_recruitment.group_hr_recruitment_interviewer",
        help='Number of hired employees for this job position during recruitment phase.',
        store=True)

    job_source_ids = fields.One2many('hr.recruitment.source', 'job_id', groups="hr_recruitment.group_hr_recruitment_interviewer")
    tag_ids = fields.Many2many('hr.job.tag', string='Tags')
    currency_id = fields.Many2one(
        'res.currency', related='company_id.currency_id', readonly=True, groups="hr.group_hr_user,hr_recruitment.group_hr_recruitment_user")
    salary_min = fields.Monetary('Minimum Salary', currency_field='currency_id', groups="hr.group_hr_user,hr_recruitment.group_hr_recruitment_user")
    salary_max = fields.Monetary('Maximum Salary', currency_field='currency_id', groups="hr.group_hr_user,hr_recruitment.group_hr_recruitment_user")
    payment_interval = fields.Selection([
        ('hourly', 'Hour'),
        ('daily', 'Day'),
        ('weekly', 'Week'),
        ('biweekly', 'Bi-Week'),
        ('monthly', 'Month'),
        ('yearly', 'Year'),
    ], string='Scheduled Pay', default='monthly', required=True, groups="hr.group_hr_user,hr_recruitment.group_hr_recruitment_user")
    company_partner_id = fields.Many2one('res.partner', compute='_compute_company_partner_id')
    applicant_matching_score = fields.Integer(
        string="Matching Score(%)",
        compute="_compute_applicant_matching_score",
        compute_sql="_compute_sql_applicant_matching_score",
        compute_sudo=True,
        aggregator=None,
        groups="hr_recruitment.group_hr_recruitment_interviewer",
    )
    matching_applicant_skill_ids = fields.Many2many(
        string="Matching Skills",
        comodel_name="hr.skill",
        compute="_compute_matching_applicant_skill_ids",
        groups="hr_recruitment.group_hr_recruitment_interviewer",
    )
    missing_applicant_skill_ids = fields.Many2many(
        string="Missing Skills",
        comodel_name="hr.skill",
        compute="_compute_matching_applicant_skill_ids",
        groups="hr_recruitment.group_hr_recruitment_interviewer",
    )

    _expected_experience_negative = models.Constraint(
        'CHECK(expected_experience >= 0)',
        'Expected experience cannot be negative.',
    )

    @api.depends('application_ids.date_closed')
    def _compute_no_of_hired_employee(self):
        counts = dict(self.env['hr.applicant']._read_group(
            domain=[
                ('job_id', 'in', self.ids),
                ('date_closed', '!=', False),
                '|',
                    ('active', '=', False),
                    ('active', '=', True),
            ],
            groupby=['job_id'],
            aggregates=['__count']))
        for job in self:
            job.no_of_hired_employee = counts.get(job, 0)

    @api.depends_context('uid')
    def _compute_activities(self):
        self.env.cr.execute("""
            SELECT
                app.job_id,
                COUNT(*) AS act_count
             FROM mail_activity act
             JOIN hr_applicant app ON app.id = act.res_id
             JOIN hr_recruitment_stage sta ON app.stage_id = sta.id
            WHERE act.user_id = %(user_id)s AND act.res_model = 'hr.applicant'
              AND app.active
              AND app.job_id IN %(job_ids)s
              AND sta.hired_stage IS NOT TRUE
              AND COALESCE(act.active, TRUE) = TRUE
            GROUP BY app.job_id
        """, {
            'today': fields.Date.context_today(self),
            'user_id': self.env.uid,
            'job_ids': tuple(self.ids or [0]),
            # or [0] is used in case we only have newIds (web studio)
        })
        job_activities = defaultdict(dict)
        for activity in self.env.cr.dictfetchall():
            job_activities[activity['job_id']] = activity['act_count']
        for job in self:
            job.activity_count = job_activities[job.id]

    @api.depends('application_ids.interviewer_ids')
    def _compute_extended_interviewer_ids(self):
        # Use SUPERUSER_ID as the search_read is protected in hr_referral
        results_raw = self.env['hr.applicant'].with_user(SUPERUSER_ID).search_fetch([
            ('job_id', 'in', self.ids),
            ('interviewer_ids', '!=', False)
        ], ['interviewer_ids', 'job_id'])
        interviewers_by_job = defaultdict(set)
        for result_raw in results_raw:
            interviewers_by_job[result_raw.job_id.id] |= set(result_raw.interviewer_ids.ids)
        for job in self:
            job.extended_interviewer_ids = [(6, 0, list(interviewers_by_job[job.id]))]

    def _compute_is_favorite(self):
        for job in self:
            job.is_favorite = self.env.user.employee_id in job.favorite_recruiter_ids

    def _inverse_is_favorite(self):
        employee = self.env.user.employee_id
        if not employee:
            return

        unfavorited_jobs, favorited_jobs = self.partitioned(lambda job: employee in job.sudo().favorite_recruiter_ids)
        # the user only (un)links its own employee, which it may not be allowed to read
        favorited_jobs.sudo().write({'favorite_recruiter_ids': [Command.link(employee.id)]})
        unfavorited_jobs.sudo().write({'favorite_recruiter_ids': [Command.unlink(employee.id)]})

    def _compute_sql_is_favorite(self, table):
        employee = self.env.user.employee_id
        if not employee:
            return SQL("FALSE")
        return SQL(
            "%s IN (SELECT job_id FROM job_favorite_recruiter_rel WHERE recruiter_id = %s)",
            table.id, employee.id,
        )

    def _compute_document_ids(self):
        applicants = self.mapped('application_ids').filtered(lambda self: not self.employee_id)
        app_to_job = dict((applicant.id, applicant.job_id.id) for applicant in applicants)
        attachments = self.env['ir.attachment'].search([
            '|',
            '&', ('res_model', '=', 'hr.job'), ('res_id', 'in', self.ids),
            '&', ('res_model', '=', 'hr.applicant'), ('res_id', 'in', applicants.ids)])
        result = dict.fromkeys(self.ids, self.env['ir.attachment'])
        for attachment in attachments:
            if attachment.res_model == 'hr.applicant':
                result[app_to_job[attachment.res_id]] |= attachment
            else:
                result[attachment.res_id] |= attachment

        for job in self:
            job.document_ids = result.get(job.id, False)
            job.documents_count = len(job.document_ids)

    def _compute_all_application_count(self):
        read_group_result = self.env['hr.applicant'].with_context(active_test=False)._read_group([
            ('job_id', 'in', self.ids),
            '|',
                ('active', '=', True),
                '&',
                ('active', '=', False), ('refuse_reason_id', '!=', False),
        ], ['job_id'], ['__count'])
        result = {job.id: count for job, count in read_group_result}
        for job in self:
            job.all_application_count = result.get(job.id, 0)

    def _compute_application_count(self):
        read_group_result = self.env['hr.applicant']._read_group([('job_id', 'in', self.ids)], ['job_id'], ['__count'])
        result = {job.id: count for job, count in read_group_result}
        for job in self:
            job.application_count = result.get(job.id, 0)

    def _compute_open_application_count(self):
        hired_stages = self.env['hr.recruitment.stage'].search([('hired_stage', '=', True)])
        result = dict(self.env['hr.applicant']._read_group([
            ('job_id', 'in', self.ids),
            ('stage_id', 'not in', hired_stages.ids),
        ], ['job_id'], ['__count']))
        for job in self:
            job.open_application_count = result.get(job, 0)

    def _compute_employee_count(self):
        res = {
            job.id: count
            for job, count in self.env['hr.employee'].sudo()._read_group(
                domain=[
                    ('job_id', 'in', self.ids),
                    ('company_id', 'in', self.env.companies.ids),
                ],
                groupby=['job_id'],
                aggregates=['__count'],
            )
        }
        for job in self:
            job.employee_count = res.get(job.id, 0)

    def _get_first_stage(self):
        self.ensure_one()
        return self.env['hr.recruitment.stage'].search([
            '|',
            ('job_ids', '=', False),
            ('job_ids', '=', self.id)], order='sequence asc', limit=1)

    def _compute_new_application_count(self):
        self.env.cr.execute(
            """
                WITH job_stage AS (
                    SELECT DISTINCT ON (j.id) j.id AS job_id, s.id AS stage_id, s.sequence AS sequence
                      FROM hr_job j
                 LEFT JOIN hr_job_hr_recruitment_stage_rel rel
                        ON rel.hr_job_id = j.id
                      JOIN hr_recruitment_stage s
                        ON s.id = rel.hr_recruitment_stage_id
                        OR s.id NOT IN (
                                        SELECT "hr_recruitment_stage_id"
                                          FROM "hr_job_hr_recruitment_stage_rel"
                                         WHERE "hr_recruitment_stage_id" IS NOT NULL
                                        )
                     WHERE j.id in %s
                  ORDER BY 1, 3 asc
                )
                SELECT s.job_id, COUNT(a.id) AS new_applicant
                  FROM hr_applicant a
                  JOIN job_stage s
                    ON s.job_id = a.job_id
                   AND a.stage_id = s.stage_id
                   AND a.active IS TRUE
                 WHERE a.company_id in %s
                    OR a.company_id is NULL
              GROUP BY s.job_id
            """, [tuple(self.ids or [0]), tuple(self.env.companies.ids)]
            # or [0] is used in case we only have newIds (web studio)
        )

        new_applicant_count = dict(self.env.cr.fetchall())
        for job in self:
            job.new_application_count = new_applicant_count.get(job.id, 0)

    def _compute_applicant_hired(self):
        hired_stages = self.env['hr.recruitment.stage'].search([('hired_stage', '=', True)])
        hired_data = self.env['hr.applicant']._read_group([
            ('job_id', 'in', self.ids),
            ('stage_id', 'in', hired_stages.ids),
        ], ['job_id'], ['__count'])
        job_hires = {job.id: count for job, count in hired_data}
        for job in self:
            job.applicant_hired = job_hires.get(job.id, 0)

    @api.depends('application_count', 'new_application_count')
    def _compute_old_application_count(self):
        for job in self:
            job.old_application_count = job.application_count - job.new_application_count

    def _alias_get_creation_values(self):
        values = super()._alias_get_creation_values()
        values['alias_model_id'] = self.env['ir.model']._get('hr.applicant').id
        if self.id:
            values['alias_defaults'] = defaults = ast.literal_eval(self.alias_defaults or "{}")
            defaults.update({
                'job_id': self.id,
                'department_id': self.department_id.id,
                'company_id': self.department_id.company_id.id or self.company_id.id,
                'recruiter_id': self.recruiter_id.id,
            })
        return values

    @api.onchange('salary_min', 'salary_max')
    def _onchange_salary(self):
        if self.salary_min > self.salary_max:
            self.salary_min, self.salary_max = self.salary_max, self.salary_min

    @api.depends('company_id')
    def _compute_company_partner_id(self):
        for job in self:
            job.company_partner_id = job.company_id.partner_id or self.env.company.partner_id

    @api.depends_context("active_applicant_id")
    @api.depends("job_skill_ids", "expected_degree", "expected_experience")
    def _compute_applicant_matching_score(self):
        applicant = self._get_matching_applicant_from_context()
        if not applicant:
            self.applicant_matching_score = 0
            return
        for job in self:
            job.applicant_matching_score = applicant._get_matching_scores(job)["matching_score"]

    def _compute_sql_applicant_matching_score(self, table):
        applicant = self._get_matching_applicant_from_context()
        if not applicant:
            # cast to int4 as a bare 0 in ORDER BY is read as a column position
            return SQL("0::int4")
        applicant_levels = applicant._get_current_level_by_skill()
        totals = table._make_alias("applicant_matching_skills")
        # Use a LEFT JOIN so that the jobs without skills stay in the search, with totals of 0, and another one so
        # that job_skills_total also counts the job skills the applicant lacks
        table._query.add_join(
            kind="LEFT JOIN",
            alias=totals,
            table=SQL(
                """(SELECT job_level.job_id,
                           SUM(job_level.level_progress) AS job_skills_total,
                           SUM(LEAST(COALESCE(applicant_level.level_progress, 0), job_level.level_progress * 2))
                               AS skills_total
                      FROM %(job_levels)s AS job_level
                 LEFT JOIN %(applicant_levels)s AS applicant_level USING (skill_id)
                  GROUP BY job_level.job_id)""",
                job_levels=self._get_current_level_by_skill_sql(),
                applicant_levels=applicant._get_levels_sql(applicant_levels),
            ),
            condition=SQL("%s = %s", totals.job_id, table.id),
        )
        return applicant._get_matching_score_sql(
            job_degree=SQL("COALESCE(%s, 0) * 100", table.expected_degree.score),
            job_skills_total=SQL("COALESCE(%s, 0)", totals.job_skills_total),
            job_experience=SQL("COALESCE(%s, 0)", table.expected_experience),
            applicant_degree=applicant.type_id.score * 100,
            skills_total=SQL("COALESCE(%s, 0)", totals.skills_total),
            applicant_experience=applicant.experience,
        )

    @api.depends_context("active_applicant_id")
    @api.depends("job_skill_ids")
    def _compute_matching_applicant_skill_ids(self):
        applicant = self._get_matching_applicant_from_context()
        applicant_skills = applicant.current_applicant_skill_ids.skill_id
        for job in self:
            job_skills = job.current_job_skill_ids.skill_id
            if not applicant or not job_skills:
                job.matching_applicant_skill_ids = False
                job.missing_applicant_skill_ids = False
                continue
            job.matching_applicant_skill_ids = job_skills & applicant_skills
            job.missing_applicant_skill_ids = job_skills - applicant_skills

    def _get_matching_applicant_from_context(self):
        """
        Return the active applicant from the context. Used to calculate matching score for the jobs.

        :return: the ``hr.applicant`` of ``active_applicant_id`` in the context, empty if not given
        """
        return self.env["hr.applicant"].browse(self.env.context.get("active_applicant_id"))

    def _get_current_level_by_skill(self):
        """
        Return the highest current required level of the job per skill. Only certifications can have multiple active
        levels for the same skill. More info in the docstring of ``_check_not_overlapping_regular_skill``.

        :return: ``{skill: level_progress}``, with ``hr.skill`` records as keys
        """
        self.ensure_one()
        return {
            skill: max(job_skills.mapped("level_progress"))
            for skill, job_skills in self.current_job_skill_ids.grouped("skill_id").items()
        }

    @api.model
    def _get_current_level_by_skill_sql(self):
        """
        SQL version of ``_get_current_level_by_skill``, for all jobs at once.

        :return: a query with the columns ``job_id``, ``skill_id`` and ``level_progress``
        """
        today = fields.Date.context_today(self)
        query = self.env["hr.job.skill"]._search(
            Domain("skill_type_id.active", "=", True)
            & Domain("is_company_visible", "=", True)
            & (Domain("valid_to", "=", False) | Domain("valid_to", ">=", today)),
        )
        query.groupby = SQL("%s, %s", query.table.job_id, query.table.skill_id)
        return query.subselect(
            SQL(
                "%(job_id)s AS job_id, %(skill_id)s AS skill_id, MAX(%(level)s) AS level_progress",
                job_id=query.table.job_id,
                skill_id=query.table.skill_id,
                level=query.table.level_progress,
            ),
        )

    @api.depends_context("show_matching_score_in_name", "active_applicant_id", "formatted_display_name")
    def _compute_display_name(self):
        super()._compute_display_name()
        if self.env.context.get("show_matching_score_in_name", False):
            # in formatted names (many2one dropdowns), "\t" adds a gap and "--text--" is muted
            name_format = "%s \t --%s%%--" if self.env.context.get("formatted_display_name") else "%s (%s%%)"
            for job in self:
                if score := job.applicant_matching_score:
                    job.display_name = name_format % (job.display_name or job.name, score)

    @api.model
    def name_search(self, name="", domain=None, operator="ilike", limit=100):
        if not (self.env.context.get("show_matching_score_in_name") and self._get_matching_applicant_from_context()):
            return super().name_search(name=name, domain=domain, operator=operator, limit=limit)
        domain = Domain("display_name", operator, name) & Domain(domain or Domain.TRUE)
        records = self.search_fetch(
            domain,
            ["display_name"],
            order="applicant_matching_score desc, id",
            limit=limit,
        )
        return [(record.id, record.display_name) for record in records.sudo()]

    @api.model_create_multi
    def create(self, vals_list):
        jobs = super().create(vals_list)
        jobs.sudo().interviewer_ids._create_recruitment_interviewers()
        # the creator's employee is a favorite recruiter of the new jobs, linked with sudo as a
        # recruitment officer is not always allowed to read the employees
        jobs_without_favorites = self.browse(job.id for job, vals in zip(jobs, vals_list) if 'favorite_recruiter_ids' not in vals)
        if jobs_without_favorites:
            jobs_without_favorites.sudo().favorite_recruiter_ids = self._get_default_favorite_recruiter_ids()
        return jobs

    def write(self, vals):
        old_interviewers = self.interviewer_ids
        old_managers = {}
        old_recruiters = {}
        for job in self:
            old_managers[job] = job.manager_id
            old_recruiters[job] = job.recruiter_id
        if 'active' in vals and not vals['active']:
            self.application_ids.active = False
        res = super().write(vals)
        if 'interviewer_ids' in vals:
            interviewers_to_clean = old_interviewers - self.interviewer_ids
            interviewers_to_clean._remove_recruitment_interviewers()
            self.sudo().interviewer_ids._create_recruitment_interviewers()

        # Subscribe the recruiter if it has changed.
        if "recruiter_id" in vals or "company_id" in vals:
            for job in self.filtered(lambda job: job.recruiter_id != old_recruiters[job]):
                to_unsubscribe = [
                    partner
                    for partner in old_recruiters[job].user_partner_id.ids
                    if partner not in job.manager_id._get_related_partners().ids
                ]
                job.message_unsubscribe(to_unsubscribe)
                application_ids = job.application_ids.filtered(
                    lambda x:
                        x.recruiter_id == old_recruiters[job] and
                        x.application_status == 'ongoing'
                )
                if application_ids:
                    application_ids.message_unsubscribe(to_unsubscribe)
                    application_ids.with_context(mail_auto_subscribe_no_notify=True).recruiter_id = job.recruiter_id

        # Since the alias is created upon record creation, the default values do not reflect the current values unless
        # specifically rewritten
        # List of fields to keep synched with the alias
        alias_fields = {'department_id', 'recruiter_id', 'company_id'}
        if any(field for field in alias_fields if field in vals):
            for job in self:
                alias_default_vals = job._alias_get_creation_values().get('alias_defaults', '{}')
                job.alias_defaults = alias_default_vals
        return res

    def _creation_subtype(self):
        return self.env.ref('hr_recruitment.mt_job_new')

    def _get_accessible_applicants(self):
        return self.application_ids

    def action_open_attachments(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'ir.attachment',
            'name': _('Documents'),
            'context': {
                'default_res_model': self._name,
                'default_res_id': self.ids[0],
                'show_partner_name': 1,
            },
            'view_mode': 'list',
            'views': [
                (self.env.ref('hr_recruitment.ir_attachment_hr_recruitment_list_view').id, 'list')
            ],
            'search_view_id': self.env.ref('hr_recruitment.ir_attachment_view_search_inherit_hr_recruitment').ids,
            'domain': ['|',
                '&', ('res_model', '=', 'hr.job'), ('res_id', 'in', self.ids),
                '&', ('res_model', '=', 'hr.applicant'), ('res_id', 'in', self._get_accessible_applicants().ids),
            ],
        }

    def action_open_activities(self):
        action = self.env["ir.actions.actions"]._for_xml_id("hr_recruitment.action_hr_job_applications")
        views = ['activity'] + [view for view in action['view_mode'].split(',') if view != 'activity']
        action['view_mode'] = ','.join(views)
        action['views'] = [(False, view) for view in views]
        action['context'] = {
            'default_job_id': self.id,
            'search_default_job_id': self.id,
            'search_default_running_applicant_activities': True,
        }
        return action

    @api.model
    def _action_load_recruitment_scenario(self):

        admin_user = self.env.ref('base.user_admin')
        employee_admin = self.env['hr.employee'].search([('user_id', '=', admin_user.id)], limit=1)

        if not employee_admin:
            self.env['hr.employee'].create({
                'name': admin_user.name,
                'user_id': admin_user.id,
                'image_1920': admin_user.image_1920,
            })

        convert_file(
            self.sudo().env,
            "hr_recruitment",
            "data/scenarios/hr_recruitment_scenario.xml",
            None,
            mode="init",
        )

        return {
            "type": "ir.actions.client",
            "tag": "reload",
        }

    def action_open_employees(self):
        self.ensure_one()
        if self.env['hr.employee'].has_access('read'):
            res_model = "hr.employee"
        else:
            res_model = "hr.employee.public"

        return {
            'name': _("Related Employees"),
            'type': 'ir.actions.act_window',
            'res_model': res_model,
            'view_mode': 'list,kanban,form',
            'views': [(False, 'list'), (False, 'kanban'), (False, 'form')],
            'domain': [('company_id', 'in', self.env.companies.ids)],
            'context': {
                'default_job_id': self.id,
                'search_default_group_job': 1,
                'search_default_job_id': self.id,
                'expand': 1
            },
        }

    def action_job_add_applicants(self):
        action = {
            "name": self.env._("Matching Talents"),
            "type": "ir.actions.act_window",
            "res_model": "job.add.applicants",
            "target": "new",
            "views": [[self.env.ref('hr_recruitment.job_add_applicants_from_job_view_form').id, "form"]],
            "context": {
                "is_modal": True,
                "default_job_ids": self.ids
                or self.env.context.get("default_job_ids"),
            },
        }
        if len(self) == 1:
            action["context"]["active_job_id"] = self.id
            action["context"]["active_job_applicant_ids"] = self.application_ids.ids
        return action
