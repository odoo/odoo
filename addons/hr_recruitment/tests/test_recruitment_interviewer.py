# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError

from odoo.addons.mail.tests.common import MailCase
from odoo.tests import tagged


@tagged('recruitment_interviewer')
class TestRecruitmentInterviewer(MailCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        user_group = cls.env.ref("base.group_user")
        interviewer_group = cls.env.ref(
            "hr_recruitment.group_hr_recruitment_interviewer"
        )
        manager_group = cls.env.ref("hr_recruitment.group_hr_recruitment_manager")
        officer_group = cls.env.ref("hr_recruitment.group_hr_recruitment_user")
        cls.simple_user, cls.interviewer_user, cls.manager_user, cls.officer_user = (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                [
                    {
                        "name": "Simple User",
                        "login": "smp",
                        "email": "smp@example.com",
                        "group_ids": [Command.set(user_group.ids)],
                        "create_employee": True,
                    },
                    {
                        "name": "Recruitment Interviewer",
                        "login": "itw",
                        "email": "itw@example.com",
                        "group_ids": [
                            Command.set((user_group + interviewer_group).ids)
                        ],
                        "create_employee": True,
                    },
                    {
                        "name": "Recruitment Manager",
                        "login": "mng",
                        "email": "mng@example.com",
                        "group_ids": [Command.set((user_group + manager_group).ids)],
                        "create_employee": True,
                    },
                    {
                        "name": "Recruitment Officer",
                        "login": "rec_officer",
                        "email": "rec_officer@example.com",
                        "group_ids": [Command.set((user_group + officer_group).ids)],
                        "create_employee": True,
                    },
                ]
            )
        )

        cls.simple_employee = cls.simple_user.employee_id
        cls.interviewer_employee = cls.interviewer_user.employee_id
        cls.manager_employee = cls.manager_user.employee_id
        cls.officer_employee = cls.officer_user.employee_id

        cls.job = cls.env['hr.job'].create({
            'name': 'super nice job',
            'recruiter_id': cls.manager_employee.id,
        })

    def test_interviewer_group(self):
        """
            Test that adding a user as interviewer to a job / applicant adds
            that user in the Interviewer group. Also checks that removing the
            user will remove them when they are no longer required (e.g. no
            longer interviewer of any job/applicant).
        """
        interviewer_group = self.env.ref('hr_recruitment.group_hr_recruitment_interviewer')

        self.assertFalse(interviewer_group.id in self.simple_user.all_group_ids.ids, "Simple User should not be interviewer")

        self.job.interviewer_ids = self.simple_user.ids
        self.assertTrue(interviewer_group.id in self.simple_user.all_group_ids.ids, "Simple User should be added as interviewer")

        self.job.write({'interviewer_ids': [(5, 0, 0)]})
        self.assertFalse(interviewer_group.id in self.simple_user.all_group_ids.ids, "Simple User should be removed from interviewer")

        applicant = self.env['hr.applicant'].create({
            'partner_name': 'toto',
            'job_id': self.job.id,
            'interviewer_ids': self.simple_user.ids,
        })
        self.assertTrue(interviewer_group.id in self.simple_user.all_group_ids.ids, "Simple User should be added as interviewer")

        applicant.interviewer_ids = False
        self.assertFalse(interviewer_group.id in self.simple_user.all_group_ids.ids, "Simple User should be removed from interviewer")

        self.job.interviewer_ids = self.simple_user.ids
        applicant.interviewer_ids = self.simple_user.ids
        self.assertTrue(interviewer_group.id in self.simple_user.all_group_ids.ids, "Simple User should be added as interviewer")

        applicant.interviewer_ids = False
        self.assertTrue(interviewer_group.id in self.simple_user.all_group_ids.ids, "Simple User should stay interviewer")

        self.job.write({'interviewer_ids': [(5, 0, 0)]})
        applicant.interviewer_ids = self.simple_user.ids
        self.assertTrue(interviewer_group.id in self.simple_user.all_group_ids.ids, "Simple User should stay interviewer")

        applicant.interviewer_ids = False
        self.assertFalse(interviewer_group.id in self.simple_user.all_group_ids.ids, "Simple User should be removed from interviewer")

    def test_interviewer_access_rights(self):
        """Interviewers only read applicants they interview, can edit them but cannot create employees."""
        applicant = self.env['hr.applicant'].create({
            'partner_name': 'toto',
            'job_id': self.job.id,
        })

        with self.assertRaises(AccessError):
            applicant.with_user(self.interviewer_user).read()

        applicant = self.env['hr.applicant'].create({
            'partner_name': 'toto',
            'job_id': self.job.id,
            'interviewer_ids': self.interviewer_user.ids,
        })
        applicant.with_user(self.interviewer_user).read()

        self.job.interviewer_ids = self.interviewer_user.ids
        applicant = self.env['hr.applicant'].create({
            'partner_name': 'toto',
            'job_id': self.job.id,
        })
        applicant.with_user(self.interviewer_user).read()

        # An interviewer can change the interviewers
        applicant.with_user(self.interviewer_user).interviewer_ids = self.simple_user.ids
        self.assertEqual(self.simple_user, applicant.interviewer_ids)

        with self.assertRaises(UserError):
            applicant.with_user(self.interviewer_user).create_employee_from_applicant()

        # An interviewer can edit an applicant linked to a talent, even without access to the talent
        talent = self.env['talent.pool.add.applicants'].create({
            'applicant_ids': applicant.ids,
            'talent_pool_ids': self.env['hr.talent.pool'].create({'name': 'Pool'}).ids,
        })._add_applicants_to_pool()
        applicant.with_user(self.interviewer_user).write({'priority': '1', 'linkedin_profile': 'linkedin.com/in/toto'})
        self.assertEqual(talent.linkedin_profile, 'linkedin.com/in/toto')

    def test_update_interviewer_for_multiple_applicants(self):
        """
            Test that assigning interviewer to multiple applicants.
        """
        applicant = self.env['hr.applicant'].create({
            'partner_name': 'Applicant',
            'job_id': self.job.id,
            'interviewer_ids': [(6, 0, [self.interviewer_user.id])]
        })
        applicants = applicant + applicant.copy({'interviewer_ids': [(6, 0, [self.simple_user.id])]})

        # update interviewer to multiple applicants.
        applicants.write({'interviewer_ids': [(4, self.manager_user.id)]})

        # Ensure all interviewers are assigned
        self.assertCountEqual(
            applicants.interviewer_ids.ids, [self.interviewer_user.id, self.simple_user.id, self.manager_user.id]
        )

        # Checked that notification message is created
        message = self.env['mail.message'].search([('res_id', '=', applicant.id)], limit=1)
        self.assertEqual(message.subject, f"You have been assigned as an interviewer for {applicant.display_name}")

    def test_update_recruiter_for_ongoing_application(self):
        """Changing the job recruiter updates ongoing applications but not hired ones."""
        Application = self.env['hr.applicant']

        ongoing_application = Application.create({
            'job_id': self.job.id,
            'recruiter_id': self.manager_employee.id,
            'application_status': 'ongoing',
        })
        hired_application = Application.create({
            'job_id': self.job.id,
            'recruiter_id': self.manager_employee.id,
            'date_closed': fields.Datetime.now(),
            'application_status': 'hired',
        })
        self.job.write({"recruiter_id": self.officer_employee.id})
        self.assertEqual(ongoing_application.recruiter_id, self.officer_employee)
        self.assertEqual(hired_application.recruiter_id, self.manager_employee)

    def test_officer_create_and_favorite_job(self):
        """A job created by an officer is a favorite of their employee, and toggling is_favorite updates it."""
        # a recruitment officer is not always allowed to read the employees
        job = (
            self.env["hr.job"]
            .with_user(self.officer_user)
            .create({"name": "Officer job"})
        )
        self.assertEqual(job.sudo().favorite_recruiter_ids, self.officer_employee)
        self.assertTrue(job.is_favorite)
        job.is_favorite = False
        self.assertFalse(job.sudo().favorite_recruiter_ids)
        job.is_favorite = True
        self.assertEqual(job.sudo().favorite_recruiter_ids, self.officer_employee)

    def test_interviewer_talent_pool_actions_hidden(self):
        """Add-to-pool and add-to-job actions are hidden from interviewers and shown to managers."""
        # only the recruitment officers can use the wizards adding applicants to a pool or a job
        action_job_add_applicants = self.env.ref('hr_recruitment.action_job_add_applicants')
        for user, visible in ((self.interviewer_user, False), (self.manager_user, True)):
            views = self.env['hr.applicant'].with_user(user).get_views(
                [(False, 'list'), (False, 'kanban'), (False, 'form')], {'toolbar': True})
            for view_type in ('list', 'kanban', 'form'):
                arch = views['views'][view_type]['arch']
                self.assertEqual('name="action_talent_pool_add_applicants"' in arch, visible)
                if view_type != 'kanban':
                    self.assertEqual('name="action_job_add_applicants"' in arch, visible)
            toolbar_actions = views['views']['form']['toolbar'].get('action', [])
            self.assertEqual(action_job_add_applicants.id in [action['id'] for action in toolbar_actions], visible)
