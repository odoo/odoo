# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, freeze_time, new_test_user, tagged

from odoo.addons.hr.tests.common import TestHrCommon
from odoo.addons.mail.tests.common import MockEmail


@tagged('post_install', '-at_install')
@freeze_time('2026-06-15')
class TestPersonalInfoReview(TestHrCommon, MockEmail):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.belgium = cls.env.ref('base.be')
        cls.user = new_test_user(cls.env, login='review_emp', groups='base.group_user', name='Review Employee', email='review@example.com')
        cls.employee.write({
            'user_id': cls.user.id,
            'hr_responsible_id': cls.res_users_hr_officer.id,
            'private_street': 'Old Street 1',
            'private_city': 'Namur',
            'private_country_id': cls.belgium.id,
            'km_home_work': 10,
        })
        cls.employee.version_id.date_version = date(2026, 1, 1)
        cls.env['res.users.log'].with_user(cls.user).sudo().create({})  # the employee accepted the invitation

    def _send_review_request(self, employees, values=None):
        """Request the review of ``employees`` as the HR officer, through the composer form."""
        action = employees.with_user(self.res_users_hr_officer).action_request_personal_info_review()
        if action['type'] == 'ir.actions.client':
            action = action['params']['next']
        composer_form = Form(self.env['mail.compose.message'].with_user(self.res_users_hr_officer).with_context(action['context']))
        for fname, value in (values or {}).items():
            composer_form[fname] = value
        with self.mock_mail_gateway():
            composer_form.save().action_send_mail()

    def test_request_review_action(self):
        employee_without_user = self.env['hr.employee'].create({'name': 'No User'})
        archived_user = new_test_user(self.env, login='archived_emp', groups='base.group_user', email='archived@example.com')
        employee_archived_user = self.env['hr.employee'].create({'name': 'Archived User', 'user_id': archived_user.id})
        archived_user.active = False
        new_user = new_test_user(self.env, login='new_emp', groups='base.group_user', email='new@example.com')
        employee_not_signed_up = self.env['hr.employee'].create({'name': 'Not Signed Up', 'user_id': new_user.id})
        action = (self.employee | employee_without_user | employee_archived_user | employee_not_signed_up).with_user(
            self.res_users_hr_officer).action_request_personal_info_review()
        self.assertEqual(action['tag'], 'display_notification')
        self.assertEqual(action['params']['message'],
            "2 employees have no user and were not sent the request: No User, Archived User. Send them an invitation first.\n"
            "Not Signed Up has not accepted their invitation yet and was not sent the request. Send them the invitation again first.")
        self.assertEqual(action['params']['next']['context']['default_res_ids'], self.employee.ids)

        action = employee_without_user.with_user(self.res_users_hr_officer).action_request_personal_info_review()
        self.assertEqual(action['params']['message'], "No User has no user and was not sent the request. Send them an invitation first.")
        self.assertFalse(action['params']['next'], "nothing to send")

        action = self.employee.with_user(self.res_users_hr_officer).action_request_personal_info_review()
        self.assertEqual(action['res_model'], 'mail.compose.message', "no notification when every employee has a user")

    def test_request_review_send(self):
        # an HR officer who is not a template editor can edit the message
        template_editor_group = self.env.ref('mail.group_mail_template_editor')
        self.env.ref('base.group_user').implied_ids -= template_editor_group
        self.res_users_hr_officer.group_ids -= template_editor_group
        self.assertFalse(self.res_users_hr_officer.has_group('mail.group_mail_template_editor'))
        self.employee.message_subscribe(self.res_users_hr_manager.partner_id.ids)
        self.user.notification_type = 'inbox'

        composer_form = Form(self.env['mail.compose.message'].with_user(self.res_users_hr_officer).with_context(
            self.employee.with_user(self.res_users_hr_officer).action_request_personal_info_review()['context']))
        self.assertIn('Hello Richard,', composer_form.body, "the message of a single employee is shown as sent")
        self.assertIn('Review my information', composer_form.body)
        self.assertEqual(composer_form.partner_ids[:], self.user.partner_id)

        self._send_review_request(self.employee, {
            'subject': 'Yearly check',
            'body': '<p>Hello Richard,</p><p>Please check your bank account.</p><a href="/odoo/my-profile">Review my information</a>',
        })
        message = self.employee.message_ids[0]
        self.assertEqual(message.subject, 'Yearly check')
        self.assertEqual(message.author_id, self.res_users_hr_officer.partner_id)
        self.assertIn('Please check your bank account.', message.body, "the chatter keeps the message sent")
        review_mails = [mail for mail in self._mails if mail['subject'] == 'Yearly check']
        self.assertEqual(len(review_mails), 1, "sent by e-mail to the employee only, not to the followers")
        self.assertIn('review@example.com', review_mails[0]['email_to'][0], "sent by e-mail even if notified in Odoo")
        self.assertIn('/odoo/my-profile', review_mails[0]['body'])
        self.assertEqual(len(self._mails), 1)

    def test_request_review_send_batch(self):
        # an HR officer who is not a template editor can send the request to several employees
        template_editor_group = self.env.ref('mail.group_mail_template_editor')
        self.env.ref('base.group_user').implied_ids -= template_editor_group
        self.res_users_hr_officer.group_ids -= template_editor_group
        user_2 = new_test_user(self.env, login='review_emp_2', groups='base.group_user', name='Review Employee 2', email='review2@example.com')
        self.env['res.users.log'].with_user(user_2).sudo().create({})
        self.assertFalse(self.res_users_hr_officer.has_group('mail.group_mail_template_editor'))
        employee_2 = self.env['hr.employee'].create({'name': 'Monica', 'user_id': user_2.id})
        self._send_review_request(self.employee | employee_2)
        self.assertIn('Hello Richard,', self.employee.message_ids[0].body)
        self.assertIn('Hello Monica,', employee_2.message_ids[0].body)
        # in batch, the e-mails are queued
        review_mails = self.env['mail.mail'].search([('subject', '=', 'Please review your personal information')])
        self.assertEqual(review_mails.recipient_ids, self.user.partner_id | user_2.partner_id)
        self.assertFalse(self.env['mail.mail'].search([('subject', 'like', 'invites you')]), "no invitation is sent")

    def test_request_review_cannot_be_scheduled(self):
        action = self.employee.with_user(self.res_users_hr_officer).action_request_personal_info_review()
        composer = self.env['mail.compose.message'].with_user(self.res_users_hr_officer).with_context(action['context']).create({
            'scheduled_date': '2026-06-20 08:00:00',
        })
        with self.assertRaises(UserError):
            composer.action_schedule_message()

    def test_open_my_profile(self):
        action = self.env['res.users'].with_user(self.user).action_open_my_profile()
        self.assertEqual(action['res_id'], self.user.id)
        self.assertEqual(action['res_model'], 'res.users')

    def test_edit_my_profile_creates_version(self):
        old_version = self.employee.version_id
        self.user.with_user(self.user).write({
            'private_street': 'New Street 2',
            'private_city': 'Liège',
            'private_country_id': self.belgium.id,  # unchanged
            'private_email': 'private@example.com',
        })
        versions = self.employee.version_ids.sorted('date_version')
        self.assertEqual(len(versions), 2)
        new_version = versions[-1]
        self.assertEqual(new_version.date_version, date(2026, 6, 15))
        self.assertEqual(self.employee.current_version_id, new_version)
        self.assertEqual((new_version.private_street, new_version.private_city), ('New Street 2', 'Liège'))
        self.assertEqual((old_version.private_street, old_version.private_city), ('Old Street 1', 'Namur'))
        self.assertEqual(self.employee.private_email, 'private@example.com')
        self.assertEqual(self.user.with_user(self.user).private_street, 'New Street 2')

        notification = self.env['mail.message'].search([
            ('model', '=', 'hr.employee'), ('res_id', '=', self.employee.id),
            ('partner_ids', 'in', self.res_users_hr_officer.partner_id.ids),
        ], order='id desc', limit=1)
        self.assertIn('A new version starting on 06/15/2026 was created.', notification.body)

        # a second save on the same day updates the version of today
        self.user.with_user(self.user).write({'private_zip': '4000', 'km_home_work': 25})
        self.assertEqual(len(self.employee.version_ids), 2)
        self.assertEqual((new_version.private_zip, new_version.km_home_work), ('4000', 25))
        self.assertEqual(old_version.km_home_work, 10)
        notification = self.env['mail.message'].search([
            ('model', '=', 'hr.employee'), ('res_id', '=', self.employee.id),
            ('partner_ids', 'in', self.res_users_hr_officer.partner_id.ids),
        ], order='id desc', limit=1)
        self.assertNotIn('A new version', notification.body)

    def test_edit_my_profile_version_field_access(self):
        """The version fields are written apart from res.users.write: their field access is still checked."""
        ResUsers = self.registry['res.users']
        version_fields = ResUsers._get_personal_info_version_fields(self.env['res.users'])
        with patch.object(ResUsers, '_get_personal_info_version_fields', lambda self: [*version_fields, 'job_id']):
            job = self.env['hr.job'].create({'name': 'Boss'})
            with self.assertRaises(AccessError):
                self.user.with_user(self.user).write({'job_id': job.id})
        self.assertFalse(self.employee.job_id)

    def test_edit_my_profile_without_change(self):
        self.user.with_user(self.user).write({'private_street': 'Old Street 1', 'private_phone': '+32 470 00 00 00'})
        self.assertEqual(len(self.employee.version_ids), 1)
        self.assertEqual(self.employee.private_phone, '+32 470 00 00 00')

    def test_edit_my_profile_with_future_version(self):
        future_version = self.employee.create_version({'date_version': date(2026, 9, 1), 'private_city': 'Mons'})
        self.user.with_user(self.user).write({'private_street': 'New Street 2', 'private_city': 'Liège'})
        self.assertEqual(len(self.employee.version_ids), 3)
        self.assertEqual(future_version.private_street, 'New Street 2', "the old value is replaced on the future version")
        self.assertEqual(future_version.private_city, 'Mons', "a value planned on the future version is kept")
