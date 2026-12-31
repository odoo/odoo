# Part of Odoo. See LICENSE file for full copyright and licensing details.

from markupsafe import Markup
from werkzeug.exceptions import NotFound

from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.http import request
from odoo.tools.misc import verify_limited_field_access_token

from odoo.addons.mail.controllers.store import StoreController
from odoo.addons.mail.tools.discuss import Store, mail_route


class ThreadController(StoreController):

    # access helpers
    # ------------------------------------------------------------

    @classmethod
    def _get_message_with_access(cls, message_id, mode="read", **kwargs):
        """ Simplified getter that filters access params only, making model methods
        using strong parameters. """
        message_su = (
            request.env["mail.message"]
            .sudo()
            .with_context(active_test=False)
            .search_fetch([("id", "=", message_id)])
            .with_context(active_test=True)
        )
        if not message_su:
            return message_su
        return message_su._get_with_access(
            mode=mode,
            **{
                key: value for key, value in kwargs.items()
                if key in request.env[message_su.model or 'mail.thread']._get_allowed_access_params()
            },
        )

    @classmethod
    def _get_thread_with_access_for_post(cls, thread_model, thread_id, **kwargs):
        """ Helper allowing to fetch thread with access when requesting 'create'
        access on mail.message, aka rights to post on the document. Default
        behavior is to rely on _mail_post_access but it might be customized.
        See '_mail_get_operation_for_mail_message_operation'. """
        thread_su = request.env[thread_model].sudo().browse(int(thread_id))
        for document_domain, access_mode in thread_su._mail_get_operation_for_mail_message_operation('create'):
            if thread_su.filtered_domain(document_domain):
                break
        else:
            return request.env[thread_model]  # match _get_thread_with_access void result
        return cls._get_thread_with_access(thread_model, thread_id, mode=access_mode, **kwargs)

    @classmethod
    def _get_thread_with_access(cls, thread_model, thread_id, mode="read", **kwargs):
        """ Simplified getter that filters access params only, making model methods
        using strong parameters. """
        return request.env[thread_model]._get_thread_with_access(
            int(thread_id), mode=mode, **{
                key: value for key, value in kwargs.items()
                if key in request.env[thread_model]._get_allowed_access_params()
            },
        )

    # main routes
    # ------------------------------------------------------------

    @mail_route("/mail/thread/recipients", methods=["POST"], type="jsonrpc", auth="user")
    def mail_thread_recipients(self, thread_model, thread_id, message_id=None):
        """ Fetch discussion-based suggested recipients, creating partners on the fly """
        thread = self._get_thread_with_access(thread_model, thread_id, mode='read')
        if message_id:
            message = self._get_message_with_access(message_id, mode="read")
            suggested = thread._message_get_suggested_recipients(
                reply_message=message, no_create=False,
            )
        else:
            suggested = thread._message_get_suggested_recipients(
                reply_discussion=True, no_create=False,
            )
        return [
            {
                'email': info['email'],
                'id': info['partner_id'],
                'name': info['name'],
                'recipient_type': info['recipient_type'],
            }
            for info in suggested if info['partner_id']
        ]

    @mail_route("/mail/thread/recipients/get_suggested_recipients", methods=["POST"], type="jsonrpc", auth="user")
    def mail_thread_recipients_get_suggested_recipients(self, thread_model, thread_id, partner_ids=None, main_email=False):
        """This method returns the suggested recipients with updates coming from the frontend.
        :param thread_model: Model on which we are currently working on.
        :param thread_id: ID of the document we need to compute
        :param partner_ids: IDs of new customers that were edited on the frontend, usually only the customer but could be more.
        :param main_email: New email edited on the frontend linked to the @see _mail_get_primary_email_field
        """
        thread = self._get_thread_with_access(thread_model, thread_id)
        partner_ids = request.env['res.partner'].search([('id', 'in', partner_ids)])
        recipients = thread._message_get_suggested_recipients(reply_discussion=True, additional_partners=partner_ids, primary_email=main_email)
        if partner_ids:
            old_customer_ids = set(thread._mail_get_partners()[thread.id].ids) - set(partner_ids.ids)
            recipients = list(filter(lambda rec: rec.get('partner_id') not in old_customer_ids, recipients))
        return [{key: recipient[key] for key in recipient if key in ['name', 'email', 'partner_id']} for recipient in recipients]

    @mail_route("/mail/partner/from_email", methods=["POST"], type="jsonrpc", auth="user")
    def mail_thread_partner_from_email(self, thread_model, thread_id, emails):
        thread = self._get_thread_with_access(thread_model, thread_id)
        if not thread:
            raise NotFound()
        partners = [
            {"id": partner.id, "name": partner.name, "email": partner.email}
            for partner in thread._partner_find_from_emails_single(
                emails, no_create=not request.env.user.has_group("base.group_partner_manager")
            )
        ]
        return partners

    @mail_route("/mail/read_subscription_data", methods=["POST"], type="jsonrpc", auth="user")
    def read_subscription_data(self, follower_id):
        """Get subscription data for a follower.

        Computes:

        - message_subtype_data: data about document subtypes: which are
            available, which are followed if any"""
        # limited to internal, who can read all followers
        follower = request.env["mail.followers"].browse(follower_id)
        follower.check_access("read")
        record = request.env[follower.res_model].browse(follower.res_id)
        record.check_access("read")
        # find current model subtypes, add them to a dictionary
        subtypes = record._mail_get_message_subtypes()
        if follower.partner_id.partner_share:
            subtypes = subtypes.filtered(lambda subtype: not subtype.internal)
        store = Store().add(subtypes, ["name", "parent_id"]).add(follower, ["subtype_ids"])
        relation_subtype_id = request.env["mail.message.subtype"].search_fetch(
            [("parent_id.res_model", "=", record._name)], field_names=["relation_field"], limit=1)
        parent_record = record[relation_subtype_id.relation_field] if relation_subtype_id else None
        store.add(parent_record, "_store_model_name_fields", as_thread=True)
        store.add(record, "_store_model_name_fields", as_thread=True)
        return {
            "store_data": store,
            "subtype_ids": subtypes.sorted(
                key=lambda s: (
                    s.parent_id.res_model or "",
                    s.res_model or "",
                    s.internal,
                    s.sequence,
                ),
            ).ids,
            "parent_id": parent_record.id if parent_record else None,
            "parent_model": parent_record._name if parent_record else None,
        }

    @mail_route(
        "/mail/thread/followers",
        methods=["POST"],
        type="jsonrpc",
        auth="user",
        replica=True,
    )
    def mail_thread_followers(
        self, thread_model, thread_id, exclude_ids=None, limit=20, search_term=None,
    ):
        """This method returns a page of followers sorted by name and then by id,
        excluding the ones already known client-side (see `ListLoader`).
        :param thread_model: Model on which we are currently working.
        :param thread_id: ID of the document whose followers are fetched.
        :param exclude_ids: IDs of the followers already fetched.
        :param limit: Maximum number of followers to fetch.
        :param search_term: Term used to filter followers by name or email.
        :return: Follower data and IDs. If exclude_ids is empty or len(followers) < limit, returns:
            followersCount: including the current user, to update the global thread count.
        :rtype: dict
        """
        thread = self._get_thread_with_access(thread_model, thread_id)
        if not thread:
            raise NotFound()
        thread_domain = (
            Domain("res_id", "=", thread_id)
            & Domain("res_model", "=", thread_model)
        )
        domain = thread_domain & Domain("partner_id", "!=", request.env.user.partner_id.id)
        if search_term:
            domain &= (
                Domain("name", "ilike", search_term)
                | Domain("email", "ilike", search_term)
            )
        if exclude_ids:
            domain &= Domain("id", "not in", exclude_ids)
        followers = request.env["mail.followers"].search_fetch(
            domain, limit=limit, order="name ASC, id ASC",
        )
        store = Store().add(followers, "_store_follower_fields")
        result = {"store_data": store, "follower_ids": followers.ids}
        if not exclude_ids or len(followers) < limit:
            store.add(
                thread,
                lambda res: res.attr(
                    "followersCount",
                    request.env["mail.followers"].search_count(thread_domain),
                    version=False,
                ),
                as_thread=True,
            )
        return result

    def _prepare_message_data(self, post_data, *, thread, from_create=True, **kwargs):
        res = {
            key: value
            for key, value in post_data.items()
            if key in thread._get_allowed_message_params()
        }
        if from_create:
            thread_su = thread.sudo()
            access_mode = None
            for domain, mode in thread_su._mail_get_operation_for_mail_message_operation("create"):
                if thread_su.filtered_domain(domain):
                    access_mode = mode
                    break
            if (
                not request.env.user._is_internal()
                or not access_mode
                or not thread.sudo(False)
                .with_context(allowed_company_ids=[])
                .has_access(access_mode)
            ):
                res["message_type"] = "comment"
                res["subtype_xmlid"] = "mail.mt_comment"
            else:
                res.setdefault("message_type", "comment")
        if (attachment_ids := post_data.get("attachment_ids")) is not None:
            attachments = request.env["ir.attachment"].browse(map(int, attachment_ids))
            if not attachments._has_attachments_ownership(post_data.get("attachment_tokens")):
                msg = self.env._(
                    "One or more attachments do not exist, or you do not have the rights to access them.",
                )
                raise UserError(msg)
            res["attachment_ids"] = attachments.ids
        if "body" in post_data:
            # User input is HTML string, so it needs to be in a Markup.
            # It will be sanitized by the field itself when writing on it.
            res["body"] = Markup(post_data["body"]) if post_data["body"] else post_data["body"]
        partners = request.env["res.partner"].browse(map(int, post_data.get("partner_ids") or []))
        partners_cc = request.env["res.partner"].browse(map(int, post_data.get("partner_cc_ids") or []))
        partner_emails = post_data.get("partner_emails")
        partner_cc_emails = post_data.get("partner_cc_emails")
        role_ids = post_data.get("role_ids")
        if partners or partner_emails or partners_cc or partner_cc_emails or role_ids is not None:
            if role_ids:
                # sudo - res.users: getting partners linked to the role is allowed.
                partners |= (
                    request.env["res.users"]
                    .sudo()
                    .search_fetch([("role_ids", "any", [("id", "in", role_ids)])], ["partner_id"])
                    .partner_id
                )
            if partner_emails:
                partners |= thread._partner_find_from_emails_single(
                    partner_emails,
                    no_create=not request.env.user.has_group("base.group_partner_manager"),
                )
            if partner_cc_emails:
                partners_cc |= thread._partner_find_from_emails_single(
                    partner_cc_emails,
                    no_create=not request.env.user.has_group("base.group_partner_manager"),
                )
            for source, target in ((partners, 'partner_ids'), (partners_cc, 'partner_cc_ids')):
                res[target] = source.filtered(
                    lambda p: (not self.env.user.share and p.has_access("read"))
                    or (
                        verify_limited_field_access_token(
                            p,
                            "id",
                            post_data.get("partner_ids_mention_token", {}).get(str(p.id), ""),
                            scope="mail.message_mention",
                        )
                    ),
                ).ids
        return res

    @mail_route("/mail/message/post", methods=["POST"], type="jsonrpc", auth="public")
    def mail_message_post(self, thread_model, thread_id, post_data, context=None, **kwargs):
        store = Store()
        request.update_context(message_post_store=store)
        if context:
            request.update_context(**context)
        request.env["mail.canned.response"]._update_last_used(kwargs.get("canned_response_ids", []))
        thread = self._get_thread_with_access_for_post(thread_model, thread_id, **kwargs)
        if not thread:
            raise NotFound()
        user, guest = request.env["res.users"]._get_current_persona()
        if thread_model == "discuss.channel":
            if not user and not guest:
                raise NotFound()
            if thread.channel_type != "chat":
                thread._find_or_create_member_for_self()
        if not self._get_thread_with_access(thread_model, thread_id, mode="write"):
            thread = thread.with_context(mail_post_autofollow_author_skip=True, mail_post_autofollow=False)
        # sudo: mail.thread - users can post on accessible threads
        message = thread.sudo().message_post(
            **self._prepare_message_data(post_data, thread=thread, from_create=True, **kwargs),
        )
        store.add(message, "_store_message_fields", fields_params={"chatter_fields": True})
        return {"store_data": store, "message_id": message.id}

    @mail_route("/mail/message/update_content", methods=["POST"], type="jsonrpc", auth="public")
    def mail_message_update_content(self, message_id, update_data, **kwargs):
        message = self._get_message_with_access(message_id, mode="write", **kwargs)
        if not message:
            raise NotFound()
        deleted_by = None
        if not self._can_edit_message(message, **kwargs):
            # messages of other authors can only be deleted, keeping the name of the user deleting them
            if any(update_data.values()) or not self._can_delete_message(message, **kwargs):
                raise NotFound()
            update_data = {**update_data, "body": "", "attachment_ids": []}
            deleted_by = self._get_deleted_by_name(message)
        # sudo: mail.message - access is checked in _get_with_access and _can_edit/_can_delete_message
        message = message.sudo()
        # a deleted message cannot be edited
        if message._filter_empty():
            if any(update_data.values()):
                raise NotFound()
            # already deleted, e.g. from a stale chatter: show it as deleted
            return Store().add(message, "_store_message_fields")
        thread = request.env[message.model].browse(message.res_id)
        thread._message_update_content(
            message,
            **self._prepare_message_data(update_data, thread=thread, from_create=False, **kwargs),
            deleted_by=deleted_by,
        )
        return Store().add(message, "_store_message_fields")

    # side check for access
    # ------------------------------------------------------------

    @classmethod
    def _can_edit_message(cls, message, **kwargs):
        return message.sudo().is_current_user_or_guest_author

    @classmethod
    def _can_delete_message(cls, message, **kwargs):
        return cls._can_edit_message(message, **kwargs) or request.env.user._is_admin()

    @classmethod
    def _get_deleted_by_name(cls, message):
        return request.env.user.name

    @mail_route("/mail/thread/unsubscribe", methods=["POST"], type="jsonrpc", auth="user")
    def mail_thread_unsubscribe(self, res_model, res_id, partner_ids):
        thread = self.env[res_model].browse(res_id)
        thread.message_unsubscribe(partner_ids)
        return Store().add(thread, self._store_thread_follow_fields, as_thread=True)

    @mail_route("/mail/thread/subscribe", methods=["POST"], type="jsonrpc", auth="user")
    def mail_thread_subscribe(self, res_model, res_id, partner_ids):
        thread = self.env[res_model].browse(res_id)
        thread.message_subscribe(partner_ids)
        return Store().add(thread, self._store_thread_follow_fields, as_thread=True)

    @classmethod
    def _store_thread_follow_fields(cls, res: Store.FieldList):
        res.from_method("_store_thread_fields", request_list=["followers", "suggestedRecipients"])
