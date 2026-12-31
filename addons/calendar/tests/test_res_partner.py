# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, timedelta

from odoo.exceptions import AccessError
from odoo.tests.common import new_test_user, tagged, TransactionCase
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.addons.mail.tools.discuss import Store


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestResPartner(TransactionCase):

    def test_meeting_count(self):
        test_user = new_test_user(self.env, login='test_user', groups='base.group_user, base.group_partner_manager')
        Partner = self.env['res.partner'].with_user(test_user)
        Event = self.env['calendar.event'].with_user(test_user)

        # Partner hierarchy
        #     1       5
        #    /|
        #   2 3
        #     |
        #     4

        test_partner_1 = Partner.create({'name': 'test_partner_1'})
        test_partner_2 = Partner.create({'name': 'test_partner_2', 'parent_id': test_partner_1.id})
        test_partner_3 = Partner.create({'name': 'test_partner_3', 'parent_id': test_partner_1.id})
        test_partner_4 = Partner.create({'name': 'test_partner_4', 'parent_id': test_partner_3.id})
        test_partner_5 = Partner.create({'name': 'test_partner_5'})
        test_partner_6 = Partner.create({'name': 'test_partner_6'})
        test_partner_7 = Partner.create({'name': 'test_partner_7', 'parent_id': test_partner_6.id})

        Event.create({'name': 'event_1',
                      'partner_ids': [(6, 0, [test_partner_1.id,
                                              test_partner_2.id,
                                              test_partner_3.id,
                                              test_partner_4.id])]})
        Event.create({'name': 'event_2',
                      'partner_ids': [(6, 0, [test_partner_1.id,
                                              test_partner_3.id])]})
        Event.create({'name': 'event_2',
                      'partner_ids': [(6, 0, [test_partner_2.id,
                                              test_partner_3.id])]})
        Event.create({'name': 'event_3',
                      'partner_ids': [(6, 0, [test_partner_3.id,
                                              test_partner_4.id])]})
        Event.create({'name': 'event_4',
                      'partner_ids': [(6, 0, [test_partner_1.id])]})
        Event.create({'name': 'event_5',
                      'partner_ids': [(6, 0, [test_partner_3.id])]})
        Event.create({'name': 'event_6',
                      'partner_ids': [(6, 0, [test_partner_4.id])]})
        Event.create({'name': 'event_7',
                      'partner_ids': [(6, 0, [test_partner_5.id])]})
        Event.create({'name': 'event_8',
                      'partner_ids': [(6, 0, [test_partner_5.id,
                                              test_partner_7.id])]})

        #Test rule to see if ir.rules are applied
        calendar_event_model_id = self.env['ir.model']._get('calendar.event').id
        self.env['ir.access'].create({
            'name': 'test_rule',
            'model_id': calendar_event_model_id,
            'operation': 'r',
            'domain': [('name', 'not in', ['event_9', 'event_10'])],
        })

        # create generally requires read -> prevented by above test rule
        Event.sudo().create({'name': 'event_9',
                      'partner_ids': [(6, 0, [test_partner_2.id,
                                              test_partner_3.id])]})

        Event.sudo().create({'name': 'event_10',
                      'partner_ids': [(6, 0, [test_partner_5.id])]})

        self.assertEqual(test_partner_1.meeting_count, 7)
        self.assertEqual(test_partner_2.meeting_count, 2)
        self.assertEqual(test_partner_3.meeting_count, 6)
        self.assertEqual(test_partner_4.meeting_count, 3)
        self.assertEqual(test_partner_5.meeting_count, 2)
        self.assertEqual(test_partner_6.meeting_count, 1)
        self.assertEqual(test_partner_7.meeting_count, 1)

    def test_view_multicompany_contact_with_inaccessible_meeting_parent(self):
        """Check the partner's meeting accesses in a multi-company environment."""

        company1 = self.env.ref('base.main_company')
        company2 = self.env['res.company'].create({'name': 'OtherCompany'})

        company1.partner_id.company_id = company1

        # create two users
        allcompany_user = mail_new_test_user(
            self.env,
            name='All company User',
            login='allcompany_user',
            company_id=company1.id,
            company_ids=[company1.id, company2.id],
            groups='base.group_user',
        )
        company1_user = mail_new_test_user(
            self.env,
            name='Restricted Kanban User',
            login='restricted_kanban_user',
            company_id=company1.id,
            company_ids=[company1.id, company2.id],
            groups='base.group_user',
        )
        company1_user.partner_id.write({'company_id': company1.id, 'parent_id': company1.partner_id.id})

        # create an event that includes both users' partners (imitates the provided payload)
        self.env['calendar.event'].create({
            'name': 'test',
            'start': '2026-02-16 17:00:00',
            'stop': '2026-02-16 18:00:00',
            'partner_ids': [allcompany_user.partner_id.id, company1_user.partner_id.id],
        })

        # compute the meeting_count as seen from another company
        self.env.invalidate_all()
        c1_partner_seen_from_c2 = company1_user.partner_id.with_user(allcompany_user).with_company(company2)
        self.assertEqual(c1_partner_seen_from_c2.meeting_count, 1, "Should compute meeting count without access error as partner is accessible in all companies")

    def test_portal_user_only_gets_own_is_in_meeting(self):
        portal_user, colleague = (
            mail_new_test_user(self.env, login=login, groups="base.group_portal") for login in ("portal", "colleague")
        )
        partners = (portal_user | colleague).partner_id
        partners.parent_id = self.env["res.partner"].create({"name": "Customer", "is_company": True})
        now = datetime.now()
        event = self.env["calendar.event"].create(
            {
                "name": "Ongoing",
                "start": now - timedelta(hours=1),
                "stop": now + timedelta(hours=1),
                "partner_ids": partners.ids,
            }
        )
        event.attendee_ids.state = "accepted"
        self.env.invalidate_all()
        self.assertTrue(colleague.partner_id.is_in_meeting)
        with self.assertRaises(AccessError):
            colleague.partner_id.with_user(portal_user).read(["is_in_meeting"])
        data = Store().add(portal_user.with_user(portal_user), "_store_init_fields").as_dict()
        self.assertEqual([values["is_in_meeting"] for values in data["res.users"]], [True])

    def test_im_status_with_events_on_extreme_dates(self):
        user, other_user = (
            mail_new_test_user(self.env, login=login, groups="base.group_user", tz="Asia/Tokyo")
            for login in ("user", "other_user")
        )
        self.env["calendar.event"].with_user(user).create(
            [
                {
                    "name": "Always",
                    "allday": True,
                    "start": "0001-01-01 08:00:00",
                    "stop": "9999-12-31 18:00:00",
                    "start_date": "0001-01-01",
                    "stop_date": "9999-12-31",
                    "partner_ids": user.partner_id.ids,
                },
                {
                    "name": "Last second",
                    "start": "9999-12-31 23:59:59",
                    "stop": "9999-12-31 23:59:59",
                    "partner_ids": user.partner_id.ids,
                },
            ]
        )
        for tz in ("Asia/Tokyo", "America/Los_Angeles"):
            user.tz = tz
            data = Store().add(user.partner_id.with_user(other_user), "_store_partner_fields").as_dict()
            self.assertEqual([values["is_in_meeting"] for values in data["res.users"]], [True])
            self.env["res.users"]._cron_send_im_status_changes()
