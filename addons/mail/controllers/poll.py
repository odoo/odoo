from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.addons.mail.controllers.thread import ThreadController
from odoo.addons.mail.models.mail_poll import PollValues
from odoo.addons.mail.tools.discuss import mail_route, Store
from odoo.fields import Command, Domain


class PollController(ThreadController):
    @mail_route("/mail/poll/create", type="jsonrpc", auth="user", methods=["POST"])
    def poll_create(
        self,
        options,
        question,
        thread_id,
        thread_model,
        allow_multiple_options=False,
        duration=None,
        end_dt=None,
    ):
        """Create a poll ending either after ``duration`` minutes, or at the exact
        ``end_dt`` (UTC datetime string) when given."""
        if not self.env.user._is_internal():
            return
        thread = self._get_thread_with_access_for_post(thread_model, thread_id)
        if not thread:
            return
        now = fields.Datetime.now()
        if end_dt:
            end_dt = fields.Datetime.to_datetime(end_dt)
            if end_dt <= now:
                raise UserError(self.env._("The end time must be in the future."))
        else:
            end_dt = now + timedelta(minutes=duration)
        poll_values = PollValues({
            "allow_multiple_options": allow_multiple_options,
            "option_ids": [
                Command.create({"option_emoji": option.get("emoji"), "option_label": option["label"]})
                for option in options
            ],
            "poll_end_dt": end_dt,
            "poll_question": question,
        })
        message = thread.with_context(mail_create_poll_values=poll_values).message_post(
            body="", message_type="comment", subtype_xmlid="mail.mt_comment",
        )
        # sudo - mail.poll: can access the poll we just created.
        poll = message.sudo().started_poll_ids
        self.env.ref("mail.ir_cron_mail_end_polls")._trigger(end_dt)
        Store(*thread._store_target()).add(poll, "_store_poll_fields")
        return poll.id

    @mail_route("/mail/poll/end", type="jsonrpc", auth="user", methods=["POST"])
    def poll_end(self, poll_id):
        poll_domain = Domain("id", "=", poll_id) & Domain("end_message_id", "=", False)
        if not self.env.user._is_admin():
            poll_domain &= Domain("create_uid", "=", self.env.user.id)
        # sudo - mail.poll: creator of the poll or admins can end a poll prematurely.
        self.env["mail.poll"].sudo().search_fetch(poll_domain)._end_and_notify()

    @mail_route("/mail/poll/delete", type="jsonrpc", auth="user", methods=["POST"])
    def poll_delete(self, poll_id):
        poll_domain = Domain("id", "=", poll_id)
        if not self.env.user._is_admin():
            poll_domain &= Domain("create_uid", "=", self.env.user.id)
        # sudo - mail.poll: creator of the poll or admins can delete a poll.
        polls = self.env["mail.poll"].sudo().search_fetch(poll_domain)
        for poll in polls.filtered(lambda p: not self._can_edit_message(p.start_message_id)):
            # as for other messages, keep the name of the administrator deleting the poll of someone
            # else, on the message starting the poll and on the one ending it, emptied as well
            for message in poll.start_message_id | poll.end_message_id:
                self.env[message.model].browse(message.res_id)._message_update_content(
                    message, body="", strict=False, deleted_by=self._get_deleted_by_name(message),
                )
        polls.unlink()

    @mail_route("/mail/poll/vote", type="jsonrpc", auth="public", methods=["POST"])
    def poll_vote(self, poll_id, option_ids):
        options_domain = [("poll_id", "=", poll_id), ("id", "in", option_ids)]
        # sudo - mail.poll.option: can access poll options, vote access is validated
        # by "_get_thread_with_access_for_post" afterwards.
        options_sudo = self.env["mail.poll.option"].sudo().search_fetch(options_domain)
        start_message = options_sudo.poll_id.start_message_id
        thread = self._get_thread_with_access_for_post(start_message.model, start_message.res_id)
        if not thread:
            return
        user, guest = self.env["res.users"]._get_current_persona()
        # sudo - mail.poll.vote: user can create vote on poll of accessible thread.
        vote = self.env["mail.poll.vote"].sudo().create(
            [
                {
                    "option_id": option.id,
                    "guest_id": guest.id,
                    "user_id": user.id,
                }
                for option in options_sudo
            ]
        )
        self_bus_channel = guest if self.env.user._is_public() else self.env.user
        Store(bus_channel=self_bus_channel).add(
            options_sudo,
            lambda res: res.attr("selected_by_self", version=False),
        )
        store = Store(*thread._store_target())
        store.add(
            options_sudo.poll_id.option_ids,
            lambda res: (
                res.attr("number_of_votes", version=False),
                res.attr("vote_percentage", version=False),
            ),
        )
        store.add(vote, "_store_vote_fields")

    @mail_route("/mail/poll/remove_vote", type="jsonrpc", auth="public", methods=["POST"])
    def poll_remove_vote(self, poll_id):
        votes_domain = [("option_id.poll_id", "=", poll_id), ("is_self_vote", "=", True)]
        # sudo - mail.poll.vote: removing/accessing self vote is allowed.
        votes_sudo = self.env["mail.poll.vote"].sudo().search_fetch(votes_domain)
        user, guest = self.env["res.users"]._get_current_persona()
        if not votes_sudo:
            # sudo - mail.poll: accessing poll to re-send "selected_by_self" to the current
            # user is allowed.
            poll_sudo = self.env["mail.poll"].sudo().search_fetch([("id", "=", poll_id)])
            store = Store(bus_channel=user or guest)
            store.add(
                poll_sudo.option_ids,
                lambda res: res.attr("selected_by_self", version=False),
            )
            return
        options_sudo = votes_sudo.option_id
        poll_sudo = votes_sudo.option_id.poll_id
        votes_sudo.unlink()
        Store(bus_channel=user or guest).add(
            options_sudo,
            lambda res: res.attr("selected_by_self", version=False),
        )
        thread = self.env[options_sudo.poll_id.start_message_id.model].browse(
            options_sudo.poll_id.start_message_id.res_id
        )
        store = Store(*thread._store_target())
        store.add(
            poll_sudo.option_ids,
            lambda res: (
                res.attr("number_of_votes", version=False),
                res.attr("vote_percentage", version=False),
            ),
        )
        store.add(
            options_sudo,
            lambda res: res.many("vote_ids", [], mode="DELETE", value=votes_sudo),
        )
