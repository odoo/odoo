# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, fields

from datetime import datetime, timedelta
from freezegun import freeze_time
from unittest.mock import patch

from odoo.tests.common import HttpCase, new_test_user
from odoo.exceptions import UserError, ValidationError
from odoo.addons.bus.tests.common import BusCase, BusResult
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.addons.mail.tools.discuss import Store


class TestDiscussSubChannels(BusCase, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_employee = mail_new_test_user(cls.env, "user_employee", groups="base.group_user")
        cls.general = cls.env["discuss.channel"].create({"name": "General"})
        cls.general._add_members(users=cls.user_employee)
        cls.general_message = cls.general.message_post(body="Hello there!")

    def test_01_gc_unpin_outdated_sub_channels(self):
        bob = new_test_user(self.env, "bob_user", groups="base.group_user")
        parent = self.env["discuss.channel"].create({"name": "General"})
        parent._create_sub_channel()
        sub_channel = parent.sub_channel_ids[0]
        sub_channel._add_members(users=self.env.user)
        self_member = sub_channel.self_member_id
        self.assertTrue(self_member.is_pinned)
        # Last interrest of the member is older than 2 days, no activity on the
        # channel: should be unpinned.
        two_days_later_dt = datetime.now() + timedelta(days=3)
        with freeze_time(two_days_later_dt) as frozen_time:
            self.env["discuss.channel.member"]._gc_unpin_outdated_sub_channels()
            self.assertFalse(self_member.is_pinned)
            unpin_dt = self_member.unpin_dt
            # The member isn't unpinned again when GC re-runs.
            frozen_time.tick(delta=timedelta(days=1))
            self.env["discuss.channel.member"]._gc_unpin_outdated_sub_channels()
            self.assertEqual(self_member.unpin_dt, unpin_dt)
        with freeze_time(two_days_later_dt) as frozen_time:
            # Last interrest older than 2 days, activity on the channel: should be kept.
            message = sub_channel.with_user(bob).message_post(body="Hey!", message_type="comment")
            self_member._mark_as_read(message.id)
            self.env["discuss.channel.member"]._gc_unpin_outdated_sub_channels()
            self.assertTrue(self_member.is_pinned)
            # Unread messages: should be kept regardless of last interrest.
            message = sub_channel.with_user(bob).message_post(body="Another message!", message_type="comment")
            frozen_time.tick(delta=timedelta(days=3))
            self.env["discuss.channel.member"]._gc_unpin_outdated_sub_channels()
            self.assertTrue(self_member.is_pinned)
            self_member._mark_as_read(message.id)
            self.env["discuss.channel.member"]._gc_unpin_outdated_sub_channels()
            self.assertFalse(self_member.is_pinned)
        # Ensure regular channels are not impacted.
        channel = self.env["discuss.channel"].create({"name": "General"})
        with freeze_time(two_days_later_dt):
            self.env["discuss.channel.member"]._gc_unpin_outdated_sub_channels()
            self.assertTrue(channel.self_member_id.is_pinned)

    def test_02_sub_channel_members_sync_with_parent(self):
        parent = self.env["discuss.channel"].create({"name": "General"})
        parent.action_unfollow()
        self.assertFalse(parent.self_member_id)
        parent._create_sub_channel()
        sub_channel = parent.sub_channel_ids[0]
        # Member created for sub channel (_create_sub_channel): should also be
        # created for the parent channel.
        self.assertTrue(parent.self_member_id)
        self.assertTrue(sub_channel.self_member_id)
        # Member removed from parent channel: should also be removed from the sub
        # channel.
        parent.action_unfollow()
        self.assertFalse(parent.self_member_id)
        self.assertFalse(sub_channel.self_member_id)
        # Member created for sub channel (_add_members): should also be created
        # for parent.
        sub_channel._add_members(users=self.env.user)
        self.assertTrue(parent.self_member_id)
        self.assertTrue(sub_channel.self_member_id)

    def test_03_cannot_create_recursive_sub_channel(self):
        parent = self.env["discuss.channel"].create({"name": "General"})
        parent._create_sub_channel()
        sub_channel = parent.sub_channel_ids[0]
        with self.assertRaises(ValidationError):
            sub_channel._create_sub_channel()

    def test_04_sub_channel_panel_search(self):
        bob_user = new_test_user(self.env, "bob_user", groups="base.group_user")
        self.authenticate("bob_user", "bob_user")
        channel = self.env["discuss.channel"]._create_channel(name="General", group_id=None)
        channel._add_members(users=bob_user)
        for i in range(100):
            channel._create_sub_channel(name=f"Sub Channel {i}")
        self.start_tour(
            f"/odoo/discuss?active_id=discuss.channel_{channel.id}",
            "test_discuss_sub_channel_search",
            login="bob_user",
        )

    def test_05_cannot_upate_first_message_nor_parent_channel(self):
        parent = self.env["discuss.channel"].create({"name": "General"})
        parent.message_post(body="Hello there!")
        parent._create_sub_channel(from_message_id=parent.message_ids[0].id)
        sub_channel = parent.sub_channel_ids[0]
        random_channel = self.env["discuss.channel"].create({"name": "Random"})
        parent.message_post(body="Random message")
        with self.assertRaises(UserError, msg="Cannot change initial message nor parent channel of: Hello there!."):
            sub_channel.parent_channel_id = random_channel
        with self.assertRaises(UserError, msg="Cannot change initial message nor parent channel of: Hello there!."):
            sub_channel.from_message_id = parent.message_ids[0]

    def test_06_initial_message_must_belong_to_parent_channel(self):
        parent = self.env["discuss.channel"].create({"name": "General"})
        random_channel = self.env["discuss.channel"].create({"name": "Random"})
        random_channel.message_post(body="Hello world!")
        with self.assertRaises(
            ValidationError,
            msg="Cannot create Hello world!: initial message should belong to parent channel.",
        ):
            parent._create_sub_channel(from_message_id=random_channel.message_ids[0].id)

    def test_07_unlink_sub_channel(self):
        bob_user = new_test_user(self.env, "bob_user", groups="base.group_user")
        baz_user = new_test_user(self.env, "baz_user", groups="base.group_user")
        parent_1 = self.env["discuss.channel"].with_user(bob_user).create({"name": "Parent 1"})
        parent_1_baz_member = parent_1._add_members(users=baz_user)
        parent_1_sub_channel_1 = parent_1._create_sub_channel(name="Parent 1 Sub 1")
        parent_1_sub_channel_1._add_members(users=baz_user)
        parent_1_sub_channel_2 = parent_1._create_sub_channel(name="Parent 1 Sub 2")
        parent_1_sub_channel_2._add_members(users=baz_user)
        parent_2 = self.env["discuss.channel"].with_user(baz_user).create({"name": "Parent 2"})
        parent_2_bob_member = parent_2._add_members(users=bob_user)
        parent_2_sub_channel = parent_2._create_sub_channel(name="Parent 2 Sub")
        parent_2_sub_channel._add_members(users=bob_user)
        parent_3 = self.env["discuss.channel"].with_user(bob_user).create({"name": "Parent 3"})
        guest = self.env["mail.guest"].create({"name": "Guest"})
        parent_3_guest_member = parent_3._add_members(guests=guest)
        parent_3_sub_channel = parent_3._create_sub_channel(name="Parent 3 Sub")
        parent_3_sub_channel._add_members(guests=guest)
        members_to_unlink = parent_1_baz_member + parent_2_bob_member + parent_3_guest_member
        members_to_unlink.sudo().unlink()
        self.assertNotIn(
            baz_user.partner_id,
            parent_1.channel_member_ids.partner_id
            | parent_1.sub_channel_ids.channel_member_ids.partner_id,
        )
        self.assertNotIn(
            bob_user.partner_id,
            parent_2.channel_member_ids.partner_id
            | parent_2.sub_channel_ids.channel_member_ids.partner_id,
        )
        self.assertNotIn(
            guest,
            parent_3.channel_member_ids.guest_id
            | parent_3.sub_channel_ids.channel_member_ids.guest_id,
        )
        self.assertIn(bob_user.partner_id, parent_1_sub_channel_1.channel_member_ids.partner_id)
        self.assertIn(bob_user.partner_id, parent_1_sub_channel_2.channel_member_ids.partner_id)
        self.assertIn(baz_user.partner_id, parent_2_sub_channel.channel_member_ids.partner_id)
        self.assertIn(bob_user.partner_id, parent_3_sub_channel.channel_member_ids.partner_id)

    def test_08_group_public_id_synced_with_parent(self):
        parent = self.env["discuss.channel"].create({"name": "General"})
        parent._create_sub_channel()
        sub_channel = parent.sub_channel_ids[0]
        self.assertEqual(parent.group_public_id, self.env.ref("base.group_user"))
        self.assertEqual(sub_channel.group_public_id, parent.group_public_id)
        parent.group_public_id = self.env.ref("base.group_system")
        self.assertEqual(parent.group_public_id, self.env.ref("base.group_system"))
        self.assertEqual(sub_channel.group_public_id, parent.group_public_id)
        parent.group_public_id = None
        self.assertEqual(parent.group_public_id, self.env["res.groups"])
        self.assertEqual(sub_channel.group_public_id, parent.group_public_id)

    def test_09_cannot_change_group_public_id_of_sub_channel(self):
        parent = self.env["discuss.channel"].create({"name": "General"})
        parent._create_sub_channel()
        sub_channel = parent.sub_channel_ids[0]
        with self.assertRaises(UserError):
            sub_channel.group_public_id = self.env.ref("base.group_system")

    def test_10_sub_channel_message_author_member(self):
        bob_user = new_test_user(self.env, "bob_user", groups="base.group_user")
        parent = self.env["discuss.channel"].create({
            "name": "General",
            "channel_member_ids": [Command.create({"partner_id": bob_user.partner_id.id})],
        })
        message = parent.with_user(bob_user).message_post(body="Hello there!")
        sub_channel = parent._create_sub_channel(from_message_id=message.id)
        self.assertIn(bob_user.partner_id, sub_channel.channel_member_ids.partner_id)
        self.assertEqual(len(sub_channel.channel_member_ids), 2)

    def test_11_sub_channel_fallback_name_on_empty_message(self):
        parent = self.env["discuss.channel"].create({"name": "General"})
        message = parent.message_post(body="Hello there!", message_type="comment")
        parent._message_update_content(message, body="")
        sub_channel = parent._create_sub_channel(from_message_id=message.id)
        self.assertEqual(sub_channel.name, "This message has been removed")

    def test_12_unlink_children_members_only_once(self):
        parent = self.env["discuss.channel"].create({"name": "General"})
        child = parent._create_sub_channel()

        og_unlink = self.env.registry["discuss.channel.member"].unlink
        unlinked_member_ids = []
        expected_unlinked_member_ids = sorted((parent.self_member_id | child.self_member_id).ids)

        def _patched_unlink(records):
            unlinked_member_ids.extend(records.ids)
            og_unlink(records)

        with patch.object(self.env.registry["discuss.channel.member"], "unlink", _patched_unlink):
            (parent | child).channel_member_ids.unlink()
        self.assertEqual(expected_unlinked_member_ids, sorted(unlinked_member_ids))

    def test_13_mentioned_user_becomes_sub_channel_member(self):
        alice_user = new_test_user(self.env, "alice_user", groups="base.group_user")
        bob_user = new_test_user(self.env, "bob_user", groups="base.group_user")
        parent = self.env["discuss.channel"].create({
            "name": "General",
            "channel_member_ids": [
                Command.create({"partner_id": alice_user.partner_id.id}),
                Command.create({"partner_id": bob_user.partner_id.id}),
            ],
        })
        message = parent.with_user(bob_user).message_post(body="Hello there!")
        sub_channel = parent._create_sub_channel(from_message_id=message.id)
        self.assertNotIn(alice_user.partner_id, sub_channel.channel_member_ids.partner_id)
        sub_channel.with_user(bob_user).message_post(
            body="Check this out @Alice",
            partner_ids=[alice_user.partner_id.id],
        )
        self.assertIn(alice_user.partner_id, sub_channel.channel_member_ids.partner_id)

    def test_10_mentioned_partner_with_several_users_becomes_sub_channel_member(self):
        alice_user = new_test_user(self.env, "alice_user", groups="base.group_user")
        # only an administrator can read the notification settings of another user
        bob_user = new_test_user(self.env, "bob_user", groups="base.group_user,base.group_system")
        carol_user = new_test_user(self.env, "carol_user", groups="base.group_user")
        for user in (alice_user, carol_user):
            self.env["res.users"].create({
                "group_ids": [Command.set([self.env.ref("base.group_user").id])],
                "login": f"{user.login}_second",
                "partner_id": user.partner_id.id,
            })
        parent = self.env["discuss.channel"].create({
            "name": "General",
            "channel_member_ids": [
                Command.create({"partner_id": alice_user.partner_id.id}),
                Command.create({"partner_id": bob_user.partner_id.id}),
            ],
        })
        message = parent.with_user(bob_user).message_post(body="Hello there!")
        sub_channel = parent._create_sub_channel(from_message_id=message.id)
        sub_channel.with_user(bob_user).message_post(
            body="Check this out @Alice @Carol",
            partner_ids=[alice_user.partner_id.id, carol_user.partner_id.id],
        )
        self.assertIn(alice_user.partner_id, sub_channel.channel_member_ids.partner_id)
        self.assertIn(carol_user.partner_id, sub_channel.channel_member_ids.partner_id)

    def test_14_sub_channel_of_message_sent_to_non_member(self):
        group = self.env["discuss.channel"]._create_group(users_to=self.user_employee)
        group_message = group.message_post(body="Hello group!")
        self.authenticate(self.user_employee.login, self.user_employee.password)
        for channel, message in ((self.general, self.general_message), (group, group_message)):
            with self.subTest(channel_type=channel.channel_type):
                other_message = channel.message_post(body="Hello again!")
                sub_channel = channel._create_sub_channel(from_message_id=message.id)
                sub_channel_message = sub_channel.message_post(body="Hello thread!")
                self.assertNotIn(
                    self.user_employee.partner_id,
                    sub_channel.channel_member_ids.partner_id,
                )
                data = self.make_jsonrpc_request(
                    "/mail/store",
                    {"fetch_params": [["/discuss/channel/messages", {"channel_id": channel.id}]]},
                )
                vals_by_message_id = {vals["id"]: vals for vals in data["mail.message"]}
                self.assertEqual(vals_by_message_id[message.id]["linkedSubChannel"], sub_channel.id)
                self.assertFalse(vals_by_message_id[other_message.id]["linkedSubChannel"])
                channel_vals = next(
                    vals for vals in data["discuss.channel"] if vals["id"] == sub_channel.id
                )
                self.assertEqual(channel_vals["name"], sub_channel.name)
                self.assertIn(sub_channel_message.id, vals_by_message_id)

    def test_15_sub_channel_sent_to_parent_channel_on_create(self):
<<<<<<< cbf3f4c20c7a613517b555d84a901b2419f960e4
        def notifications():
            return [
                BusResult(
                    self.env.user,
                    "mail.record/insert",
                    Store()
                    .add(self.general, lambda res: res.attr("member_count", version=False))
                    .add(self.general.self_member_id, "_store_member_fields"),
                ),
                BusResult(
                    self.env.user,
                    "mail.record/insert",
                    Store().add(sub_channel, "_store_channel_fields"),
                ),
                BusResult(
                    self.env.user,
                    "mail.record/insert",
                    Store()
                    .add(sub_channel, lambda res: res.attr("member_count", version=False))
                    .add(sub_channel.self_member_id, "_store_member_fields"),
                ),
                BusResult(
                    self.general,
                    "mail.record/insert",
                    {
                        "mail.message": [
                            {
                                "id": self.general_message.id,
                                "linkedSubChannel": sub_channel.id,
                            },
                        ],
                        "discuss.channel": [
                            {
                                "id": sub_channel.id,
                                "last_interest_dt": fields.Datetime.to_string(
                                    sub_channel.last_interest_dt,
                                ),
                                "name": sub_channel.name,
                                "parent_channel_id": self.general.id,
                            },
                        ],
                    },
                ),
                BusResult(self.general, "discuss.channel/new_message"),
            ]

        with self.assertBus(notifications):
            sub_channel = self.general._create_sub_channel(from_message_id=self.general_message.id)
||||||| 303737dd7b9e8287c11d2d7a714a7704a2294c43
        self.env["bus.bus"].sudo().search([]).unlink()
        sub_channel = self.general._create_sub_channel(from_message_id=self.general_message.id)
        self.env.cr.precommit.run()
        notifications = [
            (json.loads(notif.channel), json.loads(notif.message))
            for notif in self.env["bus.bus"].sudo().search([])
        ]
        self.assertIn(
            (
                [self.env.cr.dbname, "discuss.channel", self.general.id],
                {
                    "type": "mail.record/insert",
                    "payload": {
                        "mail.message": [
                            {
                                "id": self.general_message.id,
                                "linkedSubChannel": sub_channel.id,
                            },
                        ],
                        "discuss.channel": [
                            {
                                "id": sub_channel.id,
                                "last_interest_dt": fields.Datetime.to_string(
                                    sub_channel.last_interest_dt,
                                ),
                                "name": sub_channel.name,
                                "parent_channel_id": self.general.id,
                            },
                        ],
                        "__store_version__": ANY,
                    },
                },
            ),
            notifications,
        )
=======
        self.env["bus.bus"].sudo().search([]).unlink()
        sub_channel = self.general._create_sub_channel(from_message_id=self.general_message.id)
        self.env.cr.precommit.run()
        notifications = [
            (json.loads(notif.channel), json.loads(notif.message))
            for notif in self.env["bus.bus"].sudo().search([])
        ]
        payload = next(
            notif["payload"]
            for channel, notif in notifications
            if channel == [self.env.cr.dbname, "discuss.channel", self.general.id]
            and notif["type"] == "mail.record/insert"
            and "mail.message" in notif["payload"]
        )
        message_vals = payload["mail.message"][0]
        self.assertEqual(message_vals["id"], self.general_message.id)
        self.assertEqual(message_vals["author_id"], self.general_message.author_id.id)
        self.assertEqual(message_vals["body"], ["markup", "<p>Hello there!</p>"])
        self.assertEqual(message_vals["linkedSubChannel"], sub_channel.id)
        self.assertIn(
            {
                "id": sub_channel.id,
                "last_interest_dt": fields.Datetime.to_string(sub_channel.last_interest_dt),
                "name": sub_channel.name,
                "parent_channel_id": self.general.id,
            },
            payload["discuss.channel"],
        )
>>>>>>> 482e2160a34a99184392d5c3439130f744450ba6
