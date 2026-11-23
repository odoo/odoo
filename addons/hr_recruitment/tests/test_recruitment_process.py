# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json

from odoo.addons.hr.tests.common import TestHrCommon
from odoo.tests.common import new_test_user
from odoo.tools.misc import file_open


class TestRecruitmentProcess(TestHrCommon):

    def test_00_recruitment_process(self):
        """ Test recruitment process """

        dep_rd = self.env['hr.department'].create({
            'name': 'Research & Development',
        })
        job_developer = self.env['hr.job'].create({
            'name': 'Experienced Developer',
            'department_id': dep_rd.id,
            'no_of_recruitment': 5,
        })
        employee_niv = self.env['hr.employee'].create({
            'name': 'Sharlene Rhodes',
        })
        job_developer = job_developer.with_user(self.res_users_hr_officer.id)
        employee_niv = employee_niv.with_user(self.res_users_hr_officer.id)

        # Create a new HR Recruitment Officer
        res_users_hr_recruitment_officer = self.env['res.users'].create({
            'company_id': self.env.ref('base.main_company').id,
            'name': 'HR Recruitment Officer',
            'login': "hrro",
            'email': "hrofcr@yourcompany.com",
            'group_ids': [(6, 0, [self.env.ref('hr_recruitment.group_hr_recruitment_user').id])]
        })

        # An applicant is interested in the job position. So he sends a resume by email.
        # In Order to test process of Recruitment so giving HR officer's rights
        with file_open('hr_recruitment/tests/resume.eml', 'rb') as request_file:
            request_message = request_file.read()

        alias_domain = self.env['mail.alias.domain'].create({
            'name': 'mycompany.com',  # Based on the to email in hr_recruitment/tests/resume.eml
        })
        alias_model = self.env['ir.model'].search([('model', '=', 'hr.applicant')], limit=1)
        alias = self.env['mail.alias'].create({
            'alias_name': 'hr',  # Based on the to email in hr_recruitment/tests/resume.eml
            'alias_model_id': alias_model.id,
            'alias_domain_id': alias_domain.id,
            'alias_defaults': json.dumps({'job_id': job_developer.id}),
        })
        alias.alias_status = 'valid'

        self.env['mail.thread'].with_user(res_users_hr_recruitment_officer).message_process(None, request_message)

        # After getting the mail, I check the details of the new applicant.
        applicant = self.env['hr.applicant'].search([('email_from', 'ilike', 'Richard_Anderson@yahoo.com')], limit=1)
        self.assertTrue(applicant, "Applicant is not created after getting the mail")
        resume_ids = self.env['ir.attachment'].search([
            ('name', '=', 'resume.pdf'),
            ('res_model', '=', self.env['hr.applicant']._name),
            ('res_id', '=', applicant.id)])
        self.assertEqual(applicant.partner_name, 'Mr. Richard Anderson', 'Applicant name does not match.')
        self.assertEqual(applicant.stage_id, self.env.ref('hr_recruitment.stage_job0'),
            "Stage should be 'New' and is '%s'." % (applicant.stage_id.name))
        self.assertTrue(resume_ids, 'Resume is not attached.')
        # I assign the Job position to the applicant
        applicant.write({'job_id': job_developer.id})
        # I schedule meeting with applicant for interview.
        applicant_meeting = applicant.action_create_meeting()
        self.assertEqual(applicant_meeting['context']['default_name'], 'Mr. Richard Anderson',
            'Applicant name does not match.')

    def test_01_hr_application_notification(self):
        new_job_application_mt = self.env.ref(
            "hr_recruitment.mt_job_applicant_new"
        )
        new_application_mt = self.env.ref(
            "hr_recruitment.mt_applicant_new"
        )
        user = self.env["res.users"].with_context(no_reset_password=True).create(
            {
                "name": "user_1",
                "login": "user_1",
                "email": "user_1@example.com",
                "group_ids": [
                    (4, self.env.ref("hr.group_hr_manager").id),
                    (4, self.env.ref("hr_recruitment.group_hr_recruitment_manager").id),
                ],
            }
        )
        job = self.env["hr.job"].create({"name": "Test Job for Notification"})
        # Make test user follow Test HR Job
        self.env["mail.followers"].create(
            {
                "res_model": "hr.job",
                "res_id": job.id,
                "partner_id": user.partner_id.id,
                "subtype_ids": [(4, new_job_application_mt.id)],
            }
        )
        application = self.env["hr.applicant"].create(
            {"partner_name": "Test Job Application for Notification", "job_id": job.id}
        )
        new_application_message = application.message_ids.filtered(
            lambda m: m.subtype_id == new_application_mt
        )
        self.assertTrue(
            user.partner_id in new_application_message.notified_partner_ids
        )

    def test_job_platforms(self):
        self.env['hr.job.platform'].create({
            'name': 'YourJobPlatform',
            'email': 'yourjobplatform@platform.com',
            'regex': '^New application:.*from (.*)'
        })
        # Regex applied on Subject
        applicant = self.env['hr.applicant'].message_new({
            'message_id': 'message_id_for_rec',
            'email_from': '"Job Platform Application" <yourjobplatform@platform.com>',
            'from': '"Job Platform Application" <yourjobplatform@platform.com>',
            'subject': 'New application: ERP Implementation Consultant from John Doe',
            'body': 'I want to apply to your company',
        })

        # Regex applied on Body
        applicant2 = self.env['hr.applicant'].message_new({
            'message_id': 'message_id_for_rec',
            'email_from': '"Job Platform Application" <yourjobplatform@platform.com>',
            'from': '"Job Platform Application" <yourjobplatform@platform.com>',
            'subject': 'Very badly formatted subject :D',
            'body': 'New application: ERP Implementation Consultant from John Doe',
        })

        self.assertEqual(applicant.partner_name, 'John Doe')
        self.assertFalse(applicant.email_from)

        self.assertEqual(applicant2.partner_name, 'John Doe')
        self.assertFalse(applicant2.email_from)

    def test_application_forwarded_by_internal_contact(self):
        """ Applications forwarded by an internal contact are not linked to it. """
        user = new_test_user(self.env, login='forwarder', email='forwarder@company.com')
        employee, former_employee = self.env['hr.employee'].create([
            {'name': 'Employee', 'work_email': 'employee@company.com'},
            {'name': 'Former Employee', 'work_email': 'former.employee@company.com', 'active': False},
        ])
        self.env.company.email = 'info@company.com'
        shared_mailbox = self.env['res.partner'].create({
            'name': 'HR Mailbox',
            'email': 'hr@company.com',
            'parent_id': self.env.company.partner_id.id,
        })
        candidate = new_test_user(self.env, login='candidate', groups='base.group_portal', email='candidate@example.com')
        for idx, (author, subject, is_forwarded) in enumerate([
            (user.partner_id, 'Fwd: Application of John Doe', True),
            (user.partner_id, '', True),
            (employee.work_contact_id, 'Fwd: Application of John Doe', True),
            (former_employee.work_contact_id, 'Fwd: Application of John Doe', True),
            (self.env.company.partner_id, 'Fwd: Application of John Doe', True),
            (shared_mailbox, 'Fwd: Application of John Doe', True),
            (candidate.partner_id, 'Fwd: Application of John Doe', False),
        ]):
            with self.subTest(author=author.name, subject=subject):
                applicant = self.env['hr.applicant'].browse(self.env['mail.thread'].message_process('hr.applicant', f"""\
MIME-Version: 1.0
Message-ID: <forwarded-{idx}@example.com>
From: {author.email_formatted}
To: jobs@example.com
Subject: {subject}
Content-Type: text/plain; charset="UTF-8"

Please find attached the CV of John Doe"""))
                if is_forwarded:
                    self.assertFalse(applicant.partner_id)
                    self.assertFalse(applicant.email_from)
                else:
                    self.assertEqual(applicant.partner_id, author)

    def test_application_does_not_update_sender_contact(self):
        """ The sender of an application is linked to it but, as it can be spoofed, its contact is never updated. """
        contact = self.env['res.partner'].create({
            'name': 'Contact',
            'email': 'contact@example.com',
            'phone': '+32 470 00 00 00',
        })
        for idx, (sender, subject, applicant_name) in enumerate([
            ('"Spoofed" <contact@example.com>', 'Application', 'Spoofed'),
            ('contact@example.com', 'Application', 'Contact'),
            ('contact@example.com', '', 'Contact'),
        ]):
            with self.subTest(sender=sender, subject=subject):
                applicant = self.env['hr.applicant'].browse(self.env['mail.thread'].message_process('hr.applicant', f"""\
MIME-Version: 1.0
Message-ID: <application-{idx}@example.com>
From: {sender}
To: jobs@example.com
Subject: {subject}
Content-Type: text/plain; charset="UTF-8"

Please find attached my CV"""))
                self.assertRecordValues(applicant, [{
                    'partner_id': contact.id,
                    'partner_name': applicant_name,
                    'email_from': 'contact@example.com',
                    'partner_phone': '+32 470 00 00 00',
                }])
                self.assertRecordValues(contact, [{
                    'name': 'Contact',
                    'email': 'contact@example.com',
                    'phone': '+32 470 00 00 00',
                }])

    def test_applicant_does_not_update_its_contact(self):
        """ The contact of an applicant may not be the candidate's (employee, agency, spoofed sender):
        it is never updated, even by a recruiter, changing the email links the contact of that email instead. """
        recruiter = new_test_user(self.env, login='recruiter', groups='hr_recruitment.group_hr_recruitment_user')
        employee = self.env['hr.employee'].create({'name': 'Employee', 'work_email': 'employee@company.com'})
        agency = self.env['res.partner'].create({
            'name': 'Agency',
            'email': 'agency@example.com',
            'phone': '+32 470 11 11 11',
        })
        contacts = employee.work_contact_id | agency
        for contact in contacts:
            with self.subTest(contact=contact.name):
                applicant = self.env['hr.applicant'].create({
                    'partner_name': contact.name,
                    'partner_id': contact.id,
                }).with_user(recruiter)

                applicant.write({'partner_name': 'John Doe', 'partner_phone': '+32 470 00 00 00'})
                self.assertEqual(applicant.partner_id, contact)

                applicant.email_from = 'john.doe@example.com'
                self.assertNotEqual(applicant.partner_id, contact)
                self.assertRecordValues(applicant.partner_id, [{
                    'name': 'John Doe',
                    'email': 'john.doe@example.com',
                    'phone': '+32 470 00 00 00',
                }])

        self.assertRecordValues(contacts, [
            {'name': 'Employee', 'email': 'employee@company.com', 'phone': False},
            {'name': 'Agency', 'email': 'agency@example.com', 'phone': '+32 470 11 11 11'},
        ])

    def test_hired_applicant_contact(self):
        """ The contact of a hired applicant becomes the employee's: as the applicant does not update it, it gets
        the applicant's name then. A contact that can't be the candidate's (internal or company contact) is left
        untouched: the employee gets a new one. """
        applicant = self.env['hr.applicant'].create({'partner_name': 'Application', 'email_from': 'john.doe@example.com'})
        contact = applicant.partner_id
        applicant.write({'partner_name': 'John Doe', 'partner_phone': '+32 470 00 00 00'})
        applicant.create_employee_from_applicant()
        self.assertRecordValues(applicant.employee_id, [{
            'name': 'John Doe',
            'work_contact_id': contact.id,
            'private_phone': '+32 470 00 00 00',
        }])
        self.assertEqual(contact.name, 'John Doe')

        forwarder = self.env['hr.employee'].create({
            'name': 'Forwarder',
            'work_email': 'forwarder@company.com',
            'work_phone': '+32 2 000 00 00',
        })
        agency = self.env['res.partner'].create({
            'name': 'Agency',
            'email': 'agency@example.com',
            'phone': '+32 2 111 11 11',
            'is_company': True,
        })
        agency_recruiter = self.env['res.partner'].create({
            'name': 'Agency Recruiter',
            'email': 'recruiter@agency.example.com',
            'phone': '+32 2 222 22 22',
            'parent_id': agency.id,
        })
        contacts = forwarder.work_contact_id | agency | agency_recruiter
        for other_contact in contacts:
            with self.subTest(contact=other_contact.name):
                applicant = self.env['hr.applicant'].create({'partner_name': 'John Doe', 'partner_id': other_contact.id})
                applicant.partner_phone = '+32 470 00 00 00'
                applicant.create_employee_from_applicant()
                employee = applicant.employee_id
                self.assertRecordValues(employee, [{
                    'name': 'John Doe',
                    'private_email': False,
                    'private_phone': '+32 470 00 00 00',
                }])
                self.assertNotIn(employee.work_contact_id, contacts)
                self.assertEqual(employee.work_contact_id.name, 'John Doe')

        self.assertRecordValues(contacts, [
            {'name': 'Forwarder', 'email': 'forwarder@company.com', 'phone': '+32 2 000 00 00'},
            {'name': 'Agency', 'email': 'agency@example.com', 'phone': '+32 2 111 11 11'},
            {'name': 'Agency Recruiter', 'email': 'recruiter@agency.example.com', 'phone': '+32 2 222 22 22'},
        ])

    def test_email_application_multi_company(self):
        """ Make sure that receiving emails for jobs in companies different from self.env.company work. """
        other_company = self.env['res.company'].create({'name': 'Other Company'})
        job_developer = self.env['hr.job'].create({
            'name': 'Experienced Developer (Other Company)',
            'company_id': other_company.id,
        })

        with file_open('hr_recruitment/tests/resume.eml', 'rb') as request_file:
            request_message = request_file.read()
        self.env['mail.thread'].message_process('hr.applicant', request_message, custom_values={"job_id": job_developer.id})

        # Make sure the applicant are created in the right company
        applicant = self.env['hr.applicant'].search([('email_from', 'ilike', 'Richard_Anderson@yahoo.com')], limit=1)
        self.assertEqual(applicant.company_id, other_company, 'Applicant should be created in the right company')

    def test_email_application_department_with_no_company(self):
        """
        Test that applicants created from incoming emails are assigned the job's company when the job's department
        has no company set.
        """
        mystery_company = self.env["res.company"].create({"name": "Mystery Company"})
        _mail_alias_domain = self.env["mail.alias.domain"].create(
            {
                "company_ids": [(4, mystery_company.id)],
                "name": "test.example.com",
            }
        )
        alias = self.env["mail.alias"].create(
            {
                "alias_domain_id": mystery_company.alias_domain_id.id,
                "alias_name": "mystery_job",
                "alias_model_id": self.env["ir.model"]._get_id("hr.job"),
            }
        )

        mystery_department = self.env["hr.department"].create({"name": "Mystery Department", "company_id": False})
        mystery_job = self.env["hr.job"].create(
            {
                "name": "Mystery Job",
                "company_id": mystery_company.id,
                "department_id": mystery_department.id,
                "alias_id": alias.id,
            }
        )

        email = f"""MIME-Version: 1.0
Message-ID: <verymysteriousapplication>
From: Applicant <test@example.com>
To: {mystery_job.alias_id.display_name}
Subject: Job Application
Content-Type: text/plain; charset="UTF-8"

I want to work for you!"""

        applicant_from_email = self.env["mail.thread"].message_process("hr.applicant", email)
        applicant = self.env["hr.applicant"].browse(applicant_from_email)
        self.assertEqual(
            applicant.department_id, mystery_department, "Applicant should be assigned to the right department"
        )
        self.assertEqual(applicant.company_id, mystery_company, "Applicant should be created in the right company")

    def test_email_application_after_job_company_change(self):
        """
        Test that applicants created from incoming emails are assigned the job's new company
        after the company of the job has been changed, even if the job had a department of
        the previous company.
        """
        company_a = self.env["res.company"].create({"name": "Company A"})
        company_b = self.env["res.company"].create({"name": "Company B"})
        self.env["mail.alias.domain"].create({
            "company_ids": [(4, company_a.id), (4, company_b.id)],
            "name": "test.example.com",
        })
        department_a = self.env["hr.department"].create({"name": "Department A", "company_id": company_a.id})
        job = self.env["hr.job"].create({
            "name": "Moving Job",
            "company_id": company_a.id,
            "department_id": department_a.id,
            "alias_name": "moving_job",
        })

        job.company_id = company_b
        self.assertFalse(job.department_id, "The department of the previous company should be removed from the job")

        email = f"""MIME-Version: 1.0
Message-ID: <applicationaftercompanychange>
From: Applicant <test@example.com>
To: {job.alias_id.alias_full_name}
Subject: Job Application
Content-Type: text/plain; charset="UTF-8"

I want to work for you!"""

        applicant_from_email = self.env["mail.thread"].message_process("hr.applicant", email)
        applicant = self.env["hr.applicant"].browse(applicant_from_email)
        self.assertEqual(applicant.job_id, job, "Applicant should be linked to the job")
        self.assertEqual(applicant.company_id, company_b, "Applicant should be created in the job's new company")
