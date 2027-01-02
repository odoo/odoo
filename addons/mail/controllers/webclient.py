# Part of Odoo. See LICENSE file for full copyright and licensing details.
from collections import defaultdict

from odoo.exceptions import AccessError, MissingError
from odoo.fields import Domain
from odoo.http import request

from odoo.addons.mail.controllers.thread import ThreadController
from odoo.addons.mail.models.mail_message import SHARE_DOMAIN
from odoo.addons.mail.tools.discuss import Store
from odoo.addons.mail.tools.store_handler import store_handler


class WebclientController(ThreadController):
    """Generic store handlers for the web client."""

    def _process_request_loop(self, store: Store, fetch_params):
        # aggregate of messages to return, to batch them in a single query when all the fetch
        # params have been processed
        # sudo: mail.message - public has no access on messages, aggregated messages are access-checked
        request.update_context(
            messages=request.env["mail.message"].sudo(request.env.user._is_public()),
            add_inbox_fields=False,
            add_chatter_fields=False,
        )
        super()._process_request_loop(store, fetch_params)
        if messages := request.env.context["messages"]:
            fields_params = {
                **({"inbox_fields": True} if request.env.context["add_inbox_fields"] else {}),
                **({"chatter_fields": True} if request.env.context["add_chatter_fields"] else {}),
            }
            if request.env.context["add_inbox_fields"]:
                # sudo: bus.bus: reading non-sensitive last id
                bus_last_id = request.env["bus.bus"].sudo()._bus_last_id()
                store.add(messages, "_store_message_fields", fields_params=fields_params)
                for records in messages._records_by_model_name().values():
                    if not isinstance(records, request.env.registry["mail.thread"]):
                        continue
                    store.add(
                        records,
                        lambda res: (
                            # sudo: mail.thread: users can read their own message_needaction_counter on the thread
                            res.attr("message_needaction_counter", sudo=True, version=False),
                            res.attr(
                                "message_needaction_counter_bus_id", bus_last_id, version=False,
                            ),
                        ),
                        as_thread=True,
                    )
            else:
                store.add(messages, "_store_message_fields", fields_params=fields_params)

    @store_handler("mail.thread", audience="internal")
    def store_mail_thread(self, store, thread_model, thread_id, request_list):
        thread = self._get_thread_with_access(thread_model, thread_id, mode="read")
        if not thread:
            thread = request.env[thread_model].browse(thread_id)
            store.add(
                thread,
                lambda res: (
                    res.attr("hasReadAccess", False, version=False),
                    res.attr("hasWriteAccess", False, version=False),
                ),
                as_thread=True,
            )
        else:
            store.add(
                thread,
                "_store_thread_fields",
                fields_params={"request_list": request_list, "chatter_fields": True},
                as_thread=True,
            )

    @store_handler("init_messaging", audience="everyone")
    def store_init_messaging(self, store: Store):
        member_domain = [("is_self", "=", True), ("rtc_inviting_session_id", "!=", False)]
        channels = request.env["discuss.channel"].search_fetch(
            [("channel_member_ids", "any", member_domain)],
        )
        if request.env.user._is_internal():
            # sudo: res.partner - reading the odoobot partner id is acceptable
            odoobot = request.env.ref("base.partner_root").sudo()
            odoobot_chat = request.env["discuss.channel"].search_fetch([
                ("channel_type", "=", "chat"),
                ("is_member", "=", True),
                ("channel_member_ids.partner_id", "=", odoobot.id),
            ])
            channels |= odoobot_chat
        request.update_context(channels=request.env.context["channels"] | channels)

    @store_handler("res.partner", audience="everyone")
    def store_get_res_partner(self, store: Store, id):
        partner = request.env["res.partner"].search_fetch([("id", "=", id)])
        store.add(partner, "_store_partner_fields")

    @store_handler("res.users", audience="everyone")
    def store_get_res_users(self, store: Store, id):
        user = request.env["res.users"].search_fetch([("id", "=", id)])
        store.add(user, "_store_user_fields")

    @store_handler("res.role")
    def store_get_res_role(self, store: Store, id):
        role = request.env["res.role"].search_fetch([("id", "=", id)], ["active", "name"])
        # Counts the role members: no write_date reflects it.
        store.add(
            role,
            lambda res: (res.attr("active"), res.attr("name"), res.attr("user_ids_count", version=False)),
        )

    @store_handler("/mail/role/members")
    def store_get_role_members(self, store: Store, role_id, limit, exclude_ids=()):
        """Resolves with a page of the role members' partners, sorted by name, excluding the ones
        already known client-side (see `ListLoader`), and with the role.
        The role is False when it is deleted or archived; archived members are left out, so a
        role whose members are all archived resolves with no partners."""
        role = request.env["res.role"].search_fetch([("id", "=", role_id)], ["name"])
        # sudo: res.partner - all the members a role mention notifies, including portal users of other companies
        partners = request.env["res.partner"].sudo().search(
            Domain("user_ids.role_ids", "in", role.ids)
            & Domain("active", "in", [True, False])
            & Domain("id", "not in", exclude_ids),
            order="name, id",
            limit=limit,
        )
        store.resolve_data_request(
            lambda res: (
                res.one("role", ["name"], value=role),
                res.many("partners", ["name", "write_date"], value=partners, version=False),
            ),
        )

    @store_handler("mail.activity")
    def store_get_mail_activity(self, store: Store, ids):
        activities = request.env["mail.activity"].with_context(active_test=False).search_fetch(
            [("id", "in", ids)]
        )
        store.add(activities, "_store_activity_fields")

    @store_handler("mail.message")
    def store_get_mail_message(self, store: Store, ids):
        """Messages linked in the composer, as added once posted (`_store_linked_messages_fields`)."""
        # no sudo: the ids come from the composer content
        messages = request.env["mail.message"].search(Domain("id", "in", ids))
        rec_by_m = messages._record_by_message()
        store.add(
            messages,
            lambda res: (
                res.extend(["model", "res_id"]),
                # sudo: mail.thread - reading record name of accessible message is acceptable
                res.one(
                    "thread",
                    lambda res: res.attr("display_name", version=False),
                    value=rec_by_m.get,
                    as_thread=True,
                    sudo=True,
                    version=lambda m: m.write_date,
                ),
            ),
        )

    @store_handler("record_link")
    def store_get_record_link(self, store: Store, model, ids):
        """Names of the records linked in a message body that the user can read. Invalid params are
        ignored, as raising would fail the other fetches of the request."""
        if (
            not isinstance(model, str)
            or model not in request.env
            or request.env[model]._abstract
            or not isinstance(ids, list)
            or not all(isinstance(id_, int) and not isinstance(id_, bool) for id_ in ids)
        ):
            return
        records = request.env[model].with_context(
            allowed_company_ids=request.env.user._get_company_ids(),
        ).browse(ids).exists()._filtered_access("read")
        try:
            records.mapped("display_name")
        except (AccessError, MissingError):
            return
        # display_name depends on the context: no reliable version.
        store.add(
            records,
            lambda res: res.attr("display_name", version=False),
            as_thread=True,
        )

    @store_handler("/mail/poll_option/votes", audience="everyone")
    def store_poll_option_votes(self, store: Store, poll_option_id):
        # sudo - mail.poll.option: validated by "_get_thread_with_access" afterwards.
        if opt_sudo := request.env["mail.poll.option"].sudo().search([("id", "=", poll_option_id)]):
            message = opt_sudo.poll_id.start_message_id
            if self._get_thread_with_access(message.model, message.res_id, mode="read"):
                store.add(opt_sudo.vote_ids, "_store_vote_fields")

    @store_handler("failures")
    def store_get_failures(self, store: Store):
        domain = [
            ("author_id", "=", request.env.user.partner_id.id),
            ("notification_status", "in", ("bounce", "exception")),
            ("mail_message_id.message_type", "!=", "user_notification"),
            ("mail_message_id.model", "!=", False),
            ("mail_message_id.res_id", "!=", 0),
        ]
        # sudo as to not check ACL, which is far too costly
        # sudo: mail.notification - return only failures of current user as author
        notifications = request.env["mail.notification"].sudo().search(domain, limit=100)
        found = defaultdict(list)
        for message in notifications.mail_message_id:
            found[message.model].append(message.res_id)
        existing = {
            model: set(request.env[model].browse(ids).exists().ids)
            for model, ids in found.items()
        }
        valid, lost = notifications.partitioned(
            lambda n: n.mail_message_id.res_id in existing[n.mail_message_id.model]
        )
        # might break readonly status of mail/store, but in really rare cases
        # and solves it by removing useless notifications
        if lost:
            lost.sudo().unlink()  # no unlink right except admin, ok to remove as lost anyway
        store.add(valid.mail_message_id, "_store_notification_fields")

    @store_handler("/mail/thread/messages", audience="everyone", readonly=False)
    def store_get_thread_messages(
        self,
        store: Store,
        thread_model,
        thread_id,
        fetch_params=None,
        access_params=None,
    ):
        request.update_context(add_chatter_fields=True)
        # chatter of mail.thread documents only, other models (e.g. channels) use their own routes
        if (
            thread_model not in request.env or
            not isinstance(request.env[thread_model], request.env.registry["mail.thread"])
        ):
            return
        if thread := self._get_thread_with_access(
            thread_model,
            thread_id,
            mode="read",
            **(access_params or {}),
        ):
            domain = Domain.TRUE
            if not request.env.user._is_internal() or not thread.sudo(False).has_access("read"):
                domain = (
                    SHARE_DOMAIN
                    & Domain("message_type", "in", thread._get_customer_portal_message_types())
                    & ~request.env["mail.message"]._get_empty_domain()
                )
            messages = self._resolve_messages(
                store,
                domain=domain,
                thread=thread,
                fetch_params=fetch_params,
                # sudo: public has no access on messages, thread access is checked and domain restricted to shared messages
                sudo=thread.env.su or request.env.user._is_public(),
            )
            if not request.env.user._is_public():
                messages.set_message_done()

    @store_handler("systray_get_activities")
    def store_systray_get_activities(self, store: Store):
        # sudo: bus.bus: reading non-sensitive last id
        bus_last_id = request.env["bus.bus"].sudo()._bus_last_id()
        groups = request.env["res.users"]._get_activity_groups()
        store.add_global_values(
            activities_to_assign_count=request.env["res.users"]._get_activities_to_assign_count(),
            activityCounter=sum(group.get("total_count", 0) for group in groups),
            activity_counter_bus_id=bus_last_id,
            activity_groups=groups,
        )

    @store_handler("mail.canned.response")
    def store_mail_canned_response(self, store: Store):
        domain = [
            "|",
            ("create_uid", "=", request.env.user.id),
            ("group_ids", "in", request.env.user.all_group_ids.ids),
        ]
        store.add(
            request.env["mail.canned.response"].search_fetch(domain),
            "_store_canned_response_fields",
        )

    @store_handler("avatar_card")
    def store_avatar_card(self, store: Store, id=None, model=None, with_roles=False):
        if not id or model not in self._get_supported_avatar_card_models():
            return
        context = {
            "active_test": False,
            "allowed_company_ids": request.env.user._get_company_ids(),
        }
        record = request.env[model].with_context(**context).search([("id", "=", id)])
        store.add(record, "_store_avatar_card_fields")
        # res.role is readable by internal users only
        if with_roles and model in ("res.users", "res.partner") and request.env.user._is_internal():
            user = record if model == "res.users" else record.main_user_id
            # sudo: res.users - can access roles of user of accessible partner
            # active_test: archived roles are not shown
            store.add(
                user.sudo().with_context(active_test=True),
                lambda res: res.many("role_ids", ["name"]),
            )

    @classmethod
    def _get_supported_avatar_card_models(self):
        return ["res.users", "res.partner"]

    @classmethod
    def _resolve_messages(
        self,
        store: Store,
        /,
        *,
        domain=None,
        thread=None,
        fetch_params=None,
        add_to_store=True,
        sudo=False,
    ):
        fetch_res = (
            request.env["mail.message"]
            .sudo(sudo)
            ._message_fetch(domain, thread=thread, **(fetch_params or {}))
        )
        messages = fetch_res.pop("messages")
        if add_to_store:
            request.update_context(messages=request.env.context["messages"] | messages)
        store.resolve_data_request(
            lambda res: (
                [res.attr(k, v, version=False) for k, v in fetch_res.items()],
                res.many("messages", [], value=messages, version=False),
            ),
        )
        return messages
