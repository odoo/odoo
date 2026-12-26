# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime, timedelta, UTC
from markupsafe import Markup
from unittest.mock import patch
from unittest.mock import DEFAULT
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from psycopg2 import IntegrityError

from odoo import fields, exceptions, tests
from odoo.addons.bus.tests.common import BusResult
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.addons.mail.tests.common_activity import ActivityScheduleCase
from odoo.addons.test_mail.models.test_mail_models import MailTestActivity
from odoo.tests import tagged, Form, HttpCase, users
from odoo.fields import Domain
from odoo.tests.common import freeze_time
from odoo.tools import mute_logger


class TestActivityCommon(ActivityScheduleCase):

    @classmethod
    def setUpClass(cls):
        super(TestActivityCommon, cls).setUpClass()
        cls.test_record, cls.test_record_2 = cls.env['mail.test.activity'].create([
            {'name': 'Test'},
            {'name': 'Test_2'},
        ])


@tests.tagged('mail_activity', 'phone_validation')
class TestActivityPhoneInternals(TestActivityCommon):

    def test_call_activity_phone_uses_declared_phone_field(self):
        record = self.test_record
        record.name = '0498707070'

        with patch.object(
            self.env.registry[record._name],
            '_phone_get_number_fields',
            autospec=True,
            return_value=['name'],
        ):
            activity = record.activity_schedule('mail.mail_activity_data_call')

        self.assertNotIn('phone', record)
        self.assertEqual(activity.phone, record.name)

    def test_call_activity_phone_falls_back_to_partner(self):
        partner = self.env['res.partner'].create({
            'name': 'Belgian partner',
            'country_id': self.env.ref('base.be').id,
            'phone': '0498707070',
        })
        record = self.test_record
        record.name = 'Partner-only record'

        with patch.object(
            self.env.registry[record._name],
            '_mail_get_partners',
            autospec=True,
            return_value={record.id: partner},
        ):
            activity = record.activity_schedule('mail.mail_activity_data_call')

        self.assertFalse(record._phone_get_number_fields())
        self.assertEqual(partner.phone_formatted, '+32 498 70 70 70')
        self.assertEqual(activity.phone, partner.phone_formatted)


