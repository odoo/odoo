# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, date
from dateutil.relativedelta import relativedelta
from freezegun import freeze_time
from markupsafe import Markup

from odoo import fields
from odoo.tools import format_time
from odoo.tests import Form, tagged
from odoo.tests.common import new_test_user
from odoo.addons.base.tests.test_ir_cron import CronMixinCase
from odoo.addons.bus.tests.common import BusResult
from odoo.addons.mail.tests.common import MailCase


class CalendarMailCommon(MailCase, CronMixinCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # give default values for all email aliases and domain
        cls._init_mail_gateway()
        cls._init_mail_servers()

        cls.test_alias = cls.env['mail.alias'].create({
            'alias_domain_id': cls.mail_alias_domain.id,
            'alias_model_id': cls.env['ir.model']._get_id('calendar.event'),
            'alias_name': 'test.alias.event',
        })
        cls.event = cls.env['calendar.event'].create({
            'name': "Doom's day",
            'start': datetime(2019, 10, 25, 8, 0),
            'stop': datetime(2019, 10, 27, 18, 0),
        })
        cls.user = new_test_user(
            cls.env,
            'xav',
            email='em@il.com',
            notification_type='inbox',
        )
        cls.user_employee_2 = new_test_user(
            cls.env,
            email='employee.2@test.mycompany.com',
            groups='base.group_user,base.group_partner_manager',
            login='employee.2@test.mycompany.com',
            notification_type='email',
        )
        cls.user_admin = cls.env.ref('base.user_admin')
        cls.user_root = cls.env.ref('base.user_root')

        cls.customers = cls.env['res.partner'].create([
            {
                'email': 'test.customer@example.com',
                'name': 'Customer Email',
            }, {
                'email': 'wrong',
                'name': 'Wrong Email',
            }, {
                'email': f'"Alias Customer" <{cls.test_alias.alias_full_name}>',
                'name': 'Alias Email',
            },
        ])


@tagged('post_install', '-at_install', 'mail_flow')
class TestCalendarMail(CalendarMailCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_employee = cls.user
        cls.test_template_event = cls.env['mail.template'].with_user(cls.user_admin).create({
            'auto_delete': True,
            'body_html': '<p>Hello <t t-out="object.partner_id.name"/></p>',
            'email_from': '{{ object.user_id.email_formatted or user.email_formatted or "" }}',
            'model_id': cls.env['ir.model']._get_id('calendar.event'),
            'name': 'Test Event Template',
            'subject': 'Test {{ object.name }}',
            'use_default_to': True,
        })
        cls.event.write({
            'partner_ids': [(4, p.id) for p in cls.user_employee_2.partner_id + cls.customers],
        })

    def test_assert_initial_values(self):
        self.assertFalse(self.event.message_partner_ids)
        self.assertEqual(self.event.partner_ids, self.user_employee_2.partner_id + self.customers)
        self.assertEqual(self.event.user_id, self.user_root)

    def test_event_date_updated_attendee_timezone(self):
        """The "Date updated" email shows the new time of the meeting in the
        timezone of the attendee, not in the one of the user who moved it."""
        self.user_admin.write({'email': 'admin@test.example.com', 'tz': 'Europe/Brussels'})
        customer = self.customers[0]
        customer.tz = 'America/New_York'
        with freeze_time('2022-07-01 10:00:00'), self.mock_mail_gateway(mail_unlink_sent=False):
            event = self.env['calendar.event'].with_user(self.user_admin).create({
                'name': 'Late call',
                'start': datetime(2022, 7, 6, 14, 0),
                'stop': datetime(2022, 7, 6, 15, 0),
                'partner_ids': [(4, customer.id)],
            })
            # 02:00 UTC: 10:00 PM on July 6th in New York, 04:00 AM on July 7th in Brussels
            event.write({
                'start': datetime(2022, 7, 7, 2, 0),
                'stop': datetime(2022, 7, 7, 3, 0),
            })
        self.assertMailMail(
            customer, 'sent',
            author=self.user_admin.partner_id,
            content='07/06/2022 at (10:00 PM To 11:00 PM) (America/New_York)',
            fields_values={'subject': 'Late call: Date updated'},
        )

    def test_event_get_default_recipients(self):
        event = self.event.with_user(self.user_employee)
        defaults = event._message_get_default_recipients()
        self.assertDictEqual(
            defaults[event.id],
            {'email_cc': '', 'email_to': '', 'partner_ids': (self.customers[0] + self.user_employee_2.partner_id).ids},
            'Correctly filters out robodoo and aliases'
        )

    def test_event_get_suggested_recipients(self):
        event = self.event.with_user(self.user_employee)
        suggested = event._message_get_suggested_recipients()
        self.assertListEqual(suggested, [
            {
                'create_values': {},
                'email': self.customers[0].email_normalized,
                'name': self.customers[0].name,
                'partner_id': self.customers[0].id,
                'recipient_type': 'to',
            }, {  # wrong email suggested, can be corrected ?
                'create_values': {},
                'email': self.customers[1].email_normalized,
                'name': self.customers[1].name,
                'partner_id': self.customers[1].id,
                'recipient_type': 'to',
            }, {
                'create_values': {},
                'email': self.user_employee_2.partner_id.email_normalized,
                'name': self.user_employee_2.partner_id.name,
                'partner_id': self.user_employee_2.partner_id.id,
                'recipient_type': 'to',
            },
        ], 'Correctly filters out robodoo and aliases')

    def test_event_template(self):
        event, template = self.event.with_user(self.user_employee), self.test_template_event.with_user(self.user_employee)
        message = event.message_post_with_source(
            template,
            message_type='comment',
            subtype_id=self.env.ref('mail.mt_comment').id,
        )
        self.assertEqual(
            message.notified_partner_ids, self.customers[0] + self.customers[1] + self.user_employee_2.partner_id,
            'Matches suggested recipients',
        )


@tagged('post_install', '-at_install', 'mail_flow')
class TestEventNotifications(CalendarMailCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.user.partner_id

    def test_assert_initial_values(self):
        self.assertFalse(self.event.partner_ids)

    @freeze_time('2018')  # class event has hardcoded dates
    def test_message_invite(self):
        self.env['ir.config_parameter'].sudo().set_int('mail.mail_force_send_limit', 100)
        with self.assertSinglePostNotifications([{'partner': self.partner, 'type': 'inbox'}], {
            'message_type': 'user_notification',
            'subtype': 'mail.mt_note',
        }):
            self.event.partner_ids = self.partner

        # remove custom threshold, sends immediately instead of queuing
        email_partner = self.env['res.partner'].create({'name': 'bob invitee', 'email': 'bob.invitee@test.lan'})
        with self.mock_mail_gateway(mail_unlink_sent=False):
            self.event.partner_ids += email_partner
        self.assertMailMail(email_partner, 'sent', author=self.env.ref('base.partner_root'))

    def test_message_invite_allday(self):
        with self.assertSinglePostNotifications([{'partner': self.partner, 'type': 'inbox'}], {
            'message_type': 'user_notification',
            'subtype': 'mail.mt_note',
        }):
            self.env['calendar.event'].with_context(mail_create_nolog=True).create([{
                'name': 'Meeting',
                'allday': True,
                'start_date': fields.Date.today() + relativedelta(days=7),
                'stop_date': fields.Date.today() + relativedelta(days=8),
                'partner_ids': [(4, self.partner.id)],
            }])

    @freeze_time('2018')  # class event has hardcoded dates
    def test_message_invite_email_notif_mass_queued(self):
        """Check that more than 20 notified attendees means mails are queued."""
        self.env['ir.config_parameter'].sudo().set_int('mail.mail_force_send_limit', 100)
        additional_attendees = self.env['res.partner'].create([{
            'name': f'test{n}',
            'email': f'test{n}@example.com'} for n in range(101)])
        with self.mock_mail_gateway(mail_unlink_sent=False), self.mock_mail_app():
            self.event.partner_ids = additional_attendees

        self.assertNotified(
            self._new_msgs,
            [{
                'is_read': True,
                'partner': partner,
                'type': 'email',
            } for partner in additional_attendees],
        )

    def test_message_invite_self(self):
        with self.assertNoNotifications():
            self.event.with_user(self.user).partner_ids = self.partner

    def test_message_inactive_invite(self):
        self.event.active = False
        with self.assertNoNotifications():
            self.event.partner_ids = self.partner

    def test_message_set_inactive_invite(self):
        self.event.active = False
        with self.assertNoNotifications():
            self.event.write({
                'partner_ids': [(4, self.partner.id)],
                'active': False,
            })

    def test_message_datetime_changed(self):
        self.event.partner_ids = self.partner
        "Invitation to Presentation of the new Calendar"
        with self.assertSinglePostNotifications([{'partner': self.partner, 'type': 'inbox'}], {
            'message_type': 'user_notification',
            'subtype': 'mail.mt_note',
        }):
            self.event.start = fields.Datetime.now() + relativedelta(days=1)

    @freeze_time('2018')  # class event has hardcoded dates
    def test_message_datetime_changed_with_activity(self):
        self.env['mail.activity'].create({
            'activity_type_id': self.env.ref('mail.mail_activity_data_meeting').id,
            'calendar_event_id': self.event.id,
            'res_model_id': self.env['ir.model']._get_id('res.partner'),
            'res_id': self.customers[0].id,
        })
        self.event.partner_ids = self.partner

        with self.assertSinglePostNotifications([{'partner': self.partner, 'type': 'inbox'}], {
            'message_type': 'user_notification',
            'subtype': 'mail.mt_note',
        }):
            self.event.start = fields.Datetime.now() + relativedelta(days=1)

    def test_message_date_changed(self):
        self.event.write({
            'allday': True,
            'start_date': fields.Date.today() + relativedelta(days=7),
            'stop_date': fields.Date.today() + relativedelta(days=8),
        })
        self.event.partner_ids = self.partner
        with self.assertSinglePostNotifications([{'partner': self.partner, 'type': 'inbox'}], {
            'message_type': 'user_notification',
            'subtype': 'mail.mt_note',
        }):
            self.event.start_date += relativedelta(days=-1)

    def test_message_date_changed_past(self):
        self.event.write({
            'allday': True,
            'start_date': fields.Date.today(),
            'stop_date': fields.Date.today() + relativedelta(days=1),
        })
        self.event.partner_ids = self.partner
        with self.assertNoNotifications():
            self.event.write({'start': date(2019, 1, 1)})

    def test_message_set_inactive_date_changed(self):
        self.event.write({
            'allday': True,
            'start_date': date(2019, 10, 15),
            'stop_date': date(2019, 10, 15),
        })
        self.event.partner_ids = self.partner
        with self.assertNoNotifications():
            self.event.write({
                'start_date': self.event.start_date - relativedelta(days=1),
                'active': False,
            })

    def test_message_inactive_date_changed(self):
        self.event.write({
            'allday': True,
            'start_date': date(2019, 10, 15),
            'stop_date': date(2019, 10, 15),
            'active': False,
        })
        self.event.partner_ids = self.partner
        with self.assertNoNotifications():
            self.event.start_date += relativedelta(days=-1)

    @freeze_time('2018')  # class event has hardcoded dates
    def test_message_add_and_date_changed(self):
        self.event.partner_ids -= self.partner
        with self.assertSinglePostNotifications([{'partner': self.partner, 'type': 'inbox'}], {
            'message_type': 'user_notification',
            'subtype': 'mail.mt_note',
        }):
            self.event.write({
                'start': self.event.start - relativedelta(days=1),
                'partner_ids': [(4, self.partner.id)],
            })

    def test_bus_notif(self):
        alarm = self.env['calendar.alarm'].create({
            'name': 'Alarm',
            'alarm_type': 'notification',
            'interval': 'minutes',
            'duration': 30,
        })
        now = datetime(2019, 10, 25, 8, 0)

        def notifications():
            return [
                BusResult(
                    self.user,
                    "calendar.alarm",
                    [
                        {
                            "alarm_id": alarm.id,
                            "event_id": self.event.id,
                            "title": "Doom's day",
                            "message": Markup("<br/>%s - %s<br/>Online<br/>") % (
                                format_time(self.env, self.event.start, time_format="short"),
                                format_time(self.env, self.event.stop, time_format="short")
                            ),
                            "timer": 20 * 60,
                            "notify_at": fields.Datetime.to_string(now + relativedelta(minutes=20)),
                        },
                    ],
                ),
            ]

        with self.mock_datetime_and_now(now):
            with self.assertBus(notifications):
                self.partner.write({
                    'calendar_last_notif_ack': now
                })
                self.event.with_context(no_mail_to_attendees=True).write({
                    'start': now + relativedelta(minutes=50),
                    'stop': now + relativedelta(minutes=55),
                    'partner_ids': [(4, self.partner.id)],
                    'alarm_ids': [(6, 0, alarm.ids)]
                })

    def test_bus_notif_organizer(self):
        """Test that Admin user receives bus alarm notifications."""
        alarm = self.env['calendar.alarm'].create({
            'name': "Alarm",
            'alarm_type': "notification",
            'interval': "minutes",
            'duration': 30,
        })
        now = datetime(2019, 10, 25, 8, 0)
        admin_partner = self.user_admin.partner_id
        admin_partner.write({
            'calendar_last_notif_ack': now
        })
        event = self.env['calendar.event'].with_user(self.user_admin).with_context(no_mail_to_attendees=True).create({
            'name': "Admin Meeting",
            'start': now + relativedelta(minutes=50),
            'stop': now + relativedelta(minutes=55),
            'user_id': self.user_admin.id,
            'partner_ids': [fields.Command.set(admin_partner.ids)],
            'alarm_ids': [fields.Command.set([alarm.id])],
        })

        def notifications():
            return [
                BusResult(
                    self.user_admin,
                    "calendar.alarm",
                    [
                        {
                            "alarm_id": alarm.id,
                            "event_id": event.id,
                            "title": "Admin Meeting",
                            "message": Markup("<br/>%s - %s<br/>Online<br/>") % (
                                format_time(self.env, event.start, time_format="short"),
                                format_time(self.env, event.stop, time_format="short")
                            ),
                            "timer": 20 * 60,
                            "notify_at": fields.Datetime.to_string(now + relativedelta(minutes=20)),
                        },
                    ],
                ),
            ]

        with self.mock_datetime_and_now(now):
            with self.assertBus(notifications):
                event.with_context(no_mail_to_attendees=True).write({
                    'alarm_ids': [fields.Command.set([alarm.id])],
                })

    def test_email_alarm(self):
        now = fields.Datetime.now()
        with self.capture_triggers('calendar.ir_cron_scheduler_alarm') as capt:
            alarm = self.env['calendar.alarm'].with_user(self.user).create({
                'name': 'Alarm',
                'alarm_type': 'email',
                'interval': 'minutes',
                'duration': 20,
            })
            self.event.with_user(self.user).write({
                'name': 'test event',
                'start': now + relativedelta(minutes=15),
                'stop': now + relativedelta(minutes=18),
                'partner_ids': [fields.Command.link(self.partner.id)],
                'alarm_ids': [fields.Command.link(alarm.id)],
            })
            self.env.cr.flush()  # flush is required to make partner_ids be present in the event and create the triggers

        self.assertEqual(len(capt.records), 1)
        self.assertLessEqual(capt.records.call_at, now)
        with self.mock_datetime_and_now(now):
            self.env['calendar.alarm_manager'].with_context(lastcall=now - relativedelta(minutes=25))._send_reminder()
            self.env.flush_all()
            new_messages = self.env['mail.message'].search([('model', '=', 'calendar.event'), ('res_id', '=', self.event.id), ('subject', '=', 'test event - Reminder')])
            user_message = new_messages.filtered(lambda x: self.event.user_id.partner_id in x.partner_ids)
            self.assertTrue(user_message, "Organizer must receive a reminder")

    def test_email_alarm_recurrence(self):
        # test that only a single cron trigger is created for recurring events.
        # Once a notification has been sent, the next one should be created.
        # It prevent creating hunderds of cron trigger at event creation
        alarm = self.env['calendar.alarm'].create({
            'name': 'Alarm',
            'alarm_type': 'email',
            'interval': 'minutes',
            'duration': 1,
        })
        cron = self.env.ref('calendar.ir_cron_scheduler_alarm')
        cron.lastcall = False
        with self.capture_triggers('calendar.ir_cron_scheduler_alarm') as capt:
            with freeze_time('2022-04-13 10:00+0000'):
                now = fields.Datetime.now()
                self.env['calendar.event'].create({
                    'name': "Single Doom's day",
                    'start': now + relativedelta(minutes=15),
                    'stop': now + relativedelta(minutes=20),
                    'alarm_ids': [fields.Command.link(alarm.id)],
                })
                self.env.cr.flush()
                self.assertEqual(len(capt.records), 1)
        with self.capture_triggers('calendar.ir_cron_scheduler_alarm') as capt:
            with freeze_time('2022-04-13 10:00+0000'):
                self.env['calendar.event'].create({
                    'name': "Recurring Doom's day",
                    'start': now + relativedelta(minutes=15),
                    'stop': now + relativedelta(minutes=20),
                    'recurrency': True,
                    'rrule_type': 'monthly',
                    'month_by': 'date',
                    'day': 13,
                    'count': 5,
                    'alarm_ids': [fields.Command.link(alarm.id)],
                })
                self.env.cr.flush()
                self.assertEqual(len(capt.records), 1, "1 trigger should have been created for the whole recurrence")
                self.assertEqual(capt.records.call_at, datetime(2022, 4, 13, 10, 14))
                self.env['calendar.alarm_manager']._send_reminder()
                self.env.cr.flush()
                self.assertEqual(len(capt.records), 1)

            self.env['ir.cron.trigger'].search([('cron_id', '=', cron.id)]).unlink()

            with freeze_time('2022-05-16 10:00+0000'):
                self.env['calendar.alarm_manager']._send_reminder()
                self.env.cr.flush()
                self.assertEqual(capt.records.mapped('call_at'), [datetime(2022, 6, 13, 10, 14)])
                self.assertEqual(len(capt.records), 1, "1 more trigger should have been created")

        with self.capture_triggers('calendar.ir_cron_scheduler_alarm') as capt:
            with freeze_time('2022-04-13 10:00+0000'):
                now = fields.Datetime.now()
                self.env['calendar.event'].create({
                    'name': "Single Doom's day",
                    'start_date': now.date(),
                    'stop_date': now.date() + relativedelta(days=1),
                    'allday': True,
                    'alarm_ids': [fields.Command.link(alarm.id)],
                })
                self.env.cr.flush()
                self.assertEqual(len(capt.records), 1)

        with self.capture_triggers('calendar.ir_cron_scheduler_alarm') as capt:
            with freeze_time('2022-04-13 10:00+0000'):
                now = fields.Datetime.now()
                self.env['calendar.event'].create({
                    'name': "Single Doom's day",
                    'start_date': now.date(),
                    'stop_date': now.date() + relativedelta(days=1),
                    'allday': True,
                    'recurrency': True,
                    'rrule_type': 'monthly',
                    'month_by': 'date',
                    'day': 13,
                    'count': 5,
                    'alarm_ids': [fields.Command.link(alarm.id)],
                })
                self.env.cr.flush()
                self.assertEqual(len(capt.records), 1)

        with self.capture_triggers('calendar.ir_cron_scheduler_alarm') as capt:
            # Create alarm with one hour interval.
            alarm_hour = self.env['calendar.alarm'].create({
                'name': 'Alarm',
                'alarm_type': 'email',
                'interval': 'hours',
                'duration': 1,
            })
            # Create monthly recurrence, ensure the next alarm is set to the first event
            # and then one month later must be set one hour before to the last event.
            with freeze_time('2024-04-16 10:00+0000'):
                now = fields.Datetime.now()
                self.env['calendar.event'].create({
                    'name': "Single Doom's day",
                    'start': now + relativedelta(hours=2),
                    'stop': now + relativedelta(hours=3),
                    'recurrency': True,
                    'rrule_type': 'monthly',
                    'count': 2,
                    'day': 16,
                    'alarm_ids': [fields.Command.link(alarm_hour.id)],
                })
                self.env.cr.flush()
                # Ensure that there is only one alarm set, exactly for one hour previous the event.
                self.assertEqual(len(capt.records), 1, "Only one trigger must be created for the entire recurrence.")
                self.assertEqual(capt.records.mapped('call_at'), [datetime(2024, 4, 16, 11, 0)], "Alarm must be one hour before the first event.")

            self.env['ir.cron.trigger'].search([('cron_id', '=', cron.id)]).unlink()

            with freeze_time('2024-04-22 10:00+0000'):
                # The next alarm will be set through the next_date selection for the next event.
                # Ensure that there is only one alarm set, exactly for one hour previous the event.
                self.env['calendar.alarm_manager']._send_reminder()
                self.env.cr.flush()
                self.assertEqual(len(capt.records), 1, "Only one trigger must be created for the entire recurrence.")
                self.assertEqual(capt.records.mapped('call_at'), [datetime(2024, 5, 16, 11, 0)], "Alarm must be one hour before the second event.")

    def test_email_alarm_daily_recurrence(self):
        # test email alarm is sent correctly on daily recurrence
        alarm = self.env['calendar.alarm'].create({
            'name': 'Alarm',
            'alarm_type': 'email',
            'interval': 'minutes',
            'duration': 5,
        })
        cron = self.env.ref('calendar.ir_cron_scheduler_alarm')
        cron.lastcall = False
        with self.capture_triggers('calendar.ir_cron_scheduler_alarm') as capt:
            with freeze_time('2022-04-13 10:00+0000'):
                now = fields.Datetime.now()
                self.env['calendar.event'].create({
                    'name': "Recurring Event",
                    'start': now + relativedelta(minutes=15),
                    'stop': now + relativedelta(minutes=20),
                    'recurrency': True,
                    'rrule_type': 'daily',
                    'count': 3,
                    'alarm_ids': [fields.Command.link(alarm.id)],
                })
                self.env.cr.flush()
                self.assertEqual(len(capt.records), 1, "1 trigger should have been created for the whole recurrence (1)")
                self.assertEqual(capt.records.call_at, datetime(2022, 4, 13, 10, 10))

        with self.capture_triggers('calendar.ir_cron_scheduler_alarm') as capt:
            with freeze_time('2022-04-13 10:11+0000'):
                self.env['calendar.alarm_manager']._send_reminder()
                self.env.cr.flush()
                self.assertEqual(len(capt.records), 1)

        with self.capture_triggers('calendar.ir_cron_scheduler_alarm') as capt:
            with freeze_time('2022-04-14 10:11+0000'):
                # as done by the cron, only process the alarms since the last call
                self.env['calendar.alarm_manager'].with_context(lastcall=datetime(2022, 4, 13, 10, 11))._send_reminder()
                self.env.cr.flush()
                self.assertEqual(len(capt.records), 1, "1 trigger should have been created for the whole recurrence (2)")
                self.assertEqual(capt.records.call_at, datetime(2022, 4, 15, 10, 10))

    def test_email_alarm_recurrence_rescheduled_by_cron(self):
        """The reminder cron schedules the alarms of the next occurrence of the recurrence."""
        alarm, alarm_15 = self.env['calendar.alarm'].create([{
            'name': 'Alarm',
            'alarm_type': 'email',
            'interval': 'minutes',
            'duration': 5,
        }, {
            'name': 'Alarm 15',
            'alarm_type': 'email',
            'interval': 'minutes',
            'duration': 15,
        }])
        cron = self.env.ref('calendar.ir_cron_scheduler_alarm')
        cron.lastcall = False
        with freeze_time('2022-04-13 10:00+0000'):
            now = fields.Datetime.now()
            self.env['calendar.event'].create({
                'name': "Recurring Event",
                'start': now + relativedelta(minutes=20),
                'stop': now + relativedelta(minutes=25),
                'partner_ids': [fields.Command.link(self.customers[0].id)],
                'recurrency': True,
                'rrule_type': 'daily',
                'count': 3,
                'alarm_ids': (alarm + alarm_15).ids,
            })

        with self.capture_triggers('calendar.ir_cron_scheduler_alarm') as capt, \
                self.mock_mail_gateway(mail_unlink_sent=False), \
                self.enter_registry_test_mode(), \
                freeze_time('2022-04-13 10:06+0000'):
            cron.method_direct_trigger()
        self.assertMailMail(self.customers[0], 'sent', author=self.user_root.partner_id)
        self.assertEqual(capt.records.mapped('call_at'), [datetime(2022, 4, 14, 10, 5), datetime(2022, 4, 14, 10, 15)],
            "The alarms of the next occurrence should be scheduled")

        # the runner sets lastcall with the real database time, set it back in the frozen timeline
        cron.lastcall = datetime(2022, 4, 13, 10, 6)
        with self.capture_triggers('calendar.ir_cron_scheduler_alarm') as capt, \
                self.mock_mail_gateway(mail_unlink_sent=False), \
                self.enter_registry_test_mode(), \
                freeze_time('2022-04-13 10:16+0000'):
            cron.method_direct_trigger()
        self.assertEqual(len(self._new_mails), 1, "Only the 5 minutes alarm should be sent")
        self.assertMailMail(self.customers[0], 'sent', author=self.user_root.partner_id)
        # each alarm of an occurrence schedules the alarms of the next one again
        # this is accepted as a limitation for now as it has no functional impact
        self.assertEqual(capt.records.mapped('call_at'), [datetime(2022, 4, 14, 10, 5), datetime(2022, 4, 14, 10, 15)])

    def test_notification_event_timezone(self):
        """
            Check the domain that decides when calendar events should be notified to the user.
        """
        def search_event():
            return self.env['calendar.event'].search(self.env['res.users']._systray_get_calendar_event_domain())

        self.env.user.tz = 'Europe/Brussels' # UTC +1 15th November 2023
        events = self.env['calendar.event'].create([{
            'name': "Meeting",
            'start': datetime(2023, 11, 15, 18, 0), # 19:00
            'stop': datetime(2023, 11, 15, 19, 0),  # 20:00
        },
        {
            'name': "Tomorrow meeting",
            'start': datetime(2023, 11, 15, 23, 0),  # 00:00 next day
            'stop': datetime(2023, 11, 16, 0, 0),  # 01:00 next day
        }
        ])
        with freeze_time('2023-11-15 17:30:00'):    # 18:30 before event
            self.assertEqual(search_event(), events[0])
        with freeze_time('2023-11-15 18:00:00'):    # 19:00 during event
            self.assertEqual(search_event(), events[0])
        with freeze_time('2023-11-15 18:30:00'):    # 19:30 during event
            self.assertEqual(search_event(), events[0])
        with freeze_time('2023-11-15 19:00:00'):    # 20:00 during event
            self.assertEqual(search_event(), events[0])
        with freeze_time('2023-11-15 19:30:00'):    # 20:30 after event
            self.assertEqual(len(search_event()), 0)
        events.unlink()

        self.env.user.tz = 'America/Lima' # UTC -5 15th November 2023
        event = self.env['calendar.event'].create({
            'name': "Meeting",
            'start': datetime(2023, 11, 16, 0, 0), # 19:00 15th November
            'stop': datetime(2023, 11, 16, 1, 0),  # 20:00 15th November
        })
        with freeze_time('2023-11-15 23:30:00'):    # 18:30 before event
            self.assertEqual(search_event(), event)
        with freeze_time('2023-11-16 00:00:00'):    # 19:00 during event
            self.assertEqual(search_event(), event)
        with freeze_time('2023-11-16 00:30:00'):    # 19:30 during event
            self.assertEqual(search_event(), event)
        with freeze_time('2023-11-16 01:00:00'):    # 20:00 during event
            self.assertEqual(search_event(), event)
        with freeze_time('2023-11-16 01:30:00'):    # 20:30 after event
            self.assertEqual(len(search_event()), 0)
        event.unlink()

        event = self.env['calendar.event'].create({
            'name': "Meeting",
            'start': datetime(2023, 11, 16, 21, 0), # 16:00 16th November
            'stop': datetime(2023, 11, 16, 22, 0),  # 27:00 16th November
        })
        with freeze_time('2023-11-15 19:00:00'):    # 14:00 the day before event
            self.assertEqual(len(search_event()), 0)
        event.unlink()

        self.env.user.tz = 'Asia/Manila'  # UTC +8 15th November 2023
        events = self.env['calendar.event'].create([{
            'name': "Very early meeting",
            'start': datetime(2023, 11, 14, 16, 30),  # 0:30
            'stop': datetime(2023, 11, 14, 17, 0),  # 1:00
        },
        {
            'name': "Meeting on 2 days",
            'start': datetime(2023, 11, 15, 15, 30),  # 23:30
            'stop': datetime(2023, 11, 15, 16, 30),  # 0:30 next day
        },
        {
            'name': "Early meeting tomorrow",
            'start': datetime(2023, 11, 15, 23, 0),  # 00:00 next day
            'stop': datetime(2023, 11, 16, 0, 0),  # 01:00 next day
        },
        {
            'name': "All day meeting",
            'allday': True,
            'start': "2023-11-15",
        }
        ])
        with freeze_time('2023-11-15 16:00:00'):
            # Not the all day event nor the event ended yesterday
            self.assertEqual(len(search_event()), 2)
        events.unlink()

    def test_recurring_meeting_reminder_notification(self):
        alarm = self.env['calendar.alarm'].create({
            'name': 'Alarm',
            'alarm_type': 'notification',
            'interval': 'minutes',
            'duration': 30,
        })

        self.event._apply_recurrence_values({
            'interval': 2,
            'rrule_type': 'weekly',
            'tue': True,
            'count': 2,
        })

        now = datetime(2019, 10, 25, 8, 0)

        def notifications():
            return [
                BusResult(
                    self.user,
                    "calendar.alarm",
                    [
                        {
                            "alarm_id": alarm.id,
                            "event_id": self.event.id,
                            "title": "Doom's day",
                            "message": Markup("<br/>%s - %s<br/>Online<br/>") % (
                                format_time(self.env, self.event.start, time_format="short"),
                                format_time(self.env, self.event.stop, time_format="short")
                            ),
                            "timer": 20 * 60,
                            "notify_at": fields.Datetime.to_string(now + relativedelta(minutes=20)),
                        },
                    ],
                ),
            ]

        with self.mock_datetime_and_now(now):
            with self.assertBus(notifications):
                self.partner.write({
                    'calendar_last_notif_ack': now
                })
                self.event.with_context(no_mail_to_attendees=True).write({
                    'start': now + relativedelta(minutes=50),
                    'stop': now + relativedelta(minutes=55),
                    'partner_ids': [(4, self.partner.id)],
                    'alarm_ids': [(6, 0, alarm.ids)]
                })

    def test_calendar_recurring_event_delete_notification(self):
        """ Ensure that we can delete a specific occurrence of a recurring event
            and notify the participants about the cancellation. """
        # Setup for creating a test event with recurring properties.
        start = datetime.combine(date.today(), datetime.min.time()).replace(hour=9)
        stop = datetime.combine(date.today(), datetime.min.time()).replace(hour=12)
        event = self.env['calendar.event'].create({
            'name': 'Test Event Delete Notification',
            'description': 'Test Description',
            'start': start.strftime("%Y-%m-%d %H:%M:%S"),
            'stop': stop.strftime("%Y-%m-%d %H:%M:%S"),
            'duration': 3,
            'recurrency': True,
            'rrule_type': 'daily',
            'count': 3,
            'location': 'Odoo S.A.',
            'partner_ids': [(6, 0, self.user_employee_2.partner_id.ids)],
            'privacy': 'public',
            'show_as': 'busy',
        })

        # Edit the default cancellation email template and select future_events to delete the next events of the recurrence.
        wizard = self.env['calendar.event.archive.or.unlink.wizard'].create({'calendar_event_id': event.id})
        form = Form(wizard)
        form.body = f'{form.body} (edited)'
        form.recipient_ids.remove(id=self.user_employee_2.partner_id.id)
        form.recipient_ids.add(self.user_admin.partner_id)
        form.recurrence_choice = 'future_events'
        form.subject = f'{form.subject} (edited)'
        form.save()

        # Simulate sending the email and ensure one email was sent.
        with self.mock_mail_gateway():
            wizard.action_send_mail_and_unlink()
        self.assertEqual(len(self._new_mails), 1)
        # Check that the mail has been generated from the edition of the default cancellation email template.
        self.assertIn('Event canceled', self._new_mails.body)
        self.assertIn('(edited)', self._new_mails.body)
        self.assertEqual(self._new_mails.subject, 'Canceled event: Test Event Delete Notification (edited)')
        # Check that the mail is sent only to the recipients set in the wizard.
        self.assertMailMail(
            self.user_admin.partner_id, 'outgoing',
            fields_values={
                'partner_ids': self.user_admin.partner_id,
                'recipient_ids': self.user_admin.partner_id,
            },
        )

    def test_get_next_notif(self):
        """
            Test that the next notifications are correctly computed for recurring events.
        """
        now = datetime(2024, 1, 10, 8, 0)
        self.user.partner_id.calendar_last_notif_ack = now - relativedelta(days=2)
        start = now - relativedelta(days=1)
        stop = start + relativedelta(hours=1)
        next_month = now + relativedelta(days=30)
        weekday_flags = ['mon', 'tue', 'wed', 'thu', 'fri']
        weekday_flag = weekday_flags[start.weekday()]
        weekday_dict = {flag: False for flag in weekday_flags}
        weekday_dict[weekday_flag] = True

        # until_date event first alarm
        alarm = self.env['calendar.alarm'].create({
            'name': 'Alarm',
            'alarm_type': 'notification',
            'interval': 'minutes',
            'duration': 15,
        })

        event_vals = {
            'start': start,
            'stop': stop,
            'name': 'Weekly Sales Meeting',
            'alarm_ids': [[6, 0, [alarm.id]]],
            'partner_ids': [(4, self.user.partner_id.id)],
        }
        self.event.write(event_vals)
        self.event._apply_recurrence_values({
            'interval': 1,
            'rrule_type': 'weekly',
            'end_type': 'end_date',
            'until': next_month.date().isoformat(),
            **weekday_dict,
        })
        events = self.env['calendar.event'].search([('name', '=', 'Weekly Sales Meeting')])
        self.env.flush_all()
        # 2 hours before the next occurrence, so it enters the 24 hours notification window
        with self.mock_datetime_and_now(start + relativedelta(days=7, hours=-2)):
            result = self.env['calendar.alarm_manager'].with_user(self.user).get_next_notif()
        self.assertEqual(len(result), 1)
        first_alarm = fields.Datetime.from_string(result[0]['notify_at'])
        self.assertEqual(first_alarm, start + relativedelta(days=7) - relativedelta(minutes=15))
        events.unlink()

        # count event last alarm
        recurrence_count = 5
        start = now - relativedelta(days=1)
        stop = start + relativedelta(hours=1)
        event_vals = {
            'start': start,
            'stop': stop,
            'name': 'Daily Sales Meeting',
            'alarm_ids': [[6, 0, [alarm.id]]],
            'partner_ids': [(4, self.user.partner_id.id)],
        }
        self.event = self.env['calendar.event'].create(event_vals)
        self.event._apply_recurrence_values({
            'interval': 1,
            'rrule_type': 'daily',
            'end_type': 'count',
            'count': recurrence_count
        })
        self.env.flush_all()
        # during the second occurrence: its own alarm and the third occurrence's one are due
        with self.mock_datetime_and_now(now + relativedelta(minutes=30)):
            result = self.env['calendar.alarm_manager'].with_user(self.user).get_next_notif()
        self.assertEqual(len(result), 2)
        expected_alarms = sorted(start + relativedelta(days=offset) - relativedelta(minutes=15) for offset in range(1, recurrence_count))
        actual_alarms = sorted(fields.Datetime.from_string(notif['notify_at']) for notif in result)
        for expected, actual in zip(expected_alarms, actual_alarms):
            self.assertEqual(actual, expected)

    def test_get_next_notif_between_alarms(self):
        """'now' is in between alarms of one event and before the alarm of another event."""
        alarm_15_minutes = self.env['calendar.alarm'].create({
            'name': 'Alarm 15 minutes',
            'alarm_type': 'notification',
            'interval': 'minutes',
            'duration': 15,
        })
        alarm_9_minutes = self.env['calendar.alarm'].create({
            'name': 'Alarm 9 minutes',
            'alarm_type': 'notification',
            'interval': 'minutes',
            'duration': 9,
        })

        # alarm expected at 21:00 and 21:06
        event_1 = self.env['calendar.event'].create({
            'name': 'Meeting 1',
            'start': datetime(2024, 1, 10, 21, 15, 0),
            'stop': datetime(2024, 1, 10, 21, 45, 0),
            'alarm_ids': [(6, 0, (alarm_15_minutes | alarm_9_minutes).ids)],
            'partner_ids': [(4, self.user.partner_id.id)],
        })

        # alarm expected at 21:15
        event_2 = self.env['calendar.event'].create({
            'name': 'Meeting 2',
            'start': datetime(2024, 1, 10, 21, 30, 0),
            'stop': datetime(2024, 1, 10, 21, 45, 0),
            'alarm_ids': [(6, 0, alarm_15_minutes.ids)],
            'partner_ids': [(4, self.user.partner_id.id)],
        })
        now = datetime(2024, 1, 10, 21, 5, 0)
        self.user.partner_id.calendar_last_notif_ack = now
        with self.mock_datetime_and_now(now):
            result = self.env['calendar.alarm_manager'].with_user(self.user).get_next_notif()
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]['event_id'], event_1.id)
        self.assertEqual(result[0]['notify_at'], datetime(2024, 1, 10, 21, 6, 0))
        self.assertEqual(result[1]['event_id'], event_2.id)
        self.assertEqual(result[1]['notify_at'], datetime(2024, 1, 10, 21, 15, 0))

    def test_get_next_notif_cross_user_horizon(self):
        """An earlier alarm on another user's event must not hide the current partner's next alarm."""
        now = fields.Datetime.now()
        alarm = self.env['calendar.alarm'].create({
            'name': 'Alarm',
            'alarm_type': 'notification',
            'interval': 'minutes',
            'duration': 15,
        })
        my_event = self.env['calendar.event'].create({
            'name': 'My Meeting',
            'start': now + relativedelta(hours=2),
            'stop': now + relativedelta(hours=3),
            'alarm_ids': [(6, 0, alarm.ids)],
            'partner_ids': [(4, self.user.partner_id.id)],
        })

        result_before = self.env['calendar.alarm_manager'].with_user(self.user).get_next_notif()
        self.assertEqual([r['event_id'] for r in result_before], my_event.ids, "The partner's upcoming alarm should be returned")

        # another user's event, not attended by self.partner, with an earlier alarm
        self.env['calendar.event'].create({
            'name': 'Someone Else Meeting',
            'start': now + relativedelta(minutes=30),
            'stop': now + relativedelta(hours=1),
            'alarm_ids': [(6, 0, alarm.ids)],
            'partner_ids': [(4, self.user_employee_2.partner_id.id)],
        })

        result_after = self.env['calendar.alarm_manager'].with_user(self.user).get_next_notif()
        self.assertEqual(result_after, result_before, "Another user's earlier alarm must not hide the partner's next alarm")

    def test_get_next_notif_alarm_in_more_than_24_hours(self):
        """get alarm for event starting in more than 24 hours"""
        now = datetime(2024, 1, 10, 13, 0, 0)
        alarm = self.env['calendar.alarm'].create({
            'name': 'Alarm',
            'alarm_type': 'notification',
            'interval': 'hours',
            'duration': 24,
        })
        # alarm expected at 2024-01-10 14:00:00 (in 1 hour)
        event = self.env['calendar.event'].create({
            'name': 'My Meeting',
            'start': now + relativedelta(hours=25),
            'stop': now + relativedelta(hours=26),
            'alarm_ids': [(6, 0, alarm.ids)],
            'partner_ids': [(4, self.user.partner_id.id)],
        })
        self.user.partner_id.calendar_last_notif_ack = now
        with self.mock_datetime_and_now(now):
            result = self.env['calendar.alarm_manager'].with_user(self.user).get_next_notif()
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['event_id'], event.id)
        self.assertEqual(result[0]['notify_at'], datetime(2024, 1, 10, 14, 0, 0))
