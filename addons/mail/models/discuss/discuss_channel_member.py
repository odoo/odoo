# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import requests
from datetime import datetime, timedelta
from markupsafe import Markup

from odoo import api, fields, models, _
from odoo.addons.mail.tools.discuss import Store
from odoo.addons.mail.tools.web_push import PUSH_NOTIFICATION_ACTION, PUSH_NOTIFICATION_TYPE
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import SQL

from ...tools import jwt, discuss

_logger = logging.getLogger(__name__)
SFU_MODE_THRESHOLD = 3
POST_LEAVE_MESSAGE = object()


class DiscussChannelMember(models.Model):
    _name = 'discuss.channel.member'
    _inherit = ["bus.listener.mixin", "bus.sync.mixin"]
    _description = "Channel Member"
    _rec_names_search = ("channel_id", "partner_id", "guest_id")

    # identity
    partner_id = fields.Many2one("res.partner", "Partner", ondelete="cascade", index=True)
    guest_id = fields.Many2one("mail.guest", "Guest", ondelete="cascade", index=True)
    is_self = fields.Boolean(compute="_compute_is_self", search="_search_is_self")
    can_unlink = fields.Boolean(compute="_compute_can_unlink")
    # channel
    channel_id = fields.Many2one("discuss.channel", "Channel", ondelete="cascade", required=True, bypass_search_access=True)
    channel_role = fields.Selection(
        [("owner", "Owner"), ("admin", "Admin")],
        default=None,
        string="Channel Role",
        help="The role of the member in the channel. The owner can add and remove admins. The owner and admins can edit the channel and its members.",
        groups="base.group_system",
    )
    # state
    is_favorite = fields.Boolean("Favorite")
    seen_message_id = fields.Many2one('mail.message', string='Last Seen', index="btree_not_null")
    new_message_separator = fields.Integer(help="Message id before which the separator should be displayed", default=0, required=True)
    message_unread_counter = fields.Integer('Unread Messages Counter', compute='_compute_message_unread', compute_sudo=True)
    is_unread = fields.Boolean(
        "Has unread messages",
        compute="_compute_is_unread", compute_sql="_compute_sql_is_unread", compute_sudo=True,
    )
    custom_notifications = fields.Selection(
        [("all", "All Messages"), ("mentions", "Mentions Only"), ("no_notif", "Nothing")],
        "Customized Notifications",
        help="Use default from user settings if not specified. This setting will only be applied to channels.",
    )
    invitation_sent_dt = fields.Datetime(
        "Invitation Sent On",
        help="Date and time at which the invitation was last sent to this member. Cleared when the member joins, so a value means the invitation is still pending.",
    )
    mute_until_dt = fields.Datetime("Mute notifications until", help="If set, the member will not receive notifications from the channel until this date.")
    is_pinned = fields.Boolean("Is pinned on the interface", compute="_compute_is_pinned", search="_search_is_pinned")
    unpin_dt = fields.Datetime("Unpin date", index=True, help="Contains the date and time when the channel was unpinned by the user.")
    last_interest_dt = fields.Datetime(
        "Last Activity",
        default=lambda self: fields.Datetime.now() - timedelta(seconds=1),
        index=True,
        help="Contains the date and time of the last interesting event that happened in this channel for this user. This includes: creating, joining, pinning",
    )
    last_seen_dt = fields.Datetime("Last seen date")
    # RTC
    rtc_session_ids = fields.One2many(string="RTC Sessions", comodel_name='discuss.channel.rtc.session', inverse_name='channel_member_id')
    rtc_inviting_session_id = fields.Many2one('discuss.channel.rtc.session', string='Ringing session')

    _channel_id_id_idx = models.Index("(channel_id, id)")
    _seen_message_id_idx = models.Index("(channel_id, partner_id, seen_message_id)")

    @api.autovacuum
    def _gc_unpin_outdated_sub_channels(self):
        outdated_dt = fields.Datetime.now() - timedelta(days=2)
        self.env["discuss.channel"].flush_model()
        self.env["discuss.channel.member"].flush_model()
        self.env["mail.message"].flush_model()
        self.env.cr.execute(SQL(
            """
            SELECT member.id
              FROM discuss_channel_member member
              JOIN discuss_channel channel
                ON channel.id = member.channel_id
               AND channel.parent_channel_id IS NOT NULL
             WHERE (
                       member.unpin_dt IS NULL
                    OR member.last_interest_dt >= member.unpin_dt
                    OR channel.last_interest_dt >= member.unpin_dt
               )
               AND COALESCE(member.last_interest_dt, member.create_date) < %(outdated_dt)s
               AND COALESCE(channel.last_interest_dt, channel.create_date) < %(outdated_dt)s
               AND NOT EXISTS (
                   SELECT 1
                     FROM mail_message
                    WHERE %(is_channel_message)s
                      AND mail_message.id >= member.new_message_separator
                      AND mail_message.message_type NOT IN ('notification', 'user_notification')
               )
            """,
            is_channel_message=self.env["discuss.channel"]._get_message_sql(
                SQL("mail_message"),
                SQL("channel.id"),
            ),
            outdated_dt=outdated_dt,
        ))
        members = self.env["discuss.channel.member"].search(
            [("id", "in", [row[0] for row in self.env.cr.fetchall()])],
        )
        members.unpin_dt = fields.Datetime.now()
        for member, store in members._get_member_store_list():
            store.add(member.channel_id, lambda res: res.attr("close_chat_window", True, version=False))

    @api.constrains('partner_id')
    def _contrains_no_public_member(self):
        for member in self:
            if any(user._is_public() for user in member.partner_id.user_ids):
                raise ValidationError(_("Channel members cannot include public users."))

    @api.constrains("channel_role", "channel_id")
    def _check_channel_role_supported(self):
        for member in self:
            if (
                member.channel_role
                and member.channel_id.channel_type not in member.channel_id._role_allowed_channel_types()
            ):
                raise ValidationError(
                    _(
                        "The role '%(role_name)s' is not supported for the channel type '%(channel_type)s'.",
                        role_name=member.channel_role,
                        channel_type=member.channel_id.channel_type,
                    )
                )

    def _compute_can_unlink(self):
        for member in self:
            member.can_unlink = member.has_access("unlink")

    @api.constrains("channel_id", "rtc_inviting_session_id")
    def _constrains_rtc_inviting_session_id(self):
        for member in self:
            # sudo: discuss.channel.rtc.session - reading its channel to validate is acceptable
            if (
                member.rtc_inviting_session_id
                and member.rtc_inviting_session_id.sudo().channel_id != member.channel_id
            ):
                raise ValidationError(_("The call invitation must belong to the member's channel."))

    @api.depends_context("uid", "guest")
    def _compute_is_self(self):
        if not self:
            return
        user, guest = self.env["res.users"]._get_current_persona()
        self.is_self = False
        for member in self:
            if user and member.partner_id == user.partner_id:
                member.is_self = True
            if guest and member.guest_id == guest:
                member.is_self = True

    def _search_is_self(self, operator, operand):
        if operator != 'in':
            return NotImplemented
        user, guest = self.env["res.users"]._get_current_persona()
        domain_partner = Domain("partner_id", "=", user.partner_id.id) if user else Domain.FALSE
        domain_guest = Domain("guest_id", "=", guest.id) if guest else Domain.FALSE
        return domain_partner | domain_guest

    def _search_is_pinned(self, operator, operand):
        if operator != 'in':
            return NotImplemented

        def custom_pinned(table):
            return SQL(
                """(%(unpin)s IS NULL
                    OR %(last_interest)s >= %(unpin)s
                    OR %(channel_last_interest)s >= %(unpin)s
                )""",
                unpin=table.unpin_dt,
                last_interest=table.last_interest_dt,
                channel_last_interest=table.channel_id.last_interest_dt,
            )

        return Domain.custom(to_sql=custom_pinned)

    @api.depends("channel_id.message_ids", "new_message_separator")
    def _compute_message_unread(self):
        if self.ids:
            self.env['mail.message'].flush_model()
            self.flush_recordset(['channel_id', 'new_message_separator'])
            self.env.cr.execute(SQL("""
                     SELECT count(mail_message.id) AS count,
                            discuss_channel_member.id
                       FROM mail_message
                 INNER JOIN discuss_channel_member
                         ON %(is_channel_message)s
                      WHERE mail_message.message_type != 'user_notification'
                        AND (
                            mail_message.message_type != 'notification'
                            OR mail_message.subtype_id = %(subtype_id)s
                        )
                        AND mail_message.id >= discuss_channel_member.new_message_separator
                        AND discuss_channel_member.id IN %(ids)s
                   GROUP BY discuss_channel_member.id
            """,
                ids=tuple(self.ids),
                is_channel_message=self.env["discuss.channel"]._get_message_sql(
                    SQL("mail_message"),
                    SQL("discuss_channel_member.channel_id"),
                ),
                subtype_id=self.env["ir.model.data"]._xmlid_to_res_id(
                    "mail.mt_important_notification",
                ),
            ))
            unread_counter_by_member = {res['id']: res['count'] for res in self.env.cr.dictfetchall()}
            for member in self:
                member.message_unread_counter = unread_counter_by_member.get(member.id)
        else:
            self.message_unread_counter = 0

    @api.depends("message_unread_counter")
    def _compute_is_unread(self):
        for member in self:
            member.is_unread = member.message_unread_counter > 0

    def _compute_sql_is_unread(self, table):
        return SQL("""
            EXISTS (
                SELECT 1
                  FROM mail_message
                 WHERE %(is_channel_message)s
                    AND mail_message.message_type != 'user_notification'
                    AND (
                        mail_message.message_type != 'notification'
                        OR mail_message.subtype_id = %(subtype_id)s
                    )
                   AND mail_message.id >= %(separator)s
            )
            """,
            is_channel_message=self.env["discuss.channel"]._get_message_sql(
                SQL("mail_message"),
                table.channel_id,
            ),
            separator=table.new_message_separator,
            subtype_id=self.env["ir.model.data"]._xmlid_to_res_id("mail.mt_important_notification"),
        )

    @api.depends("partner_id.name", "guest_id.name", "channel_id.display_name")
    def _compute_display_name(self):
        for member in self:
            member.display_name = _(
                "“%(member_name)s” in “%(channel_name)s”",
                member_name=member.partner_id.name or member.guest_id.name,
                channel_name=member.channel_id.display_name,
            )

    @api.depends("last_interest_dt", "unpin_dt", "channel_id.last_interest_dt")
    def _compute_is_pinned(self):
        for member in self:
            member.is_pinned = (
                not member.unpin_dt
                or (
                    member.last_interest_dt
                    and member.last_interest_dt >= member.unpin_dt
                )
                or (
                    member.channel_id.last_interest_dt
                    and member.channel_id.last_interest_dt >= member.unpin_dt
                )
            )

    _partner_unique = models.UniqueIndex("(channel_id, partner_id) WHERE partner_id IS NOT NULL")
    _guest_unique = models.UniqueIndex("(channel_id, guest_id) WHERE guest_id IS NOT NULL")
    _partner_or_guest_exists = models.Constraint(
        'CHECK((partner_id IS NOT NULL AND guest_id IS NULL) OR (partner_id IS NULL AND guest_id IS NOT NULL))',
        'A channel member must be a partner or a guest.',
    )

    @api.model
    def _load_records_create(self, vals_list):
        # A data member loses its xmlid when its partner leaves the channel: reuse the member
        # created by joining again (module data only, imports must still report duplicates).
        if not self.env.context.get("install_mode"):
            return super()._load_records_create(vals_list)
        existing = {}
        for index, vals in enumerate(vals_list):
            if vals.get("channel_id") and vals.get("partner_id"):
                member = self.search([
                    ("channel_id", "=", vals["channel_id"]),
                    ("partner_id", "=", vals["partner_id"]),
                ], limit=1)
                if member:
                    existing[index] = member
        new_members = iter(super()._load_records_create(
            [vals for index, vals in enumerate(vals_list) if index not in existing]
        ))
        return self.browse([
            existing[index].id if index in existing else next(new_members).id
            for index in range(len(vals_list))
        ])

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if "channel_id" not in vals:
                raise UserError(
                    _(
                        "It appears you're trying to create a channel member, but it seems like you forgot to specify the related channel. "
                        "To move forward, please make sure to provide the necessary channel information."
                    )
                )
            channel = self.env["discuss.channel"].browse(vals["channel_id"])
            partner = self.env["res.partner"].browse(vals.get("partner_id"))
            guest = self.env["mail.guest"].browse(vals.get("guest_id"))
            if (
                channel.channel_type == "chat"
                and channel._member_indices(partner, guest) not in channel.member_indices.split(",")
            ):
                raise UserError(
                    _("Adding more members to this chat isn't possible; it's designed for just two people.")
                )
        name_members_by_channel = {
            channel: channel.channel_name_member_ids
            for channel in self.env["discuss.channel"].browse(
                {vals["channel_id"] for vals in vals_list}
            )
        }
        res = super().create(vals_list)
        # help the ORM to detect changes
        res.partner_id.invalidate_recordset(["channel_ids"])
        res.guest_id.invalidate_recordset(["channel_ids"])
        # Always link members to parent channels as well. Member list should be
        # kept in sync.
        for member in res:
            if parent := member.channel_id.parent_channel_id:
                parent._add_members(partners=member.partner_id, guests=member.guest_id)
        for channel, members in name_members_by_channel.items():
            if channel.channel_name_member_ids == members:
                continue
            Store(bus_channel=channel).add(
                channel,
                lambda res: res.many("channel_name_member_ids", "_store_member_fields", sort="id"),
            )
        return res

    def write(self, vals):
        for channel_member in self:
            for field_name in ['channel_id', 'partner_id', 'guest_id']:
                if field_name in vals and vals[field_name] != channel_member[field_name].id:
                    raise AccessError(_('You can not write on %(field_name)s.', field_name=field_name))
        res = super().write(vals)
        self._write_after_hook(vals)
        return res

    def _write_after_hook(self, vals):
        """Hook called after a write operation, including parent and children calls."""

    def _sync_field_names(self, res):
        super()._sync_field_names(res)
        # sudo: discuss.channel.member - reading channel ownership related to a member is considered acceptable
        res["channel_id", None].attr("channel_role", sudo=True)
        res["channel_id", None].attr("invitation_sent_dt")
        res[None].extend(["custom_notifications", "is_favorite"])
        res[None].extend(["is_pinned", "last_interest_dt"])
        res[None].attr("message_unread_counter", version=False)
        res[None].extend(["mute_until_dt", "new_message_separator"])
        # sudo: discuss.channel.rtc.session - each member can see who is inviting them
        res[None].one("rtc_inviting_session_id", "_store_extra_fields", sudo=True)
        res[None].attr("unpin_dt")

    def _store_sync_extra_fields(self, res: Store.FieldList):
        super()._store_sync_extra_fields(res)
        self._store_identifying_fields(res)
        if "message_unread_counter" in res:
            res.attr(
                "message_unread_counter_bus_id",
                self.env["bus.bus"].sudo()._bus_last_id(),
                version=False,
            )
        if "is_pinned" in res:
            res.remove("is_pinned")
            res.one("channel_id", "_store_channel_fields", predicate=lambda m: m.is_pinned)

    @api.ondelete(at_uninstall=False)
    def _unlink_notify_channel_left(self):
        close_chat_window = self.env.context.get("close_chat_window", True)
        post_leave_message = self.env.context.get("post_leave_message") is POST_LEAVE_MESSAGE
        for member in self:
            channel = member.channel_id
            if close_chat_window:
                for bus_channel in member._bus_channels():
                    custom_store = Store(bus_channel=bus_channel)
                    custom_store.add(
                        channel,
                        lambda res: (
                            res.attr("close_chat_window", True, version=False),
                            res.attr("isLocallyPinned", False, version=False),
                        ),
                    )
            if channel.channel_type != "channel" and post_leave_message:
                notification = Markup(
                    '<div class="o_mail_notification" data-oe-type="channel-left">%s</div>',
                ) % self.env._("left the channel")
                # sudo: mail.message - post as sudo since the user just unsubscribed from the channel
                channel.sudo().message_post(
                    body=notification,
                    message_type='notification',
                    subtype_xmlid="mail.mt_comment",
                    author_id=member.partner_id.id,
                )

    def unlink(self):
        # sudo: discuss.channel.rtc.session - cascade unlink of sessions for self member
        self.sudo().rtc_session_ids.unlink()  # ensure unlink overrides are applied
        # always unlink members of sub-channels as well
        if self:
            domains = [
                [
                    ("partner_id", "=", member.partner_id.id),
                    ("guest_id", "=", member.guest_id.id),
                    ("channel_id", "in", member.channel_id.sub_channel_ids.ids),
                ]
                for member in self
            ]
            self.env["discuss.channel.member"].search_fetch(
                Domain("id", "not in", self.ids) & Domain.OR(domains),
            ).unlink()
        # sudo - discuss.channel: allowed to access channels to update member-based naming
        name_members_by_channel = {
            channel: channel.channel_name_member_ids for channel in self.channel_id
        }
        members_by_channel = {
            channel: self.filtered(lambda m: m.channel_id == channel) for channel in self.channel_id
        }
        res = super().unlink()
        stores = Store.Stores()
        for channel, members in name_members_by_channel.items():
            # sudo - discuss.channel: updating channel names according to members is allowed,
            # even after the member left the channel.
            channel_sudo = channel.sudo()
            if channel_sudo.channel_name_member_ids == members:
                continue
            stores[channel].add(
                channel_sudo,
                lambda res: res.many("channel_name_member_ids", "_store_member_fields", sort="id"),
            )
        for channel, members in members_by_channel.items():
            stores[channel].delete(members).add(channel, lambda res: res.attr("member_count", version=False))
        return res

    def _bus_channels(self):
        return self.partner_id._bus_channels() or self.guest_id._bus_channels()

    def _notify_typing(self, is_typing):
        """ Broadcast the typing notification to channel members
            :param is_typing: (boolean) tells whether the members are typing or not
        """
        version = self.env.cr.now()
        for member in self:
            Store(bus_channel=member.channel_id).add(
                member,
                lambda res: (
                    res.from_method("_store_member_fields"),
                    res.attr("isTyping", is_typing, version=version),
                    res.attr("is_typing_dt", fields.Datetime.now(), version=version),
                ),
            )

    def _set_cron_for_unmute(self):
        for member in self:
            if member.mute_until_dt and member.mute_until_dt != datetime.max:
                self.env.ref("mail.ir_cron_discuss_channel_member_unmute")._trigger(member.mute_until_dt)

    @api.model
    def _cleanup_expired_mutes(self):
        """
        Cron job for cleanup expired unmute by resetting mute_until_dt
        """
        members = self.search([("mute_until_dt", "<=", fields.Datetime.now())])
        members.write({"mute_until_dt": False})

    def _get_member_store_list(self):
        """Returns the list of (member, store) combinations.
        This is necessary because members are currently linked to partners,
        which can have multiple users."""
        stores = Store.Stores()
        return [
            (member, stores[bus_channel])
            for member in self
            for bus_channel in member._bus_channels()
        ]

    def _store_avatar_card_fields(self, res: Store.FieldList):
        res.attr("channel_id")
        self._store_persona(
            res,
            partner_fields=lambda res: (
                res.attr("name"),
                res.from_method("_store_avatar_fields"),
                res.from_method("_store_im_status_fields", internal=True),
                res.from_method("_store_mention_fields"),
            ),
            guest_fields=lambda res: (
                res.from_method("_store_avatar_fields"),
                res.from_method("_store_im_status_fields", internal=True),
            ),
        )

    def _store_welcome_page_fields(self, res: Store.FieldList):
        res.attr("channel_id")
        self._store_persona(
            res,
            partner_fields=lambda res: (res.attr("name"), res.from_method("_store_avatar_fields")),
            guest_fields="_store_avatar_fields",
        )

    def _store_guest_dynamic_fields(self, res: Store.FieldList):
        pass

    def _store_partner_dynamic_fields(self, res: Store.FieldList):
        pass

    def _store_persona_default_fields(self, res: Store.FieldList):
        res.attr("channel_id")
        self._store_persona(
            res,
            partner_fields=lambda res: (
                res.from_method("_store_partner_fields"),
                res.from_method("_store_mention_fields"),
            ),
            guest_fields=lambda res: (
                res.from_method("_store_avatar_fields"),
                res.from_method("_store_im_status_fields", internal=True),
            ),
        )

    def _store_identifying_fields(self, res: Store.FieldList):
        res.attr("channel_id")
        self._store_persona(res, partner_fields=[], guest_fields=[])

    def _store_persona(self, res: Store.FieldList, *, partner_fields, guest_fields):
        # sudo: res.partner - reading partner related to a member is considered acceptable
        res.one(
            "partner_id",
            partner_fields,
            dynamic_fields="_store_partner_dynamic_fields",
            predicate=lambda m: m.partner_id,
            sudo=True,
        )
        # sudo: mail.guest - reading guest related to a member is considered acceptable
        res.one(
            "guest_id",
            guest_fields,
            dynamic_fields="_store_guest_dynamic_fields",
            predicate=lambda m: m.guest_id,
            sudo=True,
        )

    def _store_seen_fields(self, res: Store.FieldList):
        res.attr("seen_message_id")
        self._store_avatar_card_fields(res)

    def _store_member_fields(self, res: Store.FieldList):
        # sudo: discuss.channel.member - reading channel ownership related to a member is considered acceptable
        res.attr("channel_role", sudo=True)
        res.extend(["create_date", "invitation_sent_dt", "last_seen_dt", "seen_message_id"])
        self._store_persona_default_fields(res)

    # --------------------------------------------------------------------------
    # RTC (voice/video)
    # --------------------------------------------------------------------------

    def _rtc_join_call(self, store: Store = None, check_rtc_session_ids=None, camera=False):
        self.ensure_one()
        session_domain = []
        if self.partner_id:
            session_domain = [("partner_id", "=", self.partner_id.id)]
        elif self.guest_id:
            session_domain = [("guest_id", "=", self.guest_id.id)]
        user_sessions = self.search(session_domain).rtc_session_ids
        check_rtc_session_ids = (check_rtc_session_ids or []) + user_sessions.ids
        self.channel_id._rtc_cancel_invitations(member_ids=self.ids)
        user_sessions.unlink()
        rtc_session = self.env['discuss.channel.rtc.session'].create({'channel_member_id': self.id, 'is_camera_on': camera})
        rtc_updates = self._rtc_sync_sessions(check_rtc_session_ids=check_rtc_session_ids)
        ice_servers = self.env["mail.ice.server"]._get_ice_servers()
        self._join_sfu(ice_servers)
        if store:
            store.add(
                self.channel_id,
                "_store_rtc_update_fields",
                fields_params={"added": rtc_updates[0], "removed": rtc_updates[1]},
            )
            sfu_url = discuss.get_sfu_url(self.env)
            user = (
                rtc_session.create_uid
                if rtc_session.partner_id
                else self.env["res.users"]
            )
            permissions = self._get_recording_permissions(user, sfu_url)
            store.add_model_values(
                "Rtc",
                lambda res: (
                    res.attr("can_record_audio", permissions["audioRecording"]),
                    res.attr("can_record_transcription", permissions["transcription"]),
                    res.attr("can_record_video", permissions["videoRecording"]),
                    res.attr("iceServers", ice_servers or False),
                    res.one(
                        "localSession",
                        "_store_rtc_session_fields",
                        value=rtc_session,
                    ),
                    res.attr(
                        "serverInfo",
                        self._get_rtc_server_info(rtc_session, ice_servers),
                    ),
                ),
            )
        if self.channel_id._should_invite_members_to_join_call():
            self._rtc_invite_members()

    def _join_sfu(self, ice_servers=None, force=False):
        session_count = len(self.channel_id.rtc_session_ids)
        if not session_count or (session_count < 2 and not force):
            return
        if session_count < SFU_MODE_THRESHOLD and not force:
            if self.channel_id.sfu_channel_uuid:
                self.channel_id.sfu_channel_uuid = None
                self.channel_id.sfu_server_url = None
            return
        if self.channel_id.sfu_channel_uuid and self.channel_id.sfu_server_url:
            return
        sfu_server_url = discuss.get_sfu_url(self.env)
        if not sfu_server_url:
            return
        channel_key = discuss.get_derived_sfu_key(self.env, self.channel_id.id)
        json_web_token = jwt.sign(
            {"iss": f"{self.get_base_url()}:channel:{self.channel_id.id}", "key": channel_key},
            key=discuss.get_sfu_key(self.env),
            ttl=30,
            algorithm=jwt.Algorithm.HS256,
        )
        try:
            response = requests.get(
                sfu_server_url + "/v1/channel",
                headers={"Authorization": "Bearer " + json_web_token},
                params={"recordingAddress": self.channel_id._get_recording_address()},
                timeout=3,
            )
            response.raise_for_status()
        except requests.exceptions.RequestException as error:
            _logger.warning("Failed to obtain a channel from the SFU server, user will stay in p2p: %s", error)
            return
        response_dict = response.json()
        self.channel_id.sfu_channel_uuid = response_dict["uuid"]
        self.channel_id.sfu_server_url = response_dict["url"]
        for session in self.channel_id.rtc_session_ids:
            session._bus_send(
                "discuss.channel.rtc.session/sfu_hot_swap",
                {"serverInfo": self._get_rtc_server_info(session, ice_servers, key=channel_key)},
            )

    def _get_recording_permissions(self, user, sfu_url=True):
        can_record = bool(user and user._is_internal() and sfu_url)
        channel = self.channel_id
        can_record_media = can_record and channel._has_recording_feature()
        return {
            "audioRecording": can_record_media,
            "transcription": can_record and channel._has_transcription_feature(),
            "videoRecording": can_record_media,
        }

    def _get_rtc_server_info(self, rtc_session, ice_servers=None, key=None):
        """Return SFU credentials for the session's joining user or guest.

        The session creator identifies its user even when another participant
        promotes the call to the SFU. Guest sessions omit the user identity.
        """
        sfu_channel_uuid = self.channel_id.sfu_channel_uuid
        sfu_server_url = self.channel_id.sfu_server_url
        if not sfu_channel_uuid or not sfu_server_url:
            return None
        if not key:
            key = discuss.get_derived_sfu_key(self.env, self.channel_id.id)
        user = (
            rtc_session.create_uid if rtc_session.partner_id else self.env["res.users"]
        )
        claims = {
            "sfu_channel_uuid": sfu_channel_uuid,
            "session_id": rtc_session.id,
            "label": rtc_session.channel_member_id._get_html_link_title(),
            "ice_servers": ice_servers,
            "permissions": self._get_recording_permissions(user),
        }
        if user:
            claims["user_id"] = user.id
        json_web_token = jwt.sign(
            claims,
            key=key,
            ttl=60 * 60 * 8,
            algorithm=jwt.Algorithm.HS256,
        )  # 8 hours
        return {"url": sfu_server_url, "channelUUID": sfu_channel_uuid, "jsonWebToken": json_web_token}

    def _rtc_leave_call(self, session_id=None):
        self.ensure_one()
        if self.rtc_session_ids:
            if session_id:
                self.rtc_session_ids.filtered(lambda rec: rec.id == session_id).unlink()
                return
            self.rtc_session_ids.unlink()
        else:
            self.channel_id._rtc_cancel_invitations(member_ids=self.ids)

    def _rtc_sync_sessions(self, check_rtc_session_ids=None):
        """Synchronize the RTC sessions for self channel member.

            - Inactive sessions of the channel are deleted.
            - Current sessions are returned.
            - Sessions given in check_rtc_session_ids that no longer exists
              are returned as non-existing.

            :param list check_rtc_session_ids: list of the ids of the sessions to check
            :returns: (current_rtc_sessions, outdated_rtc_sessions)
            :rtype: tuple
        """
        self.ensure_one()
        self.channel_id.rtc_session_ids._delete_inactive_rtc_sessions()
        check_rtc_sessions = self.env['discuss.channel.rtc.session'].browse([int(check_rtc_session_id) for check_rtc_session_id in (check_rtc_session_ids or [])])
        return self.channel_id.rtc_session_ids, check_rtc_sessions - self.channel_id.rtc_session_ids

    def _get_rtc_invite_members_domain(self, member_ids=None):
        """ Get the domain used to get the members to invite to and RTC call on
        the member's channel.

        :param list member_ids: List of the partner ids to invite.
        """
        self.ensure_one()
        domain = Domain.AND([
            [('channel_id', '=', self.channel_id.id)],
            [('rtc_inviting_session_id', '=', False)],
            [('rtc_session_ids', '=', False)],
            Domain.OR([
                [("partner_id", "=", False)],
                [("partner_id.user_ids.manual_im_status", "!=", "busy")],
            ]),
            Domain("guest_id", "=", False) | Domain("guest_id.presence_ids.last_poll", ">", "-12H"),
        ])
        if member_ids:
            domain &= Domain('id', 'in', member_ids)
        return domain

    def _rtc_invite_members(self, member_ids=None):
        """ Sends invitations to join the RTC call to all connected members of the thread who are not already invited,
            if member_ids is set, only the specified ids will be invited.

            :param list member_ids: list of the partner ids to invite
        """
        self.ensure_one()
        members = self.env["discuss.channel.member"].search(
            self._get_rtc_invite_members_domain(member_ids)
        )
        if members:
            members.rtc_inviting_session_id = self.rtc_session_ids.id
            Store(bus_channel=self.channel_id).add(
                self.channel_id,
                lambda res: res.many(
                    "invited_member_ids",
                    "_store_avatar_card_fields",
                    value=members,
                    mode="ADD",
                    version=False,
                ),
            )
            devices, private_key, public_key = self.env["mail.push.device"]._web_push_get_partners_parameters(members.partner_id.ids)
            if devices:
                user, guest = self.env["res.users"]._get_current_persona()
                caller = guest or user.partner_id
                icon = f"/web/image/{caller._name}/{caller.id}/avatar_128"
                if self.channel_id.channel_type == "group":
                    icon = f"/web/image/discuss.channel/{self.channel_id.id}/avatar_128"
                languages = [partner.lang for partner in devices.partner_id]
                payload_by_lang = {}
                for lang in languages:
                    if self.channel_id.channel_type == "chat":
                        title = caller.name
                    elif self.channel_id.channel_type == "channel":
                        title = f"#{self.channel_id.display_name}"
                    else:
                        title = self.channel_id.with_context(lang=lang).display_name
                    env_lang = self.with_context(lang=lang).env
                    payload_by_lang[lang] = {
                        "title": title,
                        "options": {
                            "body": env_lang._("Incoming call"),
                            "icon": icon,
                            "vibrate": [100, 50, 100],
                            "requireInteraction": True,
                            "tag": self.channel_id._get_call_notification_tag(),
                            "data": {
                                "type": PUSH_NOTIFICATION_TYPE.CALL,
                                "model": "discuss.channel",
                                "action": "mail.action_discuss",
                                "res_id": self.channel_id.id,
                            },
                            "actions": [
                                {
                                    "action": PUSH_NOTIFICATION_ACTION.DECLINE,
                                    "type": "button",
                                    "title": env_lang._("Decline"),
                                },
                                {
                                    "action": PUSH_NOTIFICATION_ACTION.ACCEPT,
                                    "type": "button",
                                    "title": env_lang._("Accept"),
                                },
                            ]
                        }
                    }
                devices._web_push_send_notification(private_key, public_key, payload_by_lang=payload_by_lang)
        return members

    def _mark_as_read(self, last_message_id):
        """
        Mark channel as read by updating the seen message id of the current
        member as well as its new message separator.

        :param last_message_id: the id of the message to be marked as read.
        """
        self.ensure_one()
        if self.invitation_sent_dt:
            # Reading the channel is showing up: the invitation is no longer pending.
            self.invitation_sent_dt = False
        domain = (
            self.channel_id._get_message_domain()
            & Domain("id", "<=", last_message_id)
            & self.env["mail.message"]._get_search_domain_share()
        )
        # sudo: technical method, actual ACL should not impact mark as read, but
        # include share domain to avoid leaking message IDs
        last_message = self.env["mail.message"].sudo().search(domain, order="id DESC", limit=1)
        if not last_message:
            return
        self._set_last_seen_message(last_message)
        # Mark as read only moves forward.
        self._set_new_message_separator(max(self.new_message_separator, last_message.id + 1))

    def _mark_channels_as_read(self):
        """Mark the channels of these members as read up to their last message, as
        `_mark_as_read` does for one member, with their last messages searched at once."""
        # Reading the channels is showing up: their invitations are no longer pending.
        self.filtered("invitation_sent_dt").invitation_sent_dt = False
        last_messages = self.channel_id._get_last_messages()
        if not last_messages:
            return
        last_message_by_channel_id = last_messages.grouped("res_id")
        members = self.filtered(lambda m: m.channel_id.id in last_message_by_channel_id)
        for member in members:
            last_message = last_message_by_channel_id[member.channel_id.id]
            member._set_last_seen_message(last_message)
            # Mark as read only moves forward.
            member._set_new_message_separator(
                max(member.new_message_separator, last_message.id + 1),
            )

    def _set_last_seen_message(self, message, notify=True):
        """
        Set the last seen message of the current member.

        :param message: the message to set as last seen message.
        :param notify: whether to send a bus notification relative to the new
            last seen message.
        """
        self.ensure_one()
        bus_channels = self._bus_channels()
        if self.seen_message_id.id < message.id:
            self.write({
                "seen_message_id": message.id,
                "last_seen_dt": fields.Datetime.now(),
            })
            if self.channel_id.channel_type in self.channel_id._types_allowing_seen_infos():
                bus_channels = self.channel_id
        if not notify:
            return
        for bus_channel in bus_channels:
            Store(bus_channel=bus_channel).add(self, "_store_seen_fields")

    def _set_new_message_separator(self, message_id):
        """
        :param message_id: id of the message above which the new message
            separator should be displayed.
        """
        self.ensure_one()
        if message_id == self.new_message_separator:
            bus_last_id = self.env["bus.bus"].sudo()._bus_last_id()
            for bus_channel in self._bus_channels():
                Store(bus_channel=bus_channel).add(
                    self,
                    lambda res: (
                        res.attr("message_unread_counter", version=False),
                        res.attr("message_unread_counter_bus_id", bus_last_id, version=False),
                        res.attr("new_message_separator"),
                        res.from_method("_store_identifying_fields"),
                    ),
                )
            return
        self.new_message_separator = message_id

    def _get_html_link_title(self):
        return self.partner_id.name if self.partner_id else self.guest_id.name

    def _get_member_html_link(self, *args, **kwargs):
        if self.partner_id:
            return self.partner_id._get_html_link(
                title=f"@{self._get_html_link_title()}", extra_classes="o_mail_redirect"
            )
        return Markup("<strong>%s</strong>") % self.guest_id.name
