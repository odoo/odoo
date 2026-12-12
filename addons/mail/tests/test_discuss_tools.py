# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.tests.common import new_test_user

from odoo.addons.bus.tests.common import BusResult, pop_store_version
from odoo.addons.mail.models.discuss.discuss_channel import DiscussChannel
from odoo.addons.mail.models.res_partner import ResPartner
from odoo.addons.mail.tests.common import MailCase, mail_new_test_user
from odoo.addons.mail.tools.discuss import Store


class TestDiscussTools(MailCase):
    """Test class for discuss tools."""

    # 0xx generic tests (key not in ids_by_model)

    def test_010_store_dict(self):
        """Test dict is present in result."""
        store = Store()
        store.add_model_values("key1", {"id": 1, "test": True})
        self.assertEqual(store._build_result(), {"key1": [{"id": 1, "test": True}]})

    def test_011_store_dict_update_same_id(self):
        """Test dict update same id."""
        store = Store()
        store.add_model_values("key1", {"id": 1, "test": True})
        store.add_model_values("key1", {"id": 1, "test": False, "abc": 1})
        self.assertEqual(store._build_result(), {"key1": [{"id": 1, "test": False, "abc": 1}]})

    def test_012_store_dict_update_multiple_ids(self):
        """Test dict update multiple ids."""
        store = Store()
        store.add_model_values("key1", {"id": 1, "test": True})
        store.add_model_values("key1", {"id": 2, "test": True})
        store.add_model_values("key1", {"id": 2, "test": False, "abc": 1})
        self.assertEqual(
            store._build_result(),
            {"key1": [{"id": 1, "test": True}, {"id": 2, "test": False, "abc": 1}]},
        )

    def test_040_store_invalid(self):
        """Test adding invalid value."""
        store = Store()
        store.add_model_values("key1", True)
        with self.assertRaises(TypeError):
            store._build_result()

    def test_042_store_invalid_missing_id(self):
        """Test Thread adding invalid list value."""
        store = Store()
        store.add_model_values("key1", {"test": True})
        with self.assertRaises(AssertionError):
            store._build_result()

    def test_060_store_data_empty_val(self):
        """Test empty values are not present in result."""
        store = Store()
        store.add_model_values("key1", {})
        self.assertEqual(store._build_result(), {})

    def test_061_store_data_empty_not_empty(self):
        """Test mixing empty and non-empty values."""
        store = Store()
        store.add_model_values("key1", {})
        store.add_model_values("key2", {"id": 1})
        self.assertEqual(store._build_result(), {"key2": [{"id": 1}]})

    def test_075_store_same_related_field_twice(self):
        """Test adding the same related field twice combines their data"""
        user = mail_new_test_user(self.env, login="test_user", name="Test User")
        store = Store().add(
            user,
            lambda res: (
                res.one("partner_id", ["name"]),
                res.one("partner_id", ["country_id"]),
            ),
        )
        data = store._build_result()
        pop_store_version(data)
        self.assertEqual(
            data,
            {
                "res.partner": [
                    {
                        "id": user.partner_id.id,
                        "name": "Test User",
                        "country_id": False,
                    },
                ],
                "res.users": [
                    {"id": user.id, "partner_id": user.partner_id.id},
                ],
            },
        )
    # 1xx Store specific tests (singleton in ids_by_model)

    def test_110_store_store_singleton(self):
        """Test Store dict is present in result as a singleton."""
        store = Store()
        store.add_global_values(test=True)
        self.assertEqual(store._build_result(), {"Store": {"test": True}})

    def test_111_store_store_dict_update(self):
        """Test Store dict update."""
        store = Store()
        store.add_global_values(test=True)
        store.add_global_values(test=False, abc=1)
        self.assertEqual(store._build_result(), {"Store": {"test": False, "abc": 1}})

    def test_140_store_store_invalid_bool(self):
        """Test Store adding invalid value."""
        store = Store()
        store.add_model_values("key1", True)
        with self.assertRaises(TypeError):
            store._build_result()

    def test_141_store_store_invalid_list(self):
        """Test adding invalid value."""
        store = Store()
        store.add_model_values("key1", [{"test": True}])
        with self.assertRaises(AssertionError):
            store._build_result()

    def test_160_store_store_data_empty_val(self):
        """Test Store empty values are not present in result."""
        store = Store()
        store.add_global_values()
        self.assertEqual(store._build_result(), {})

    def test_161_store_store_data_empty_not_empty(self):
        """Test Store mixing empty and non-empty values."""
        store = Store()
        store.add_global_values()
        store.add_model_values("key2", {"id": 1})
        self.assertEqual(store._build_result(), {"key2": [{"id": 1}]})

    # 2xx Thread specific tests (dual id in ids_by_model)

    def test_210_store_thread_dict(self):
        """Test Thread dict is present in result."""
        store = Store()
        store.add_model_values("mail.thread", {"id": 1, "model": "res.partner", "test": True})
        self.assertEqual(
            store._build_result(), {"mail.thread": [{"id": 1, "model": "res.partner", "test": True}]}
        )

    def test_211_store_thread_dict_update_same_id(self):
        """Test Thread dict update same id."""
        store = Store()
        store.add_model_values("mail.thread", {"id": 1, "model": "res.partner", "test": True})
        store.add_model_values("mail.thread", {"id": 1, "model": "res.partner", "test": False, "abc": 1})
        self.assertEqual(
            store._build_result(),
            {"mail.thread": [{"id": 1, "model": "res.partner", "test": False, "abc": 1}]},
        )

    def test_212_store_thread_dict_update_multiple_ids(self):
        """Test Thread dict update multiple ids."""
        store = Store()
        store.add_model_values("mail.thread", {"id": 1, "model": "res.partner", "test": True})
        store.add_model_values("mail.thread", {"id": 2, "model": "res.partner", "test": True})
        store.add_model_values("mail.thread", {"id": 2, "model": "res.partner", "test": False, "abc": 1})
        self.assertEqual(
            store._build_result(),
            {
                "mail.thread": [
                    {"id": 1, "model": "res.partner", "test": True},
                    {"id": 2, "model": "res.partner", "test": False, "abc": 1},
                ]
            },
        )

    def test_213_store_thread_dict_update_multiple_models(self):
        """Test Thread dict update multiple models."""
        store = Store()
        store.add_model_values("mail.thread", {"id": 1, "model": "res.partner", "test": True})
        store.add_model_values("mail.thread", {"id": 2, "model": "res.partner", "test": True})
        store.add_model_values("mail.thread", {"id": 2, "model": "discuss.channel", "test": True, "abc": 1})
        store.add_model_values("mail.thread", {"id": 2, "model": "discuss.channel", "test": False, "abc": 2})
        store.add_model_values("mail.thread", {"id": 1, "model": "res.partner", "test": False})
        self.assertEqual(
            store._build_result(),
            {
                "mail.thread": [
                    {"id": 1, "model": "res.partner", "test": False},
                    {"id": 2, "model": "res.partner", "test": True},
                    {"id": 2, "model": "discuss.channel", "test": False, "abc": 2},
                ]
            },
        )

    def test_240_store_thread_invalid_bool(self):
        """Test Thread adding invalid bool value."""
        store = Store()
        store.add_model_values("mail.thread", True)
        with self.assertRaises(TypeError):
            store._build_result()

    def test_241_store_thread_invalid_list(self):
        """Test Thread adding invalid list value."""
        store = Store()
        store.add_model_values("mail.thread", [True])
        with self.assertRaises(AttributeError):
            store._build_result()

    def test_242_store_thread_invalid_missing_id(self):
        """Test Thread adding invalid missing id."""
        store = Store()
        store.add_model_values("mail.thread", {"model": "res.partner"})
        with self.assertRaises(AssertionError):
            store._build_result()

    def test_243_store_thread_invalid_missing_model(self):
        """Test Thread adding invalid list value."""
        store = Store()
        store.add_model_values("mail.thread", {"id": 1})
        with self.assertRaises(AssertionError):
            store._build_result()

    def test_260_store_thread_data_empty_val(self):
        """Test Thread empty values are not present in result."""
        store = Store()
        store.add_model_values("mail.thread", {})
        self.assertEqual(store._build_result(), {})

    def test_261_store_thread_data_empty_not_empty(self):
        """Test Thread mixing empty and non-empty values."""
        store = Store()
        store.add_model_values("key1", {})
        store.add_model_values("mail.thread", {"id": 1, "model": "res.partner"})
        self.assertEqual(store._build_result(), {"mail.thread": [{"id": 1, "model": "res.partner"}]})

    # 3xx Tests with real models

    def test_350_non_list_extra_fields_copy_when_following_relations(self):
        """Test that non-list extra fields are properly copied when following relations."""
        user = new_test_user(self.env, "test_user_350@example.com")
        store = Store().add(
            user,
            lambda res: res.one(
                "partner_id",
                lambda res: (
                    res.from_method("_store_partner_fields"),
                    res.attr("email"),
                ),
            ),
        )
        self.assertEqual(store._build_result()["res.partner"][0]["email"], "test_user_350@example.com")

    def test_355_single_extra_fields_copy_with_records(self):
        """Test that dynamic_fields apply individually to each record even when list extra fields are present."""
        user_a = new_test_user(self.env, "test_user_355_a@example.com")
        user_b = new_test_user(self.env, "test_user_355_b@example.com")

        def fields(user_res: Store.FieldList, user):
            if user == user_a:
                user_res.attr("email")

        store = Store().add(
            user_a + user_b,
            lambda res: res.one("partner_id", lambda res: res.attr("name"), dynamic_fields=fields),
        )
        data = store._build_result()
        self.assertEqual(data["res.partner"][0]["email"], "test_user_355_a@example.com")
        self.assertNotIn("email", data["res.partner"][1])

    def test_360_internal_fields(self):
        public_category = self.env["discuss.category"].create({"name": "Public Channels"})
        public_channel = self.env["discuss.channel"].create(
            {
                "name": "Public Channel",
                "description": "secret",
                "group_public_id": False,
                "discuss_category_id": public_category.id,
            },
        )
        odoobot_partner = self.env.ref("base.partner_root")
        bob_user = new_test_user(self.env, "bob_user", name="Bob", email="bob@secret.com")
        bob_member = public_channel._add_members(users=bob_user)
        portal_user = new_test_user(self.env, login="portal_user", groups="base.group_portal")
        test_message = public_channel.message_post(body="Test Message")

        def _get_fields(res):
            res.attr("name")
            res.for_internal_users(["description"])
            res.many(
                "channel_member_ids",
                lambda res: (
                    res.one(
                        "partner_id",
                        lambda res: (
                            res.attr("name"),
                            res.for_internal_users(["email", "phone"]),
                        ),
                    ),
                    res.attr("seen_message_id"),
                ),
            )
            res.for_internal_users(lambda res: res.many("message_ids", ["author_id"]))
            res.one(
                "discuss_category_id",
                lambda res: (
                    res.attr("id"),
                    res.for_internal_users("_store_category_fields"),
                ),
            )

        non_internal_payload = {
            "discuss.category": [{"id": public_category.id}],
            "discuss.channel": [
                {
                    "channel_member_ids": public_channel.channel_member_ids.ids,
                    "discuss_category_id": public_category.id,
                    "id": public_channel.id,
                    "name": "Public Channel",
                },
            ],
            "discuss.channel.member": [
                {
                    "id": public_channel.self_member_id.id,
                    "partner_id": odoobot_partner.id,
                    "seen_message_id": test_message.id,
                },
                {
                    "id": bob_member.id,
                    "partner_id": bob_user.partner_id.id,
                    "seen_message_id": False,
                },
            ],
            "res.partner": [
                {"id": odoobot_partner.id, "name": "OdooBot"},
                {"id": bob_user.partner_id.id, "name": "Bob"},
            ],
        }
        internal_payload = {
            "discuss.channel": [
                {
                    "description": "secret",
                    "id": public_channel.id,
                    "message_ids": [test_message.id],
                },
            ],
            "discuss.category": [
                {
                    "bus_channel_access_token": public_category._get_bus_channel_access_token(),
                    "id": public_category.id,
                    "name": "Public Channels",
                    "sequence": public_category.sequence,
                },
            ],
            "mail.message": [{"id": test_message.id, "author_id": odoobot_partner.id}],
            "res.partner": [
                {"id": odoobot_partner.id, "email": "odoobot@example.com", "phone": False},
                {"id": bob_user.partner_id.id, "email": "bob@secret.com", "phone": False},
            ],
        }
        with self.assertBus([
            BusResult(public_channel, "mail.record/insert", non_internal_payload),
            BusResult((public_channel, "internal_users"), "mail.record/insert", internal_payload),
        ]):
            store = Store(bus_channel=public_channel)
            store.add(public_channel, _get_fields)
        with self.assertBus([BusResult(portal_user, "mail.record/insert", non_internal_payload)]):
            store = Store(bus_channel=portal_user)
            store.add(public_channel, _get_fields)

    def test_363_clear_fields_for_internal_users(self):
        """Test that clear() removes the fields for internal users, for the internal store of a
        channel target as for a store that is for internal users."""
        public_channel = self.env["discuss.channel"].create(
            {"name": "Public Channel", "group_public_id": False},
        )
        bob_user = new_test_user(self.env, "bob_user", name="Bob", email="bob@secret.com")

        def _get_fields(res):
            res.attr("name")
            res.for_internal_users(["email"])
            res.clear()
            res.attr("phone")

        with self.assertBus(
            [
                BusResult(
                    public_channel,
                    "mail.record/insert",
                    {"res.partner": [{"id": bob_user.partner_id.id, "phone": False}]},
                ),
            ],
        ):
            Store(bus_channel=public_channel).add(bob_user.partner_id, _get_fields)
        with self.assertBus(
            [
                BusResult(
                    bob_user,
                    "mail.record/insert",
                    {"res.partner": [{"id": bob_user.partner_id.id, "phone": False}]},
                ),
            ],
        ):
            Store(bus_channel=bob_user).add(bob_user.partner_id, _get_fields)

    def test_365_target_blocks(self):
        """Test that the target blocks of a field list are evaluated for the target of each store
        the field list is added to."""
        bob_user = new_test_user(self.env, "bob_user", name="Bob", email="bob@secret.com")
        portal_user = new_test_user(self.env, login="portal_user", groups="base.group_portal")
        field_list = Store._format_fields(
            lambda res: (res.attr("name"), res.for_internal_users(["email"])),
            bob_user.partner_id,
        )
        result = Store(bus_channel=bob_user).add(bob_user.partner_id, field_list)._build_result()
        self.assertEqual(
            pop_store_version(result),
            {
                "res.partner": [
                    {"email": "bob@secret.com", "id": bob_user.partner_id.id, "name": "Bob"},
                ],
            },
        )
        result = Store(bus_channel=portal_user).add(bob_user.partner_id, field_list)._build_result()
        self.assertEqual(
            pop_store_version(result),
            {"res.partner": [{"id": bob_user.partner_id.id, "name": "Bob"}]},
        )

    def test_367_for_group(self):
        """Test that for_group() adds its fields only for a target user of the group."""
        alice_user = mail_new_test_user(
            self.env,
            login="alice_user",
            groups="base.group_user,base.group_system",
            name="Alice",
        )
        emma_user = mail_new_test_user(
            self.env,
            login="emma_user",
            groups="base.group_user",
            name="Emma",
        )
        field_list = Store._format_fields(
            lambda res: (res.attr("name"), res.for_group("base.group_system", ["login"])),
            alice_user,
        )
        result = Store(bus_channel=alice_user).add(alice_user, field_list)._build_result()
        self.assertEqual(
            pop_store_version(result),
            {"res.users": [{"id": alice_user.id, "login": "alice_user", "name": "Alice"}]},
        )
        result = Store(bus_channel=emma_user).add(alice_user, field_list)._build_result()
        self.assertEqual(
            pop_store_version(result),
            {"res.users": [{"id": alice_user.id, "name": "Alice"}]},
        )
        channel = self.env["discuss.channel"].create({
            "description": "Text 367",
            "group_public_id": False,
            "name": "Channel 367",
        })
        field_list = Store._format_fields(
            lambda res: (
                res.attr("default_display_mode"),
                res.for_group("base.group_system", ["name"]),
                res.for_internal_users(["description"]),
            ),
            channel,
        )
        with self.assertBus(
            [
                BusResult(
                    channel,
                    "mail.record/insert",
                    {"discuss.channel": [{"default_display_mode": False, "id": channel.id}]},
                ),
                BusResult(
                    (channel, "internal_users"),
                    "mail.record/insert",
                    {"discuss.channel": [{"description": "Text 367", "id": channel.id}]},
                ),
            ],
        ):
            Store(bus_channel=channel).add(channel, field_list)

    def test_368_sync_target_blocks(self):
        """Test that the target blocks of the fields to sync are evaluated for each store, the
        fields for internal users going to the internal store of a channel."""
        channel = self.env["discuss.channel"].create({
            "group_public_id": False,
            "name": "Channel 368",
        })

        def _sync_field_names(self, res):
            res[None].from_method("_store_sync_368_fields")

        def _store_sync_368_fields(self, res):
            res.attr("default_display_mode")
            res.for_internal_users(["description"])

        with (
            patch.object(DiscussChannel, "_sync_field_names", _sync_field_names),
            patch.object(
                DiscussChannel,
                "_store_sync_368_fields",
                _store_sync_368_fields,
                create=True,
            ),
            self.assertBus(
                [
                    BusResult(
                        channel,
                        "mail.record/insert",
                        {
                            "discuss.channel": [
                                {"default_display_mode": "video_full_screen", "id": channel.id},
                            ],
                        },
                    ),
                    BusResult(
                        (channel, "internal_users"),
                        "mail.record/insert",
                        {"discuss.channel": [{"description": "Text 368", "id": channel.id}]},
                    ),
                ],
            ),
        ):
            channel.write({"default_display_mode": "video_full_screen", "description": "Text 368"})

    def test_376_target_group_of_user_from_restricted_env(self):
        """Test that the group of a user target is checked whatever the env it is read in."""
        portal_user = mail_new_test_user(self.env, "portal_user_376", groups="base.group_portal")
        employee = mail_new_test_user(self.env, "user_employee_376")
        portal_env = self.env(user=portal_user)
        self.assertFalse(portal_user._is_internal())
        self.env.transaction.invalidate_ormcache()
        target = Store.Target(employee.with_env(portal_env))
        self.assertTrue(target.is_for_group(portal_env, "base.group_user"))
        self.assertTrue(employee._is_internal())

    def test_369_bus_batch_stores_equal_independent_stores(self):
        """Test that each store of a bus batch gets the result of a store built alone, when it
        changes a relation value read for the whole batch."""
        partner = self.env["res.partner"].create({"name": "Emma"})
        users = [mail_new_test_user(self.env, f"user_369_{i}") for i in range(3)]
        origin_store_avatar_card_fields = ResPartner._store_avatar_card_fields

        def store_avatar_card_fields(partner, res):
            origin_store_avatar_card_fields(partner, res)
            res.many("test_ids", [], value=[], version=False)

        self.patch(ResPartner, "_store_avatar_card_fields", store_avatar_card_fields)

        def add_partner(store):
            return store.add(partner, "_store_avatar_card_fields").add(
                partner,
                [Store.Many("test_ids", [], mode="ADD", value=[{"id": 1}], version=False)],
            )

        expected_by_user = {
            user.id: json.loads(json.dumps(add_partner(Store(bus_channel=user))._build_result())) for user in users
        }
        with self.mock_bus():
            for user in users:
                add_partner(Store(bus_channel=user))
        result_by_user = {
            json.loads(notif.channel)[2]: json.loads(notif.message)["payload"] for notif in self._new_bus_notifs
        }
        self.assertEqual(result_by_user, expected_by_user)

    def test_370_bus_batch_reuses_field_lists(self):
        """Test that the stores of a bus batch reuse the field list built for the same records."""
        group = self.env["res.groups"].create({"name": "Group 370"})
        users = (
            mail_new_test_user(self.env, "user_370_a")
            | mail_new_test_user(self.env, "user_370_b")
            | mail_new_test_user(self.env, "user_370_c")
        )
        users.group_ids = [Command.link(group.id)]
        channel = self.env["discuss.channel"].create({"name": "Channel 370"})
        with (
            patch.object(
                DiscussChannel,
                "_store_channel_fields",
                autospec=True,
                side_effect=DiscussChannel._store_channel_fields,
            ) as store_channel_fields,
            self.assertBus(
                lambda: [
                    BusResult(channel, "mail.record/insert"),
                    *(
                        BusResult(member.partner_id.user_ids, "mail.record/insert")
                        for member in channel.channel_member_ids.sorted("id")
                        if member.partner_id in users.partner_id
                    ),
                ],
            ),
        ):
            channel.group_ids = group
        self.assertEqual(store_channel_fields.call_count, 2)

    def test_371_bus_batch_reads_shared_values_once(self):
        """Test that the stores of a bus batch read the values of the same records once they are
        added to a second store."""
        group = self.env["res.groups"].create({"name": "Group 371"})
        users = (
            mail_new_test_user(self.env, "user_371_a")
            | mail_new_test_user(self.env, "user_371_b")
            | mail_new_test_user(self.env, "user_371_c")
            | mail_new_test_user(self.env, "user_371_d")
        )
        users.group_ids = [Command.link(group.id)]
        channel = self.env["discuss.channel"].create({"name": "Channel 371"})
        token_reads_in_bus_batch = []
        origin_get_avatar_128_access_token = DiscussChannel._get_avatar_128_access_token

        def get_avatar_128_access_token(channel):
            if channel.env.cr.precommit.data.get("mail.store.field_lists") is not None:
                token_reads_in_bus_batch.append(channel)
            return origin_get_avatar_128_access_token(channel)

        self.patch(DiscussChannel, "_get_avatar_128_access_token", get_avatar_128_access_token)
        self._reset_bus()
        with self.mock_bus():
            channel.group_ids = group
        channel_data_by_user = [
            json.loads(notif.message)["payload"]["discuss.channel"]
            for notif in self._new_bus_notifs
            if json.loads(notif.channel)[1:] in (["res.users", user.id] for user in users)
        ]
        self.assertEqual(len(channel_data_by_user), 4)
        self.assertEqual(channel_data_by_user[0][0]["name"], "Channel 371")
        self.assertEqual(channel_data_by_user[1], channel_data_by_user[0])
        self.assertEqual(channel_data_by_user[2], channel_data_by_user[0])
        self.assertEqual(channel_data_by_user[3], channel_data_by_user[0])
        self.assertEqual(len(token_reads_in_bus_batch), 3)

    def test_372_bus_batch_target_blocks_per_target(self):
        """Test that the stores of a bus batch evaluate the target blocks of shared records for
        each target, internal and portal users mixed."""
        partner = self.env["res.partner"].create({"email": "emma@example.com", "name": "Emma"})
        internal_a = mail_new_test_user(self.env, "internal_372_a")
        internal_b = mail_new_test_user(self.env, "internal_372_b")
        internal_c = mail_new_test_user(self.env, "internal_372_c")
        portal_a = mail_new_test_user(self.env, "portal_372_a", groups="base.group_portal")
        portal_b = mail_new_test_user(self.env, "portal_372_b", groups="base.group_portal")
        targets = [internal_a, internal_b, portal_a, internal_c, portal_b]
        with self.mock_bus():
            for user in targets:
                Store(bus_channel=user).add(partner, "_store_avatar_card_fields")
        partner_data_by_user = {
            json.loads(notif.channel)[2]: json.loads(notif.message)["payload"]["res.partner"]
            for notif in self._new_bus_notifs
        }
        for user in targets:
            data = next(p for p in partner_data_by_user[user.id] if p["id"] == partner.id)
            self.assertEqual(data["name"], "Emma")
            if user.share:
                self.assertNotIn("email_normalized", data)
            else:
                self.assertEqual(data.get("email_normalized"), "emma@example.com")

    def test_373_bus_batch_mixed_targets_equal_independent_stores(self):
        """Test that each store of a bus batch gets the notifications of a store built alone, with
        the acting user and a channel with its internal store among the targets."""
        alice_user = mail_new_test_user(self.env, "alice_user_373")
        emma_user = mail_new_test_user(self.env, "emma_user_373")
        portal_user = mail_new_test_user(self.env, "portal_user_373", groups="base.group_portal")
        channel = self.env["discuss.channel"].create({"group_public_id": False, "name": "Channel 373"})
        channel._add_members(users=alice_user | emma_user | portal_user)
        channel = channel.with_user(alice_user)
        targets = [emma_user, alice_user, channel, portal_user]

        self.patch(self.registry["bus.bus"], "_bus_last_id", lambda bus: 0)

        def add_channel(store):
            store.add(channel, "_store_channel_fields").add(emma_user.partner_id, "_store_avatar_card_fields")

        def notifs_by_channel():
            return {notif.channel: json.loads(notif.message)["payload"] for notif in self._new_bus_notifs}

        self._reset_bus()
        expected = {}
        for target in targets:
            with self.mock_bus():
                add_channel(Store(bus_channel=target))
            expected.update(notifs_by_channel())
        with self.mock_bus():
            for target in targets:
                add_channel(Store(bus_channel=target))
        self.assertIn(
            ["discuss.channel", channel.id, "internal_users"],
            [json.loads(bus_channel)[1:] for bus_channel in expected],
        )
        self.assertEqual(notifs_by_channel(), expected)

    def test_374_bus_batch_keeps_target_block_place(self):
        """Test that each store of a bus batch gets the result of a store built alone, when a
        target block is next to fields with the same key and the same related model."""
        partner, first, second = self.env["res.partner"].create(
            [{"name": "Emma"}, {"name": "First"}, {"name": "Second"}],
        )
        users = [mail_new_test_user(self.env, f"user_374_{i}") for i in range(4)]
        origin_store_avatar_card_fields = ResPartner._store_avatar_card_fields

        def store_avatar_card_fields(partner, res):
            origin_store_avatar_card_fields(partner, res)
            res.for_internal_users(
                lambda res: (
                    res.attr("test_key", "from block", version=False),
                    res.many("test_block_ids", ["name"], value=lambda p: first, version=False),
                ),
            )
            res.attr("test_key", "after block", version=False)
            res.attr("test_key_2", "before block", version=False)
            res.for_internal_users(lambda res: res.attr("test_key_2", "from block", version=False))
            res.many("test_after_ids", ["name"], value=lambda p: second, version=False)
            res.for_internal_users(lambda res: res.attr("name", "from block", version=False))
            res.extend(["name"])
            res.attr("email", "attr before", version=False)
            res.for_internal_users(["email"])

        self.patch(ResPartner, "_store_avatar_card_fields", store_avatar_card_fields)

        def add_partner(store):
            return store.add(partner, "_store_avatar_card_fields")

        expected_by_user = {
            user.id: json.loads(json.dumps(add_partner(Store(bus_channel=user))._build_result())) for user in users
        }
        with self.mock_bus():
            for user in users:
                add_partner(Store(bus_channel=user))
        result_by_user = {
            json.loads(notif.channel)[2]: json.loads(notif.message)["payload"] for notif in self._new_bus_notifs
        }
        self.assertEqual(result_by_user, expected_by_user)

    def test_375_bus_batch_leading_target_block(self):
        """Test that each store of a bus batch gets the result of a store built alone, when the
        field list starts with a target block that is false for the target."""
        partner = self.env["res.partner"].create({"name": "Emma"})
        users = [mail_new_test_user(self.env, f"portal_user_375_{i}", groups="base.group_portal") for i in range(4)]

        def store_avatar_card_fields(partner, res):
            res.for_internal_users(["email"])
            res.attr("test_key", "never", predicate=lambda p: False, version=False)

        self.patch(ResPartner, "_store_avatar_card_fields", store_avatar_card_fields)

        def add_partner(store):
            return store.add(partner, "_store_avatar_card_fields")

        expected_by_user = {
            user.id: json.loads(json.dumps(add_partner(Store(bus_channel=user))._build_result())) for user in users
        }
        self.assertEqual([data["id"] for data in expected_by_user[users[0].id]["res.partner"]], [partner.id])
        with self.mock_bus():
            for user in users:
                add_partner(Store(bus_channel=user))
        result_by_user = {
            json.loads(notif.channel)[2]: json.loads(notif.message)["payload"] for notif in self._new_bus_notifs
        }
        self.assertEqual(result_by_user, expected_by_user)

    def test_390_add_no_loop(self):
        """Test that store.add() does not loop indefinitely but it is still allowed to process
        consecutive calls."""
        user_a = new_test_user(self.env, "test_user_390@example.com")
        store = Store()
        store.add(user_a, "_store_im_status_fields")
        data = store._build_result()
        self.assertEqual(data["res.users"][0]["im_status"], "offline")
        self.env["mail.presence"]._update_presence(user_a)
        store.add(user_a, "_store_im_status_fields")
        data2 = store._build_result()
        self.assertEqual(data2["res.users"][0]["im_status"], "online")

    def test_391_add_no_loop_callable_identity_obj(self):
        def _store_partner_test_fields(res):
            res.attr("test", lambda p: p.id, predicate=lambda p: p.id, version=False)
            res.one("main_user_id", _store_user_test_fields, version=False)

        def _store_user_test_fields(res):
            res.attr("test", lambda u: u.id, predicate=lambda u: u.id, version=False)
            res.one("partner_id", _store_partner_test_fields)

        user = new_test_user(self.env, "test_user_391@example.com")
        data = Store().add(user, _store_user_test_fields)._build_result()
        self.assertEqual(data["res.partner"][0]["test"], user.partner_id.id)
        self.assertEqual(data["res.users"][0]["test"], user.id)

    def test_392_add_callable_identity_captured_values(self):
        partner = self.env["res.partner"].create({"name": "Test Partner 392"})
        attachment = self.env["ir.attachment"].create({"name": "test_392.txt", "raw": b"392"})
        messages = partner.message_post(body="a") + partner.message_post(body="b")
        messages.attachment_ids = attachment
        data = (
            Store()
            .add(
                messages,
                lambda res: res.many(
                    "attachment_ids",
                    [],
                    dynamic_fields=lambda res, message: res.for_current_user(
                        lambda res: res.attr("test", message.id, version=False),
                    ),
                ),
            )
            ._build_result()
        )
        self.assertEqual(data["ir.attachment"][0]["test"], messages[1].id)
        self.assertNotEqual(
            Store._deep_freeze(messages[0]._store_message_fields),
            Store._deep_freeze(messages[1]._store_message_fields),
        )

    def test_393_delayed_add(self):
        """Test that delayed store.add() postpones reading fields until _build_result()."""
        user_a = new_test_user(self.env, "test_user_390@example.com")
        store = Store()
        store.add(user_a, "_store_im_status_fields")
        self.assertEqual(user_a.im_status, "offline")
        self.env["mail.presence"]._update_presence(user_a)
        data = store._build_result()
        self.assertEqual(data["res.users"][0]["im_status"], "online")

    def test_394_callable_identity_captured_records_and_empty_cell(self):
        partners = self.env["res.partner"].create([{"name": "A 394"}, {"name": "B 394"}])

        def get_fields(records):
            return lambda res: res.attr("test", records.ids)

        def get_identity_before_assignment():
            def fields(res):
                res.attr("test", value)

            identity = Store._deep_freeze(fields)
            value = "assigned after the identity"
            return identity

        self.assertEqual(
            Store._deep_freeze(get_fields(partners)),
            Store._deep_freeze(get_fields(partners)),
        )
        self.assertNotEqual(
            Store._deep_freeze(get_fields(partners)),
            Store._deep_freeze(get_fields(partners.with_context(test_394=True))),
        )
        self.assertNotEqual(
            Store._deep_freeze(get_fields(partners)),
            Store._deep_freeze(get_fields(partners[::-1])),
        )
        self.assertNotEqual(
            Store._deep_freeze({"records": partners}),
            Store._deep_freeze({"records": partners[::-1]}),
        )
        self.assertTrue(get_identity_before_assignment())

    def test_395_delayed_add_ignores_deleted_record(self):
        """Test that delayed store.add() ignores deleted records."""
        user_a = new_test_user(self.env, "test_user_390@example.com")
        store = Store()
        store.add(user_a, ["name"])
        user_a.unlink()
        data = store._build_result()
        self.assertFalse(data)

    def test_396_add_no_loop_fresh_captured_values(self):
        def _store_partner_test_fields(res):
            captured = {}
            res.attr(
                "test",
                lambda p: p.id,
                predicate=lambda p: captured is not None,
                version=False,
            )
            res.one("main_user_id", _store_user_test_fields, version=False)

        def _store_user_test_fields(res):
            captured = []
            res.attr(
                "test",
                lambda u: u.id,
                predicate=lambda u: captured is not None,
                version=False,
            )
            res.one("partner_id", _store_partner_test_fields)

        class StoreTestFields:
            def partner_fields(self, res):
                res.one("main_user_id", StoreTestFields().user_fields, version=False)

            def user_fields(self, res):
                res.one("partner_id", StoreTestFields().partner_fields)

        user = new_test_user(self.env, "test_user_396@example.com")
        data = Store().add(user, _store_user_test_fields)._build_result()
        self.assertEqual(data["res.partner"][0]["test"], user.partner_id.id)
        self.assertEqual(data["res.users"][0]["test"], user.id)
        data = Store().add(user, StoreTestFields().user_fields)._build_result()
        self.assertEqual(data["res.partner"][0]["main_user_id"], user.id)
        self.assertEqual(data["res.users"][0]["partner_id"], user.partner_id.id)

    def test_397_delayed_delete_keeps_deleted_record(self):
        """Test that delayed store.delete() keeps deleted records."""
        user_a = new_test_user(self.env, "test_user_390@example.com")
        store = Store()
        user_a.unlink()
        store.add(user_a, ["name"])
        store.delete(user_a)
        data = store._build_result()
        self.assertEqual({"res.users": [{"id": user_a.id, "_DELETE": True}]}, data)

    def test_399_attr_version_survives_unversioned_sibling_field(self):
        user_a = new_test_user(self.env, "test_user_399@example.com")
        explicit_version = fields.Datetime.now() - timedelta(days=1)

        def _get_fields(res):
            res.attr("name", version=lambda u: explicit_version)
            res.attr("email")

        store = Store()
        store.add(user_a, _get_fields)
        data = store._build_result()
        record = data["res.users"][0]
        self.assertEqual(
            record["__field_versions__"]["name"],
            explicit_version.isoformat(timespec="microseconds"),
        )
        self.assertNotEqual(record["__version__"], explicit_version.isoformat(timespec="microseconds"))

    def test_398_unstored_fields_are_versioned_with_their_dependencies(self):
        user_a = new_test_user(self.env, "test_user_398@example.com")
        older, newer = datetime(2020, 1, 1), datetime(2020, 1, 2)

        def set_write_dates(user_date, partner_date):
            # Within a test, every write shares the same transaction timestamp.
            self.env.flush_all()
            self.env.cr.execute(
                "UPDATE res_users SET write_date = %s WHERE id = %s", [user_date, user_a.id],
            )
            self.env.cr.execute(
                "UPDATE res_partner SET write_date = %s WHERE id = %s",
                [partner_date, user_a.partner_id.id],
            )
            self.env.invalidate_all()

        def _get_fields(res):
            res.extend(["email", "name"])
            res.attr("fake", 42)
            res.attr("is_admin", lambda u: False)
            res.attr("explicit_unversioned", 1, version=False)

        def get_field_versions():
            store = Store()
            store.add(user_a, _get_fields)
            return store._build_result()["res.users"][0]["__field_versions__"]

        with self.assertLogs("odoo.addons.mail.tools.discuss", "WARNING") as logs:
            set_write_dates(newer, older)
            field_versions = get_field_versions()
            set_write_dates(older, newer)
            self.assertEqual(get_field_versions()["name"], newer.isoformat(timespec="microseconds"))
        self.assertEqual(
            field_versions,
            {
                # Related (inherited): latest write_date of the records along the path.
                "email": newer.isoformat(timespec="microseconds"),
                "name": newer.isoformat(timespec="microseconds"),
                "fake": None,
                "is_admin": None,
                "explicit_unversioned": None,
            },
        )
        # Explicit opt-out is silent.
        self.assertEqual(
            {line.split(" ")[1] for line in logs.output},
            {"res.users.fake", "res.users.is_admin"},
        )

    def test_399_unstored_field_without_reliable_version(self):
        user = new_test_user(self.env, "test_user_399@example.com")
        # Depending on an x2many: unlinking does not write the linked record.
        self.assertIsNone(Store._get_unstored_field_version(user, "login_date"))
        # Depending on the context: no single version.
        self.assertIsNone(Store._get_unstored_field_version(user, "vat_label"))
        # Stored fields and unknown fields have no unstored version.
        self.assertIsNone(Store._get_unstored_field_version(user, "login"))
        self.assertIsNone(Store._get_unstored_field_version(user, "unknown_field"))

    def test_399_unstored_many_add_warning(self):
        channel = self.env["discuss.channel"].create({"name": "General"})
        message = channel.message_post(body="Hello")

        def build(**kwargs):
            store = Store()
            store.add(
                channel,
                lambda res: res.many("messages", [], value=message, mode="ADD", **kwargs),
            )
            store._build_result()

        with self.assertLogs("odoo.addons.mail.tools.discuss", "WARNING") as logs:
            build()
        self.assertEqual(len(logs.output), 1)
        self.assertIn("discuss.channel.messages", logs.output[0])
        # Explicit versions are silent, as a callable too.
        with self.assertNoLogs("odoo.addons.mail.tools.discuss", "WARNING"):
            build(version=False)
            build(version=lambda c: c.write_date)
        # Nothing to send: nothing to warn about.
        store = Store()
        with self.assertNoLogs("odoo.addons.mail.tools.discuss", "WARNING"):
            store.add(
                channel,
                lambda res: res.many("messages", [], value=[], mode="ADD"),
            )
            store._build_result()

    def test_399_unversioned_field_warns_once_per_add(self):
        users = new_test_user(self.env, "test_user_399_a@example.com") | new_test_user(
            self.env, "test_user_399_b@example.com"
        )
        store = Store()
        store.add(users, lambda res: res.attr("fake", 42))
        with self.assertLogs("odoo.addons.mail.tools.discuss", "WARNING") as logs:
            store._build_result()
        self.assertEqual(len(logs.output), 1)

    # 4xx Tests many command modes

    def test_450_replace_clear_existing_data(self):
        general = self.env["discuss.channel"].create({"name": "General"})
        general.message_post(body="Message 1")
        general.message_post(body="Message 2")
        store = Store()
        store.add(
            general,
            lambda res: (
                res.many("messages", [], value=general.message_ids[0], mode="ADD", version=False),
                res.many("messages", [], value=general.message_ids[1], mode="REPLACE"),
            ),
        )
        data = store._build_result()
        self.assertEqual(data["discuss.channel"][0]["messages"], general.message_ids[1].ids)

    def test_460_replace_wrapped_into_command_when_multiple_commands_are_added(self):
        general = self.env["discuss.channel"].create({"name": "General"})
        general.message_post(body="Message 1")
        general.message_post(body="Message 2")
        general.message_post(body="Message 3")
        store = Store()
        store.add(
            general,
            lambda res: res.many("messages", [], value=general.message_ids, mode="REPLACE"),
        )
        data = store._build_result()
        store = Store()
        self.assertEqual(data["discuss.channel"][0]["messages"], general.message_ids.ids)
        store.add(
            general,
            lambda res: (
                res.many("messages", [], value=general.message_ids, mode="REPLACE"),
                res.many("messages", [], value=general.message_ids[2], mode="DELETE"),
            ),
        )
        data = store._build_result()
        pop_store_version(data)
        self.assertEqual(
            data["discuss.channel"][0]["messages"],
            [("REPLACE", general.message_ids.ids), ("DELETE", general.message_ids[2].ids)],
        )

    def test_470_many_commands_accumulated_for_fake_fields(self):
        general = self.env["discuss.channel"].create({"name": "General"})
        store = Store()
        store.add(general, lambda res: res.many("messages", [], value=[1], mode="DELETE"))
        store.add(
            general, lambda res: res.many("messages", [], value=[2], mode="ADD", version=False),
        )
        data = store._build_result()
        pop_store_version(data)
        self.assertEqual(
            data["discuss.channel"][0]["messages"],
            [("DELETE", [1]), ("ADD", [2])],
        )

    def test_480_many_fake_field_per_record(self):
        general = self.env["discuss.channel"].create({"name": "General"})
        holiday = self.env["discuss.channel"].create({"name": "Holiday"})
        store = Store()
        store.add(
            general | holiday,
            lambda res: res.many("messages", [], value=lambda m: [m.id], mode="DELETE"),
        )
        data = store._build_result()
        pop_store_version(data)
        channels = data["discuss.channel"]
        self.assertEqual(channels[0]["messages"], [("DELETE", [general.id])])
        self.assertEqual(channels[1]["messages"], [("DELETE", [holiday.id])])

    def test_490_many_delete_versioned_with_transaction_time(self):
        general = self.env["discuss.channel"].create({"name": "General"})
        store = Store()
        store.add(general, lambda res: res.many("messages", [], value=[1], mode="DELETE"))
        data = store._build_result()
        self.assertEqual(
            data["discuss.channel"][0]["messages"],
            [
                (
                    "DELETE",
                    [{"id": 1, "__version__": self.env.cr.now().isoformat(timespec="microseconds")}],
                ),
            ],
        )
