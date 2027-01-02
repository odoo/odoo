from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestGymMembership(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.plan = cls.env["gym.membership.plan"].create(
            {
                "name": "Monthly",
                "duration_months": 1,
                "price": 25,
            }
        )
        cls.member = cls.env["res.partner"].create({"name": "Gym Member"})
        cls.other_member = cls.env["res.partner"].create({"name": "Another Member"})

    def _create_membership(self, partner, start_date, end_date):
        return self.env["gym.membership"].create(
            {
                "partner_id": partner.id,
                "plan_id": self.plan.id,
                "start_date": start_date,
                "end_date": end_date,
            }
        )

    def test_membership_state_tracks_dates_and_cancellation(self):
        today = fields.Date.today()
        active = self._create_membership(
            self.member, today - timedelta(days=1), today + timedelta(days=30)
        )
        upcoming = self._create_membership(
            self.member, today + timedelta(days=1), today + timedelta(days=31)
        )
        expired = self._create_membership(
            self.member, today - timedelta(days=31), today - timedelta(days=1)
        )

        self.assertEqual(active.state, "active")
        self.assertEqual(upcoming.state, "upcoming")
        self.assertEqual(expired.state, "expired")

        active.action_cancel()
        self.assertEqual(active.state, "cancelled")

    def test_end_date_cannot_precede_start_date(self):
        today = fields.Date.today()
        with self.assertRaises(ValidationError):
            self._create_membership(
                self.member, today, today - timedelta(days=1)
            )

    def test_portal_user_can_only_read_own_memberships(self):
        today = fields.Date.today()
        own_membership = self._create_membership(
            self.member, today, today + timedelta(days=30)
        )
        self._create_membership(
            self.other_member, today, today + timedelta(days=30)
        )
        portal_user = self.env["res.users"].with_context(no_reset_password=True).create(
            {
                "name": "Gym Portal Member",
                "login": "gym-portal-member@example.com",
                "partner_id": self.member.id,
                "group_ids": [Command.set(self.env.ref("base.group_portal").ids)],
            }
        )

        memberships = self.env["gym.membership"].with_user(portal_user).search([])
        self.assertEqual(memberships, own_membership)
        with self.assertRaises(AccessError):
            own_membership.with_user(portal_user).write({"end_date": today})