@tests.tagged('mail_activity')
class TestActivityRights(TestActivityCommon):

    def test_activity_action_open_document_no_access(self):
        def _employee_no_access(records, operation):
            """Simulates employee having no access to the document"""
            if records.env.uid == self.user_employee.id and not records.env.su:
                return Domain.FALSE
            return DEFAULT

        test_activity = self.env['mail.activity'].with_user(self.user_admin).create({
            'activity_type_id': self.env.ref('test_mail.mail_act_test_todo').id,
            'res_model_id': self.env.ref('test_mail.model_mail_test_activity').id,
            'res_id': self.test_record.id,
            'user_id': self.user_employee.id,
            'summary': 'Test Activity',
        })

        action = test_activity.with_user(self.user_employee).action_open_document()
        self.assertEqual(action['res_model'], self.test_record._name)
        self.assertEqual(action['res_id'], self.test_record.id)

        # If user has no access to the record, should return activity view instead
        with patch.object(MailTestActivity, '_access_domain', autospec=True, side_effect=_employee_no_access):
            self.env.transaction.invalidate_access_cache()
            self.assertFalse(self.test_record.with_user(self.user_employee).has_access('read'))

            action = test_activity.with_user(self.user_employee).action_open_document()
            self.assertEqual(action['res_model'], 'mail.activity')
            self.assertEqual(action['res_id'], test_activity.id)

    @mute_logger('odoo.addons.mail.models.mail_mail')
    def test_activity_security_user_access(self):
        """ Internal user can modify assigned or created or if write on document """
        def _employee_crash(records, operation):
            """ If employee is test employee, consider they have no access on document """
            if records.env.uid == self.user_employee.id and not records.env.su:
                return Domain.FALSE
            return DEFAULT

        act_emp_for_adm = self.test_record.with_user(self.user_employee).activity_schedule(
            'test_mail.mail_act_test_todo',
            user_id=self.user_admin.id,
        )
        act_emp_for_emp = self.test_record.with_user(self.user_employee).activity_schedule(
            'test_mail.mail_act_test_todo',
            user_id=self.user_employee.id,
        )
        act_adm_for_adm = self.test_record.with_user(self.user_admin).activity_schedule(
            'test_mail.mail_act_test_todo',
            user_id=self.user_admin.id,
        )
        act_adm_for_emp = self.test_record.with_user(self.user_admin).activity_schedule(
            'test_mail.mail_act_test_todo',
            user_id=self.user_employee.id,
        )

        for activity, can_write in [
            (act_emp_for_adm, True), (act_emp_for_emp, True),
            (act_adm_for_adm, False), (act_adm_for_emp, True),
        ]:
            with self.subTest(user=activity.user_id.name, creator=activity.create_uid.name):
                # no document access -> based on create_uid / user_id
                with patch.object(MailTestActivity, '_access_domain', autospec=True, side_effect=_employee_crash):
                    activity = activity.with_user(self.user_employee)
                    self.assertEqual(activity.can_write, can_write)
                    if can_write:
                        activity.write({'summary': 'Caramba'})
                    else:
                        with self.assertRaises(exceptions.AccessError):
                            activity.write({'summary': 'Caramba'})

                # document access -> ok bypass
                activity.write({'summary': 'Caramba caramba'})

    def test_activity_security_user_access_customized(self):
        """ Test '_mail_get_operation_for_mail_message_operation' support when scheduling activities. """
        access_open, access_ro, access_locked = self.env['mail.test.access.custo'].with_user(self.user_admin).create([
            {'name': 'Open'},
            {'name': 'Open RO', 'is_readonly': True},
            {'name': 'Locked', 'is_locked': True},
        ])
        admin_activities = self.env['mail.activity']
        for record in access_open + access_ro + access_locked:
            admin_activities += record.with_user(self.user_admin).activity_schedule(
                'test_mail.mail_act_test_todo_generic',
            )

        # sanity checks on rule implementation
        (access_open + access_ro + access_locked).with_user(self.user_employee).check_access('read')
        access_open.with_user(self.user_employee).check_access('write')
        with self.assertRaises(exceptions.AccessError):
            (access_ro + access_locked).with_user(self.user_employee).check_access('write')

        # '_mail_get_operation_for_mail_message_operation' allows to post, hence posting activities
        emp_new_1 = access_open.with_user(self.user_employee).activity_schedule(
            'test_mail.mail_act_test_todo_generic',
        )
        emp_new_2 = access_ro.with_user(self.user_employee).activity_schedule(
            'test_mail.mail_act_test_todo_generic',
        )

        with self.assertRaises(exceptions.AccessError):
            access_locked.with_user(self.user_employee).activity_schedule(
                'test_mail.mail_act_test_todo_generic',
            )

        self.env.invalidate_all()
        self.env.transaction.invalidate_access_cache()
        # check read access correctly uses '_mail_get_operation_for_mail_message_operation'
        admin_activities[0].with_user(self.user_employee).read(['summary'])
        admin_activities[1].with_user(self.user_employee).read(['summary'])

        self.env.invalidate_all()
        self.env.transaction.invalidate_access_cache()
        # check search correctly uses '_mail_get_operation_for_mail_message_operation'
        found = self.env['mail.activity'].with_user(self.user_employee).search([('res_model', '=', 'mail.test.access.custo')])
        self.assertEqual(found, admin_activities[:2] + emp_new_1 + emp_new_2, 'Should respect _ge_mail_get_operation_for_mail_message_operationt_mail_message_access, reading non locked records')

    @users('employee')
    def test_activity_security_user_access_assign(self):
        """ Assigning activities to others, on creation or edit, needs write access """
        access_open, access_ro, access_locked = self.env['mail.test.access.custo'].sudo().create([
            {'name': 'Open'},
            {'name': 'Open RO', 'is_readonly': True},
            {'name': 'Locked', 'is_locked': True},
        ])
        for record, user, can_write in [
            (access_open, self.user_employee, True), (access_open, self.user_admin, True),
            (access_ro, self.user_employee, True), (access_ro, self.user_admin, False),
            (access_locked, self.user_employee, False),
        ]:
            with self.subTest(record=record.name, user=user.name):
                form = Form(self.env['mail.activity'].with_context(
                    default_res_model_id=self.env['ir.model']._get_id(record._name),
                    default_res_id=record.id,
                ))
                form.user_id = user
                self.assertEqual(form.can_write, can_write)
                if can_write:
                    form.save()
                else:
                    with self.assertRaises(exceptions.AccessError):
                        form.save()

        # cannot reassign activities to others if no write access to the document
        activity = self.env['mail.activity'].create({
            'res_model_id': self.env['ir.model']._get_id(access_ro._name),
            'res_id': access_ro.id,
            'user_id': self.user_employee.id,
        })
        form = Form(activity)
        form.user_id = self.user_admin
        self.assertFalse(form.can_write)
        self.assertFalse(form.is_assignee_valid)
        with self.assertRaises(exceptions.AccessError):
            form.save()

        activity = self.env['mail.activity'].with_user(self.user_admin).create({
            'res_model_id': self.env['ir.model']._get_id(access_ro._name),
            'res_id': access_ro.id,
            'user_id': self.user_admin.id,
        })
        form = Form(activity.with_env(self.env))
        self.assertFalse(form.can_write)
        self.assertTrue(form.is_assignee_valid)

        todo = self.env['mail.activity'].create({'user_id': self.user_employee.id})
        form = Form(todo)
        form.user_id = self.user_admin
        self.assertTrue(form.can_write)
        form.save()

    @mute_logger('odoo.addons.mail.models.mail_mail')
    def test_activity_security_user_noaccess_automated(self):
        def _employee_crash(records, operation):
            """ If employee is test employee, consider they have no access on document """
            if records.env.uid == self.user_employee.id and not records.env.su:
                return Domain.FALSE
            if records.env.uid == self.user_admin.id and not records.env.su:
                return Domain.TRUE
            return DEFAULT

        with patch.object(MailTestActivity, '_access_domain', autospec=True, side_effect=_employee_crash):
            _activity = self.test_record.activity_schedule(
                'test_mail.mail_act_test_todo',
                user_id=self.user_employee.id)

            activity2 = self.test_record.activity_schedule('test_mail.mail_act_test_todo', user_id=self.user_admin.id)
            activity2.write({'user_id': self.user_employee.id})

    def test_activity_security_user_noaccess_manual(self):
        test_activity = self.env['mail.activity'].with_user(self.user_admin).create({
            'activity_type_id': self.env.ref('test_mail.mail_act_test_todo').id,
            'res_model_id': self.env.ref('test_mail.model_mail_test_activity').id,
            'res_id': self.test_record.id,
            'user_id': self.user_admin.id,
            'summary': 'Summary',
        })
        test_activity.flush_recordset()

        # can _search activities if access to the document
        searched_activity = self.env['mail.activity'].with_user(self.user_employee)._search(
            [('id', '=', test_activity.id)])
        self.assertTrue(searched_activity, "Activity not found by employee")

        # can formatted_read_group activities if access to the document
        read_group_result = self.env['mail.activity'].with_user(self.user_employee).formatted_read_group(
            [('id', '=', test_activity.id)],
            ['summary'],
            ['__count'],
        )
        self.assertEqual(1, read_group_result[0]['__count'])
        self.assertEqual('Summary', read_group_result[0]['summary'])

        # ---------------------------------------
        # Let only the creator access an activity
        self.env['ir.access'].create({
            'name': 'Hop hop hop Ernest',
            'model_id': self.env['ir.model']._get('mail.activity').id,
            'operation': 'crud',
            'domain': '[("user_id", "=", user.id)]',
        })

        # cannot _search activities if no access to the document
        searched_activity = self.env['mail.activity'].with_user(self.user_employee)._search(
            [('id', '=', test_activity.id)])
        self.assertFalse(searched_activity)

        # cannot read_group activities if no access to the document
        result = self.env['mail.activity'].with_user(self.user_employee).formatted_read_group(
            [('id', '=', test_activity.id)],
            ['summary'],
            ['__count'],
        )
        self.assertFalse(result)

        # cannot read activities if no access to the document
        with self.assertRaises(exceptions.AccessError):
            test_activity.with_user(self.user_employee).fetch(['summary'])

        # cannot search_read activities if no access to the document
        result = self.env['mail.activity'].with_user(self.user_employee).search_read(
            [('id', '=', test_activity.id)],
            ['summary'])
        self.assertFalse(result)

        # can create activities for people that cannot access record
        self.env['mail.activity'].create({
            'activity_type_id': self.env.ref('test_mail.mail_act_test_todo').id,
            'res_model_id': self.env.ref('test_mail.model_mail_test_activity').id,
            'res_id': self.test_record.id,
            'user_id': self.user_employee.id,
        })

        # cannot create activities if no access to the document
        with self.assertRaises(exceptions.AccessError):
            self.test_record.with_user(self.user_employee).activity_schedule(
                'test_mail.mail_act_test_todo',
                user_id=self.user_admin.id)

        # ---------------------------------------
        # Assign the activity to the user
        test_activity.user_id = self.user_employee
        test_activity.flush_recordset()

        # user can read activities assigned to him even if he has no access to the document
        found = self.env['mail.activity'].with_user(self.user_employee).search(
            [('id', '=', test_activity.id)])
        self.assertEqual(found, test_activity)
        found.fetch(['summary'])

        # user can read_group activities assigned to him even if he has no access to the document
        read_group_result = self.env['mail.activity'].with_user(self.user_employee).formatted_read_group(
            [('id', '=', test_activity.id)],
            ['summary'],
            ['__count'],
        )
        self.assertEqual(1, read_group_result[0]['__count'])
        self.assertEqual('Summary', read_group_result[0]['summary'])


