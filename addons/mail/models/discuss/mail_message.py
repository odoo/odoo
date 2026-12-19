# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models, fields
from odoo.exceptions import UserError
from odoo.tools import is_html_empty

from odoo.addons.mail.tools.discuss import Store

# internal conversations only: the others reach customers, through their own flows
FORWARD_CHANNEL_TYPES = ("channel", "group", "chat")
FORWARD_LIMIT = 5


class MailMessage(models.Model):
    _inherit = "mail.message"

    call_history_ids = fields.One2many("discuss.call.history", "start_call_message_id")
    channel_id = fields.Many2one("discuss.channel", compute="_compute_channel_id")
    # stays set when the original message is deleted, unlike forwarded_from_id
    is_forwarded = fields.Boolean("Forwarded")
    forwarded_from_id = fields.Many2one(
        "mail.message", "Forwarded From", index="btree_not_null", ondelete="set null",
    )

    @api.depends("model", "res_id")
    def _compute_channel_id(self):
        for message in self:
            if message.model == "discuss.channel" and message.res_id:
                message.channel_id = self.env["discuss.channel"].browse(message.res_id)
            else:
                message.channel_id = False

    def _get_with_access(self, mode="read", **kwargs):
        """Override to allow users/guests to edit their own messages in channels."""
        valid = super()._get_with_access(mode=mode, **kwargs)
        if valid < self and mode == "write":
            valid |= (self - valid).filtered(
                lambda m: m.channel_id and m.is_current_user_or_guest_author
            )
        return valid

    def _store_message_fields(self, res: Store.FieldList, **kwargs):
        super()._store_message_fields(res, **kwargs)
        res.many(
            "call_history_ids",
            lambda res: (
                res.attr("duration_hour"),
                res.attr("end_dt"),
                res.attr("has_recording", version=False),
            ),
            predicate=lambda m: m.body and 'data-oe-type="call"' in m.body,
        )
        res.attr("is_forwarded", predicate=lambda m: m.is_forwarded)
        if res.is_for_current_user():
            # sudo(False): the original message is only linked for those who can read it
            readable_originals = self.forwarded_from_id.sudo(False)._filtered_access("read")
            res.one(
                "forwarded_from_id",
                "_store_forwarded_from_fields",
                predicate=lambda m: m.forwarded_from_id in readable_originals,
            )
        else:
            # only the id: each reader fetches the original message when they can read it
            res.one("forwarded_from_id", [], predicate=lambda m: m.forwarded_from_id)

    def _store_forwarded_from_fields(self, res: Store.FieldList):
        res.extend(["model", "res_id"])
        # sudo: mail.thread - reading the name of the thread of a readable message is allowed
        res.one(
            "thread",
            lambda res: res.attr("display_name", version=False),
            as_thread=True,
            sudo=True,
            version=lambda m: m.write_date,
        )

    def _store_extra_fields(self, res: Store.FieldList, *, format_reply):
        super()._store_extra_fields(res, format_reply=format_reply)
        if format_reply:
            channel_ids = self.filtered(lambda m: m.model == "discuss.channel").mapped("res_id")
            # sudo: discuss.channel - can read the type of the channel of an accessible message
            channels = self.env["discuss.channel"].sudo().browse(channel_ids)
            top_channel_ids = channels.filtered(
                lambda channel: (
                    channel.channel_type in ("channel", "group") and not channel.parent_channel_id
                ),
            ).ids
            if channel_messages := self.filtered(
                lambda message: (
                    message.model == "discuss.channel" and message.res_id in top_channel_ids
                ),
            ):
                sub_channels = self.env["discuss.channel"].search_fetch(
                    [("from_message_id", "in", channel_messages.ids)],
                    ["from_message_id", "name"],
                )
                sub_channel_by_message = {
                    channel.from_message_id: channel for channel in sub_channels
                }
                res.one(
                    "linkedSubChannel",
                    ["name"],
                    predicate=lambda message: message in channel_messages,
                    value=lambda message: sub_channel_by_message.get(
                        message,
                        self.env["discuss.channel"],
                    ),
                    version=lambda message: (
                        sub_channel_by_message.get(message) or message
                    ).create_date,
                )
                res.many(
                    "sub_channel_last_messages",
                    "_store_message_fields",
                    only_data=True,
                    predicate=lambda message: message == channel_messages[0],
                    value=sub_channels._get_last_messages(),
                )
            # sudo: mail.message: access to parent is allowed
            res.one(
                "parent_id",
                "_store_message_fields",
                fields_params={"format_reply": False},
                predicate=lambda m: m.channel_id,
                sudo=True,
            )

    def _forward(self, channels, partners, body=None):
        """Post a copy of this message in each conversation, as forwarded by the current user: the
        copy keeps the content and the attachments of this message, but not its author, and does
        not follow later edits of it. The optional body of the current user is posted before it.

        :param channels: discuss.channel the current user is a member of
        :param partners: res.partner whose chat with the current user gets the copy, created
            when needed
        :param body: optional html message of the current user
        :returns: the posted messages
        """
        self.ensure_one()
        if len(channels) + len(partners) > FORWARD_LIMIT:
            raise UserError(self.env._(
                "A message can be forwarded to at most %(limit)s conversations at a time.",
                limit=FORWARD_LIMIT,
            ))
        if is_html_empty(self.body) and not self.attachment_ids:
            raise UserError(self.env._("This message has no content to forward."))
        # the user of this message forwards it, whatever the env of the given channels
        channels = channels.with_env(self.env)
        if channels.filtered(lambda c: c.is_readonly and not c.can_self_edit_readonly_channel):
            raise UserError(self.env._("You cannot post in a read-only channel."))
        for partner in partners:
            channels |= self.env["discuss.channel"]._get_or_create_chat(partners_to=partner.ids)
        messages = self.env["mail.message"]
        for channel in channels:
            if not is_html_empty(body):
                # sudo: discuss.channel - members can post in their channels
                messages += channel.sudo().message_post(
                    body=body, message_type="comment", subtype_xmlid="mail.mt_comment",
                )
            # sudo: ir.attachment - the attachments of a readable message can be read
            attachments = self.attachment_ids.sudo().copy(
                {"res_model": "discuss.channel", "res_id": channel.id},
            )
            # sudo: discuss.channel - members can post in their channels
            messages += channel.sudo().message_post(
                attachment_ids=attachments.ids,
                body=self.body,
                forwarded_from_id=self.id,
                is_forwarded=True,
                message_type="comment",
                subtype_xmlid="mail.mt_comment",
            )
        return messages

    def _bus_channels(self):
        self.ensure_one()
        if self.channel_id:
            return self.channel_id._bus_channels()
        guest = self.env["mail.guest"]._get_guest_from_context()
        if self.env.user._is_public() and guest:
            return guest._bus_channels()
        return super()._bus_channels()
