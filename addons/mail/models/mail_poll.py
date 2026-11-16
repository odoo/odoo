# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.addons.mail.tools.discuss import Store


class PollValues(dict):
    """Dict flagging context values as set by the server, so clients can't forge them"""


class MailPoll(models.Model):
    _description = "Poll"
    _name = "mail.poll"

    allow_multiple_options = fields.Boolean()
    end_message_id = fields.Many2one("mail.message", ondelete="cascade")
    option_ids = fields.One2many("mail.poll.option", "poll_id", ui_required=True)
    poll_end_dt = fields.Datetime(index=True)
    poll_question = fields.Char(required=True)
    start_message_id = fields.Many2one(
        "mail.message", ondelete="cascade", required=True
    )
    winning_option_id = fields.Many2one("mail.poll.option", compute="_compute_winning_option_ids")

    _unique_start_message_id = models.Constraint(
        "UNIQUE(start_message_id)", "A start message can only be linked to one poll."
    )
    _unique_end_message_id = models.Constraint(
        "UNIQUE(end_message_id)", "An end message can only be linked to one poll."
    )

    @api.depends("end_message_id", "option_ids.vote_percentage")
    def _compute_winning_option_ids(self):
        ongoing_polls = self.filtered(lambda poll: not poll.end_message_id)
        ongoing_polls.winning_option_id = None
        for poll in self - ongoing_polls:
            max_vote = max(
                (option.vote_percentage for option in poll.option_ids),
                default=0,
            )
            winners = [
                option
                for option in poll.option_ids
                if option.vote_percentage == max_vote and option.vote_percentage > 0
            ]
            poll.winning_option_id = winners[0] if len(winners) == 1 else None

    @api.constrains("option_ids")
    def _check_option_ids(self):
        if any(len(poll.option_ids) < 2 for poll in self):
            raise ValidationError(self.env._("At least two options are required"))

    def _store_poll_fields(self, res: Store.FieldList, *, with_start_message_id=True):
        res.extend(["allow_multiple_options", "create_date", "create_uid", "end_message_id"])
        res.many("option_ids", "_store_poll_option_fields")
        res.extend(["poll_end_dt", "poll_question"])
        # Computed from the votes, which do not write the poll.
        res.one("winning_option_id", [], version=False)
        if with_start_message_id:
            res.one("start_message_id", "_store_message_fields")

    def _end_and_notify(self):
        thread_by_message = self.start_message_id._record_by_message()
        thread_by_poll = {poll: thread_by_message[poll.start_message_id] for poll in self}
        stores = Store.Stores()
        self.poll_end_dt = fields.Datetime.now()
        for poll in self:
            thread_by_poll[poll].with_context(mail_end_poll=poll).message_post(
                body="",
                message_type="comment",
                subtype_xmlid="mail.mt_comment",
            )
            stores[thread_by_poll[poll]._store_target()].add(poll, "_store_poll_fields")

    @api.model
    def _end_expired_polls(self):
        self.env["mail.poll"].search_fetch(
            [("poll_end_dt", "<=", "now"), ("end_message_id", "=", None)],
        )._end_and_notify()

    @api.ondelete(at_uninstall=False)
    def _poll_on_delete(self):
        thread_by_message = (self.start_message_id | self.end_message_id)._record_by_message()
        stores = Store.Stores()
        for message in self.start_message_id | self.end_message_id:
            stores[thread_by_message[message]._store_target()].add(
                message,
                lambda res: (
                    res.many("started_poll_ids", []),
                    res.many("ended_poll_ids", []),
                ),
            )