@tests.tagged('mail_activity')
class TestActivityFlow(TestActivityCommon):

    def test_activity_compute_assignation(self):
        """ Test user_id and role_id computes upon activity type changes. """
        for init_user, init_role, target_type, exp_user, exp_role in self._get_assignation_compute_cases():
            with self.subTest(init_user=init_user, init_role=init_role, target_type=target_type.name):
                with Form(self.env['mail.activity'].with_context(
                    default_res_model_id=self.env['ir.model']._get_id('mail.test.activity'),
                    default_res_id=self.test_record.id
                )) as form:
                    form.user_id = init_user
                    form.role_id = init_role
                    form.activity_type_id = target_type
                    self.assertEqual(form.user_id, exp_user)
                    self.assertEqual(form.role_id, exp_role)

    def test_activity_flow_employee(self):
        with self.with_user('employee'):
            test_record = self.env['mail.test.activity'].browse(self.test_record.id)
            self.assertEqual(test_record.activity_ids, self.env['mail.activity'])

            # employee record an activity and check the deadline
            activity = self.env['mail.activity'].create({
                'summary': 'Test Activity',
                'date_deadline': date.today() + relativedelta(days=1),
                'activity_type_id': self.env.ref('mail.mail_activity_data_email').id,
                'res_model_id': self.env['ir.model']._get(test_record._name).id,
                'res_id': test_record.id,
            })
            self.assertEqual(test_record.activity_summary, 'Test Activity')
            self.assertEqual(test_record.activity_state, 'planned')

            test_record.activity_ids.write({'date_deadline': date.today() - relativedelta(days=1)})
            self.assertEqual(test_record.activity_state, 'overdue')

            test_record.activity_ids.write({'date_deadline': date.today()})
            self.assertEqual(test_record.activity_state, 'today')

            # activity is done
            activity.action_feedback(feedback='So much feedback')
            self.assertEqual(activity.feedback, 'So much feedback')
            self.assertEqual(test_record.activity_ids, self.env['mail.activity'])
            self.assertEqual(test_record.message_ids[0].subtype_id, self.env.ref('mail.mt_activities'))

    @mute_logger('odoo.addons.mail.models.mail_mail')
    def test_activity_notify_other_user(self):
        self.user_admin.notification_type = 'email'
        rec = self.test_record.with_user(self.user_employee)
        with self.assertSinglePostNotifications(
                [{'partner': self.partner_admin, 'type': 'email'}],
                message_info={'content': 'assigned you the following activity', 'subtype': 'mail.mt_note', 'message_type': 'user_notification'}):
            activity = rec.activity_schedule(
                'test_mail.mail_act_test_todo',
                user_id=self.user_admin.id)
        self.assertEqual(activity.create_uid, self.user_employee)
        self.assertEqual(activity.user_id, self.user_admin)

    def test_activity_notify_same_user(self):
        self.user_employee.notification_type = 'email'
        rec = self.test_record.with_user(self.user_employee)
        with self.assertNoNotifications():
            activity = rec.activity_schedule(
                'test_mail.mail_act_test_todo',
                user_id=self.user_employee.id)
        self.assertEqual(activity.create_uid, self.user_employee)
        self.assertEqual(activity.user_id, self.user_employee)

    @mute_logger('odoo.addons.mail.models.mail_mail')
    def test_activity_dont_notify_no_user_change(self):
        self.user_employee.notification_type = 'email'
        activity = self.test_record.activity_schedule('test_mail.mail_act_test_todo', user_id=self.user_employee.id)
        with self.assertNoNotifications():
            activity.with_user(self.user_admin).write({'user_id': self.user_employee.id})
        self.assertEqual(activity.user_id, self.user_employee)

    @freeze_time('2026-01-22')
    def test_activity_edition(self):
        """ Test summary, date_deadline, note computed based on activity_type """
        todo_activity_type = self.env.ref('mail.mail_activity_data_todo')
        todo_activity_type.write({'default_note': 'Test note', 'default_user_id': self.user_employee.id})
        call_activity_type = self.env['mail.activity.type'].create({
            'name': 'call',
            'summary': False,
        })

        test_activity = self.env['mail.activity'].create({
            'res_model_id': self.env['ir.model']._get_id('mail.test.activity'),
            'res_id': self.test_record.id,
            'activity_type_id': call_activity_type.id,
        })
        self.assertEqual(
            test_activity.summary,
            'call',
            'summary should fallback to name when first loaded activity_type does not contain the default summary.'
        )
        self.assertEqual(
            test_activity.date_deadline,
            date(2026, 1, 22),
            'date_deadline should fallback to today when first loaded activity_type does not have the delay_count.'
        )
        self.assertFalse(test_activity.note, 'note should be computed based on activity_type.')

        test_activity.activity_type_id = todo_activity_type
        self.assertEqual(
            test_activity.summary,
            'TodoSummary',
            'summary should be computed based on the default_summary provided on activity_type'
        )
        self.assertEqual(
            test_activity.date_deadline,
            date(2026, 1, 22) + relativedelta(days=4),
            'date_deadline should be computed based on delay_count provided on activity_type.'
        )
        self.assertEqual(test_activity.note, Markup('<p>Test note</p>'), 'note should be computed based on activity_type.')

        test_activity.activity_type_id = call_activity_type
        # Values should not change as call_activity_type doesn't contains the default values.
        self.assertEqual(test_activity.summary, 'TodoSummary')
        self.assertEqual(test_activity.date_deadline, date(2026, 1, 22) + relativedelta(days=4))
        self.assertEqual(test_activity.note, Markup('<p>Test note</p>'))

    def test_activity_type_unlink(self):
        """ Removing type should allocate activities to Todo """
        email_activity_type = self.env['mail.activity.type'].create({
            'name': 'email',
            'summary': 'Email Summary',
        })
        temp_record = self.env['mail.test.activity'].create({'name': 'Test'})
        activity = temp_record.activity_schedule(
            activity_type_id=email_activity_type.id,
            user_id=self.user_employee.id,
        )
        self.assertEqual(activity.activity_type_id, email_activity_type)
        email_activity_type.unlink()
        self.assertEqual(activity.activity_type_id, self.env.ref('mail.mail_activity_data_todo'))

        # Todo is protected, niark niark
        with self.assertRaises(exceptions.UserError):
            self.env.ref('mail.mail_activity_data_todo').unlink()

    @mute_logger('odoo.sql_db')
    def test_activity_values(self):
        """ Test activities are created with right model / res_id values linking
        to records without void values. 0 as res_id especially is not wanted. """
        # creating activities on a temporary record generates activities with res_id
        # being 0, which is annoying -> never create activities in transient mode
        temp_record = self.env['mail.test.activity'].new({'name': 'Test'})
        with self.assertRaises(IntegrityError):
            activity = temp_record.activity_schedule('test_mail.mail_act_test_todo', user_id=self.user_employee.id)

        test_record = self.env['mail.test.activity'].browse(self.test_record.ids)

        # document should be complete: both model and res_id
        with self.assertRaises(IntegrityError):
            self.env['mail.activity'].create({
                'res_model_id': self.env['ir.model']._get_id(test_record._name),
            })
        with self.assertRaises(IntegrityError):
            self.env['mail.activity'].create({
                'res_model_id': self.env['ir.model']._get_id(test_record._name),
                'res_id': False,
            })
        with self.assertRaises(IntegrityError):
            self.env['mail.activity'].create({
                'res_id': test_record.id,
            })
        # free activity is ok (no model, no res_id)
        self.env['mail.activity'].create({'user_id': self.env.uid})

        activity = self.env['mail.activity'].create({
            'res_id': test_record.id,
            'res_model_id': self.env['ir.model']._get_id(test_record._name),
        })
        with self.assertRaises(IntegrityError):
            activity.write({'res_model_id': False})
            self.env.flush_all()
        with self.assertRaises(IntegrityError):
            activity.write({'res_id': False})
            self.env.flush_all()
        with self.assertRaises(IntegrityError):
            activity.write({'res_id': 0})
            self.env.flush_all()


