# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import new_test_user

from odoo.addons.mail.tests.common import MailCase
from odoo.tests import tagged


@tagged('recruitment_interviewer')

@tagged('at_install', '-post_install')  # LEGACY at_install, fails post install
class TestRecruitmentInterviewer(MailCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.simple_user = new_test_user(cls.env, 'smp',
            groups='base.group_user', name='Simple User', email='smp@example.com')
        cls.interviewer_user = new_test_user(cls.env, 'itw',
            groups='base.group_user,hr_recruitment.group_hr_recruitment_interviewer',
            name='Recruitment Interviewer', email='itw@example.com')
        cls.manager_user = new_test_user(cls.env, 'mng',
            groups='base.group_user,hr_recruitment.group_hr_recruitment_manager',
            name='Recruitment Manager', email='mng@example.com')

        cls.simple_employee = cls.simple_user.employee_id
        cls.interviewer_employee = cls.interviewer_user.employee_id
        cls.manager_employee = cls.manager_user.employee_id

        cls.job = cls.env['hr.job'].create({
            'name': 'super nice job',
            'recruiter_id': cls.manager_employee.id,
        })


    def test_interviewer_access_rights(self):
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


    def test_officer_create_and_favorite_job(self):
        # a recruitment officer is not always allowed to read the employees
        officer = new_test_user(self.env, 'rec_officer',
            groups='base.group_user,hr_recruitment.group_hr_recruitment_user',
            name='Recruitment Officer', email='rec_officer@example.com')
        officer_employee = officer.employee_id or self.env['hr.employee'].create({'name': 'Recruitment Officer', 'user_id': officer.id})
        job = self.env['hr.job'].with_user(officer).create({'name': 'Officer job'})
        self.assertEqual(job.sudo().favorite_recruiter_ids, officer_employee)
        self.assertTrue(job.is_favorite)
        job.is_favorite = False
        self.assertFalse(job.sudo().favorite_recruiter_ids)
        job.is_favorite = True
        self.assertEqual(job.sudo().favorite_recruiter_ids, officer_employee)

    def test_interviewer_talent_pool_actions_hidden(self):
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
