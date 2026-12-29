# Part of Odoo. See LICENSE file for full copyright and licensing details.
import re

from collections import defaultdict

from odoo import Command, api, fields, models, tools
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import SQL, clean_context
from odoo.tools.misc import unquote
from odoo.tools.translate import _

# The profile name of a LinkedIn URL: the path segment after "/in/", without query string nor fragment, lowercased.
# A too short or missing one (e.g. "linkedin.com/in/", often typed in the website form) identifies nobody.
LINKEDIN_PROFILE_NAME_REGEX = re.compile(r'(?:^|/)in/([^/?#&\s]+)')
LINKEDIN_PROFILE_NAME_MIN_LENGTH = 3


AVAILABLE_PRIORITIES = [
    ('0', 'Normal'),
    ('1', 'Good'),
    ('2', 'Very Good'),
    ('3', 'Excellent')
]


class HrApplicant(models.Model):
    _name = 'hr.applicant'
    _description = "Applicant"
    _order = "priority desc, sequence, id desc"
    _inherit = [
               'mail.thread.main.attachment',
               'mail.thread.blacklist',
               'mail.thread.phone',
               'mail.activity.mixin',
               'utm.mixin',
               'mail.tracking.duration.mixin',
    ]
    _rec_name = "partner_name"
    _mailing_enabled = True
    _primary_email = 'email_from'
    _track_duration_field = 'stage_id'

    def _recruiter_domain(self):
        recruiter_groups = [
            self.env.ref("hr_recruitment.group_hr_recruitment_manager").id,
            self.env.ref("hr_recruitment.group_hr_recruitment_user").id,
        ]
        return (
            Domain("user_id", "!=", False)
            & Domain("user_id.share", "=", False)
            & Domain("user_id.group_ids", "in", recruiter_groups)
            & Domain("company_id", "=?", unquote("company_id"))
        )

    sequence = fields.Integer(string='Sequence', index=True, default=10)
    active = fields.Boolean("Active", default=True, help="If the active field is set to false, it will allow you to hide the case without removing it.", index=True)

    partner_id = fields.Many2one('res.partner', "Contact", copy=False, index='btree_not_null')
    partner_name = fields.Char("Applicant's Name", tracking=True)
    email_from = fields.Char(
        string="Email",
        size=128,
        compute='_compute_partner_phone_email',
        inverse='_inverse_partner_email',
        copy=True,
        store=True,
        tracking=True,
        index='trigram',
    )
    email_normalized = fields.Char(index='trigram')  # inherited via mail.thread.blacklist
    partner_phone = fields.Char(
        string="Phone",
        size=32,
        compute='_compute_partner_phone_email',
        inverse='_inverse_partner_email',
        copy=True,
        store=True,
        tracking=True,
        index='btree_not_null',
    )
    partner_phone_sanitized = fields.Char(
        string="Sanitized Phone Number", compute='_compute_partner_phone_sanitized', store=True, index='btree_not_null'
    )
    linkedin_profile = fields.Char('LinkedIn Profile', tracking=True, index='btree_not_null')
    linkedin_profile_name = fields.Char('LinkedIn Profile Name', store=True, compute='_compute_linkedin_profile_name', index='btree_not_null')
    type_id = fields.Many2one('hr.recruitment.degree', "Degree", tracking=True)
    availability = fields.Date("Availability", help="The date at which the applicant will be available to start working", tracking=True)
    color = fields.Integer("Color Index", default=0)
    employee_id = fields.Many2one('hr.employee', string="Employee", help="Employee linked to the applicant.", copy=False, index='btree_not_null')
    emp_is_active = fields.Boolean(string="Employee Active", related='employee_id.active')
    employee_name = fields.Char(related='employee_id.name', string="Employee Name", readonly=False, tracking=False)

    probability = fields.Float("Probability")
    create_date = fields.Datetime("Applied on", readonly=True)
    stage_id = fields.Many2one('hr.recruitment.stage', 'Stage', ondelete='restrict', tracking=True,
                               compute='_compute_stage', store=True, readonly=False,
                               ui_domain="['&', '|', ('job_ids', '=', False), ('job_ids', '=', job_id), '|', ('company_id', '=', False), ('company_id', '=', company_id)]",
                               copy=False, index=True,
                               group_expand='_read_group_stage_ids')
    last_stage_id = fields.Many2one('hr.recruitment.stage', "Last Stage",
                                    help="Stage of the applicant before being in the current stage. Used for lost cases analysis.")
    categ_ids = fields.Many2many('hr.applicant.category', string="Tags", tracking=True)
    currency_id = fields.Many2one('res.currency', string='Currency', related='company_id.currency_id')
    company_id = fields.Many2one('res.company', "Company", compute='_compute_company', store=True, index=True, readonly=False, tracking=True, domain=lambda self: [('id', 'in', self.env.companies.ids)])
    recruiter_id = fields.Many2one('hr.employee', "Recruiter", compute='_compute_recruiter', ui_domain=lambda self: str(self._recruiter_domain()),
        tracking=True, store=True, index=True, readonly=False)
    date_closed = fields.Datetime("Hire Date", compute='_compute_date_closed', store=True, readonly=False, tracking=True, copy=False)
    date_open = fields.Datetime("Assigned", readonly=True)
    date_last_stage_update = fields.Datetime("Last Stage Update", index=True, default=fields.Datetime.now)
    priority = fields.Selection(AVAILABLE_PRIORITIES, "Evaluation", default='0')
    salary_proposed = fields.Monetary("Proposed", aggregator="avg", currency_field='currency_id', help="Salary Proposed by the Organisation", groups="hr_recruitment.group_hr_recruitment_user")
    job_id = fields.Many2one('hr.job', "Job Position", ui_domain="company_id and [('company_id', '=', company_id)] or []", tracking=True, index=True, copy=False)
    salary_proposed_extra = fields.Char("Proposed Salary Extra", help="Salary Proposed by the Organisation, extra benefits", groups="hr_recruitment.group_hr_recruitment_user")
    salary_expected = fields.Monetary("Expected", aggregator="avg", currency_field='currency_id', help="Salary Expected by Applicant", groups="hr_recruitment.group_hr_recruitment_user")
    salary_expected_extra = fields.Char("Expected Salary Extra", help="Salary Expected by Applicant, extra benefits", groups="hr_recruitment.group_hr_recruitment_user")
    schedule_pay = fields.Selection([
        ('hourly', 'Hour'),
        ('daily', 'Day'),
        ('weekly', 'Week'),
        ('biweekly', 'Bi-Week'),
        ('monthly', 'Month'),
        ('yearly', 'Year'),
    ], string='Schedule Pay', default='monthly', required=True, groups="hr_recruitment.group_hr_recruitment_user")
    department_id = fields.Many2one(
        'hr.department', "Department", compute='_compute_department', store=True, readonly=False,
        ui_domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]", tracking=True)
    day_open = fields.Float(compute='_compute_day', string="Days to Open", compute_sudo=True)
    day_close = fields.Float(compute='_compute_day', string="Days to Close", compute_sudo=True)
    delay_close = fields.Float(compute="_compute_delay", string='Delay to Close', readonly=True, aggregator="avg", help="Number of days to close", store=True)
    recruiter_email = fields.Char(related='recruiter_id.work_email', string="Recruiter Work Email", readonly=True)
    attachment_number = fields.Integer(compute='_get_attachment_number', string="Number of Attachments")
    attachment_ids = fields.One2many('ir.attachment', 'res_id', domain=[('res_model', '=', 'hr.applicant')], string='Attachments')
    kanban_state = fields.Selection([
        ('normal', 'In Progress'),
        ('done', 'Ready'),
        ('waiting', 'Waiting'),
        ('blocked', 'Blocked')], string='Kanban State',
        copy=False, default='normal', required=True)
    refuse_reason_id = fields.Many2one('hr.applicant.refuse.reason', string='Refuse Reason', tracking=True)
    meeting_ids = fields.One2many('calendar.event', 'applicant_id', 'Meetings')
    meeting_display_text = fields.Char(compute='_compute_meeting_display')
    meeting_display_date = fields.Date(compute='_compute_meeting_display')
    # UTMs - enforcing the fact that we want to 'set null' when relation is unlinked
    campaign_id = fields.Many2one(ondelete='set null')
    medium_id = fields.Many2one(ondelete='set null', help="This displays how the applicant has reached out, e.g. via Email, LinkedIn, Website, etc.")
    source_id = fields.Many2one(ondelete='set null')
    interviewer_ids = fields.Many2many('res.users', 'hr_applicant_res_users_interviewers_rel',
        string='Interviewers', tracking=True, copy=False,
        ui_domain="[('share', '=', False), ('company_ids', 'in', company_id)]")
    application_status = fields.Selection([
        ('ongoing', 'Ongoing'),
        ('hired', 'Hired'),
        ('refused', 'Refused'),
        ('archived', 'Archived'),
    ], compute="_compute_application_status", search="_search_application_status")
    application_count = fields.Integer(compute='_compute_application_count', help='Applications with the same email or phone or mobile')
    applicant_properties = fields.Properties('Properties', definition='company_id.applicant_properties_definition', precompute=False, copy=True)
    applicant_notes = fields.Html()
    refuse_date = fields.Datetime('Refuse Date')
    talent_pool_ids = fields.Many2many(comodel_name="hr.talent.pool", string="Talent Pools")
    pool_applicant_id = fields.Many2one("hr.applicant", index='btree_not_null')
    linked_applicant_ids = fields.One2many('hr.applicant', 'pool_applicant_id', 'Applications')
    is_pool_applicant = fields.Boolean(compute="_compute_is_pool")
    is_applicant_in_pool = fields.Boolean(
        compute="_compute_is_applicant_in_pool", search="_search_is_applicant_in_pool"
    )
    talent_pool_count = fields.Integer(compute="_compute_talent_pool_count")
    has_parallel_applications = fields.Boolean(compute="_compute_has_parallel_applications")
    applicant_skill_ids = fields.One2many(
        "hr.applicant.skill", "applicant_id", string="Skills", copy=True
    )
    current_applicant_skill_ids = fields.One2many(
        comodel_name="hr.applicant.skill",
        inverse_name="applicant_id",
        compute="_compute_current_applicant_skill_ids",
        readonly=False,
    )
    skill_ids = fields.Many2many("hr.skill", compute="_compute_skill_ids", store=True)
    matching_skill_ids = fields.Many2many(
        comodel_name="hr.skill",
        string="Matching Factors",
        compute="_compute_matching_skill_ids",
    )
    missing_skill_ids = fields.Many2many(
        comodel_name="hr.skill",
        string="Missing Factors",
        compute="_compute_matching_skill_ids",
    )
    matching_score = fields.Integer(
        string="Matching Score", compute="_compute_matching_score", store=True, aggregator="avg",
    )
    degree_score = fields.Integer(
        string="Degree Score", compute="_compute_matching_score", store=True, aggregator="avg",
    )
    skills_score = fields.Integer(
        string="Skills Score", compute="_compute_matching_score", store=True, aggregator="avg",
    )
    experience_score = fields.Integer(
        string="Experience Score", compute="_compute_matching_score", store=True, aggregator="avg",
    )
    job_matching_score = fields.Integer(
        string="Job Matching Score",
        compute="_compute_job_matching_score",
        compute_sql="_compute_sql_job_matching_score",
        compute_sudo=True,
        aggregator=None,
    )
    is_degree_score_matching = fields.Boolean(string="Degree Score Matching",
        compute="_compute_matching_skill_ids")
    job_expected_degree = fields.Many2one('hr.recruitment.degree', related='job_id.expected_degree',
        string='Job Degree', readonly=True)
    experience = fields.Integer(string="Experience", help="Years of experience of the applicant", aggregator="avg")
    is_experience_score_matching = fields.Boolean(string="Experience Score Matching",
        compute="_compute_matching_skill_ids")
    job_expected_experience = fields.Integer(related='job_id.expected_experience', string='Job Experience')

    _job_id_stage_id_idx = models.Index("(job_id, stage_id) WHERE active IS TRUE")
    _experience_positive = models.Constraint(
        'CHECK(experience >= 0)',
        'The experience of an applicant cannot be negative.',
    )

    @api.constrains("talent_pool_ids", "pool_applicant_id")
    def _check_talent_pool_required(self):
        for talent in self:
            if talent.pool_applicant_id == talent and not talent.talent_pool_ids:
                raise ValidationError(self.env._("Talent must belong to at least one Talent Pool."))

    @api.model
    def _get_model_description(self, model_name):
        if model_name != 'hr.applicant':
            return super()._get_model_description(model_name)
        return self.env._("Application")

    @api.depends("partner_id", "email_normalized", "partner_phone_sanitized", "linkedin_profile_name", "pool_applicant_id", "job_id", "application_status")
    def _compute_has_parallel_applications(self):
        """
        This method determines whether the current application has any parallel
        applications.

        An application is considered parallel if another application:
        - Shares the same contact, email, phone number, LinkedIn profile or pool applicant.
        - Has a job position assigned.
        - Has an ongoing application status.

        Note: The current application itself is excluded from the comparison.
        """
        self.has_parallel_applications = False
        # the talents and the closed applications never show the flag: no need to look for their parallel applications
        ongoing_applications = self.filtered(lambda a: a.job_id and a.application_status == 'ongoing')
        if not ongoing_applications:
            return
        domain = ongoing_applications._get_similar_applicants_domain() & Domain([
            ("job_id", "!=", False), ("application_status", "=", "ongoing"),
        ])
        related_applicants_map = ongoing_applications._get_similar_applicants_map(domain)
        for applicant in ongoing_applications:
            applicant.has_parallel_applications = bool(related_applicants_map[applicant.id] - {applicant.id})

    def _check_phone_validity(self):
        self.ensure_one()
        return self.partner_phone_sanitized and len(self.partner_phone_sanitized) > 5

    @api.depends("partner_id", "email_normalized", "partner_phone_sanitized", "linkedin_profile_name", "pool_applicant_id.talent_pool_ids")
    def _compute_talent_pool_count(self):
        """
        This method will find the amount of talent pools the current application is associated with.
        An application can either be associated directly with a talent pool through talent_pool_ids
        and/or pool_applicant_id.talent_pool_ids or indirectly by having the same email, phone
        number or linkedin as a directly linked application.
        """
        pool_applicants = self.filtered("is_applicant_in_pool")
        (self - pool_applicants).talent_pool_count = 0

        if not pool_applicants:
            return

        directly_linked, indirectly_linked = pool_applicants.partitioned("pool_applicant_id")
        for applicant in directly_linked:
            # All talents(applications with talent_pool_ids set) have a pool_applicant_id set to
            # themselves which is the reason we only look for that instead of searching for all
            # applications with talent_pool_ids and all applications with pool_applicant_id seperately
            applicant.talent_pool_count = len(applicant.pool_applicant_id.talent_pool_ids)

        if not indirectly_linked:
            return

        domain = self._get_similar_applicants_domain() & Domain(["|", ("talent_pool_ids", "!=", False), ("pool_applicant_id", "!=", False)])
        in_pool_applicants = self.env["hr.applicant"].with_context(active_test=False).search(domain)

        in_pool_partners = defaultdict(int)
        in_pool_emails = defaultdict(int)
        in_pool_phones = defaultdict(int)
        in_pool_linkedins = defaultdict(int)

        for applicant in in_pool_applicants:
            talent_pool_count = len(applicant.pool_applicant_id.talent_pool_ids)
            if applicant.partner_id:
                in_pool_partners[applicant.partner_id.id] = talent_pool_count
            if applicant.email_normalized:
                in_pool_emails[applicant.email_normalized] = talent_pool_count
            if applicant._check_phone_validity():
                in_pool_phones[applicant.partner_phone_sanitized] = talent_pool_count
            if applicant.linkedin_profile_name:
                in_pool_linkedins[applicant.linkedin_profile_name] = talent_pool_count

        for applicant in indirectly_linked:
            if applicant.partner_id and in_pool_partners[applicant.partner_id.id]:
                applicant.talent_pool_count = in_pool_partners[applicant.partner_id.id]
            elif applicant.email_from and in_pool_emails[applicant.email_normalized]:
                applicant.talent_pool_count = in_pool_emails[applicant.email_normalized]
            elif applicant.partner_phone_sanitized and in_pool_phones[applicant.partner_phone_sanitized]:
                applicant.talent_pool_count = in_pool_phones[applicant.partner_phone_sanitized]
            elif applicant.linkedin_profile_name and in_pool_linkedins[applicant.linkedin_profile_name]:
                applicant.talent_pool_count = in_pool_linkedins[applicant.linkedin_profile_name]
            else:
                applicant.talent_pool_count = 0

    @api.depends("partner_phone")
    def _compute_partner_phone_sanitized(self):
        for applicant in self:
            applicant.partner_phone_sanitized = (
                applicant._phone_format(fname="partner_phone") or applicant.partner_phone
            )

    @api.depends("partner_id")
    def _compute_partner_phone_email(self):
        for applicant in self:
            if not applicant.partner_id:
                continue
            applicant.email_from = applicant.partner_id.email
            if not applicant.partner_phone:
                applicant.partner_phone = applicant.partner_id.phone

    def _inverse_partner_email(self):
        for applicant in self:
            email_normalized = tools.email_normalize(applicant.email_from or '')
            if not email_normalized:
                continue
            if not applicant.partner_id:
                if not applicant.partner_name:
                    raise UserError(_("You must define a Contact Name for this applicant."))
                applicant.partner_id = applicant._partner_find_from_emails_single(
                    [applicant.email_from], no_create=not self.env.context.get('auto_create_partner'),
                    additional_values={
                        email_normalized: {
                            'lang': self.env.lang,
                            'name': applicant.partner_name,
                            'phone': applicant.partner_phone,
                        },
                    },
                )
                continue
            applicant._track_record(applicant.partner_id, ['name', 'email', 'phone'], body="Contact has been updated")
            if applicant.partner_name and applicant.partner_name != applicant.partner_id.name:
                applicant.partner_id.name = applicant.partner_name
            if email_normalized and email_normalized != applicant.partner_id.email:
                applicant.partner_id.email = applicant.email_from
            if applicant.partner_phone and applicant.partner_phone != applicant.partner_id.phone:
                applicant.partner_id.phone = applicant.partner_phone

    def _find_or_create_partner(self):
        """ Link the applicants without contact to one, when the next step needs it (email, meeting,
        survey, signature, employee): the contact of their email if it exists, else a new one.
        Setting the email of an applicant doesn't create a contact anymore.

        :return: the contacts of the applicants
        :rtype: res.partner
        """
        for applicant in self.filtered(lambda a: not a.partner_id):
            if not applicant.partner_name:
                raise UserError(_("You must define a Contact Name for this applicant."))
            email_normalized = tools.email_normalize(applicant.email_from or '')
            if email_normalized:
                applicant.partner_id = applicant._partner_find_from_emails_single(
                    [applicant.email_from], no_create=False,
                    additional_values={
                        email_normalized: {
                            'lang': self.env.lang,
                            'name': applicant.partner_name,
                            'phone': applicant.partner_phone,
                        },
                    },
                )
            else:
                applicant.partner_id = self.env['res.partner'].create({
                    'name': applicant.partner_name,
                    'email': applicant.email_from,
                    'phone': applicant.partner_phone,
                })
        return self.partner_id

    @api.depends("email_normalized", "partner_phone_sanitized", "linkedin_profile")
    def _compute_application_count(self):
        """
        This method will calculate the number of applications that are either
        directly or indirectly linked to the current application(s)
        - An application is considered directly linked if it shares the same
          pool_applicant_id
        - An application is considered indirectly_linked if it has the same
          value as the current application(s) in any of the following field:
          email, phone number or linkedin

        Note: If self has pool_applicant_id, email, phone number or linkedin set
        this method will include self in the returned count
        """
        domain = self._get_similar_applicants_domain(ignore_talent=True)
        related_applicants_map = self._get_similar_applicants_map(domain)

        for applicant in self:
            applicant.application_count = len(related_applicants_map.get(applicant.id, set()))

    @api.depends("talent_pool_ids")
    def _compute_is_pool(self):
        for applicant in self:
            applicant.is_pool_applicant = applicant.talent_pool_ids

    def _get_similar_applicants_domain(self, ignore_talent=False, only_talent=False):
        """
        This method returns a domain for the applicants which match with the
        current applicant according to email_from, partner_phone or linkedin_profile.
        Thus, search on the domain will return the current applicant as well
        if any of the following fields are filled.

        A talent is an applicant without job position (it may be in no talent pool), an
        application has one.

        Args:
            ignore_talent: if you want the domain to only include applications (with a job position)
            only_talent: if you want the domain to only include talents (without job position)

        Returns:
            Domain()
        """
        domain = Domain.OR([
            Domain("id", "in", self.ids),
            Domain("partner_id", "in", self.partner_id.ids),
            Domain("email_normalized", "in", [email for email in self.mapped("email_normalized") if email]),
            Domain("partner_phone_sanitized", "in", [phone for phone in self.mapped("partner_phone_sanitized") if phone and len(phone) > 5]),
            Domain("linkedin_profile_name", "in", [linkedin_profile_name for linkedin_profile_name in self.mapped("linkedin_profile_name") if linkedin_profile_name]),
            Domain("pool_applicant_id", "in", [pool_applicant.id for pool_applicant in self.mapped("pool_applicant_id") if pool_applicant]),
        ])
        if ignore_talent:
            domain &= Domain("job_id", "!=", False)
        if only_talent:
            domain &= Domain("job_id", "=", False)
        return domain

    def _get_similar_applicants_map(self, domain):
        """
        This method returns a mapping of applicant IDs to sets of related applicant
        IDs that are either directly or indirectly linked to the current application(s)
        - An application is considered directly linked if it shares the same
          pool_applicant_id
        - An application is considered indirectly_linked if it has the same
          value as the current application(s) in any of the following field:
          contact, email, phone number (longer than a country code) or LinkedIn profile name

        An applicant is considered related if it shares the same value in any of
        the above fields with the current applicant.

        Args:
            domain: Domain to filter the applicants considered for matching.

        Returns:
            A dictionary mapping each applicant ID to a set of related applicant IDs.
        """

        matching_applicants = self.env["hr.applicant"].with_context(active_test=False).search(domain)
        partner_map = defaultdict(set)
        email_map = defaultdict(set)
        phone_map = defaultdict(set)
        linkedin_map = defaultdict(set)
        pool_applicant_map = defaultdict(set)
        for app in matching_applicants:
            if app.partner_id:
                partner_map[app.partner_id].add(app.id)
            if app.email_normalized:
                email_map[app.email_normalized].add(app.id)
            if app._check_phone_validity():
                phone_map[app.partner_phone_sanitized].add(app.id)
            if app.linkedin_profile_name:
                linkedin_map[app.linkedin_profile_name].add(app.id)
            if app.pool_applicant_id:
                pool_applicant_map[app.pool_applicant_id].add(app.id)

        related_applicants_map = defaultdict(set)
        for applicant in self:
            related_ids = set()
            if applicant.partner_id:
                related_ids.update(partner_map.get(applicant.partner_id, set()))
            if applicant.email_normalized:
                related_ids.update(email_map.get(applicant.email_normalized, set()))
            if applicant.partner_phone_sanitized:
                related_ids.update(phone_map.get(applicant.partner_phone_sanitized, set()))
            if applicant.linkedin_profile_name:
                related_ids.update(linkedin_map.get(applicant.linkedin_profile_name, set()))
            if applicant.pool_applicant_id:
                related_ids.update(pool_applicant_map.get(applicant.pool_applicant_id, set()))

            related_applicants_map[applicant.id] = related_ids

        return related_applicants_map

    @api.depends(
        "talent_pool_ids", "pool_applicant_id", "partner_id", "email_normalized", "partner_phone_sanitized", "linkedin_profile_name"
    )
    def _compute_is_applicant_in_pool(self):
        """
        Computes if an application is linked to a talent pool or not.
        An application can either be directly or indirectly linked to a talent pool.
        Direct link:
            - 1. Application has talent_pool_ids set, meaning this application
                is a talent pool application, or talent for short.
            - 2. Application has pool_applicant_id set, meaning this application
            is a copy or directly linked to a talent (scenario 1)

        Indirect link:
            - 3. Application shares a phone number, email, or linkedin with a
                direclty linked application.

        Note: While possible, linking an application to a pool through linking
        it to an indirect link is currently excluded from the implementation
        for technical reasons.
        """
        direct = self.filtered(lambda a: a.talent_pool_ids or a.pool_applicant_id)
        direct.is_applicant_in_pool = True
        indirect = self - direct

        if not indirect:
            return

        domain = self._get_similar_applicants_domain() & Domain(["|", ("talent_pool_ids", "!=", False), ("pool_applicant_id", "!=", False)])
        in_pool_applicants = self.env["hr.applicant"].with_context(active_test=False).search(domain)
        in_pool_data = {"partner_ids": set(), "emails": set(), "phones": set(), "linkedins": set()}

        for applicant in in_pool_applicants:
            if applicant.partner_id:
                in_pool_data["partner_ids"].add(applicant.partner_id.id)
            if applicant.email_normalized:
                in_pool_data["emails"].add(applicant.email_normalized)
            if applicant._check_phone_validity():
                in_pool_data["phones"].add(applicant.partner_phone_sanitized)
            if applicant.linkedin_profile_name:
                in_pool_data["linkedins"].add(applicant.linkedin_profile_name)

        for applicant in indirect:
            applicant.is_applicant_in_pool = (
                applicant.partner_id.id in in_pool_data["partner_ids"]
                or applicant.email_normalized in in_pool_data["emails"]
                or applicant.partner_phone_sanitized in in_pool_data["phones"]
                or applicant.linkedin_profile_name in in_pool_data["linkedins"]
            )

    def _search_is_applicant_in_pool(self, operator, value):
        """
        This function is needed to hide duplicates when adding applicants/talents to a talent pool.
        All applications that have either talent_pool_ids or pool_applicant_id set are considered
        directly in a pool. Furthermore, any application with the same phone number, email or linkedin
        as the first applications, that are directly in the pool, are also considered to belong to
        the same talent pool.

        Returns:
            returns a domain with ids of applications that are either directly or indirectly linked to a pool
        """
        if operator != 'in':
            return NotImplemented

        return [('id', 'in', SQL("""
                WITH talent_pool_applicants AS (
                    SELECT
                           a.id as id,
                           partner_id,
                           email_normalized,
                           partner_phone_sanitized,
                           linkedin_profile_name
                      FROM hr_applicant a
                 LEFT JOIN hr_applicant_hr_talent_pool_rel rel
                        ON a.id = rel.hr_applicant_id
                     WHERE pool_applicant_id IS NOT NULL
                        OR hr_talent_pool_id IS NOT NULL
                )
                SELECT a.id
                FROM hr_applicant a
                WHERE
                    -- Check if directly linked to a pool
                    (a.id IN (
                        SELECT DISTINCT id
                        from talent_pool_applicants
                    ))
                    OR
                    -- Check if partner matches any talent pool applicant
                    (a.partner_id IN (
                        SELECT DISTINCT partner_id
                        FROM talent_pool_applicants
                        WHERE partner_id IS NOT NULL
                    ))
                    OR
                    -- Check if email matches any talent pool applicant
                    (a.email_normalized IN (
                        SELECT DISTINCT email_normalized
                        FROM talent_pool_applicants
                        WHERE email_normalized IS NOT NULL
                    ))
                    OR
                    -- Check if phone matches any talent pool applicant
                    (a.partner_phone_sanitized IN (
                        SELECT DISTINCT partner_phone_sanitized
                        FROM talent_pool_applicants
                        WHERE partner_phone_sanitized IS NOT NULL
                            AND LENGTH(partner_phone_sanitized) > 5
                    ))
                    OR
                    -- Check if LinkedIn profile matches any talent pool applicant
                    (a.linkedin_profile_name IN (
                        SELECT DISTINCT linkedin_profile_name
                        FROM talent_pool_applicants
                        WHERE linkedin_profile_name IS NOT NULL
                    ))
        """))]

    @api.depends('date_open', 'date_closed')
    def _compute_day(self):
        for applicant in self:
            if applicant.date_open:
                date_create = applicant.create_date
                date_open = applicant.date_open
                applicant.day_open = (date_open - date_create).total_seconds() / (24.0 * 3600)
            else:
                applicant.day_open = False
            if applicant.date_closed:
                date_create = applicant.create_date
                date_closed = applicant.date_closed
                applicant.day_close = (date_closed - date_create).total_seconds() / (24.0 * 3600)
            else:
                applicant.day_close = False

    @api.depends('day_open', 'day_close')
    def _compute_delay(self):
        for applicant in self:
            if applicant.date_open and applicant.day_close:
                applicant.delay_close = applicant.day_close - applicant.day_open
            else:
                applicant.delay_close = False

    def _get_rotting_depends_fields(self):
        return super()._get_rotting_depends_fields() + ['application_status', 'date_closed']

    def _get_rotting_domain(self):
        return super()._get_rotting_domain() & Domain([
            ('application_status', '=', 'ongoing'),
            ('date_closed', '=', False),
        ])

    @api.depends_context('lang')
    @api.depends('meeting_ids', 'meeting_ids.start')
    def _compute_meeting_display(self):
        applicant_with_meetings = self.filtered('meeting_ids')
        (self - applicant_with_meetings).update({
            'meeting_display_text': _('No Meeting'),
            'meeting_display_date': ''
        })
        today = fields.Date.context_today(self)
        for applicant in applicant_with_meetings:
            count = len(applicant.meeting_ids)
            dates = applicant.meeting_ids.mapped('start')
            min_date, max_date = min(dates).date(), max(dates).date()
            if min_date >= today:
                applicant.meeting_display_date = min_date
            else:
                applicant.meeting_display_date = max_date
            if count == 1:
                applicant.meeting_display_text = _('1 Meeting')
            elif applicant.meeting_display_date >= today:
                applicant.meeting_display_text = _('Next Meeting')
            else:
                applicant.meeting_display_text = _('Last Meeting')

    @api.depends('refuse_reason_id', 'date_closed')
    def _compute_application_status(self):
        for applicant in self:
            if applicant.refuse_reason_id:
                applicant.application_status = 'refused'
            elif not applicant.active:
                applicant.application_status = 'archived'
            elif applicant.date_closed:
                applicant.application_status = 'hired'
            else:
                applicant.application_status = 'ongoing'

    def _search_application_status(self, operator, value):
        if operator != 'in':
            return NotImplemented

        domains = []
        # Map statuses to domain filters
        if 'refused' in value:
            domains.append([('active', '=', False), ('refuse_reason_id', '!=', None)])
        if 'hired' in value:
            domains.append([('active', '=', True), ('date_closed', '!=', False)])
        if 'archived' in value or False in value:
            domains.append([('active', '=', False)])
        if 'ongoing' in value:
            domains.append([('active', '=', True), ('date_closed', '=', False)])

        return Domain.OR(domains)

    def _get_attachment_number(self):
        read_group_res = self.env['ir.attachment']._read_group(
            [('res_model', '=', 'hr.applicant'), ('res_id', 'in', self.ids)],
            ['res_id'], ['__count'])
        attach_data = dict(read_group_res)
        for record in self:
            record.attachment_number = attach_data.get(record.id, 0)

    @api.model
    def _read_group_stage_ids(self, stages, domain):
        # retrieve job_id from the context and write the domain: ids + contextual columns (job or default)
        job_id = self.env.context.get('default_job_id')
        search_domain = [('job_ids', '=', False)]
        if job_id:
            job = self.env['hr.job'].browse(job_id)
            search_domain = Domain.AND([
                Domain.OR([
                    search_domain, [('job_ids', '=', job_id)]
                ]),
                Domain.OR([
                    [('company_id', '=', False)], [('company_id', '=', job.company_id.id)],
                ])
            ])
        else:
            search_domain = Domain.AND([
                search_domain,
                Domain.OR([
                    [('company_id', '=', False)], [('company_id', 'in', self.env.companies.ids)]
                ]),
            ])
        if stages:
            search_domain = Domain.OR([
                search_domain,
                [('id', 'in', stages.ids)]
            ])

        stage_ids = stages.sudo()._search(search_domain, order=stages._order)
        return stages.browse(stage_ids)

    @api.depends('job_id', 'department_id', 'job_id.company_id')
    def _compute_company(self):
        for applicant in self:
            company_id = False
            if applicant.department_id.company_id == applicant.job_id.company_id:
                company_id = applicant.department_id.company_id.id
            if not company_id and applicant.job_id:
                company_id = applicant.job_id.company_id.id
            applicant.company_id = company_id or self.env.company.id

    @api.depends('job_id', 'job_id.department_id')
    def _compute_department(self):
        for applicant in self:
            applicant.department_id = applicant.job_id.department_id.id

    @api.depends('job_id')
    def _compute_stage(self):
        for applicant in self:
            if applicant.job_id:
                if not applicant.stage_id:
                    stage_ids = self.env['hr.recruitment.stage'].search([
                        '|',
                        ('job_ids', '=', False),
                        ('job_ids', '=', applicant.job_id.id),
                        ('fold', '=', False)
                    ], order='sequence asc', limit=1).ids
                    applicant.stage_id = stage_ids[0] if stage_ids else False
            else:
                applicant.stage_id = False

    @api.depends('job_id')
    def _compute_recruiter(self):
        for applicant in self:
            applicant.recruiter_id = applicant.job_id.recruiter_id.id

    @api.depends('linkedin_profile')
    def _compute_linkedin_profile_name(self):
        for applicant in self:
            match = LINKEDIN_PROFILE_NAME_REGEX.search((applicant.linkedin_profile or '').strip().lower())
            profile_name = match and match.group(1)
            applicant.linkedin_profile_name = (
                profile_name if profile_name and len(profile_name) >= LINKEDIN_PROFILE_NAME_MIN_LENGTH else False
            )

    def _phone_get_number_fields(self):
        """ This method returns the fields to use to find the number to use to
        send an SMS on a record. """
        return ['partner_phone']

    @api.depends('stage_id.hired_stage')
    def _compute_date_closed(self):
        for applicant in self:
            if applicant.stage_id and applicant.stage_id.hired_stage and not applicant.date_closed:
                applicant.date_closed = fields.Datetime.now()
            if not applicant.stage_id.hired_stage:
                applicant.date_closed = False

    @api.depends("applicant_skill_ids", "company_id", "applicant_skill_ids.skill_type_id.company_id")
    def _compute_current_applicant_skill_ids(self):
        current_applicant_skill_by_applicant = self.applicant_skill_ids._filter_company_visible()._get_current_skills_by_applicant()
        for applicant in self:
            applicant.current_applicant_skill_ids = current_applicant_skill_by_applicant[applicant.id]

    @api.depends("applicant_skill_ids.skill_id", "company_id", "applicant_skill_ids.skill_type_id.company_id")
    def _compute_skill_ids(self):
        for applicant in self:
            applicant.skill_ids = applicant.applicant_skill_ids._filter_company_visible().skill_id

    @api.depends_context("active_job_id")
    @api.depends(
        "current_applicant_skill_ids", "type_id", "experience",
        "job_id", "job_id.job_skill_ids", "job_id.company_id", "job_id.job_skill_ids.skill_type_id.company_id",
        "job_id.expected_degree", "job_id.expected_experience",
    )
    def _compute_matching_skill_ids(self):
        matching_job_from_context = self._get_matching_job_from_context()
        for applicant in self:
            job = matching_job_from_context or applicant.job_id
            if not job or not (job.current_job_skill_ids or job.expected_degree or job.expected_experience):
                applicant.matching_skill_ids = False
                applicant.missing_skill_ids = False
                applicant.is_degree_score_matching = False
                applicant.is_experience_score_matching = False
                continue
            job_skills = job.current_job_skill_ids.skill_id
            applicant.matching_skill_ids = applicant.current_applicant_skill_ids.skill_id & job_skills
            applicant.missing_skill_ids = job_skills - applicant.matching_skill_ids
            applicant.is_degree_score_matching = (
                bool(job.expected_degree) and applicant.type_id.score >= job.expected_degree.sudo().score
            )
            applicant.is_experience_score_matching = (
                bool(job.expected_experience) and applicant.experience >= job.expected_experience
            )

    @api.depends(
        "current_applicant_skill_ids", "type_id", "experience",
        "job_id", "job_id.job_skill_ids", "job_id.company_id", "job_id.job_skill_ids.skill_type_id.company_id",
        "job_id.expected_degree", "job_id.expected_experience",
    )
    def _compute_matching_score(self):
        for applicant in self:
            applicant.update(applicant._get_matching_scores(applicant.job_id))

    @api.depends_context("active_job_id")
    @api.depends("current_applicant_skill_ids", "type_id", "experience")
    def _compute_job_matching_score(self):
        job = self._get_matching_job_from_context()
        if not job:
            self.job_matching_score = 0
            return
        for applicant in self:
            applicant.job_matching_score = applicant._get_matching_scores(job)["matching_score"]

    def _compute_sql_job_matching_score(self, table):
        job = self._get_matching_job_from_context()
        if not job:
            # cast to int4 as a bare 0 in ORDER BY is read as a column position
            return SQL("0::int4")
        job_levels = job._get_current_level_by_skill()
        totals = table._make_alias("job_matching_skills")
        # Use a LEFT JOIN so that the applicants having none of the job's skills stay in the search, with a skills
        # total of 0
        table._query.add_join(
            kind="LEFT JOIN",
            alias=totals,
            table=SQL(
                """(SELECT applicant_level.applicant_id,
                           SUM(LEAST(applicant_level.level_progress, job_level.level_progress * 2)) AS skills_total
                      FROM %(applicant_levels)s AS applicant_level
                      JOIN %(job_levels)s AS job_level USING (skill_id)
                  GROUP BY applicant_level.applicant_id)""",
                applicant_levels=self._get_current_level_by_skill_sql(skills=job.current_job_skill_ids.skill_id),
                job_levels=self._get_levels_sql(job_levels),
            ),
            condition=SQL("%s = %s", totals.applicant_id, table.id),
        )
        return self._get_matching_score_sql(
            job_degree=job.expected_degree.score * 100,
            job_skills_total=sum(job_levels.values()),
            job_experience=job.expected_experience,
            applicant_degree=SQL("COALESCE(%s, 0) * 100", table.type_id.score),
            skills_total=SQL("COALESCE(%s, 0)", totals.skills_total),
            applicant_experience=SQL("COALESCE(%s, 0)", table.experience),
        )

    def _get_matching_job_from_context(self):
        """
        Return the active job from the context. Used to calculate matching score for the applicants.

        :return: the ``hr.job`` of ``active_job_id`` in the context, empty if not given
        """
        return self.env["hr.job"].browse(self.env.context.get("active_job_id"))

    def _get_current_level_by_skill(self):
        """
        Return the highest current level of the applicant per skill. Only certifications can have multiple active levels
        for the same skill. More info in the docstring of ``_check_not_overlapping_regular_skill``.

        :return: ``{skill: level_progress}``, with ``hr.skill`` records as keys
        """
        self.ensure_one()
        return {
            skill: max(applicant_skills.mapped("level_progress"))
            for skill, applicant_skills in self.current_applicant_skill_ids.grouped("skill_id").items()
        }

    @api.model
    def _get_current_level_by_skill_sql(self, skills):
        """
        SQL version of ``_get_current_level_by_skill``, for all applicants at once.

        :param skills: ``hr.skill`` to limit the levels to
        :return: a query with the columns ``applicant_id``, ``skill_id`` and ``level_progress``
        """
        today = fields.Date.context_today(self)
        query = self.env["hr.applicant.skill"]._search(
            Domain("skill_id", "in", skills.ids)
            & Domain("is_company_visible", "=", True)
            & (
                Domain("valid_to", "=", False) | Domain("valid_to", ">=", today) | Domain("is_certification", "=", True)
            ),
        )
        query.groupby = SQL("%s, %s", query.table.applicant_id, query.table.skill_id)
        return query.subselect(
            SQL(
                """%(applicant_id)s AS applicant_id,
                   %(skill_id)s AS skill_id,
                   COALESCE(
                       MAX(%(level)s) FILTER (WHERE %(valid_to)s IS NULL OR %(valid_to)s >= %(today)s),
                       (ARRAY_AGG(%(level)s ORDER BY %(valid_to)s DESC, %(level)s DESC))[1]
                   ) AS level_progress""",
                applicant_id=query.table.applicant_id,
                skill_id=query.table.skill_id,
                level=query.table.level_progress,
                valid_to=query.table.valid_to,
                today=today,
            ),
        )

    @api.model
    def _get_levels_sql(self, levels):
        """
        Turn the levels of a single job or applicant into an SQL table, so they can be joined with the levels of
        all the searched applicants or jobs given by ``_get_current_level_by_skill_sql``.

        :param levels: ``{skill: level_progress}`` from ``_get_current_level_by_skill``
        :return: a query with the columns ``skill_id`` and ``level_progress``
        """
        return SQL(
            "(SELECT * FROM unnest(%(skill_ids)s::int4[], %(levels)s::int4[]) AS level(skill_id, level_progress))",
            skill_ids=[skill.id for skill in levels],
            levels=list(levels.values()),
        )

    def _get_matching_scores(self, job):
        """
        Calculate how well the applicant matches the requirements of the given job on the scale 0-100, based on the
        education degree, skills and experience. The expected experience weighs as much as a degree, all or nothing.
        Each applicant skill counts up to twice the skill level of the job so a score can theoretically exceed 100.
        Note: Keep this method in sync with ``_get_matching_score_sql``.

        :param job: ``hr.job`` to match against, empty when the applicant has none (e.g. a talent), which scores 0
        :return: the ``degree_score``, ``skills_score``, ``experience_score`` and their sum ``matching_score``
        """
        self.ensure_one()
        scores = dict.fromkeys(("degree_score", "skills_score", "experience_score", "matching_score"), 0)
        if not job:
            return scores
        job_levels = job._get_current_level_by_skill()
        job_degree = job.expected_degree.score * 100
        job_experience = 100 if job.expected_experience else 0
        job_total = sum(job_levels.values()) + job_degree + job_experience
        if not job_total:
            return scores
        applicant_levels = self._get_current_level_by_skill()
        applicant_degree = self.type_id.score * 100 if job_degree > 1 else 0
        skills_total = sum(
            min(applicant_levels[skill], level * 2) for skill, level in job_levels.items() if skill in applicant_levels
        )
        applicant_experience = job_experience if self.experience >= job.expected_experience else 0
        scores["degree_score"] = round(100 * applicant_degree / job_total)
        scores["skills_score"] = round(100 * skills_total / job_total)
        scores["experience_score"] = round(100 * applicant_experience / job_total)
        scores["matching_score"] = scores["degree_score"] + scores["skills_score"] + scores["experience_score"]
        return scores

    @api.model
    def _get_matching_score_sql(
        self, job_degree, job_skills_total, job_experience, applicant_degree, skills_total, applicant_experience,
    ):
        """
        SQL version of the ``matching_score`` portion of ``_get_matching_scores``, from the same totals. Each total
        is a number when it belongs to the job or applicant in the context (the same for every row), or SQL when it
        belongs to the searched records (different on each row). E.g. when searching applicants for a job, the job
        totals are numbers and the applicant totals are SQL.

        :param job_degree: degree expected by the job, out of 100
        :param job_skills_total: levels of the job skills
        :param job_experience: years of experience expected by the job
        :param applicant_degree: degree of the applicant, out of 100
        :param skills_total: levels of the applicant in the job skills, each up to twice the level of the job
        :param applicant_experience: years of experience of the applicant
        :return: the score as SQL, 0 when the job has no skills, degree or experience
        """
        job_experience_total = SQL("CASE WHEN %s > 0 THEN 100 ELSE 0 END", job_experience)
        job_total = SQL(
            "(%(job_degree)s + %(job_skills_total)s + %(job_experience_total)s)",
            job_degree=job_degree,
            job_skills_total=job_skills_total,
            job_experience_total=job_experience_total,
        )
        applicant_degree = SQL(
            "CASE WHEN %(job_degree)s > 1 THEN %(applicant_degree)s ELSE 0 END",
            job_degree=job_degree,
            applicant_degree=applicant_degree,
        )
        applicant_experience = SQL(
            "CASE WHEN %(applicant_experience)s >= %(job_experience)s THEN %(job_experience_total)s ELSE 0 END",
            applicant_experience=applicant_experience,
            job_experience=job_experience,
            job_experience_total=job_experience_total,
        )

        def percent(total):
            # float8 so that ROUND() rounds half to even like round(), NULLIF() to not divide by 0
            return SQL("ROUND(100::float8 * %(total)s / NULLIF(%(job_total)s, 0))", total=total, job_total=job_total)

        return SQL(
            "COALESCE((%(degree_score)s + %(skills_score)s + %(experience_score)s)::int4, 0)",
            degree_score=percent(applicant_degree),
            skills_score=percent(skills_total),
            experience_score=percent(applicant_experience),
        )

    @api.model
    def mail_allowed_qweb_expressions(self):
        return (
            *super().mail_allowed_qweb_expressions(),
            "object.job_id.name",
        )

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)

        # Avoid adding `(copy)` to partner_name when an applicant is created trough the talent pool mechanism
        if not self.env.context.get("no_copy_in_partner_name"):
            vals_list = [
                dict(vals, partner_name=self.env._("%s (copy)", applicant.partner_name))
                for applicant, vals in zip(self, vals_list)
            ]
        return vals_list

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # This is required for the talent pool mechanism to work. Duplicating an hr.applicant record without this
            # will cause the skills to not be duplicated or disappear randomly.
            vals["applicant_skill_ids"] = vals.pop("current_applicant_skill_ids", []) + vals.get("applicant_skill_ids", [])
            if vals.get('recruiter_id'):
                vals['date_open'] = fields.Datetime.now()
            if vals.get('email_from'):
                vals['email_from'] = vals['email_from'].strip()
            if vals.get('job_id'):
                job = self.env['hr.job'].browse(vals['job_id'])
                vals['schedule_pay'] = job.payment_interval or 'monthly'
        applicants = super().create(vals_list)
        applicants.sudo().interviewer_ids._create_recruitment_interviewers()

        for applicant in applicants:
            if applicant.talent_pool_ids and not applicant.pool_applicant_id:
                applicant.pool_applicant_id = applicant

        if (applicants.interviewer_ids.partner_id - self.env.user.partner_id):
            for applicant in applicants:
                interviewers_to_notify = applicant.interviewer_ids.partner_id - self.env.user.partner_id
                notification_subject = _("You have been assigned as an interviewer for %s", applicant.display_name)
                notification_body = _("You have been assigned as an interviewer for the Applicant %s", applicant.partner_name)
                applicant.message_notify(
                    res_id=applicant.id,
                    model=applicant._name,
                    partner_ids=interviewers_to_notify.ids,
                    author_id=self.env.user.partner_id.id,
                    email_from=self.env.user.email_formatted,
                    subject=notification_subject,
                    body=notification_body,
                    email_layout_xmlid="mail.mail_notification_layout",
                    model_description="Applicant",
                )
        return applicants

    @api.model
    def _get_sync_fields(self):
        return ('partner_name', 'email_from', 'partner_phone', 'linkedin_profile', 'categ_ids', 'type_id', 'availability')

    def _map_applicant_skill_ids_to_other_applicant_skill_ids(self, other_applicant, vals):
        """
        The applicant_skills_ids contains a list of ORM tuples i.e (command, record ID, {values})
        The challenge lies in the uniqueness of the record ID in this tuple. Each skill (e.g., 'arabic')
        has a distinct ID per applicant, i.e arabic in applicant 1 will have a different id from arabic in
        applicant 2. This means the content of applicant_skills_ids is unique for each record and attempting
        to pass it directly (e.g., applicant.pool_applicant_id.write(vals)) won't yield results so we must
        update each tuple to have the correct command and record ID for the other applicant

        :param other_applicant: the other @hr.applicant the skill_ids will be mapped to
        :param vals: list of CREATE, WRITE or UNLINK commands with skill_ids relevant to the applicant
        :return: list of CREATE, WRITE or UNLINK commands with skill_ids relevant to the other applicant
        """
        applicant_skills = {a.id: a.skill_id.id for a in self.applicant_skill_ids}
        applicant_skills_type = {a.id: a.skill_type_id.id for a in self.applicant_skill_ids}
        other_applicant_skills = {a.skill_id.id: a.id for a in other_applicant.applicant_skill_ids}
        mapped_commands = []
        for command in vals.get("applicant_skill_ids"):
            command_number = command[0]
            record_id = command[1]
            if command_number == Command.UPDATE:
                values = command[2]
                if applicant_skills[record_id] in other_applicant_skills:
                    mapped_command = Command.update(other_applicant_skills[applicant_skills[record_id]], values)
                    mapped_commands.append(mapped_command)
                else:
                    mapped_command = Command.create(
                        {
                            "skill_id": applicant_skills[record_id],
                            "skill_type_id": applicant_skills_type[record_id],
                            "skill_level_id": values["skill_level_id"],
                        },
                    )
                    mapped_commands.append(mapped_command)
            elif command_number == Command.DELETE:
                if applicant_skills[record_id] in other_applicant_skills:
                    mapped_command = Command.delete(other_applicant_skills[applicant_skills[record_id]])
                    mapped_commands.append(mapped_command)
            else:
                mapped_commands.append(command)
        return mapped_commands

    def write(self, vals):
        if "current_applicant_skill_ids" in vals or "applicant_skill_ids" in vals:
            skills = vals.pop("current_applicant_skill_ids", []) + vals.get("applicant_skill_ids", [])
            original_vals = vals.copy()
            original_vals["applicant_skill_ids"] = skills
            vals["applicant_skill_ids"] = self.env["hr.applicant.skill"]._get_transformed_commands(skills, self)
            if not self.env.context.get('skills_synced'):
                for pool_applicant, current_applicants in self.grouped('pool_applicant_id').items():
                    # Modify the skill values for the remaining applicants in the talent pool
                    source_applicant = current_applicants[0]
                    # sudo: the user (e.g. an interviewer) may not have access to the talent and its other applications
                    other_applicants = pool_applicant.sudo().linked_applicant_ids - current_applicants
                    for applicant in other_applicants:
                        mapped_skills = source_applicant._map_applicant_skill_ids_to_other_applicant_skill_ids(applicant, original_vals)
                        applicant.with_context(skills_synced=True).write({"applicant_skill_ids": mapped_skills})
        # recruiter change: update date_open
        if vals.get('recruiter_id'):
            vals['date_open'] = fields.Datetime.now()
        old_interviewers = self.interviewer_ids
        # stage_id: track last stage before update
        if 'stage_id' in vals:
            vals['date_last_stage_update'] = fields.Datetime.now()
            if 'kanban_state' not in vals:
                vals['kanban_state'] = 'normal'
            for applicant in self:
                vals['last_stage_id'] = applicant.stage_id.id
                new_stage = self.env['hr.recruitment.stage'].browse(vals['stage_id'])
                if new_stage.hired_stage and not applicant.stage_id.hired_stage:
                    if applicant.job_id.no_of_recruitment > 0:
                        applicant.job_id.no_of_recruitment -= 1
                elif not new_stage.hired_stage and applicant.stage_id.hired_stage:
                    applicant.job_id.no_of_recruitment += 1
        # kanban_state: also set date_last_stage_update
        if 'kanban_state' in vals:
            vals['date_last_stage_update'] = fields.Datetime.now()
        res = super().write(vals)

        sync_fields_in_vals = {field: vals[field] for field in self._get_sync_fields() if field in vals}
        if sync_fields_in_vals and not self.env.context.get('fields_synced', False):
            # sudo: the user (e.g. an interviewer) may not have access to the talent and its other applications
            linked_applicants = self.sudo().pool_applicant_id.linked_applicant_ids - self
            linked_applicants.with_context(fields_synced=True).write(sync_fields_in_vals)

        if 'interviewer_ids' in vals:
            interviewers_to_clean = old_interviewers - self.interviewer_ids
            interviewers_to_clean._remove_recruitment_interviewers()
            self.sudo().interviewer_ids._create_recruitment_interviewers()

            new_interviewers = self.interviewer_ids - old_interviewers - self.env.user
            if new_interviewers:
                for applicant in self:
                    notification_subject = _("You have been assigned as an interviewer for %s", applicant.display_name)
                    notification_body = _("You have been assigned as an interviewer for the Applicant %s", applicant.partner_name)
                    applicant.message_notify(
                        res_id=applicant.id,
                        model=applicant._name,
                        partner_ids=new_interviewers.partner_id.ids,
                        author_id=self.env.user.partner_id.id,
                        email_from=self.env.user.email_formatted,
                        subject=notification_subject,
                        body=notification_body,
                        email_layout_xmlid="mail.mail_notification_layout",
                        model_description="Applicant",
                    )
        return res

    def copy(self, default=None):
        if self.filtered("is_pool_applicant"):
            raise UserError(self.env._("You cannot duplicate the talent(s)."))
        return super().copy(default=default)

    @api.model
    def get_help_data(self, domain):
        # used by the help view (see `hr_applicant_view_help`)
        context = self.env.context
        if 'active_id' in context and context.get('active_model') == 'hr.job':
            hr_job = self.env['hr.job'].browse(context['active_id'])
        elif context.get('default_job_id'):
            hr_job = self.env['hr.job'].browse(context['default_job_id'])
        else:
            hr_job = self.env['hr.job']
        return {'alias_email': hr_job.alias_email}

    @api.model
    def get_view(self, view_id=None, view_type='form', **options):
        if view_type == 'form' and self.env.user.has_group('hr_recruitment.group_hr_recruitment_interviewer')\
            and not self.env.user.has_group('hr_recruitment.group_hr_recruitment_user'):
            view_id = self.env.ref('hr_recruitment.hr_applicant_view_form_interviewer').id
        return super().get_view(view_id, view_type, **options)

    def action_create_meeting(self):
        """ This opens Meeting's calendar view to schedule meeting on current applicant
            @return: Dictionary value for created Meeting view
        """
        self.ensure_one()
        partners = self._find_or_create_partner() | self.department_id.manager_id.user_id.partner_id
        if self.env.user.has_group('hr_recruitment.group_hr_recruitment_interviewer') and not self.env.user.has_group('hr_recruitment.group_hr_recruitment_user'):
            partners |= self.env.user.partner_id
        else:
            partners |= self.recruiter_id.user_partner_id

        res = self.env['ir.actions.act_window']._for_xml_id('calendar.action_calendar_event')
        # As we are redirected from the hr.applicant, calendar checks rules on "hr.applicant",
        # in order to decide whether to allow creation of a meeting.
        # As interviewer does not have create right on the hr.applicant, in order to allow them
        # to create a meeting for an applicant, we pass 'create': True to the context.
        res['context'] = {
            'create': True,
            'default_applicant_id': self.id,
            'default_partner_ids': partners.ids,
            'default_user_id': self.env.uid,
            'default_name': self.partner_name,
            'attachment_ids': self.attachment_ids.ids
        }
        return res

    def action_open_attachments(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'ir.attachment',
            'name': _('Documents'),
            'context': {
                'default_res_model': 'hr.applicant',
                'default_res_id': self.ids[0],
                'show_partner_name': 1,
            },
            'view_mode': 'list,form',
            'views': [
                (self.env.ref('hr_recruitment.ir_attachment_hr_recruitment_list_view').id, 'list'),
                (False, 'form'),
            ],
            'search_view_id': self.env.ref('hr_recruitment.ir_attachment_view_search_inherit_hr_recruitment').ids,
            'domain': [('res_model', '=', 'hr.applicant'), ('res_id', 'in', self.ids), ],
        }

    def action_open_employee(self):
        self.ensure_one()
        return {
            'name': _('Employee'),
            'type': 'ir.actions.act_window',
            'res_model': 'hr.employee',
            'view_mode': 'form',
            'res_id': self.employee_id.id,
        }

    def action_open_applications(self):
        self.ensure_one()
        similar_applicants = (
            self.env["hr.applicant"]
            .with_context(active_test=False)
            .search(
                self._get_similar_applicants_domain(ignore_talent=True),
            )
        )
        return {
            "name": _("Applications"),
            "type": "ir.actions.act_window",
            "res_model": "hr.applicant",
            "view_mode": "list,form",
            "domain": [("id", "in", similar_applicants.ids)],
            "context": {
                "active_test": False,
                "search_default_stage": 1,
                "default_applicant_ids": self.ids,
            },
        }

    def action_talent_pool_stat_button(self):
        self.ensure_one()
        # If the applicant has other applications linked to pool but for some
        # reason this applicant is not linked to that account then link it
        if not self.pool_applicant_id:
            self.link_applicant_to_talent()
        return {
            "type": "ir.actions.act_window",
            "res_model": "hr.applicant",
            "view_mode": "form",
            "target": "current",
            "res_id": self.pool_applicant_id.id,
        }

    def link_applicant_to_talent(self):
        talents = self.env["hr.applicant"].search(
            domain=self._get_similar_applicants_domain(only_talent=True) & Domain("id", "not in", self.ids),
        )
        # the talents of a pool first: they are the ones the stat button is shown for
        self.pool_applicant_id = talents.sorted(lambda talent: not talent.talent_pool_ids)[:1]

    def action_talent_pool_add_applicants(self):
        return {
            "name": _("Add applicant(s) to the pool"),
            "type": "ir.actions.act_window",
            "res_model": "talent.pool.add.applicants",
            "target": "new",
            "views": [[False, "form"]],
            "context": {
                "is_modal": True,
                "dialog_size": "medium",
                "default_talent_pool_ids": self.env.context.get(
                    "default_talent_pool_ids"
                )
                or [],
                "default_applicant_ids": self.ids,
                "display_applicant_ids": len(self) != 1,
            },
        }

    def action_job_add_applicants(self):
        action = {
            "name": _("Apply to Jobs"),
            "type": "ir.actions.act_window",
            "res_model": "job.add.applicants",
            "target": "new",
            "views": [[self.env.ref('hr_recruitment.job_add_applicants_view_form').id, "form"]],
            "context": {
                "is_modal": True,
                "default_applicant_ids": self.ids or self.env.context.get("default_applicant_ids"),
            },
        }
        if len(self) == 1:
            action["context"]["active_applicant_id"] = self.id
            applicant_job_ids = self.job_id
            if self.pool_applicant_id:
                applicant_job_ids += self.pool_applicant_id.linked_applicant_ids.job_id
            else:
                domain = self._get_similar_applicants_domain()
                applicant_job_ids += self.env["hr.applicant"].search(domain).job_id
            action["context"]["active_applicant_job_ids"] = applicant_job_ids.ids
        return action

    def _track_template_parameters(self, tracked_fields):
        res = super()._track_template_parameters(tracked_fields)
        applicant = self[0]
        # When applcant is unarchived, they are put back to the default stage automatically. In this case,
        # don't post automated message related to the stage change.
        if 'stage_id' in tracked_fields and applicant.exists()\
            and applicant.stage_id.template_id\
            and not applicant.env.context.get('just_unarchived'):
            res['stage_id'] = (applicant.stage_id.template_id, {
                'auto_delete_keep_log': False,
                'subtype_id': self.env['ir.model.data']._xmlid_to_res_id('mail.mt_note'),
            })
        return res

    def _creation_subtype(self):
        self.ensure_one()
        if self.is_pool_applicant:
            return self.env.ref('hr_recruitment.mt_talent_new', raise_if_not_found=False)
        return self.env.ref('hr_recruitment.mt_applicant_new')

    def _track_log_get_default_subtype(self, track_init_values):
        record = self[0]
        if 'stage_id' in track_init_values and record.stage_id:
            return self.env.ref('hr_recruitment.mt_applicant_stage_changed')
        return super()._track_log_get_default_subtype(track_init_values)

    def _notify_get_reply_to(self, default=None, author_id=False):
        """ Override to set alias of applicants to their job definition if any. """
        aliases = self.mapped('job_id')._notify_get_reply_to(default=default, author_id=author_id)
        res = {app.id: aliases.get(app.job_id.id) for app in self}
        leftover = self.filtered(lambda rec: not rec.job_id)
        if leftover:
            res.update(super(HrApplicant, leftover)._notify_get_reply_to(default=default, author_id=author_id))
        return res

    def _get_customer_information(self):
        email_keys_to_values = super()._get_customer_information()

        for applicant in self:
            email_key = tools.email_normalize(applicant.email_from) or applicant.email_from
            # do not fill Falsy with random data, unless monorecord (= always correct)
            if not email_key and len(self) > 1:
                continue
            email_keys_to_values.setdefault(email_key, {}).update({
                'name': applicant.partner_name or tools.parse_contact_from_email(applicant.email_from)[0] or applicant.email_from,
                'phone': applicant.partner_phone,
            })
        return email_keys_to_values

    @api.depends('partner_name')
    @api.depends_context("show_partner_name", "show_matching_score_in_name", "active_job_id", "formatted_display_name")
    def _compute_display_name(self):
        if not self.env.context.get('show_partner_name'):
            super()._compute_display_name()
        else:
            for applicant in self:
                applicant.display_name = applicant.partner_name
        if self.env.context.get("show_matching_score_in_name", False):
            # in formatted names (many2one dropdowns), "\t" adds a gap and "--text--" is muted
            name_format = "%s \t --%s%%--" if self.env.context.get("formatted_display_name") else "%s (%s%%)"
            for applicant in self:
                if score := applicant.job_matching_score:
                    applicant.display_name = name_format % (applicant.display_name or applicant.name, score)

    @api.model
    def name_search(self, name="", domain=None, operator="ilike", limit=100):
        if not (self.env.context.get("show_matching_score_in_name") and self._get_matching_job_from_context()):
            return super().name_search(name=name, domain=domain, operator=operator, limit=limit)
        domain = Domain("display_name", operator, name) & Domain(domain or Domain.TRUE)
        records = self.search_fetch(
            domain,
            ["display_name"],
            order="job_matching_score desc, id",
            limit=limit,
        )
        return [(record.id, record.display_name) for record in records.sudo()]

    @api.model
    def message_new(self, msg_dict, custom_values=None):
        # Remove default author when going through the mail gateway. Indeed, we
        # do not want to explicitly set user_id to False; however we do not
        # want the gateway user to be responsible if no other responsible is
        # found.
        self = self.with_context(default_user_id=False)
        stage = False
        if custom_values and 'job_id' in custom_values:
            job = self.env['hr.job'].browse(custom_values['job_id'])
            stage = job._get_first_stage()

        partner_name, email_from_normalized = tools.parse_contact_from_email(msg_dict.get('from'))

        defaults = {
            'partner_name': partner_name,
        }
        job_platform = self.env['hr.job.platform'].search([('email', '=', email_from_normalized)], limit=1)

        if msg_dict.get('from') and not job_platform:
            defaults['email_from'] = msg_dict.get('from')
            defaults['partner_id'] = msg_dict.get('author_id', False)
        if msg_dict.get('email_from') and job_platform:
            subject_pattern = re.compile(job_platform.regex or '')
            regex_results = re.findall(subject_pattern, msg_dict.get('subject')) + re.findall(subject_pattern, msg_dict.get('body'))
            defaults['partner_name'] = regex_results[0] if regex_results else partner_name
            del msg_dict['email_from']
        if msg_dict.get('priority'):
            defaults['priority'] = msg_dict.get('priority')
        if stage and stage.id:
            defaults['stage_id'] = stage.id
        if custom_values:
            defaults.update(custom_values)
        res = super().message_new(msg_dict, custom_values=defaults)
        res._compute_partner_phone_email()
        return res

    def _message_post_after_hook(self, message):
        if self.email_from and not self.partner_id:
            # we consider that posting a message with a specified recipient (not a follower, a specific one)
            # on a document without customer means that it was created through the chatter using
            # suggested recipients. This heuristic allows to avoid ugly hacks in JS.
            email_normalized = tools.email_normalize(self.email_from)
            new_partner = message.partner_ids.filtered(
                lambda partner: partner.email == self.email_from or (email_normalized and partner.email_normalized == email_normalized)
            )
            if new_partner:
                if new_partner[0].create_date.date() == fields.Date.today():
                    new_partner[0].write({
                        'name': self.partner_name or self.email_from,
                    })
                # The emails are compared normalized: the email of the applicant may differ in case
                if new_partner[0].email_normalized:
                    email_domain = ('email_normalized', '=', new_partner[0].email_normalized)
                else:
                    email_domain = ('email_from', '=', new_partner[0].email)
                (self | self.search([
                    ('partner_id', '=', False), email_domain, ('stage_id.fold', '=', False)
                ])).filtered(lambda applicant: not applicant.partner_id).write({'partner_id': new_partner[0].id})
        return super()._message_post_after_hook(message)

    def create_employee_from_applicant(self):
        """ Create an employee from applicant """
        self.ensure_one()
        self._check_interviewer_access()
        self._find_or_create_partner()

        action = self.env['ir.actions.act_window']._for_xml_id('hr.open_view_employee_list')
        employee = self.env['hr.employee'].with_context(clean_context(self.env.context)).with_company(self.company_id).create(self._get_employee_create_vals())
        action['res_id'] = employee.id
        employee_attachments = self.env['ir.attachment'].search([('res_model', '=','hr.employee'), ('res_id', '=', employee.id)])
        unique_attachments = self.attachment_ids.filtered(
            lambda attachment: attachment.checksum not in employee_attachments.mapped('checksum')
        )
        unique_attachments.copy({'res_model': 'hr.employee', 'res_id': employee.id})
        employee.write({
            'job_id': self.job_id.id,
            'department_id': self.department_id.id,
            'work_phone': self.department_id.company_id.phone,
        })
        return action

    def _get_employee_create_vals(self):
        self.ensure_one()
        address_id = self.partner_id.address_get(['contact'])['contact']
        address_sudo = self.env['res.partner'].sudo().browse(address_id)
        return {
            'name': self.partner_name or self.partner_id.display_name,
            'work_contact_id': self.partner_id.id,
            'job_id': self.job_id.id,
            'private_street': address_sudo.street,
            'private_street2': address_sudo.street2,
            'private_city': address_sudo.city,
            'private_state_id': address_sudo.state_id.id,
            'private_zip': address_sudo.zip,
            'private_country_id': address_sudo.country_id.id,
            'private_phone': address_sudo.phone,
            'private_email': address_sudo.email,
            'lang': address_sudo.lang,
            'department_id': self.department_id.id,
            'address_id': self.company_id.partner_id.id,
            'work_phone': self.department_id.company_id.phone,
            'applicant_ids': self.ids,
            'phone': self.partner_phone,
            'employee_skill_ids': [
                Command.create({
                    'skill_id': applicant_skill.skill_id.id,
                    'skill_level_id': applicant_skill.skill_level_id.id,
                    'skill_type_id': applicant_skill.skill_type_id.id,
                })
                for applicant_skill in self.applicant_skill_ids
            ],
        }

    def _check_interviewer_access(self):
        if self.env.user.has_group('hr_recruitment.group_hr_recruitment_interviewer') and not self.env.user.has_group('hr_recruitment.group_hr_recruitment_user'):
            raise UserError(_('You are not allowed to perform this action.'))

    def archive_applicant(self):
        if len(self) == 1:
            return {
                'type': 'ir.actions.act_window',
                'name': _('Refuse Reason'),
                'res_model': 'applicant.refuse.single',
                'view_mode': 'form',
                'target': 'new',
                'context': {
                    'default_applicant_ids': self.ids,
                    'hide_mail_template_management_options': True,
                },
                'views': [[False, 'form']],
            }
        return {
            'type': 'ir.actions.act_window',
            'name': _('Refuse Reason'),
            'res_model': 'applicant.get.refuse.reason',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_applicant_ids': self.ids,
                'hide_mail_template_management_options': True,
            },
            'views': [[False, 'form']]
        }

    def reset_applicant(self):
        """ Reinsert the applicant into the recruitment pipe in the first stage"""
        default_stage = dict()
        for job_id in self.mapped('job_id'):
            default_stage[job_id.id] = self.env['hr.recruitment.stage'].search(
                [
                    '|',
                    ('job_ids', '=', False),
                    ('job_ids', '=', job_id.id),
                    ('fold', '=', False)
                ], order='sequence asc', limit=1).id
        for applicant in self:
            applicant.write(
                {'stage_id': applicant.job_id.id and default_stage[applicant.job_id.id],
                 'refuse_reason_id': False})

    def action_archive(self):
        return super(HrApplicant, self.with_context(just_unarchived=True)).action_archive()

    def action_unarchive(self):
        res = super(HrApplicant, self.with_context(just_unarchived=True)).action_unarchive()
        self.reset_applicant()
        return res

    def _creation_message(self):
        self.ensure_one()
        if self.is_pool_applicant:
            return self.env._("Talent created")
        return super()._creation_message()