@tests.tagged("mail_activity", "post_install", "-at_install")
class TestActivitySystray(TestActivityCommon, HttpCase):
    """Test for systray_get_activities"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.test_lead_records = cls.env['mail.test.multi.company.with.activity'].create([
            {'name': 'Test Lead 1'},
            {'name': 'Test Lead 2'},
            {'name': 'Test Lead 3 (to remove)'},
            {'name': 'Test Lead 4 (Company2)', 'company_id': cls.company_2.id},
        ])
        cls.deleted_record = cls.test_lead_records[2]
        cls.dt_reference = datetime(2024, 1, 15, 8, 0, 0)

        # remove potential demo data on admin, to make test deterministic
        cls.env['mail.activity'].search([('user_id', '=', cls.user_admin.id)]).unlink()

        # records and leads and free activities
        # have 1 record (or activity) for today, one for tomorrow
        cls.test_activities = cls.env['mail.activity']
        for record, summary, dt, creator, user_id, role_id in (
            (cls.test_record, "Summary Today'", cls.dt_reference, cls.user_employee, cls.user_employee.id, False),
            (cls.test_record, "Summary Today Copy'", cls.dt_reference, cls.user_employee, cls.user_employee.id, False),
            (cls.test_record, "Role Tomorrow", cls.dt_reference + timedelta(days=1), cls.user_admin, False, cls.test_role_1.id),
            (cls.test_record, "Role Only Today", cls.dt_reference, cls.user_admin, False, cls.test_role_2.id),
            (cls.test_record_2, "Summary Tomorrow'", cls.dt_reference + timedelta(days=1), cls.user_employee, cls.user_employee.id, cls.test_role_1.id),
            (cls.test_lead_records[0], "Summary Today'", cls.dt_reference, cls.user_employee, cls.user_employee.id, cls.test_role_1.id),
            (cls.test_lead_records[1], "Summary Tomorrow'", cls.dt_reference + timedelta(days=1), cls.user_employee, cls.user_employee.id, False),
            (cls.test_lead_records[2], "Summary Tomorrow'", cls.dt_reference + timedelta(days=1), cls.user_employee, cls.user_employee.id, cls.test_role_1.id),
            (cls.test_lead_records[3], "Summary Tomorrow'", cls.dt_reference + timedelta(days=1), cls.user_admin, cls.user_employee.id, cls.test_role_1.id),
        ):
            cls.test_activities += record.with_user(creator).activity_schedule(
                "test_mail.mail_act_test_todo_generic",
                date_deadline=dt.date(),
                summary=summary,
                user_id=user_id,
                role_id=role_id,
            )

        cls.test_role_only_activities = cls.test_activities[2:4]
        cls.test_lead_activities = cls.test_activities[5:]
        cls.test_activities_removed = cls.deleted_record.activity_ids
        cls.test_activities_company_2 = cls.test_lead_records[3].activity_ids

        # add atttachments on lead-like test records
        cls.lead_act_attachments = cls.env['ir.attachment'].create(
            cls._generate_attachments_data(1, 'mail.activity', cls.test_lead_activities[-4]) +
            cls._generate_attachments_data(1, 'mail.activity', cls.test_lead_activities[-3]) +
            cls._generate_attachments_data(1, 'mail.activity', cls.test_lead_activities[-2]) +
            cls._generate_attachments_data(1, 'mail.activity', cls.test_lead_activities[-1])
        )

        # free (no model) activities
        cls.test_activities_free = cls.env['mail.activity'].with_user(cls.user_employee).create([
            {
                'date_deadline': dt,
                'summary': "Summary",
                'user_id': cls.user_employee.id,
            }
            for dt in (cls.dt_reference, cls.dt_reference + timedelta(days=1))
        ])

        # In the mean time, some FK deletes the record where the message is
        # scheduled, skipping its unlink() override
        cls.env.invalidate_all()
        cls.env.cr.execute(
            f"DELETE FROM {cls.test_lead_records._table} WHERE id = %s", (cls.deleted_record.id,)
        )

    @users("employee")
    def test_systray_activities_for_various_records(self):
        """Check that activities made on archived or not archived records, as
        well as on removed record, to check systray activities behavior and
        robustness. """
        # archive record 1
        self.test_record.action_archive()
        self.assertTrue(self.test_activities[0].exists(), 'Archiving record keeps activities')

        self.authenticate(self.user_employee.login, self.user_employee.login)
        with freeze_time(self.dt_reference):
            groups_data = self.make_jsonrpc_request("/mail/store", {"fetch_params": ["systray_get_activities"]}).get('Store', {}).get('activity_groups', [])
        self.assertEqual(len(groups_data), 3, 'Should have activities for 2 test models + generic for non accessible')

        for model_name, msg, (exp_total, exp_today, exp_planned, exp_overdue), exp_domain in [
            ('mail.activity', '2 free + 2 linked to 1', (1, 1, 3, 0), []),
            (self.test_record._name, 'Archived keeps activities', (1, 1, 1, 0), [['active', 'in', [True, False]]]),
            (self.test_lead_records._name, 'Planned do not count in total', (1, 1, 1, 0), []),
        ]:
            with self.subTest(model_name=model_name, msg=msg):
                group_values = next(values for values in groups_data if values['model'] == model_name)
                self.assertEqual(group_values['total_count'], exp_total)
                self.assertEqual(group_values['today_count'], exp_today)
                self.assertEqual(group_values['planned_count'], exp_planned)
                self.assertEqual(group_values['overdue_count'], exp_overdue)
                self.assertEqual(group_values['domain'], exp_domain)

        # check search results with removed records
        self.env.invalidate_all()
        test_with_removed = self.env['mail.activity'].sudo().search([
            ('id', 'in', self.test_activities.ids),
            ('res_model', '=', self.test_lead_records._name),
        ])
        self.assertEqual(len(test_with_removed), 4, 'Without ACL check, activities linked to removed records are kept')

        self.env.invalidate_all()
        test_with_removed_as_admin = self.env['mail.activity'].with_user(self.user_admin).search([
            ('id', 'in', self.test_activities.ids),
            ('res_model', '=', self.test_lead_records._name),
        ])
        self.assertEqual(len(test_with_removed_as_admin), 3, 'With ACL check, activities linked to removed records are not kept is not assigned to the user')

        self.env.invalidate_all()
        # interestingly, has_access('read') works, but reading fails (see below). To check with ORM.
        # self.assertFalse(
        #     self.test_activities_removed.with_user(self.user_admin).has_access('read'),
        #     'No access to an activity linked to someone and whose record has been removed '
        #     '(considered as no access to record); and should not crash (no MissingError)'
        # )
        with self.assertRaises(exceptions.AccessError):  # should not raise a MissingError
            self.test_activities_removed.with_user(self.user_admin).read(['summary'])

        self.env.invalidate_all()
        test_with_removed = self.env['mail.activity'].search([
            ('id', 'in', self.test_activities.ids),
            ('res_model', '=', self.test_lead_records._name),
        ])
        self.assertEqual(len(test_with_removed), 4, 'Even with ACL check, activities linked to removed records are kept if assigned to the user (see odoo/odoo#112126)')

        # if not assigned -> should filter out
        self.env.invalidate_all()
        self.env.transaction.invalidate_access_cache()
        self.test_activities_removed.write({'user_id': self.user_admin.id})
        test_with_removed = self.env['mail.activity'].search([
            ('id', 'in', self.test_activities.ids),
            ('res_model', '=', self.test_lead_records._name),
        ])
        self.assertEqual(len(test_with_removed), 3, 'With ACL check, activities linked to removed records are not kept if assigned to the another user')
        self.test_activities_removed.write({'user_id': self.user_employee.id})

        # be sure activities on removed records do not crash when managed, and that
        # lost attachments are removed as well
        self.env.invalidate_all()
        lead_activities = self.test_lead_activities.with_user(self.user_employee)
        lead_act_attachments = self.lead_act_attachments.with_user(self.user_employee)
        self.assertEqual(len(lead_activities), 4, 'Simulate UI where activities are still displayed even if record removed')
        self.assertEqual(len(lead_act_attachments), 4, 'Simulate UI where activities are still displayed even if record removed')
        messages = lead_activities._action_done()
        self.assertEqual(len(messages), 3, 'Should have posted one message / live record')
        self.assertEqual(lead_activities.exists(), lead_activities - self.test_activities_removed, 'Mark done should unlink activities linked to removed records')
        self.assertEqual(lead_activities.exists().mapped('active'), [False] * 3)
        self.assertEqual(
            set(lead_act_attachments.exists().mapped('res_id')), set(messages.ids),
            'Mark done should clean up attachments linked to removed record, and linked other attachments to messages')
        self.assertEqual(
            set(lead_act_attachments.exists().mapped('res_model')), set(['mail.message'] * 2))

    @users("employee")
    def test_systray_activities_to_assign_count(self):
        """ Check that the 'to assign' counter correctly counts unassigned activities targeting the user's roles. """
        self.authenticate(self.user_employee.login, self.user_employee.login)
        with freeze_time(self.dt_reference):
            store_data = self.make_jsonrpc_request("/mail/store", {"fetch_params": ["systray_get_activities"]}).get('Store', {})
        self.assertEqual(store_data.get('activities_to_assign_count'), 1)
        self.test_role_only_activities[0].write({'user_id': self.user_employee.id})
        with freeze_time(self.dt_reference):
            store_data = self.make_jsonrpc_request("/mail/store", {"fetch_params": ["systray_get_activities"]}).get('Store', {})
        self.assertEqual(store_data.get('activities_to_assign_count'), 0)

    @users("employee")
    def test_systray_activities_multi_company(self):
        """ Explicitly check MC support, as well as allowed_company_ids, that
        limits visible records in a given session, should impact systray activities. """
        self.user_employee.write({'company_ids': [(4, self.company_2.id)]})

        self.authenticate(self.user_employee.login, self.user_employee.login)
        with freeze_time(self.dt_reference):
            groups_data = self.make_jsonrpc_request("/mail/store", {"fetch_params": ["systray_get_activities"]}).get('Store', {}).get('activity_groups', [])

        for model_name, msg, (exp_total, exp_today, exp_planned, exp_overdue) in [
            ('mail.activity', 'Non accessible: deleted', (1, 1, 2, 0)),
            (self.test_record._name, 'Archiving removes activities', (1, 1, 1, 0)),
            (self.test_lead_records._name, 'Accessible (MC with all companies)', (1, 1, 2, 0)),
        ]:
            with self.subTest(model_name=model_name, msg=msg):
                group_values = next(values for values in groups_data if values['model'] == model_name)
                self.assertEqual(group_values['total_count'], exp_total)
                self.assertEqual(group_values['today_count'], exp_today)
                self.assertEqual(group_values['planned_count'], exp_planned)
                self.assertEqual(group_values['overdue_count'], exp_overdue)
                if model_name == 'mail.activity':  # for mail.activity, there is a key with activities we can check
                    self.assertEqual(sorted(group_values['activity_ids']), sorted((self.test_activities_removed + self.test_activities_free).ids))

        # when allowed companies restrict visible records, linked activities are
        # removed from systray, considering you have to log into the right company
        # to see them (change in 18+)
        with freeze_time(self.dt_reference):
            groups_data = self.make_jsonrpc_request("/mail/store", {
                "fetch_params": ["systray_get_activities"],
                "context": {"allowed_company_ids": self.company_admin.ids},
            }).get('Store', {}).get('activity_groups', [])

        for model_name, msg, (exp_total, exp_today, exp_planned, exp_overdue) in [
            ('mail.activity', 'Non accessible: deleted (MC ignored, stripped out like inaccessible records)', (1, 1, 2, 0)),
            (self.test_record._name, 'Archiving removes activities', (1, 1, 1, 0)),
            (self.test_lead_records._name, 'Accessible', (1, 1, 1, 0)),
        ]:
            with self.subTest(model_name=model_name, msg=msg):
                group_values = next(values for values in groups_data if values['model'] == model_name)
                self.assertEqual(group_values['total_count'], exp_total)
                self.assertEqual(group_values['today_count'], exp_today)
                self.assertEqual(group_values['planned_count'], exp_planned)
                self.assertEqual(group_values['overdue_count'], exp_overdue)
                if model_name == 'mail.activity':  # for mail.activity, there is a key with activities we can check
                    self.assertEqual(sorted(group_values['activity_ids']), sorted((self.test_activities_removed + self.test_activities_free).ids))

        # now not having accessible to company 2 records: tread like forbidden
        self.user_employee.write({'company_ids': [(3, self.company_2.id)]})
        with freeze_time(self.dt_reference):
            groups_data = self.make_jsonrpc_request("/mail/store", {
                "fetch_params": ["systray_get_activities"],
                "context": {"allowed_company_ids": self.company_admin.ids},
            }).get('Store', {}).get('activity_groups', [])

        for model_name, msg, (exp_total, exp_today, exp_planned, exp_overdue) in [
            ('mail.activity', 'Non accessible: deleted + company error managed like forbidden record', (1, 1, 3, 0)),
            (self.test_record._name, 'Archiving removes activities', (1, 1, 1, 0)),
            (self.test_lead_records._name, 'Accessible', (1, 1, 1, 0)),
        ]:
            with self.subTest(model_name=model_name, msg=msg):
                group_values = next(values for values in groups_data if values['model'] == model_name)
                self.assertEqual(group_values['total_count'], exp_total)
                self.assertEqual(group_values['today_count'], exp_today)
                self.assertEqual(group_values['planned_count'], exp_planned)
                self.assertEqual(group_values['overdue_count'], exp_overdue)
                if model_name == 'mail.activity':  # for mail.activity, there is a key with activities we can check
                    self.assertEqual(sorted(group_values['activity_ids']), sorted((self.test_activities_removed + self.test_activities_company_2 + self.test_activities_free).ids))


