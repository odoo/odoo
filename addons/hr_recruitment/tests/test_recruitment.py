# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, fields
from odoo.fields import Domain
from odoo.addons.mail.tests.common import MailCase
from odoo.tests import tagged, TransactionCase, Form


@tagged('recruitment')
class TestRecruitment(MailCase, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.company = cls.add_class_company('base.test_company_template', {
            'name': 'Company Test',
            'country_id': cls.env.ref('base.us').id,
        })
        cls.env.user.company_id = cls.company
        cls.env.user.company_ids = [Command.set(cls.company.ids)]

        cls.Attachment = cls.env['ir.attachment']
        # the applicants with a job position are applications, the others are talents
        cls.similar_job = cls.env['hr.job'].create({'name': 'Similar Applicants Job'})

    def test_infer_applicant_lang_from_context(self):
        """The partner created from an applicant email takes the context language over the default one."""
        # Prerequisites
        self.env['res.lang']._activate_lang('pl_PL')
        self.env['res.lang']._activate_lang('en_US')
        self.env['ir.default'].set('res.partner', 'lang', 'en_US')

        # Creating an applicant will create a partner (email_from inverse)
        applicant = self.env['hr.applicant'].sudo().with_context(lang='pl_PL', auto_create_partner=True).create({
            'partner_name': 'Test Applicant',
            'email_from': "test_aplicant@example.com"
        })
        self.assertEqual(applicant.partner_id.lang, 'pl_PL', 'Context langague not used for partner creation')

    def test_duplicate_email(self):
        """Duplicate applications are matched on email case-insensitively, not on similar emails."""
        # Tests that duplicate email matching is case insesitive
        dup1, dup2, no_dup = self.env['hr.applicant'].create([
            {
                'partner_name': 'Application 1',
                'job_id': self.similar_job.id,
                'email_from': 'laurie.poiret@aol.ru',
            },
            {
                'partner_name': 'Application 2',
                'job_id': self.similar_job.id,
                'email_from': 'laurie.POIRET@aol.ru',
            },
            {
                'partner_name': 'Application 3',
                'job_id': self.similar_job.id,
                'email_from': 'laure.poiret@aol.ru',
            },
        ])
        self.assertEqual(dup1.application_count, 2)
        self.assertEqual(dup2.application_count, 2)
        self.assertEqual(no_dup.application_count, 1)

    def test_similar_applicants_count(self):
        """Test that we find same applicant based on simmilar mail or phone."""
        A, B, C, D, E, F, _ = self.env['hr.applicant'].create([
            {
                'active': False,  # Refused/archived application should still count
                'partner_name': 'Application A',
                'job_id': self.similar_job.id,
                'email_from': 'abc@odoo.com',
                'partner_phone': '123456',
            },
            {
                'partner_name': 'Application B',
                'job_id': self.similar_job.id,
                'partner_phone': '456789',
            },
            {
                'partner_name': 'Application C',
                'job_id': self.similar_job.id,
                'email_from': 'def@odoo.com',
                'partner_phone': '123456',
            },
            {
                'partner_name': 'Application D',
                'job_id': self.similar_job.id,
                'email_from': 'abc@odoo.com',
                'partner_phone': '456789',
            },
            {
                'partner_name': 'Application E',
                'job_id': self.similar_job.id,
                'partner_phone': '',
            },
            {
                'partner_name': 'Application F',
                'job_id': self.similar_job.id,
                'email_from': 'ghi@odoo.com',
                'partner_phone': '789123',
            },
            {
                'partner_name': 'Application G',
                'job_id': self.similar_job.id,
            },
        ])
        self.assertEqual(A.application_count, 3)  # A, C, D
        self.assertEqual(B.application_count, 2)  # B, D
        self.assertEqual(C.application_count, 2)  # C, A
        self.assertEqual(D.application_count, 3)  # D, A, B
        self.assertEqual(E.application_count, 0)  # Should not match with E and G as there is no data to use for matching.
        self.assertEqual(F.application_count, 1)  # F

    def test_parallel_applications(self):
        """Only the ongoing applications to a job position flag each other as parallel applications: not the talents,
        nor the hired, refused or archived applications."""
        job_1, job_2 = self.env['hr.job'].create([{'name': 'Parallel Job 1'}, {'name': 'Parallel Job 2'}])
        parallel_1, parallel_2, ongoing, archived, talent, with_talent, hired, after_hired = self.env['hr.applicant'].create([
            {'partner_name': 'Parallel 1', 'email_from': 'parallel@odoo.com', 'job_id': job_1.id},
            {'partner_name': 'Parallel 2', 'email_from': 'PARALLEL@odoo.com', 'job_id': job_2.id},
            {'partner_name': 'Ongoing', 'partner_phone': '+32 470 00 00 01', 'job_id': job_1.id},
            {'partner_name': 'Archived', 'partner_phone': '+32 470 00 00 01', 'job_id': job_2.id, 'active': False},
            {'partner_name': 'Talent', 'email_from': 'talent@odoo.com'},
            {'partner_name': 'With Talent', 'email_from': 'talent@odoo.com', 'job_id': job_1.id},
            {'partner_name': 'Hired', 'linkedin_profile': 'linkedin.com/in/hired', 'job_id': job_1.id,
             'date_closed': fields.Datetime.now()},
            {'partner_name': 'After Hired', 'linkedin_profile': 'linkedin.com/in/hired', 'job_id': job_2.id},
        ])
        self.assertTrue(parallel_1.has_parallel_applications)
        self.assertTrue(parallel_2.has_parallel_applications)
        for applicant in ongoing | archived | talent | with_talent | hired | after_hired:
            self.assertFalse(applicant.has_parallel_applications, applicant.partner_name)

        # Refusing the parallel application removes the flag of the other one
        parallel_2.action_archive()
        parallel_1.invalidate_recordset(['has_parallel_applications'])
        self.assertFalse(parallel_1.has_parallel_applications)

    def test_similar_applicants_matching_rules(self):
        """Only meaningful data matches applicants: the LinkedIn profile name (whatever the URL around it), a phone number
        longer than a country code, and the contact."""
        partner = self.env['res.partner'].create({'name': 'Same Contact'})
        linkedin_1, linkedin_2, linkedin_3, no_profile, no_slug, short_phone_1, short_phone_2, contact_1, contact_2 = \
            self.env['hr.applicant'].create([
                {'partner_name': 'L1', 'job_id': self.similar_job.id, 'linkedin_profile': 'https://www.linkedin.com/in/John-Doe/?trk=feed'},
                {'partner_name': 'L2', 'job_id': self.similar_job.id, 'linkedin_profile': 'linkedin.com/in/john-doe#experience'},
                {'partner_name': 'L3', 'job_id': self.similar_job.id, 'linkedin_profile': 'https://au.linkedin.com/in/john-doe?trk=keyword-landing-page'},
                {'partner_name': 'L4', 'job_id': self.similar_job.id, 'linkedin_profile': 'https://www.linkedin.com/in/'},
                {'partner_name': 'L5', 'job_id': self.similar_job.id, 'linkedin_profile': 'linkedin.com'},
                {'partner_name': 'P1', 'job_id': self.similar_job.id, 'partner_phone': '+32'},
                {'partner_name': 'P2', 'job_id': self.similar_job.id, 'partner_phone': '+32'},
                {'partner_name': 'C1', 'job_id': self.similar_job.id, 'partner_id': partner.id, 'email_from': 'c1@example.com'},
                {'partner_name': 'C2', 'job_id': self.similar_job.id, 'partner_id': partner.id, 'email_from': 'c2@example.com'},
            ])
        self.assertEqual((linkedin_1 | linkedin_2 | linkedin_3).mapped('linkedin_profile_name'), ['john-doe'] * 3)
        self.assertEqual(linkedin_1.application_count, 3)
        self.assertFalse(no_profile.linkedin_profile_name)
        self.assertFalse(no_slug.linkedin_profile_name)
        self.assertEqual(no_profile.application_count, 0)
        self.assertEqual(short_phone_1.application_count, 0)
        self.assertEqual(short_phone_2.application_count, 0)
        self.assertEqual(contact_1.application_count, 2)
        self.assertEqual(contact_2.application_count, 2)

    def test_similar_applicants_talent_by_job(self):
        """The job position tells the applications from the talents, even without talent pool: a talent is not counted
        as an application, and an application is linked to the matching talent, never to itself."""
        talent, application = self.env['hr.applicant'].create([
            {'partner_name': 'Talent Without Pool', 'email_from': 'job.talent@example.com'},
            {'partner_name': 'Application', 'email_from': 'job.talent@example.com', 'job_id': self.similar_job.id},
        ])
        self.assertEqual(application.application_count, 1)
        application.link_applicant_to_talent()
        self.assertEqual(application.pool_applicant_id, talent)
        talent.link_applicant_to_talent()
        self.assertFalse(talent.pool_applicant_id)

    def test_talent_pool_count(self):
        """Talent pool count is shared through the pool talent and through matching email, phone or LinkedIn."""
        tp_A, tp_B = self.env["hr.talent.pool"].create([{"name": "Cool Pool"}, {"name": "Other Pool"}])
        t_A, t_B = self.env["hr.applicant"].create(
            [
                {
                    "partner_name": "Talent A",
                    "email_from": "abc@example.com",
                    "partner_phone": "123456",
                    "linkedin_profile": "linkedin/in/talent",
                    "talent_pool_ids": [tp_A.id, tp_B.id],
                },
                {
                    "partner_name": "Talent B",
                    "email_from": "talent_b@example.com",
                    "partner_phone": "999999",
                    "talent_pool_ids": [tp_B.id],
                },
            ]
        )
        # The only way to create a talent is through the wizards. Talents that are
        # created through the wizard also assign their own ID as pool_applicant_id
        t_A.pool_applicant_id = t_A.id
        t_B.pool_applicant_id = t_B.id

        A, B, C, D, E, F, G = self.env["hr.applicant"].create(
            [
                {"partner_name": "A", "pool_applicant_id": t_A.id},
                {
                    "partner_name": "B",
                    "email_from": "def@example.com",
                    "partner_phone": "456789",
                    "linkedin_profile": "linkedin/in/b-applicant",
                    "pool_applicant_id": t_A.id,
                },
                {
                    "partner_name": "C",
                    "email_from": "def@example.com",
                },
                {
                    "partner_name": "D",
                    "partner_phone": "456789",
                },
                {
                    "partner_name": "E",
                    "linkedin_profile": "linkedin/in/b-applicant",
                },
                {
                    "partner_name": "F",
                    "email_from": "not_linked@example.com",
                    "partner_phone": "000000",
                    "linkedin_profile": "linkedin/in/not_linked",
                },
                {"partner_name": "G", "pool_applicant_id": t_B.id},
            ]
        )
        self.assertEqual(t_A.talent_pool_count, 2)
        self.assertEqual(t_B.talent_pool_count, 1)
        self.assertEqual(A.talent_pool_count, 2)
        self.assertEqual(B.talent_pool_count, 2)
        self.assertEqual(C.talent_pool_count, 2)
        self.assertEqual(D.talent_pool_count, 2)
        self.assertEqual(E.talent_pool_count, 2)
        self.assertEqual(F.talent_pool_count, 0)
        self.assertEqual(G.talent_pool_count, 1)

    def test_compute_and_search_is_applicant_in_pool(self):
        """
        Test that the _compute_is_applicant_in_pool and _search_is_applicant_in_pool
        methods return correct information.
        An application is considered to be in a pool if it is either directly linked
        to a pool (through pool_applicant_id or talents_pool_ids) or shares a phone number,
        email or linkedin with another directly linked application.
        """
        talent_pool = self.env["hr.talent.pool"].create({"name": "Cool Pool"})
        job = self.env["hr.job"].create(
            {
                "name": "Cool Job",
            }
        )
        A, B, C, D, E, F, G, H = self.env["hr.applicant"].create(
            [
                {
                    "partner_name": "Talent A",
                    "email_from": "mainTalentEmail@example.com",
                    "talent_pool_ids": talent_pool.ids,
                },
                {
                    "partner_name": "Applicant 1 B",
                    "email_from": "otherTalentEmail@example.com",
                    "partner_phone": "123456",
                    "linkedin_profile": "linkedin.com/in/applicant",
                    "job_id": job.id,
                },
                {
                    "partner_name": "Applicant 1 C",
                    "email_from": "otherTalentEmail@example.com",
                    "job_id": job.id,
                },
                {
                    "partner_name": "Applicant 1 D",
                    "partner_phone": "123456",
                    "job_id": job.id,
                },
                {
                    "partner_name": "Applicant 1 E",
                    "linkedin_profile": "linkedin.com/in/applicant",
                    "job_id": job.id,
                },
                {
                    "partner_name": "A different applicant F",
                    "email_from": "differentEmail@example.com",
                    "partner_phone": "987654",
                    "linkedin_profile": "linkedin.com/in/NotAnApplicant",
                    "job_id": job.id,
                },
                {
                    "partner_name": "Talent With No information G",
                    "talent_pool_ids": talent_pool.ids,
                },
                {
                    "partner_name": "Applicant With No information H",
                },
            ]
        )
        B.pool_applicant_id = A.id
        H.pool_applicant_id = G.id

        # Testing the compute

        # A is directly linked to Cool Pool through talent_pool_ids
        self.assertTrue(A.is_applicant_in_pool)
        # B is directly linked to Cool Pool through pool_applicant_id
        self.assertTrue(B.is_applicant_in_pool)
        # C is indirectly linked through email to B who is directly linked
        self.assertTrue(C.is_applicant_in_pool)
        # D is indirectly linked through phone to B who is directly linked
        self.assertTrue(D.is_applicant_in_pool)
        # E is indirectly linked through linkedin to B who is directly linked
        self.assertTrue(E.is_applicant_in_pool)
        # F is not linked to a Pool
        self.assertFalse(F.is_applicant_in_pool)
        # G is directly linked to Cool Pool through talent_pool_ids
        self.assertTrue(G.is_applicant_in_pool)
        # H is directly linked to Cool Pool through pool_applicant_id
        self.assertTrue(H.is_applicant_in_pool)

        # Testing the search
        # Note: For some reason testing the search does not work if the compute
        #       is not tested first which is why these two tests are in one test.
        applicant = self.env["hr.applicant"]
        in_pool_domain = applicant._search_is_applicant_in_pool("in", [True])
        in_pool_applicants = applicant.search(Domain.AND([in_pool_domain, [("company_id", "=", self.env.company.id)]]))
        out_of_pool_applicants = applicant.search(Domain.AND([~Domain(in_pool_domain), [("company_id", "=", self.env.company.id)]]))
        self.assertCountEqual(in_pool_applicants, A | B | C | D | E | G | H)
        self.assertCountEqual(out_of_pool_applicants, F)

    def test_application_no_partner_duplicate(self):
        """ Test that when applying, the existing partner
            doesn't get duplicated.
        """
        applicant_data = {
            'partner_name': 'Test',
            'email_from': 'test@thisisatest.com',
        }
        # First application, a partner should be created
        self.env['hr.applicant'].with_context(auto_create_partner=True).create(applicant_data)
        partner_count = self.env['res.partner'].search_count([('email', '=', 'test@thisisatest.com')])
        self.assertEqual(partner_count, 1)
        # Second application, no partner should be created
        self.env['hr.applicant'].create(applicant_data)
        partner_count = self.env['res.partner'].search_count([('email', '=', 'test@thisisatest.com')])
        self.assertEqual(partner_count, 1)

    def test_target_on_application_hiring(self):
        """
        Test that the target is updated when hiring an applicant
        """
        job = self.env['hr.job'].create({
            'name': 'Test Job',
            'no_of_recruitment': 1,
        })
        applicant = self.env['hr.applicant'].create({
            'partner_name': 'Test Applicant',
            'job_id': job.id,
        })
        stage_new = self.env['hr.recruitment.stage'].create({
            'name': 'New',
            'sequence': 0,
            'hired_stage': False,
        })
        stage_hired = self.env['hr.recruitment.stage'].create({
            'name': 'Hired',
            'sequence': 1,
            'hired_stage': True,
        })
        self.assertEqual(job.no_of_recruitment, 1)
        applicant.stage_id = stage_hired
        self.assertEqual(job.no_of_recruitment, 0)

        applicant.stage_id = stage_new
        self.assertEqual(job.no_of_recruitment, 1)

    def test_open_refuse_applicant_wizard_without_partner_name(self):
        """Test opening the refuse wizard when the applicant has no partner_name."""
        applicant = self.env['hr.applicant'].create({
            'partner_phone': '123',
        })
        wizard = Form(self.env['applicant.get.refuse.reason'].with_context(
            default_applicant_ids=[applicant.id], active_test=False))

        wizard_applicant = wizard.applicant_ids[0]
        self.assertFalse(wizard_applicant.partner_name)

    def test_applicant_refuse_reason(self):

        """Refusing with duplicates archives the applicant and its duplicates but leaves unrelated applicants."""
        refuse_reason = self.env['hr.applicant.refuse.reason'].create([{'name': 'Fired'}])

        app_1, app_2 = self.env['hr.applicant'].create([
            {
                'partner_name': 'Laurie Poiret',
                'email_from': 'laurie.poiret@aol.ru',
            },
            {
                'partner_name': 'Mitchell Admin',
                'email_from': 'mitchell_admin@example.com',
            },
        ])

        applicant_get_refuse_reason = self.env['applicant.get.refuse.reason'].create([{
            'refuse_reason_id': refuse_reason.id,
            'applicant_ids': [app_1.id],
            'duplicates': True
        }])
        applicant_get_refuse_reason.action_refuse_reason_apply()
        self.assertFalse(self.env['hr.applicant'].search([('email_from', 'ilike', 'laurie.poiret@aol.ru')]))
        self.assertEqual(
            self.env['hr.applicant'].search([('email_from', 'ilike', 'mitchell_admin@example.com')]),
            app_2
        )

    def test_applicant_refuse_duplicates_keeps_talent(self):
        """Refusing an applicant with duplicates archives the duplicate applications but keeps the pool talent."""
        refuse_reason = self.env['hr.applicant.refuse.reason'].create([{'name': 'Fired'}])
        pool = self.env['hr.talent.pool'].create({'name': 'Developers'})
        talent = self.env['hr.applicant'].create({
            'partner_name': 'Faruk Demo',
            'email_from': 'refuse.duplicates@example.com',
            'talent_pool_ids': [Command.set(pool.ids)],
        })
        applicant, duplicate = self.env['hr.applicant'].create([{
            'partner_name': 'Faruk Demo',
            'job_id': self.similar_job.id,
            'email_from': 'refuse.duplicates@example.com',
        } for _i in range(2)])
        wizard = self.env['applicant.get.refuse.reason'].create({
            'refuse_reason_id': refuse_reason.id,
            'applicant_ids': [applicant.id],
            'duplicates': True,
        })
        self.assertEqual(wizard.duplicate_applicant_ids, duplicate)
        wizard.action_refuse_reason_apply()
        self.assertTrue(talent.active)
        self.assertFalse(duplicate.active)

    def test_applicant_refuse_single_editable_body(self):
        """An officer without template rights can edit the single refuse mail body, sent as written."""
        officer = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Refuse Officer',
            'login': 'refuse_officer',
            'email': 'refuse.officer@example.com',
            'group_ids': [Command.set([self.env.ref('hr_recruitment.group_hr_recruitment_user').id])],
        })
        self.assertFalse(officer.has_group('mail.group_mail_template_editor'))

        template = self.env['mail.template'].create({
            'name': 'Refuse template',
            'model_id': self.env['ir.model']._get('hr.applicant').id,
            'subject': 'About your application',
            'body_html': '<p>Dear <t t-out="object.partner_name">name</t></p>',
        })
        refuse_reason = self.env['hr.applicant.refuse.reason'].create({
            'name': 'Not a fit',
            'template_id': template.id,
        })
        applicant = self.env['hr.applicant'].create({
            'partner_name': 'Laurie Poiret',
            'email_from': 'laurie.poiret@aol.ru',
        })

        form = Form(self.env['applicant.refuse.single'].with_user(officer).with_context(
            default_applicant_ids=applicant.ids, active_test=False,
        ))
        form.refuse_reason_id = refuse_reason

        self.assertEqual(form.applicant_id, applicant)
        self.assertIn('Laurie Poiret', form.body)
        self.assertTrue(form.send_mail)

        form.subject = 'Custom subject'
        form.body = '<p>Thanks. Literal token object.partner_name kept as-is.</p>'
        wizard = form.save()

        self.assertTrue(wizard.can_edit_body)
        self.assertEqual(wizard.applicant_ids, applicant)

        with self.mock_mail_gateway():
            wizard.action_refuse_reason_apply()

        self.assertFalse(applicant.active)
        self.assertEqual(applicant.refuse_reason_id, refuse_reason)
        message = applicant.message_ids[0]
        self.assertIn('object.partner_name kept as-is', message.body)
        self.assertNotIn('Dear Laurie Poiret', message.body)
        # The applicant had no contact: it is created to send the refusal
        self.assertEqual(applicant.partner_id.email, 'laurie.poiret@aol.ru')
        self.assertEqual(message.partner_ids, applicant.partner_id)

    def test_applicant_contact_created_when_needed(self):
        existing_partner = self.env['res.partner'].create({'name': 'Laurie', 'email': 'laurie.poiret@aol.ru'})
        new_applicant, known_applicant = self.env['hr.applicant'].create([
            {'partner_name': 'New Applicant', 'email_from': 'new.applicant@example.com'},
            {'partner_name': 'Laurie Poiret', 'email_from': 'laurie.poiret@aol.ru'},
        ])
        # Setting the email doesn't create a contact, it only links the existing one
        self.assertFalse(new_applicant.partner_id)
        self.assertEqual(known_applicant.partner_id, existing_partner)

        # Going further (e.g. scheduling a meeting) creates it, unless the contact of the email exists
        known_applicant.partner_id = False
        new_applicant.action_create_meeting()
        known_applicant.action_create_meeting()
        self.assertRecordValues(new_applicant.partner_id, [{'name': 'New Applicant', 'email': 'new.applicant@example.com'}])
        self.assertEqual(known_applicant.partner_id, existing_partner)
        self.assertEqual(self.env['res.partner'].search_count([('email', '=', 'laurie.poiret@aol.ru')]), 1)

    def test_template_email_links_applicant_contact(self):
        """ A template email sent to an applicant without contact (e.g. on a stage change) links the applicant
        to the contact of the recipient, found from the email whatever its case, or created. """
        template = self.env.ref('hr_recruitment.email_template_data_applicant_interest')
        stage = self.env['hr.recruitment.stage'].create({'name': 'Interested', 'template_id': template.id})
        existing_partner = self.env['res.partner'].create({'name': 'Laurie', 'email': 'laurie.poiret@aol.ru'})
        new_applicant, known_applicant = self.env['hr.applicant'].create([
            {'partner_name': 'New Applicant', 'email_from': 'New.Applicant@Example.com'},
            {'partner_name': 'Laurie Poiret', 'email_from': 'laurie.poiret@aol.ru'},
        ])
        known_applicant.partner_id = False
        self.flush_tracking()

        with self.mock_mail_gateway():
            (new_applicant | known_applicant).stage_id = stage
            self.flush_tracking()

        self.assertEqual(new_applicant.partner_id.email_normalized, 'new.applicant@example.com')
        self.assertEqual(known_applicant.partner_id, existing_partner)
        self.assertEqual(self.env['res.partner'].search_count([('email_normalized', '=', 'new.applicant@example.com')]), 1)
        self.assertEqual(self.env['res.partner'].search_count([('email_normalized', '=', 'laurie.poiret@aol.ru')]), 1)

    def test_archive_applicant_routing(self):
        """Archiving one applicant opens the single refuse wizard, several open the multi refuse wizard."""
        app_1, app_2 = self.env['hr.applicant'].create([
            {'partner_name': 'A One', 'email_from': 'a.one@example.com'},
            {'partner_name': 'A Two', 'email_from': 'a.two@example.com'},
        ])

        single_action = app_1.archive_applicant()
        self.assertEqual(single_action['res_model'], 'applicant.refuse.single')
        self.assertEqual(single_action['context']['default_applicant_ids'], app_1.ids)

        multi_action = (app_1 | app_2).archive_applicant()
        self.assertEqual(multi_action['res_model'], 'applicant.get.refuse.reason')
        self.assertEqual(set(multi_action['context']['default_applicant_ids']), {app_1.id, app_2.id})

    def test_copy_attachments_while_creating_employee(self):
        """
        Test that attachments are copied when creating an employee from an applicant
        """
        applicant_1 = self.env['hr.applicant'].create({
            'partner_name': 'Applicant 1',
            'email_from': 'test_applicant@example.com'
        })
        applicant_attachment = self.Attachment.create({
            'raw': b'hr_recuritment',
            'name': 'textFile.txt',
            'mimetype': 'text/plain',
            'res_model': applicant_1._name,
            'res_id': applicant_1.id
        })

        employee_applicant = applicant_1.create_employee_from_applicant()
        self.assertTrue(employee_applicant['res_id'])
        attachment_employee_applicant = self.Attachment.search([
            ('res_model', '=', employee_applicant['res_model']),
            ('res_id', '=', employee_applicant['res_id']),
        ])
        self.assertEqual(applicant_attachment.raw.content, attachment_employee_applicant.raw.content)

    def test_other_applications_count(self):
        """
        Test that the application_count field does not change
        when archiving or refusing a linked application.
        """

        A1, A2, A3 = self.env["hr.applicant"].create(
            [
                {"partner_name": "test", "job_id": self.similar_job.id, "email_from": "test@example.com"},
                {"partner_name": "test", "job_id": self.similar_job.id, "email_from": "test@example.com"},
                {"partner_name": "test", "job_id": self.similar_job.id, "email_from": "test@example.com"},
            ]
        )

        self.assertEqual(A1.application_count, 3)

        # Archive A2
        A2.action_archive()
        self.assertEqual(
            A1.application_count,
            3,
            "Application_count should not change when archiving a linked application",
        )
        # Refuse A3
        refuse_reason = self.env["hr.applicant.refuse.reason"].create([{"name": "Fired"}])
        applicant_get_refuse_reason = self.env["applicant.get.refuse.reason"].create(
            [
                {
                    "refuse_reason_id": refuse_reason.id,
                    "applicant_ids": [A3.id],
                }
            ]
        )
        applicant_get_refuse_reason.action_refuse_reason_apply()
        self.assertEqual(
            A1.application_count,
            3,
            "The other_applications_count should not change when refusing an application",
        )

    def test_open_other_applications_count(self):
        """
        The smart button labeled 'Other Applications N' (where N represents the number of
        other job applications linked to the same applicant) should, when clicked, open a list view
        displaying all related applications.

        This list should include both the N other applications and the current one,
        resulting in a total of N + 1 records.
        """

        A1, _, _ = self.env["hr.applicant"].create(
            [
                {"partner_name": "test", "job_id": self.similar_job.id, "email_from": "test@example.com"},
                {"partner_name": "test", "job_id": self.similar_job.id, "email_from": "test@example.com"},
                {"partner_name": "test", "job_id": self.similar_job.id, "email_from": "test@example.com"},
            ]
        )

        res = A1.action_open_applications()
        self.assertEqual(len(res['domain'][0][2]), 3, "The list view should display 3 applications")

    def test_applicant_modify_email_number(self):
        """Applicant email and phone are written on the linked partner at creation and on update."""
        applicant = self.env['hr.applicant'].with_context(auto_create_partner=True).create({
            'partner_name': 'Mary Applicant',
            'email_from': 'applicant@example.com',
            'partner_phone': '123456789',
        })
        self.assertEqual(applicant.partner_id.email, 'applicant@example.com', "Email should have been set on the partner.")
        self.assertEqual(applicant.partner_id.phone, '123456789', "Phone should have been set on the partner.")

        applicant.email_from = 'applicant_diff@example.com'
        self.assertEqual(applicant.partner_id.email, 'applicant_diff@example.com', "Email should have been updated on the partner.")
        applicant.partner_phone = '987654321'
        self.assertEqual(applicant.partner_id.phone, '987654321', "Phone should have been updated on the partner.")

    def test_applicant_override_partner_tracking_values(self):
        """ Test that when creating an applicant with the same e-mail as an existing partner, we override
        that partner's name & phone with the applicant's. Furthermore, theses changes should be logged on both
        the applicant and the partner views
        """
        self.env = self.env(context={**self.env.context, 'lang': 'en_US'})
        partner = self.env['res.partner'].create({
            'name': 'A Partner',
            'email': 'a.partner@example.com',
            'phone': '123456789',
        })
        # This is needed because the _tracking_discard invoked by the partner's create will not be cleared otherwise
        self.flush_tracking()
        with self.mock_mail_gateway(), self.mock_mail_app():
            applicant = self.env['hr.applicant'].create({
                'partner_id': partner.id,
                'partner_name': 'Some Applicant',
                'email_from': 'a.partner@example.com',
                'partner_phone': '987654321',
            })
            self.flush_tracking()

        self.assertEqual(partner.name, applicant.partner_name)
        self.assertEqual(partner.phone, applicant.partner_phone)

        self.assertEqual(len(self._new_msgs), 3, "Applicant creation + Partner value tracking x2 (in partner & applicant views)")
        expected_trackings = [
            [
                ('commercial_company_name', 'char', 'A Partner', 'Some Applicant'),
                ('name', 'char', 'A Partner', 'Some Applicant'),
                ('phone', 'char', '123456789', '987654321'),
            ],
            [
                ('name', 'char', 'A Partner', 'Some Applicant', {'html_string': 'Name'}),
                ('phone', 'char', '123456789', '987654321', {'html_string': 'Phone'}),
            ],
        ]
        for msg, record, expected_tracking in zip(self._new_msgs[1:], [partner, applicant], expected_trackings):
            self.assertMessageFields(msg, {
                'message_type': 'tracking',
                'model': record._name,
                'res_id': record.id,
                'subtype_id': self.env.ref('mail.mt_note'),
                'subject': False,
                'tracking_values': expected_tracking
            })

    def test_stage_email_header_uses_application_label(self):
        """The light applicant mail layout shows the 'Your Application' header."""
        recipient = self.env['res.partner'].create({
            'name': 'Recipient',
            'email': 'recipient@example.com',
            'lang': 'en_US',
        })
        applicant = self.env['hr.applicant'].with_context(lang='en_US').create({
            'partner_name': 'Test Applicant',
            'email_from': 'applicant@example.com',
        })
        with self.mock_mail_gateway():
            applicant.message_post(
                body='Test body',
                partner_ids=[recipient.id],
                email_layout_xmlid='hr_recruitment.mail_notification_light_without_background',
            )

        mail = self.assertMailMailWRecord(applicant, recipient, status=None)
        self.assertIn('Your Application', mail.body_html)

    def test_send_mail_when_refuse_applicant(self):
        """Refusing with send_mail sends the refuse reason template mail to the applicant partner."""
        mail_template = self.env['mail.template'].create({
            'name': 'Test template',
            'model_id': self.env['ir.model']._get('hr.applicant').id,
            'subject': 'Application refused: {{ object.partner_name }}',
        })

        refuse_reason = self.env['hr.applicant.refuse.reason'].create([{
            'name': 'Not good',
            'template_id': mail_template.id,
        }])

        app_1 = self.env['hr.applicant'].create({
            'partner_name': 'Mario',
            'email_from': 'super@mario.bros',
        })

        applicant_get_refuse_reason = self.env['applicant.get.refuse.reason'].create({
            'refuse_reason_id': refuse_reason.id,
            'send_mail': True,
            'applicant_ids': [(6, 0, [app_1.id])],
        })
        applicant_get_refuse_reason._prepare_send_refusal_mails()
        mail = self.env['mail.mail'].search([('subject', '=', 'Application refused: Mario')], limit=1)
        self.assertEqual(mail.partner_ids, app_1.partner_id)

    def test_create_and_get_alias_for_source(self):
        """Test that create and get alias on a recruitment source."""
        job = self.env['hr.job'].create({'name': 'Test Job'})
        source = self.env['hr.recruitment.source'].create({
            'job_id': job.id,
        })

        source.create_and_get_alias()
        self.assertTrue(source.alias_id)
        expected_alias_name = self.env['mail.alias']._sanitize_alias_name(
            f"{source.job_id.name}+{source.source_id.name}"
        )
        self.assertEqual(source.alias_id.alias_name, expected_alias_name)

    def test_create_employee_from_applicant_other_company(self):
        """
        The employee created from an applicant must be in the company of the
        application, with its working hours, and not in the current company of the user
        """
        company_b = self.env['res.company'].create({'name': 'Company B'})
        self.env.user.company_ids |= company_b
        job = self.env['hr.job'].create({'name': 'Job B', 'company_id': company_b.id})
        applicant = self.env['hr.applicant'].create({'partner_name': 'Test Applicant', 'job_id': job.id})
        self.assertEqual(applicant.company_id, company_b)

        employee = self.env['hr.employee'].browse(applicant.create_employee_from_applicant()['res_id'])

        self.assertNotEqual(self.env.company.resource_calendar_id, company_b.resource_calendar_id)
        self.assertEqual(employee.company_id, company_b)
        self.assertEqual(employee.resource_calendar_id, company_b.resource_calendar_id)

    def test_default_template_applicant_refuse_reason_when_archived(self):
        """
        Ensure that an archived email template linked to a refuse reason
        is not automatically set on the refuse wizard
        """
        email_template = self.env['mail.template'].create({
            'model_id': self.env['ir.model']._get('hr.applicant').id,
            'name': 'template1',
        })
        application = self.env['hr.applicant'].create({'partner_name': 'Test'})
        refuse_reason = self.env['hr.applicant.refuse.reason'].create({
            'name': 'Fired',
            'template_id': email_template.id,
        })
        wizard = self.env['applicant.get.refuse.reason'].create({
            'refuse_reason_id': refuse_reason.id,
            'applicant_ids': [application.id],
        })

        self.assertEqual(wizard.template_id, email_template)

        email_template.active = False
        wizard = self.env['applicant.get.refuse.reason'].create({
            'refuse_reason_id': refuse_reason.id,
            'applicant_ids': [application.id],
        })

        self.assertFalse(wizard.template_id)

    def test_default_employee_email_after_direct_contract_sign(self):
        """
        When an applicant moved to hired stage and when an employee is created,
        the employee work_email should not be set, additionally the partner's email should be kept as the employee's private email.
        """
        self.env.company.email = 'mycompany@info.com'
        job = self.env['hr.job'].create({
            'department_id': self.env['hr.department'].create({'name': 'Test Department'}).id,
            'name': 'Test Job',
            'no_of_recruitment': 5,
        })
        applicant = self.env['hr.applicant'].create({
            'email_from': 'applicant@example.com',
            'job_id': job.id,
            'partner_name': 'Test Applicant',
            'stage_id': self.env['hr.recruitment.stage'].create({
                'hired_stage': True,
                'name': 'Hired',
                'sequence': 1,
            }).id,
        })

        action = applicant.create_employee_from_applicant()
        employee = self.env['hr.employee'].browse(action['res_id'])
        self.assertFalse(employee.work_email)
        self.assertEqual(employee.work_contact_id.email, employee.private_email)

    def test_applicant_refuse_single_active_test(self):
        """
        Test that refusing a single applicant and sending an email does not crash
        due to the applicant being archived before the email is sent.
        """
        template = self.env['mail.template'].create({
            'name': 'Refuse Template',
            'model_id': self.env['ir.model']._get('hr.applicant').id,
            'subject': 'Update on your application',
            'body_html': '<p>Sorry, <t t-out="object.partner_name"/>, not this time.</p>',
        })
        refuse_reason = self.env['hr.applicant.refuse.reason'].create({
            'name': 'Not a fit',
            'template_id': template.id,
        })

        applicant = self.env['hr.applicant'].create({
            'partner_name': 'Test Applicant',
            'email_from': 'test@example.com',
        })

        wizard = self.env['applicant.refuse.single'].with_context(
            default_applicant_ids=applicant.ids
        ).create({
            'refuse_reason_id': refuse_reason.id,
            'send_mail': True,
        })

        with self.mock_mail_gateway():
            wizard.action_refuse_reason_apply()

        self.assertFalse(applicant.active, "Applicant should be archived.")
        self.assertEqual(applicant.refuse_reason_id, refuse_reason, "Refuse reason should be set.")
        self.assertTrue(applicant.message_ids, "Refusal email should be posted to chatter.")