@tests.tagged('mail_activity')
@freeze_time("2024-01-01 09:00:00")
class TestActivitySystrayBusNotify(TestActivityCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_employee_2 = cls.user_employee.copy(default={'login': 'employee_2', 'email': 'user_employee_2@test.lan'})

        cls.activity_vals = [
            {
                'res_model_id': cls.env['ir.model']._get_id(cls.test_record._name),
                'res_id': cls.test_record.id,
                'date_deadline': dt,
                'user_id': cls.user_employee.id,
                'role_id': cls.test_role_1.id,
            } | extra
            for dt, extra in zip(
                (datetime(2023, 12, 31, 15, 0, 0), datetime(2023, 12, 31, 15, 0, 0), datetime(2024, 1, 1, 15, 0, 0), datetime(2024, 1, 2, 15, 0, 0)),
                ({'active': False}, {}, {}, {}),
            )
        ]

    @users('employee')
    def test_notify_create_unlink_activities(self):
        """Check creating and unlinking activities notifies of the change in 'to be done' activity count per user."""
        for user in self.env.user + self.user_employee_2:
            user_activity_vals = [vals | {'user_id': user.id} for vals in self.activity_vals]
            with self.assertBus(BusResult(user, "mail.activity/updated", {"activity_created": True, "count_diff": 2})):
                activities = self.env['mail.activity'].create(user_activity_vals)
            with self.assertBus(BusResult(user, "mail.activity/updated", {"activity_deleted": True, "count_diff": -2})):
                activities.unlink()

    @users('employee')
    def test_notify_unlink_activity_in_user_timezone(self):
        """Unlink uses the responsible's date, not the deleting user's date."""
        self.env.user.tz = 'UTC'
        self.user_employee_2.tz = 'Asia/Tokyo'
        activity_vals = self.activity_vals[2] | {
            'date_deadline': date(2024, 1, 2),
            'user_id': self.user_employee_2.id,
        }
        with freeze_time("2024-01-01 15:30:00"):
            with self.assertBus(BusResult(self.user_employee_2, "mail.activity/updated", {"activity_created": True, "count_diff": 1})):
                activity = self.env['mail.activity'].with_user(self.user_employee_2).create(activity_vals)
            with self.assertBus(BusResult(self.user_employee_2, "mail.activity/updated", {"activity_deleted": True, "count_diff": -1})):
                activity.with_user(self.env.user).unlink()

    @users('employee')
    def test_notify_create_write_unlink_mixed_user_timezones(self):
        """All notifications use each responsible's date in a mixed batch."""
        self.env.user.tz = 'UTC'
        self.user_employee_2.tz = 'Asia/Tokyo'
        activity_vals = [
            self.activity_vals[2] | {
                'date_deadline': date(2024, 1, 2),
                'user_id': user.id,
            }
            for user in self.user_employee_2 + self.env.user
        ]
        with freeze_time("2024-01-01 15:30:00"):
            with self.assertBus(BusResult(self.user_employee_2, "mail.activity/updated", {"activity_created": True, "count_diff": 1})):
                activities = self.env['mail.activity'].create(activity_vals)
            with self.assertBus(BusResult(self.user_employee_2, "mail.activity/updated", {"activity_deleted": True, "count_diff": -1})):
                activities.write({'date_deadline': date(2024, 1, 3)})
            with self.assertBus(BusResult(self.user_employee_2, "mail.activity/updated", {"activity_created": True, "count_diff": 1})):
                activities.write({'date_deadline': date(2024, 1, 2)})
            with self.assertBus(BusResult(self.user_employee_2, "mail.activity/updated", {"activity_deleted": True, "count_diff": -1})):
                activities.unlink()

    @users('employee')
    def test_notify_activity_behind_utc(self):
        """A future local activity is not counted when deleted by a UTC user."""
        self.env.user.tz = 'UTC'
        self.user_employee_2.tz = 'America/Los_Angeles'
        activity_vals = self.activity_vals[2] | {
            'date_deadline': date(2024, 1, 2),
            'user_id': self.user_employee_2.id,
        }
        with freeze_time("2024-01-02 07:30:00"):
            with self.assertBus([]):
                activity = self.env['mail.activity'].with_user(self.user_employee_2).create(activity_vals)
                activity.with_user(self.env.user).unlink()

    @users('employee')
    def test_notify_role_only_activities(self):
        """Check that creating or unlinking an activity assigned only to a role does not trigger user-specific bus notifications."""
        role_activity_vals = [
            vals | {'user_id': False, 'role_id': self.test_role_1.id}
            for vals in self.activity_vals
        ]
        with self.assertBus([]):
            activities = self.env['mail.activity'].create(role_activity_vals)
        with self.assertBus([]):
            activities.unlink()

    @users('employee')
    def test_notify_update_activities(self):
        def format_notif(user, count_diff):
            return BusResult(
                user,
                "mail.activity/updated",
                {"count_diff": count_diff} | ({"activity_created": True} if count_diff > 0 else {"activity_deleted": True}),
            )

        cases = [
            # added to counter for employee 2, removed from counter for current employee
            ({'user_id': self.user_employee_2.id}, [format_notif(self.user_employee, -2), format_notif(self.user_employee_2, 2)]),
            ({'user_id': self.user_employee_2.id, 'date_deadline': datetime(2023, 12, 31, 15, 0, 0), 'active': True}, [format_notif(self.user_employee, -2), format_notif(self.user_employee_2, 4)]),
            # just notify
            ({'date_deadline': datetime(2024, 1, 2, 15, 0, 0)}, [format_notif(self.user_employee, -2)]),  # everything is in the future -> all removed from counter
            ({'date_deadline': datetime(2023, 12, 31, 15, 0, 0)}, [format_notif(self.user_employee, 1)]),  # everything is in the past -> the one from the future is added
            ({'active': False}, [format_notif(self.user_employee, -2)]),  # everything is archived -> all removed from counter
            ({'active': True}, [format_notif(self.user_employee, 1)]),  # the archived one is unarchived -> added to counter
            ({}, []),  # no "to be done" count change -> no notif
            ([{'date_deadline': datetime(2024, 1, 2, 15, 0, 0), 'active': True}, {}, {}, {}], []),  # no change in "todo" count -> no notif
        ]
        for write_vals, expected_notifications in cases:
            with self.subTest(vals=write_vals):
                _past_archived, _past_active, _today, _tomorrow = activities = self.env['mail.activity'].create(self.activity_vals)
                with self.assertBus(expected_notifications):
                    if isinstance(write_vals, list):
                        for activity, vals in zip(activities, write_vals):
                            activity.write(vals)
                    else:
                        activities.write(write_vals)
                activities.unlink()


@tests.tagged('mail_activity')
class TestActivityViewHelpers(TestActivityCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.type_todo = cls.env.ref('test_mail.mail_act_test_todo')
        cls.type_call = cls.env.ref('test_mail.mail_act_test_call')
        cls.type_upload = cls.env.ref('test_mail.mail_act_test_upload_document')

        cls.user_employee_2 = mail_new_test_user(
            cls.env,
            name='Employee2',
            login='employee2',
        )
        cls.attachment_1, cls.attachment_2 = cls.env['ir.attachment'].create([{
            'name': f"Uploaded doc_{idx + 1}",
            'raw': b'bar',
            'res_model': cls.test_record_2._name,
            'res_id': cls.test_record_2.id,
        } for idx in range(2)])
        cls.user_employee.tz = cls.user_admin.tz

    @freeze_time("2023-10-18 06:00:00")
    def test_get_activity_data(self):
        get_activity_data = self.env['mail.activity'].get_activity_data

        with self.with_user('employee'):
            test_record, test_record_2 = self.env['mail.test.activity'].browse(
                (self.test_record + self.test_record_2).ids
            )
            now_utc = datetime.now(UTC)
            now_user = now_utc.astimezone(ZoneInfo(self.env.user.tz or 'UTC'))
            today_user = now_user.date()

            for days, user_id, role_id in (
                (-1, self.user_employee_2, self.env['res.role']),   # Overdue: user only
                (0, self.user_employee, self.test_role_1),          # Today: user + role
                (1, self.env['res.users'], self.test_role_2),       # Planned: role only
            ):
                test_record.activity_schedule(
                    'test_mail.mail_act_test_upload_document',
                    today_user + relativedelta(days=days),
                    user_id=user_id.id,
                    role_id=role_id.id)
            for days, user_id, role_id in (
                (-2, self.user_admin, self.env['res.role']),         # Done
                (0, self.user_employee, self.env['res.role']),       # Done
                (2, self.user_employee_2, self.env['res.role']),     # Ongoing: user only
                (3, self.user_admin, self.env['res.role']),          # Ongoing: user only
                (4, self.env['res.users'], self.env['res.role']),    # Ongoing: neither
                (5, self.env['res.users'], self.test_role_1),        # Ongoing: role only
                (6, self.user_employee_2, self.test_role_1),         # Ongoing: user + role
            ):
                test_record_2.activity_schedule(
                    'test_mail.mail_act_test_upload_document',
                    today_user + relativedelta(days=days),
                    user_id=user_id.id,
                    role_id=role_id.id)
            record_activities = test_record.activity_ids
            record_2_activities = test_record_2.activity_ids
            record_2_activities[0].action_feedback(feedback='Done', attachment_ids=self.attachment_1.ids)
            record_2_activities[1].action_feedback(feedback='Done', attachment_ids=self.attachment_2.ids)

            # Check get activity data
            activity_data = get_activity_data('mail.test.activity', None, fetch_done=True)
            self.assertEqual(activity_data['activity_res_ids'], [test_record.id, test_record_2.id])
            self.assertDictEqual(
                next((t for t in activity_data['activity_types'] if t['id'] == self.type_upload.id), {}),
                {
                    'id': self.type_upload.id,
                    'name': 'Document',
                    'template_ids': [],
                })

            grouped = activity_data['grouped_activities'][test_record.id][self.type_upload.id]
            grouped['ids'] = set(grouped['ids'])  # ids order doesn't matter
            self.assertDictEqual(grouped, {
                'state': 'overdue',
                'count_by_state': {'overdue': 1, 'planned': 1, 'today': 1},
                'ids': set(record_activities.ids),
                'reporting_date': record_activities[0].date_deadline,
                'user_assigned_ids': record_activities.user_id.ids,
                'role_to_assign_ids': [self.test_role_2.id],
                'summaries': [act.summary for act in record_activities],
            })

            grouped = activity_data['grouped_activities'][test_record_2.id][self.type_upload.id]
            grouped['ids'] = set(grouped['ids'])
            self.assertDictEqual(grouped, {
                'state': 'planned',
                'count_by_state': {'done': 2, 'planned': 5},  # free user or role only is planned
                'ids': set(record_2_activities.ids),
                'reporting_date': record_2_activities[2].date_deadline,
                'user_assigned_ids': record_2_activities[2:].user_id.ids,
                'role_to_assign_ids': [self.test_role_1.id],
                'attachments_info': {
                    'count': 2, 'most_recent_id': self.attachment_2.id, 'most_recent_name': 'Uploaded doc_2'},
                'summaries': [act.summary for act in record_2_activities],
            })

            # Mark all first record activities as "done" and check activity data
            record_activities.action_feedback(feedback='Done', attachment_ids=self.attachment_1.ids)
            self.assertEqual(record_activities[2].date_done, date.today())  # Thanks to freeze_time
            activity_data = get_activity_data('mail.test.activity', None, fetch_done=True)
            grouped = activity_data['grouped_activities'][test_record.id][self.type_upload.id]
            grouped['ids'] = set(grouped['ids'])
            self.assertDictEqual(grouped, {
                'state': 'done',
                'count_by_state': {'done': 3},
                'ids': set(record_activities.ids),
                'reporting_date': record_activities[2].date_done,
                'user_assigned_ids': [],
                'role_to_assign_ids': [],
                'attachments_info': {
                    'count': 1,  # 1 instead of 3 because all attachments are the same one
                    'most_recent_id': self.attachment_1.id,
                    'most_recent_name': self.attachment_1.name,
                },
                'summaries': [act.summary for act in record_activities],
            })
            self.assertEqual(activity_data['activity_res_ids'], [test_record_2.id, test_record.id])

            # Check filters (domain, pagination and fetch_done)
            self.assertEqual(
                get_activity_data('mail.test.activity', domain=[('id', 'in', test_record.ids)],
                                  fetch_done=True)['activity_res_ids'],
                [test_record.id])
            self.assertEqual(get_activity_data('mail.test.activity', None, fetch_done=False)['activity_res_ids'],
                             [test_record_2.id])
            # Note that the records are ordered by ids not by deadline (so we get the "wrong" order)
            self.assertEqual(
                get_activity_data('mail.test.activity', None, offset=1, fetch_done=True)['activity_res_ids'],
                [test_record_2.id])
            self.assertEqual(
                get_activity_data('mail.test.activity', None, limit=1, fetch_done=True)['activity_res_ids'],
                [test_record.id])

            # Unarchiving activities should restore the activity
            record_activities.action_unarchive()
            self.assertFalse(any(act.date_done for act in record_activities))
            self.assertTrue(all(act.date_deadline for act in record_activities))
            activity_data = get_activity_data('mail.test.activity', None, fetch_done=True)
            grouped = activity_data['grouped_activities'][test_record.id][self.type_upload.id]
            self.assertEqual(grouped['state'], 'overdue')
            self.assertEqual(grouped['count_by_state'], {'overdue': 1, 'planned': 1, 'today': 1})
            self.assertEqual(grouped['reporting_date'], record_activities[0].date_deadline)
            self.assertEqual(activity_data['activity_res_ids'], [test_record.id, test_record_2.id])
            grouped['ids'] = set(grouped['ids'])
            self.assertDictEqual(grouped, {
                'state': 'overdue',
                'count_by_state': {'overdue': 1, 'planned': 1, 'today': 1},
                'ids': set(record_activities.ids),
                'reporting_date': record_activities[0].date_deadline,
                'user_assigned_ids': record_activities.user_id.ids,
                'role_to_assign_ids': [self.test_role_2.id],
                'summaries': [act.summary for act in record_activities],
            })


@tests.tagged('post_install', '-at_install')
class TestTours(HttpCase):

    def test_activity_view_data_with_offset(self):
        self.patch(MailTestActivity, '_order', 'date desc, id desc')
        MailTestActivityModel = self.env['mail.test.activity']
        MailTestActivityCtx = MailTestActivityModel.with_context({"lang": "en_US"})
        MailTestActivityModel.create({
            'date': '2021-05-02',
            'name': "Task 1",
        }).activity_schedule(
            'test_mail.mail_act_test_todo',
            summary="Activity 1",
            date_deadline=fields.Date.context_today(MailTestActivityCtx) - timedelta(days=7),
            user_id=self.env.uid,
        )
        MailTestActivityModel.create({
            'date': '2021-05-16',
            'name': "Task 1 without activity",
        })
        MailTestActivityModel.create({
            'date': '2021-05-09',
            'name': "Task 2",
        }).activity_schedule(
            'test_mail.mail_act_test_todo',
            summary="Activity 2",
            date_deadline=fields.Date.context_today(MailTestActivityCtx),
            user_id=self.env.uid,
        )
        MailTestActivityModel.create({
            'date': '2021-05-16',
            'name': "Task 3",
        }).activity_schedule(
            'test_mail.mail_act_test_todo',
            summary="Activity 3",
            date_deadline=fields.Date.context_today(MailTestActivityCtx) + timedelta(days=7),
            user_id=self.env.uid,
        )
        MailTestActivityModel.create({
            'date': '2021-05-16',
            'name': "Task 2 without activity",
        })

        self.env["ir.ui.view"].create({
            "name": "Test Activity View",
            "model": "mail.test.activity",
            "type": 'activity',
            "arch": """
                <activity string="OrderedMailTestActivity">
                    <templates>
                        <div t-name="activity-box">
                            <field name="name"/>
                        </div>
                    </templates>
                </activity>
            """,
        })
        self.start_tour("/odoo?debug=1", "mail_activity_view_tour", login="admin")
