# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from collections import defaultdict
from datetime import datetime, time, timedelta, UTC
from hashlib import sha512
from secrets import choice

import psycopg2
from markupsafe import Markup

from odoo import Command, SUPERUSER_ID, _, api, fields, models, tools
from odoo.exceptions import AccessError, ConcurrencyError, UserError, ValidationError
from odoo.fields import Domain
from odoo.modules.registry import Registry
from odoo.tools import BinaryBytes, email_normalize, format_list, html2plaintext, html_escape
from odoo.tools.mimetypes import get_extension
from odoo.tools.misc import OrderedSet, hash_sign, limited_field_access_token
from odoo.tools.sql import SQL

from odoo.addons.base.models.avatar_mixin import generate_text_avatar_svg, get_random_ui_color_from_seed
from odoo.addons.base.models.ir_mail_server import MailDeliveryException
from odoo.addons.mail.models.discuss.discuss_channel_member import POST_LEAVE_MESSAGE
from odoo.addons.mail.models.mail_thread import MailThread
from odoo.addons.mail.models.mail_track_mixin import MailTrackMixin
from odoo.addons.mail.tools.discuss import Store
from odoo.addons.mail.tools.web_push import PUSH_NOTIFICATION_TYPE

group_avatar = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 530.06 530.06">
<rect width="530.06" height="530.06" fill="#875a7b"/>
<path d="m184.356059,265.030004c-23.740561,0.73266 -43.157922,10.11172 -58.252302,28.136961l-29.455881,0c-12.0169,0 -22.128621,-2.96757 -30.335161,-8.90271s-12.309921,-14.618031 -12.309921,-26.048671c0,-51.730902 9.08582,-77.596463 27.257681,-77.596463c0.87928,0 4.06667,1.53874 9.56217,4.61622s12.639651,6.19167 21.432451,9.34235s17.512401,4.72613 26.158581,4.72613c9.8187,0 19.563981,-1.68536 29.236061,-5.05586c-0.73266,5.4223 -1.0991,10.25834 -1.0991,14.508121c0,20.370061 5.93514,39.127962 17.805421,56.273922zm235.42723,140.025346c0,17.585601 -5.34888,31.470971 -16.046861,41.655892s-24.912861,15.277491 -42.645082,15.277491l-192.122688,0c-17.732221,0 -31.947101,-5.09257 -42.645082,-15.277491s-16.046861,-24.070291 -16.046861,-41.655892c0,-7.7669 0.25653,-15.350691 0.76937,-22.751371s1.53874,-15.387401 3.07748,-23.960381s3.48041,-16.523211 5.82523,-23.850471s5.4955,-14.471411 9.45226,-21.432451s8.49978,-12.89618 13.628841,-17.805421c5.12906,-4.90924 11.393931,-8.82951 18.794611,-11.76037s15.570511,-4.3964 24.509931,-4.3964c1.46554,0 4.61622,1.57545 9.45226,4.72613s10.18492,6.6678 16.046861,10.55136c5.86194,3.88356 13.702041,7.40068 23.520741,10.55136s19.710601,4.72613 29.675701,4.72613s19.857001,-1.57545 29.675701,-4.72613s17.658801,-6.6678 23.520741,-10.55136c5.86194,-3.88356 11.21082,-7.40068 16.046861,-10.55136s7.98672,-4.72613 9.45226,-4.72613c8.93942,0 17.109251,1.46554 24.509931,4.3964s13.665551,6.85113 18.794611,11.76037c5.12906,4.90924 9.67208,10.844381 13.628841,17.805421s7.10744,14.105191 9.45226,21.432451s4.28649,15.277491 5.82523,23.850471s2.56464,16.559701 3.07748,23.960381s0.76937,14.984471 0.76937,22.751371zm-225.095689,-280.710152c0,15.534021 -5.4955,28.796421 -16.486501,39.787422s-24.253401,16.486501 -39.787422,16.486501s-28.796421,-5.4955 -39.787422,-16.486501s-16.486501,-24.253401 -16.486501,-39.787422s5.4955,-28.796421 16.486501,-39.787422s24.253401,-16.486501 39.787422,-16.486501s28.796421,5.4955 39.787422,16.486501s16.486501,24.253401 16.486501,39.787422zm154.753287,84.410884c0,23.300921 -8.24325,43.194632 -24.729751,59.681133s-36.380212,24.729751 -59.681133,24.729751s-43.194632,-8.24325 -59.681133,-24.729751s-24.729751,-36.380212 -24.729751,-59.681133s8.24325,-43.194632 24.729751,-59.681133s36.380212,-24.729751 59.681133,-24.729751s43.194632,8.24325 59.681133,24.729751s24.729751,36.380212 24.729751,59.681133zm126.616325,49.459502c0,11.43064 -4.10338,20.113531 -12.309921,26.048671s-18.318261,8.90271 -30.335161,8.90271l-29.455881,0c-15.094381,-18.025241 -34.511741,-27.404301 -58.252302,-28.136961c11.87028,-17.145961 17.805421,-35.903862 17.805421,-56.273922c0,-4.24978 -0.36644,-9.08582 -1.0991,-14.508121c9.67208,3.3705 19.417361,5.05586 29.236061,5.05586c8.64618,0 17.365781,-1.57545 26.158581,-4.72613s15.936951,-6.26487 21.432451,-9.34235s8.68289,-4.61622 9.56217,-4.61622c18.171861,0 27.257681,25.865561 27.257681,77.596463zm-28.136961,-133.870386c0,15.534021 -5.4955,28.796421 -16.486501,39.787422s-24.253401,16.486501 -39.787422,16.486501s-28.796421,-5.4955 -39.787422,-16.486501s-16.486501,-24.253401 -16.486501,-39.787422s5.4955,-28.796421 16.486501,-39.787422s24.253401,-16.486501 39.787422,-16.486501s28.796421,5.4955 39.787422,16.486501s16.486501,24.253401 16.486501,39.787422z" fill="#ffffff"/>
</svg>'''


def avatar_initials(name):
    """Build the initials shown on a generated avatar from a display name.

    The first letter of the first and of the last word are used (a single word
    yields a single letter), so ``"John Doe"`` becomes ``"JD"``.

    :param str name: the display name to derive the initials from.
    :return: the uppercased initials (empty string if no name).
    :rtype: str
    """
    words = (name or "").split()
    if not words:
        return ""
    initials = words[0][0] + (words[-1][0] if len(words) > 1 else "")
    return initials.upper()


def is_channel(channel):
    """Predicate to filter channels for which the channel type is 'channel'.

    :returns: Whether the channel type is 'channel'.
    :rtype: bool
    """
    return channel.channel_type == "channel"


def is_videocall(channel):
    """Predicate to filter the channels hosting a video call meeting.

    :returns: Whether the channel is displayed as a full screen video call.
    :rtype: bool
    """
    return channel.default_display_mode == "video_full_screen"


def is_meeting(channel):
    """Predicate to filter the channels a meeting takes place in, its threads included.

    :returns: Whether the channel hosts a video call meeting or is a thread of one.
    :rtype: bool
    """
    return is_videocall(channel) or bool(channel.parent_channel_id)


def is_channel_or_group(channel):
    """Predicate to filter channels for which the channel type is either
    'channel' or 'group'.

    :returns: Whether the channel type is 'channel' or 'group'.
    :rtype: bool
    """
    return channel.channel_type in ("channel", "group")


class DiscussChannel(models.Model):
    _name = 'discuss.channel'
    _description = 'Discussion Channel'
    _mail_flat_thread = False
    _mail_post_access = 'read'
    _mail_message_reaction_access = "read"
    _inherit = ["bus.listener.mixin", "bus.sync.mixin"]

    @api.model
    def _generate_random_token(self):
        # Built to be shared on invitation link. It uses non-ambiguous characters and it is of a
        # reasonable length: enough to avoid brute force, but short enough to be shareable easily.
        # This token should not contain "mail.guest"._cookie_separator value.
        return ''.join(choice('abcdefghijkmnopqrstuvwxyzABCDEFGHIJKLMNPQRSTUVWXYZ23456789') for _i in range(10))

    # description
    name = fields.Char('Name', required=True)
    active = fields.Boolean(default=True, help="Set active to false to hide the channel without removing it.")
    can_join = fields.Boolean("Can Join", compute="_compute_can_join")
    can_leave = fields.Boolean("Can Leave", compute="_compute_can_leave")
    channel_type = fields.Selection(
        [("chat", "Chat"), ("channel", "Channel"), ("group", "Group Chat")],
        string="Conversation Type",
        required=True,
        default="channel",
        readonly=True,
        help="Chat is private and unique between 2 persons. Group is private among invited persons. Channel can be freely joined (depending on its configuration).",
    )
    is_editable = fields.Boolean('Is Editable', compute='_compute_is_editable')
    is_readonly = fields.Boolean('Read-only', help="Only admins are allowed to post messages in a read-only channel.")
    default_display_mode = fields.Selection(string="Default Display Mode", selection=[('video_full_screen', "Full screen video")], help="Determines how the channel will be displayed by default when opening it from its invitation link. No value means display text (no voice/video).")
    description = fields.Text('Description')
    image_128 = fields.Image("Image", max_width=128, max_height=128)
    avatar_128 = fields.Image("Avatar", max_width=128, max_height=128, compute='_compute_avatar_128')
    avatar_cache_key = fields.Char(compute="_compute_avatar_cache_key")
    discuss_category_id = fields.Many2one(
        "discuss.category", string="Category", ondelete="set null", index=True
    )
    channel_partner_ids = fields.Many2many(
        'res.partner', string='Partners',
        compute='_compute_channel_partner_ids', inverse='_inverse_channel_partner_ids',
        search='_search_channel_partner_ids')
    channel_member_ids = fields.One2many('discuss.channel.member', 'channel_id', string='Members')
    member_indices = fields.Char(copy=False, readonly=True)
    parent_channel_id = fields.Many2one("discuss.channel", help="Parent channel", ondelete="cascade", index=True, bypass_search_access=True, readonly=True)
    sub_channel_ids = fields.One2many("discuss.channel", "parent_channel_id", string="Sub Channels", readonly=True)
    from_message_id = fields.Many2one("mail.message", help="The message the channel was created from.", readonly=True)
    sfu_channel_uuid = fields.Char(groups="base.group_system")
    sfu_server_url = fields.Char(groups="base.group_system")
    rtc_session_ids = fields.One2many('discuss.channel.rtc.session', 'channel_id', groups="base.group_system")
    call_history_ids = fields.One2many("discuss.call.history", "channel_id")
    is_member = fields.Boolean("Is Member", compute="_compute_is_member", search="_search_is_member", compute_sudo=True)
    # sudo: discuss.channel - sudo for performance, self member can be accessed on accessible channel
    self_member_id = fields.Many2one("discuss.channel.member", compute="_compute_self_member_id", search="_search_self_member_id", compute_sudo=True)
    can_self_edit_readonly_channel = fields.Boolean(compute="_compute_can_self_edit_readonly_channel")
    # sudo: discuss.channel - sudo for performance, invited members can be accessed on accessible channel
    invited_member_ids = fields.One2many("discuss.channel.member", compute="_compute_invited_member_ids", compute_sudo=True)
    meeting_start_dt = fields.Datetime("Meeting Start", compute="_compute_meeting_dt")
    meeting_stop_dt = fields.Datetime("Meeting End", compute="_compute_meeting_dt")
    member_count = fields.Integer(string="Member Count", compute='_compute_member_count', compute_sudo=True)
    message_count = fields.Integer("# Messages", readonly=True, compute="_compute_message_count")
    message_ids = fields.One2many(
        "mail.message",
        "res_id",
        string="Messages",
        domain=lambda self: [("message_type", "!=", "user_notification")],
        bypass_search_access=True,
    )
    has_message = fields.Boolean(
        compute="_compute_has_message", search="_search_has_message", store=False
    )
    message_needaction = fields.Boolean(
        "Action Needed",
        compute="_compute_message_needaction",
        search="_search_message_needaction",
        help="If checked, new messages require your attention.",
    )
    message_needaction_counter = fields.Integer(
        "Number of Actions",
        compute="_compute_message_needaction",
        help="Number of messages requiring action",
    )
    last_interest_dt = fields.Datetime(
        "Last Activity",
        default=lambda self: fields.Datetime.now() - timedelta(seconds=1),
        index=True,
        help="Contains the date and time of the last interesting event that happened in this channel. This updates itself when new message posted.",
    )
    group_ids = fields.Many2many(
        'res.groups', string='Auto Subscription',
        help="Members of those groups will automatically added as followers. "
             "Note that they will be able to manage their subscription manually "
             "if necessary.")
    # access
    uuid = fields.Char('UUID', size=50, default=_generate_random_token, copy=False)
    group_public_id = fields.Many2one('res.groups', string='Authorized Group', compute='_compute_group_public_id', recursive=True, readonly=False, store=True)
    invitation_url = fields.Char('Invitation URL', compute='_compute_invitation_url')
    channel_name_member_ids = fields.One2many(
        "discuss.channel.member",
        compute="_compute_channel_name_member_ids",
        help="Members from which the channel name is computed when the name field is empty.",
    )
    _from_message_id_unique = models.Constraint(
        'UNIQUE(from_message_id)',
        'Messages can only be linked to one sub-channel',
    )
    _member_indices_unique = models.UniqueIndex(
        "(member_indices) WHERE channel_type = 'chat'",
        "A chat should have unique member combination.",
    )
    _member_indices_channel_check = models.Constraint(
        "CHECK(channel_type = 'chat' OR member_indices IS NULL)",
        "Only chat should have member indices.",
    )
    _member_indices_chat_check = models.Constraint(
        "CHECK(channel_type != 'chat' OR member_indices IS NOT NULL AND trim(member_indices) <> '')",
        "A chat must have member indices.",
    )
    _uuid_unique = models.Constraint(
        'UNIQUE(uuid)',
        'The channel UUID must be unique',
    )
    _group_public_id_check = models.Constraint(
        "CHECK (channel_type = 'channel' OR group_public_id IS NULL)",
        'Group authorization and group auto-subscription are only supported on channels.',
    )
    _readonly_channel_type_check = models.Constraint(
        "CHECK (is_readonly IS NOT TRUE OR channel_type = 'channel')",
        'Only channels can be read-only.',
    )

    # CONSTRAINTS
    @api.constrains("from_message_id")
    def _constraint_from_message_id(self):
        # sudo: discuss.channel - skipping ACL for constraint, more performant and no sensitive information is leaked
        if failing_channels := self.sudo().filtered(
            lambda c: c.from_message_id
            and (
                c.from_message_id.res_id not in [c.parent_channel_id.id] + c.parent_channel_id.sub_channel_ids.ids
                or c.from_message_id.model != "discuss.channel"
            )
        ):
            raise ValidationError(
                _(
                    "Cannot create %(channels)s: initial message should belong to parent channel or one of its sub-channels.",
                    channels=failing_channels.mapped("name"),
                )
            )

    @api.constrains("parent_channel_id")
    def _constraint_parent_channel_id(self):
        # sudo: discuss.channel - skipping ACL for constraint, more performant and no sensitive information is leaked
        if failing_channels := self.sudo().filtered(
            lambda c: c.parent_channel_id
            and (
                c.parent_channel_id.parent_channel_id
                or c.parent_channel_id.channel_type not in ["channel", "group"]
                or c.parent_channel_id.channel_type != c.channel_type
            )
        ):
            raise ValidationError(
                _(
                    "Cannot create %(channels)s: parent should not be a sub-channel and should be of type 'channel' or 'group'. The sub-channel should have the same type as the parent.",
                    channels=failing_channels.mapped("name"),
                ),
            )

    @api.constrains('channel_member_ids')
    def _constraint_partners_chat(self):
        # sudo: discuss.channel - skipping ACL for constraint, more performant and no sensitive information is leaked
        for ch in self.sudo().filtered(lambda ch: ch.channel_type == 'chat'):
            if len(ch.channel_member_ids) > 2:
                raise ValidationError(_("A channel of type 'chat' cannot have more than two users."))

    @api.constrains('group_public_id', 'group_ids')
    def _constraint_group_id_channel(self):
        # sudo: discuss.channel - skipping ACL for constraint, more performant and no sensitive information is leaked
        failing_channels = self.sudo().filtered(lambda channel: channel.channel_type != 'channel' and (channel.group_public_id or channel.group_ids))
        if failing_channels:
            raise ValidationError(_("For %(channels)s, channel_type should be 'channel' to have the group-based authorization or group auto-subscription.", channels=', '.join([ch.name for ch in failing_channels])))

    # COMPUTE / INVERSE

    @api.depends("channel_name_member_ids", "name")
    @api.depends_context("lang")
    def _compute_display_name(self):
        for channel in self:
            if channel.name:
                channel.display_name = channel.name
                continue
            parts = channel.channel_name_member_ids.mapped(
                lambda m: m.partner_id.name or m.guest_id.name
            )
            if channel.member_count > 3:
                remaining = channel.member_count - 3
                parts.append(
                    self.env._("1 other") if remaining == 1 else self.env._("%s others", remaining)
                )
            channel.display_name = format_list(self.env, parts)

    @api.depends("channel_member_ids")
    def _compute_channel_name_member_ids(self):
        to_compute = self.filtered(
            lambda c: c.channel_type in self._member_based_naming_channel_types()
        )
        (self - to_compute).channel_name_member_ids = False
        if not to_compute:
            return
        self.env.cr.execute("""
            SELECT channel.id, member.id
              FROM discuss_channel channel
      JOIN LATERAL
                (
                   SELECT id
                     FROM discuss_channel_member M
                    WHERE M.channel_id = channel.id
                 ORDER BY id
                    LIMIT 3
                ) as member ON TRUE
             WHERE channel.id IN %s
        """, (tuple(to_compute.ids),))
        channel_id_to_member_ids = defaultdict(list)
        for channel_id, member_id in self.env.cr.fetchall():
            channel_id_to_member_ids[channel_id].append(member_id)
        for channel in self:
            channel.channel_name_member_ids = channel_id_to_member_ids.get(channel.id)

    @api.depends("channel_type", "is_member")
    @api.depends_context("uid", "guest")
    def _compute_can_join(self):
        for channel in self:
            channel.can_join = not channel.is_member and channel.channel_type != "chat"

    @api.depends("channel_type", "is_member")
    @api.depends_context("uid", "guest")
    def _compute_can_leave(self):
        for channel in self:
            channel.can_leave = channel.is_member and channel.channel_type != 'chat'

    @api.depends("channel_type", "is_member", "group_public_id")
    @api.depends_context("uid", "guest")
    def _compute_is_editable(self):
        for channel in self:
            channel.is_editable = channel.has_access("write")

    @api.depends('channel_type', 'default_display_mode', 'display_name', 'image_128', 'uuid',
                 'channel_member_ids.partner_id.image_128', 'channel_member_ids.partner_id.name')
    @api.depends_context('uid', 'guest')
    def _compute_avatar_128(self):
        for record in self:
            record.avatar_128 = record.image_128 or record._generate_avatar()

    @api.depends('avatar_128')
    @api.depends_context('uid', 'guest')
    def _compute_avatar_cache_key(self):
        for channel in self:
            if not channel.avatar_128:
                channel.avatar_cache_key = 'no-avatar'
            else:
                channel.avatar_cache_key = sha512(channel.avatar_128).hexdigest()

    def _get_avatar_128_access_token(self):
        """Return a scoped access token for the `avatar_128` field so guests and
        other portal users can fetch the channel avatar without read access.

        :rtype: str
        """
        self.ensure_one()
        return limited_field_access_token(self, "avatar_128", scope="binary")

    def _generate_avatar(self):
        """Generate the default avatar shown when no custom image is uploaded.

        The generated content depends on the conversation kind:

        - a meeting (a group meant to be displayed as a full screen video) shows
          the day of month of its creation date;
        - a regular group shows a group glyph;
        - a channel shows the first initial of its name.
        - other conversation kinds defer to the correspondent's avatar.

        :return: the SVG avatar bytes, or ``False`` to defer to another avatar.
        :rtype: odoo.tools.BinaryBytes | bool
        """
        if self.channel_type not in ("channel", "group"):
            return False
        if self.channel_type == "group":
            if self.default_display_mode == "video_full_screen":
                return generate_text_avatar_svg(str(self.create_date.day) if self.create_date else "", str(self.id))
            bgcolor = get_random_ui_color_from_seed(str(self.id))
            avatar = group_avatar.replace('fill="#875a7b"', f'fill="{bgcolor}"')
            return BinaryBytes(avatar.encode())
        return generate_text_avatar_svg(avatar_initials(self.display_name)[:1], str(self.id))

    @api.depends('channel_member_ids.partner_id')
    def _compute_channel_partner_ids(self):
        for channel in self:
            channel.channel_partner_ids = channel.channel_member_ids.partner_id

    def _inverse_channel_partner_ids(self):
        new_members = []
        outdated = self.env['discuss.channel.member']
        for channel in self:
            current_members = channel.channel_member_ids
            partners = channel.channel_partner_ids
            partners_new = partners - current_members.partner_id

            new_members += [{
                'channel_id': channel.id,
                'partner_id': partner.id,
            } for partner in partners_new]
            outdated += current_members.filtered(lambda m: m.partner_id not in partners)
        if new_members:
            self.env['discuss.channel.member'].create(new_members)
        if outdated:
            outdated.unlink()

    def _search_channel_partner_ids(self, operator, operand):
        return [('channel_member_ids', 'any', [('partner_id', operator, operand)])]

    def _member_indices(self, partners, guests):
        return ",".join(
            [f"p{pid}" for pid in sorted(partners.ids)] + [f"g{gid}" for gid in sorted(guests.ids)],
        )

    @api.depends_context('uid', 'guest')
    @api.depends('channel_member_ids')
    def _compute_is_member(self):
        for channel in self:
            channel.is_member = bool(channel.self_member_id)

    def _search_is_member(self, operator, operand):
        if operator != 'in':
            return NotImplemented
        # Separate query to fetch candidate channels because the sub-select that _search would
        # generate leads psql query plan to take bad decisions. When candidate ids are explicitly
        # given it doesn't need to make (incorrect) guess, at the cost of one extra but fast query.
        # It is expected to return hundreds of channels, a thousand at most, which is acceptable.
        # A "join" would be ideal, but the ORM is currently not able to generate it from the domain.
        user, guest = self.env["res.users"]._get_current_persona()
        if guest:
            # sudo: discuss.channel - sudo for performance, just checking existence
            channels = guest.sudo().channel_ids
        elif user:
            # sudo: discuss.channel - sudo for performance, just checking existence
            channels = user.partner_id.sudo().channel_ids
        else:
            channels = self.env["discuss.channel"]
        return [('id', 'in', channels.ids)]

    @api.depends_context("uid", "guest")
    @api.depends("channel_member_ids")
    def _compute_self_member_id(self):
        member_by_channel = {
            channel: self.env["discuss.channel.member"].browse(member_id)
            for channel, member_id in self.env["discuss.channel.member"]._read_group(
                [("channel_id", "in", self.ids), ("is_self", "=", True)], ["channel_id"], ["id:max"]
            )
        }
        for channel in self:
            channel.self_member_id = member_by_channel.get(channel)

    def _search_self_member_id(self, operator, operand):
        if operator not in ('in', 'any', 'any!'):
            return NotImplemented
        if operator != 'any!':
            operator = 'any'
        return Domain("channel_member_ids", operator, [("is_self", "=", True), ("id", "in", operand)])

    @api.depends_context("uid", "guest")
    @api.depends("is_readonly", "self_member_id.channel_role")
    def _compute_can_self_edit_readonly_channel(self):
        for channel in self:
            channel.can_self_edit_readonly_channel = (
                # sudo: discuss.channel.member - anyone can have access to their own role
                channel.self_member_id.sudo().channel_role in ("admin", "owner")
                or self.env.user._is_admin()
            )

    @api.depends("channel_member_ids.rtc_inviting_session_id")
    def _compute_invited_member_ids(self):
        members_by_channel = {
            channel: self.env["discuss.channel.member"].browse(member_ids)
            for channel, member_ids in self.env["discuss.channel.member"]._read_group(
                [("channel_id", "in", self.ids), ("rtc_inviting_session_id", "!=", False)],
                ["channel_id"],
                ["id:array_agg"],
            )
        }
        for channel in self:
            channel.invited_member_ids = members_by_channel.get(channel)

    @api.depends("call_history_ids.end_dt", "create_date", "default_display_mode", "parent_channel_id")
    def _compute_meeting_dt(self):
        """When the meeting hosted by a video call channel takes place. An ad-hoc meeting
        ("Start Now") starts when its channel is created and lasts as long as the call it was
        started for, and a thread of a meeting takes place along with the meeting it belongs to."""
        # sudo: discuss.call.history - when the call of an accessible channel ended is not private
        calls_by_meeting = (self | self.parent_channel_id).sudo().call_history_ids.grouped("channel_id")
        for channel in self:
            meeting = channel.parent_channel_id or channel
            is_meeting = meeting.default_display_mode == "video_full_screen"
            last_call = calls_by_meeting.get(meeting, self.env["discuss.call.history"])[:1]
            channel.meeting_start_dt = is_meeting and meeting.create_date
            channel.meeting_stop_dt = is_meeting and (last_call.end_dt or meeting.create_date)

    @api.depends('channel_member_ids')
    def _compute_member_count(self):
        read_group_res = self.env['discuss.channel.member']._read_group(domain=[('channel_id', 'in', self.ids)], groupby=['channel_id'], aggregates=['__count'])
        member_count_by_channel_id = {channel.id: count for channel, count in read_group_res}
        for channel in self:
            channel.member_count = member_count_by_channel_id.get(channel.id, 0)

    @api.depends("message_ids")
    def _compute_message_count(self):
        domain = (
            self._get_message_domain()
            & Domain("message_type", "not in", ("user_notification", "notification"))
            & self.env["mail.message"]._get_search_domain_share()
        )
        # sudo: mail.message - count does not depend on ACLs (public has none), restricted to
        # shared messages
        read_group_res = self.env["mail.message"].sudo()._read_group(
            domain,
            groupby=["res_id"],
            aggregates=["__count"],
        )
        message_count_by_channel_id = dict(read_group_res)
        for channel in self:
            channel.message_count = message_count_by_channel_id.get(channel.id, 0)

    def _compute_has_message(self):
        MailThread._compute_has_message(self)

    def _search_has_message(self, operator, value):
        return MailThread._search_has_message(self, operator, value)

    def _compute_message_needaction(self):
        MailThread._compute_message_needaction(self)

    @api.model
    def _search_message_needaction(self, operator, operand):
        return MailThread._search_message_needaction(self, operator, operand)

    @api.depends("channel_type", "parent_channel_id.group_public_id")
    def _compute_group_public_id(self):
        channels = self.filtered(lambda channel: channel.channel_type == "channel")
        for channel in channels:
            if channel.parent_channel_id:
                channel.group_public_id = channel.parent_channel_id.group_public_id
            elif not channel.group_public_id:
                channel.group_public_id = self.env.ref("base.group_user")
        (self - channels).group_public_id = None

    @api.depends('uuid')
    def _compute_invitation_url(self):
        for channel in self:
            channel.invitation_url = f"/chat/{channel.id}/{channel.uuid}"

    # ------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------

    @api.model
    def _get_allowed_channel_member_create_params(self):
        return ["channel_role", "partner_id", "guest_id", "unpin_dt", "last_interest_dt"]

    @api.model_create_multi
    def create(self, vals_list):
        member_vals_lists = []
        for vals in vals_list:
            # find partners to add from partner_ids
            partner_ids = []
            for cmd in vals.get("channel_partner_ids") or []:
                if cmd[0] == Command.LINK:
                    partner_ids.append(cmd[1])
                elif cmd[0] == Command.SET:
                    partner_ids.extend(cmd[2])
                else:
                    raise ValidationError(self.env._("Invalid value when creating a channel with members, only 4 or 6 are allowed."))

            # find partners to add from channel_member_ids
            membership_ids_cmd = vals.get('channel_member_ids', [])
            for cmd in membership_ids_cmd:
                if cmd[0] != 0:
                    raise ValidationError(_('Invalid value when creating a channel with memberships, only 0 is allowed.'))
                for field_name in cmd[2]:
                    if field_name not in self._get_allowed_channel_member_create_params():
                        raise ValidationError(
                            _(
                                "Invalid field “%(field_name)s” when creating a channel with members.",
                                field_name=field_name,
                            )
                        )
            membership_pids = [
                cmd[2]["partner_id"]
                for cmd in membership_ids_cmd
                if cmd[0] == 0 and "partner_id" in cmd[2]
            ]

            partner_ids_to_add = partner_ids
            # always add current user to new channel to have right values for
            # is_pinned + ensure they have rights to see channel
            if not self.env.context.get('install_mode') and not self.env.user._is_public():
                partner_ids_to_add = list(set(partner_ids + [self.env.user.partner_id.id]))
            member_vals_list = [cmd[2] for cmd in membership_ids_cmd] + [
                {
                    "channel_role": (
                        "owner"
                        if vals.get("channel_type", "channel") in ["channel", "group"]
                        and pid == self.env.user.partner_id.id
                        and not self.env.user._is_public()
                        else None
                    ),
                    "partner_id": pid,
                }
                for pid in partner_ids_to_add
                if pid not in membership_pids
            ]
            if vals.get("channel_type") == "chat" and len(member_vals_list) > 2:
                raise ValidationError(_("A channel of type 'chat' cannot have more than two users."))
            member_vals_lists.append(member_vals_list)
            vals["member_indices"] = None
            if vals.get("channel_type") == "chat":
                vals["member_indices"] = self._member_indices(
                    self.env["res.partner"].browse(
                        member_vals["partner_id"]
                        for member_vals in member_vals_list
                        if member_vals.get("partner_id")
                    ),
                    self.env["mail.guest"].browse(
                        member_vals["guest_id"]
                        for member_vals in member_vals_list
                        if member_vals.get("guest_id")
                    ),
                )

            # clean vals
            vals.pop('channel_member_ids', False)
            vals.pop('channel_partner_ids', False)

        # Create channel and alias
        channels = super(DiscussChannel, self.with_context(mail_create_nolog=True, mail_create_nosubscribe=True)).create(vals_list)
        # sudo: discuss.channel.member - can create the initial members of a new channel
        self.env["discuss.channel.member"].sudo().create(
            [
                {**member_vals, "channel_id": channel.id}
                for channel, member_vals_list in zip(channels, member_vals_lists)
                for member_vals in member_vals_list
            ],
        )
        channels._subscribe_users_automatically()
        if not self.env.context.get("install_mode") and not self.env.user._is_public():
            Store(bus_channel=self.env.user).add(channels, "_store_channel_fields")
        return channels

    def action_reset_invitation_uuid(self):
        self.ensure_one()
        # sudo: discuss.channel.member - anyone can have access to their own role
        if self.self_member_id.sudo().channel_role not in ("admin", "owner"):
            raise AccessError(self.env._("Only channel owners or administrators can reset the invite link."))
        for channel in self | self.with_context(active_test=False).sub_channel_ids:
            channel.uuid = channel._generate_random_token()

    @api.model
    def _setup_builtin_channels(self):
        admin_lang = self.env.ref("base.partner_admin").lang
        translate_env = self.env(context=dict(self.env.context, lang=admin_lang))
        channel_general = self.env.ref("mail.channel_all_employees", raise_if_not_found=False)
        if channel_general and not channel_general.name:
            channel_general.write({
                "name": translate_env._("General"),
                "description": translate_env._(
                    "A place to connect and exchange news with colleagues across the company.",
                ),
            })
        channel_admin = self.env.ref("mail.channel_admin", raise_if_not_found=False)
        if channel_admin and not channel_admin.name:
            channel_admin.write({
                "name": translate_env._("Administrators"),
                "description": translate_env._("General channel for administrators."),
            })
        welcome_message = self.env.ref("mail.module_install_notification", raise_if_not_found=False)
        if welcome_message and not welcome_message.body:
            welcome_message.body = Markup("%s<br/>%s") % (
                translate_env._("Welcome to the #General channel 🎉"),
                translate_env._("This is a space for the whole team to connect and share updates."),
            )

    @api.ondelete(at_uninstall=False)
    def _unlink_channel(self):
        # Delete discuss.channel
        for channel in self:
            channel._bus_send("discuss.channel/delete", {"id": channel.id})

    def _delete_extra(self):
        yield from super()._delete_extra()
        yield self.env["mail.message"].search(self._get_message_domain())

    def write(self, vals):
        if "name" in vals and not vals["name"] and set(self.mapped("channel_type")) == {"group"}:
            vals = {**vals, "name": ""}
        if 'channel_type' in vals:
            failing_channels = self.filtered(lambda channel: channel.channel_type != vals.get('channel_type'))
            if failing_channels:
                raise UserError(_('Cannot change the channel type of: %(channel_names)s', channel_names=', '.join(failing_channels.mapped('name'))))
        if (
            "is_readonly" in vals
            and not (self.env.su or self.env.user._is_admin())
            and (
                failing_channels := self.filtered(
                    lambda channel: (
                        channel.is_readonly != vals["is_readonly"]
                        and not channel.can_self_edit_readonly_channel
                    ),
                )
            )
        ):
            raise UserError(
                self.env._(
                    "You do not have the rights to change the read-only state of: %(channels)s.",
                    channels=failing_channels.mapped("display_name"),
                ),
            )
        if "member_indices" in vals and (
            failing_channels := self.filtered(
                lambda channel: channel.member_indices != vals["member_indices"],
            )
        ):
            raise UserError(
                self.env._(
                    "Cannot change the member combination of: %(channel_names)s",
                    channel_names=failing_channels.mapped("display_name"),
                ),
            )
        if (
            {"name", "description", "image_128"} & set(vals)
            and not (self.env.su or self.env.user._is_admin())
            and (
                failing_channels := self.filtered(
                    lambda channel: (
                        channel.is_readonly and not channel.can_self_edit_readonly_channel
                    ),
                )
            )
        ):
            raise UserError(
                self.env._(
                    "You do not have the rights to change the name, description or avatar as a regular member of these read-only channels: %(channels)s.",
                    channels=failing_channels.mapped("display_name"),
                ),
            )
        if {"from_message_id", "parent_channel_id"} & set(vals):
            raise UserError(
                _(
                    "Cannot change initial message nor parent channel of: %(channels)s.",
                    channels=self.mapped("name"),
                )
            )
        if "group_public_id" in vals:
            if failing_channels := self.filtered(lambda channel: channel.parent_channel_id):
                raise UserError(
                    self.env._(
                        "Cannot change authorized group of sub-channel: %(channels)s.",
                        channels=failing_channels.mapped("name"),
                    )
                )
        if "active" in vals:
            if channels_to_check := self.filtered(lambda channel: channel.active != vals["active"]):
                if failing_channels := channels_to_check.filtered(
                    lambda channel: channel.channel_type in ["channel", "group"]
                    # sudo: discuss.channel.member - allow reading channel_role for access checks
                    and channel.self_member_id.sudo().channel_role != "owner"
                    and not self.env.user.has_group("base.group_system")
                ):
                    raise UserError(
                        self.env._(
                            "Cannot change the active state of the following channels: %(channels)s. "
                            "You must be the owner or a system administrator to change it.",
                            channels=", ".join(failing_channels.mapped("name")),
                        )
                    )
        if (
            "default_display_mode" in vals
            and not self.env.user._is_admin()
            and self.filtered(
                lambda channel: (
                    channel.default_display_mode != vals["default_display_mode"]
                    # sudo: discuss.channel.member - allow reading channel_role for access checks
                    and channel.self_member_id.sudo().channel_role not in ("owner", "admin")
                ),
            )
        ):
            raise AccessError(
                self.env._("Only the channel owner or database admins can convert a meeting to a chat."),
            )
        old_names = {channel: channel.name for channel in self} if "name" in vals else {}
        result = super().write(vals)
        if vals.get('group_ids'):
            self._subscribe_users_automatically()
        if old_names:
            for channel in self:
                if (
                    channel.name != old_names[channel]
                    and channel.channel_type in channel._types_notified_on_rename()
                ):
                    body = Markup(
                        '<div data-oe-type="channel_rename" class="o_mail_notification">%s</div>'
                    ) % (channel.name or channel.display_name)
                    channel.message_post(body=body, subtype_xmlid="mail.mt_comment")
        return result

    def _sync_field_names(self, res):
        # keys are bus subchannel names, values are lists of field names to sync
        super()._sync_field_names(res)
        res[None].attr("avatar_cache_key", version=False)
        res[None].attr(
            "avatar_128_access_token", lambda c: c._get_avatar_128_access_token(), version=False,
        )
        # sudo: discuss.category - guests can read categories of accessible channels
        res[None].one("discuss_category_id", "_store_category_fields", sudo=True)
        res[None].extend(["channel_type", "create_uid", "default_display_mode"])
        res[None].attr("description", predicate=is_channel_or_group)
        res[None].many("group_ids", [], predicate=is_channel)
        res[None].one(
            "group_public_id",
            lambda res: res.attr("full_name", version=False),
            predicate=is_channel,
        )
        res[None].attr("is_readonly", predicate=is_channel)
        res[None].extend(["last_interest_dt", "name", "uuid"])
        res[None].attr("member_count", version=False)

    def _update_last_interest_dt(self, date=None):
        """Update last_interest_dt while avoiding concurrency errors between parallel posters.

        Updating it to a recent value is important to unhide (if necessary) and to bump the channel
        to the top of the list when new messages are posted.

        Writing the channel row directly would lock it for the rest of the (possibly slow, e.g. AI
        flow) request transaction, so parallel posts on a busy channel pile up on that lock and crash
        with a Postgres serialization error (could not serialize access due to concurrent update).
        Instead the new value is appended to ``discuss.channel.last.interest.update`` (an INSERT never
        serializes against parallel posters and commits atomically with the message) and synced onto
        the channel after commit by ``_sync_last_interest_dt``. The ``ir_cron_discuss_channel_sync_last_interest_dt``
        cron is triggered up front, committing with the rows as a durable safety net, and the post-commit
        sync cancels it once the rows are drained; if that sync never runs or fails, the cron drains them.
        Tests and module install/upgrade keep writing synchronously (see below). Reads and sorting keep
        using the indexed channel column.
        """
        date = date or fields.Datetime.now()
        # Postcommit hooks are skipped by TestCursor.commit() in tests, and the separate transaction
        # below is unsafe while the registry is still loading (module install/upgrade); in both cases
        # nothing drains the queue, so write synchronously to avoid stale reads.
        if tools.config['test_enable'] or not self.env.registry.ready:
            # sudo: discuss.channel - can update last interest in controlled flows
            self.sudo().last_interest_dt = date
            return
        # sudo: discuss.channel.last.interest.update - internal bookkeeping in controlled flows
        self.env["discuss.channel.last.interest.update"].sudo().create(
            [{"channel_id": channel.id, "last_interest_dt": date} for channel in self]
        )
        cr = self.env.cr
        channel_ids = cr.postcommit.data.get("mail.sync_last_interest_dt")
        if channel_ids is None:
            channel_ids = cr.postcommit.data["mail.sync_last_interest_dt"] = OrderedSet()
            dbname = cr.dbname
            # sudo: ir.cron - the poster may be a public/guest visitor with no access to the cron.
            trigger = self.env.ref("mail.ir_cron_discuss_channel_sync_last_interest_dt").sudo()._trigger(
                at=fields.Datetime.now() + timedelta(minutes=1)
            )

            @cr.postcommit.add
            def sync_last_interest_dt():
                # Fast path: a fresh transaction (hence a fresh snapshot) so the channel UPDATE does not
                # conflict with writes committed during the request, applying the update within a second
                # and dropping the trigger so the cron never fires. If every channel drained, cancel the
                # trigger; if some were locked (or the sync raised) the committed trigger stays and the
                # cron drains the leftover rows a minute later.
                # SUPERUSER_ID: the request user is gone in this detached transaction, and the poster may
                # be a public/guest visitor with no write access to the channel, so the sync must run as
                # superuser (same as the cron, which runs as root).
                try:
                    with Registry(dbname).cursor() as new_cr:
                        env = api.Environment(new_cr, SUPERUSER_ID, {})
                        synced = env["discuss.channel"]._sync_last_interest_dt(channel_ids)
                        if len(synced) == len(channel_ids):
                            with tools.mute_logger('odoo.models.unlink'):
                                env["ir.cron.trigger"].browse(trigger.id).unlink()
                except psycopg2.OperationalError:  # transient (serialization/lock/connection): leave the trigger so the cron drains the durable rows
                    pass
        channel_ids.update(self.ids)

    def _sync_last_interest_dt(self, channel_ids):
        """Apply the appended ``last_interest_dt`` updates onto the given channel rows.

        Meant to run in a privileged background transaction (the post-commit hook builds a superuser
        environment, the cron runs as root), hence with a fresh snapshot, so the channel UPDATE does
        not conflict with writes committed during the original request. Channel rows are locked with
        ``try_lock_for_update`` (``FOR NO KEY UPDATE SKIP LOCKED``, allowed since ``last_interest_dt``
        is not an identifier): a row held by a concurrent syncer or a direct writer is skipped so we
        neither block nor delete its pending rows. Rows inserted after the read also stay queued.

        Returns the channels whose updates were applied (the lockable subset), letting the caller tell
        genuine batch overflow from rows left behind by locks and decide whether/when to retrigger the
        cron to drain what remains.
        """
        LastInterestUpdate = self.env["discuss.channel.last.interest.update"]
        channels = self.browse(channel_ids)
        lockable = channels.try_lock_for_update(allow_referencing=True)
        pending = LastInterestUpdate.search_fetch([("channel_id", "in", lockable.ids)])
        max_by_channel_id = {}
        for update in pending:
            channel_id = update.channel_id.id
            if channel_id not in max_by_channel_id or max_by_channel_id[channel_id] < update.last_interest_dt:
                max_by_channel_id[channel_id] = update.last_interest_dt
        for channel in lockable:
            max_dt = max_by_channel_id.get(channel.id)
            if max_dt and (not channel.last_interest_dt or channel.last_interest_dt < max_dt):
                channel.last_interest_dt = max_dt
        with tools.mute_logger('odoo.models.unlink'):
            pending.unlink()
        return lockable

    def _cron_sync_last_interest_dt(self, batch_size=1000):
        """Drain pending appended ``last_interest_dt`` updates (durable fallback for the post-commit
        sync; also recovers updates whose worker died before the post-commit hook ran).
        """
        LastInterestUpdate = self.env["discuss.channel.last.interest.update"]
        cron = self.env.ref("mail.ir_cron_discuss_channel_sync_last_interest_dt")
        channel_ids = LastInterestUpdate.search_fetch([], limit=batch_size).channel_id.ids
        if not channel_ids:
            return
        synced = self._sync_last_interest_dt(channel_ids)
        locked_ids = list(set(channel_ids) - set(synced.ids))
        drainable = LastInterestUpdate.search_count([("channel_id", "not in", locked_ids)], limit=1)
        if synced and drainable:
            cron._trigger()  # progress made and a reachable row remains: drain it right away
        elif locked_ids or drainable:
            # only locked channels left, or no progress this run: retry after a delay to let locks release
            cron._trigger(at=fields.Datetime.now() + timedelta(minutes=1))

    # ------------------------------------------------------------
    # MEMBERS MANAGEMENT
    # ------------------------------------------------------------

    def _subscribe_users_automatically(self):
        if not (new_members_to_create := self._subscribe_users_automatically_get_members()):
            return
        to_create = [
            {"channel_id": channel_id, "partner_id": partner_id}
            for channel_id in new_members_to_create
            for partner_id in new_members_to_create[channel_id]
        ]
        # sudo: discuss.channel.member - adding member of other users based on channel auto-subscribe
        new_members = self.env["discuss.channel.member"].sudo().create(to_create)
        for member, store in new_members._get_member_store_list():
            store.add(member.channel_id, "_store_channel_fields").add(
                member,
                lambda res: (
                    res.from_method("_store_member_fields"),
                    res.attr("unpin_dt"),
                ),
            )

    def _subscribe_users_automatically_get_members(self):
        """ Return new members per channel ID """
        return dict(
            (channel.id,
             ((channel.group_ids.all_user_ids.partner_id.filtered(lambda p: p.active) - channel.channel_partner_ids).ids))
                for channel in self
            )

    def action_unfollow(self):
        if self.channel_type in self._types_allowing_unfollow():
            if self.self_member_id:
                self.self_member_id.with_context(
                    post_leave_message=POST_LEAVE_MESSAGE,
                ).unlink()
            else:
                user, guest = self.env["res.users"]._get_current_persona()
                for bus_channel in (user.partner_id or guest)._bus_channels():
                    Store(bus_channel=bus_channel).add(
                        self,
                        lambda res: (
                            res.attr("close_chat_window", True, version=False),
                            res.attr("isLocallyPinned", False, version=False),
                        ),
                    )
        else:
            self.self_member_id.unpin_dt = fields.Datetime.now()

    def _add_members(
        self,
        *,
        guests=None,
        partners=None,
        users=None,
        create_member_params=None,
        invite_to_rtc_call=False,
        post_joined_message=True,
        inviting_partner=None,
        **kwargs,
    ):
        """Adds the given users, partners and guests as member of self channels.
        Prefer giving users rather than partners when possible."""
        stores = Store.Stores()
        inviting_partner = inviting_partner or self.env["res.partner"]
        partners = partners or self.env["res.partner"]
        if users:
            partners |= users.partner_id
        guests = guests or self.env["mail.guest"]
        current_user, current_guest = self.env["res.users"]._get_current_persona()
        all_new_members = self.env["discuss.channel.member"]
        last_message_by_channel = self._get_last_messages().grouped("channel_id")
        for channel in self:
            members_to_create = []
            existing_members = self.env['discuss.channel.member'].search(
                Domain('channel_id', '=', channel.id)
                & (Domain('partner_id', 'in', partners.ids) | Domain('guest_id', 'in', guests.ids))
            )
            members_to_create += [{
                **(create_member_params or {}),
                'partner_id': partner.id,
                'channel_id': channel.id,
            } for partner in partners - existing_members.partner_id]
            members_to_create += [{
                **(create_member_params or {}),
                'guest_id': guest.id,
                'channel_id': channel.id,
            } for guest in guests - existing_members.guest_id]
            if last_message := last_message_by_channel.get(channel):
                for member_vals in members_to_create:
                    member_vals.setdefault("new_message_separator", last_message.id + 1)
            if channel.parent_channel_id and channel.parent_channel_id.has_access("write"):
                new_members = self.env["discuss.channel.member"].sudo().create(members_to_create)
            else:
                new_members = self.env["discuss.channel.member"].create(members_to_create)
            all_new_members += new_members
            for member in new_members:
                for bus_channel in member._bus_channels():
                    payload = {
                        "channel_id": member.channel_id.id,
                        "invite_to_rtc_call": invite_to_rtc_call,
                    }
                    if not member.is_self and not self.env.user._is_public():
                        payload["invited_by_user_id"] = self.env.user.id
                    store = Store(
                        bus_channel,
                        notification_type="discuss.channel/joined",
                        notification_payload=payload,
                    )
                    store.add(member.channel_id, "_store_channel_fields")
                    store.add(member, ["unpin_dt"])
                if channel.channel_type != "channel" and post_joined_message:
                    notification = member.channel_id._get_member_join_notification(member)
                    member.channel_id.message_post(
                        author_id=inviting_partner.id or None,
                        body=Markup('<div class="o_mail_notification" data-oe-type="channel-joined">%s</div>') % notification,
                        message_type="notification",
                        subtype_xmlid="mail.mt_comment",
                    )
            if new_members:
                stores[channel].add(channel, lambda res: res.attr("member_count", version=False))
                stores[channel].add(new_members, "_store_member_fields")
                if channel.channel_type == "channel":
                    invited_partner_ids = new_members.filtered(lambda m: not m.is_self).partner_id.ids
                    devices, private_key, public_key = self.env["mail.push.device"]._web_push_get_partners_parameters(invited_partner_ids)
                    if devices:
                        icon = f"/web/image/discuss.channel/{channel.id}/avatar_128"
                        languages = set(devices.partner_id.mapped("lang"))
                        payload_by_lang = {}
                        for lang in languages:
                            channel_lang = channel.with_context(lang=lang)
                            payload_by_lang[lang] = {
                                "title": channel_lang.display_name,
                                "options": {
                                    "body": channel_lang.env._(
                                        "%(user)s has invited you to this channel",
                                        user=channel_lang.env.user.partner_id.display_name,
                                    ),
                                    "data": {
                                        "action": "mail.action_discuss",
                                        "model": "discuss.channel",
                                        "res_id": channel.id,
                                    },
                                    "icon": icon,
                                },
                            }
                        devices._web_push_send_notification(private_key, public_key, payload_by_lang=payload_by_lang)
            if existing_members and (bus_channel := current_user or current_guest):
                # If the current user invited these members but they are already present, notify the current user about their existence as well.
                # In particular this fixes issues where the current user is not aware of its own member in the following case:
                # create channel from form view, and then join from discuss without refreshing the page.
                stores[bus_channel].add(channel, lambda res: res.attr("member_count", version=False))
                stores[bus_channel].add(existing_members, "_store_member_fields")
        if invite_to_rtc_call:
            for channel in self:
                # sudo: discuss.channel.rtc.session - reading rtc sessions of current user
                if channel.self_member_id.sudo().rtc_session_ids:
                    # sudo: discuss.channel.rtc.session - current user can invite new members in call
                    channel.self_member_id.sudo()._rtc_invite_members(member_ids=new_members.ids)
        return all_new_members

    def _get_member_join_notification(self, member):
        if member.is_self:
            return self.env._("joined the channel")
        return self.env._("invited %s to the channel", member._get_member_html_link())

    def _get_invite_urls_by_emails(self, emails):
        """Return {email: invitation_url} for every address to invite.
        Override to customise the URL per recipient in a single batch query."""
        return {
            email: f"{self.invitation_url}?email_token={hash_sign(self.env(su=True), "mail.invite_email", email)}"
            for email in emails
        }

    @api.readonly
    def get_invite_partner_domain(self):
        """Returns the domain of the partners that may still be invited to this channel."""
        self.ensure_one()
        if not self.env.user._is_internal() or not self.has_access("read"):
            raise AccessError(self.env._("You don't have access to invite users to this channel."))
        return list(self.env["res.partner"]._get_channel_invite_domain(self))

    def invite_by_email(self, emails):
        """
        Send channel invitation emails to a list of email addresses.
        This creates "pending" members until the member has joined the conversation.
        These "pending" members can have their invitation sent again by email.

        :param emails: List of email addresses to invite.
        :type emails: list[str]

        """
        if not self.env.user._is_internal() or not self.has_access("read"):
            raise AccessError(self.env._("You don't have access to invite users to this channel."))
        if not self._allow_invite_by_email():
            raise UserError(
                self.env._("Inviting by email is not allowed for this channel type (%s).")
                % self.channel_type
            )
        eligible_emails = OrderedSet(norm for email in emails if email and (norm := email_normalize(email)))
        # Removing emails linked to members of this channel, keeping the ones
        # whose invitation is still pending to send them the link again.
        member_domain = Domain("channel_id", "=", self.id) & Domain.OR(
            [
                [(field, "=ilike", email)]
                for email in eligible_emails
                for field in ("guest_id.email", "partner_id.email")
            ],
        )
        member_domain &= Domain("invitation_sent_dt", "=", False)
        eligible_emails -= set(
            self.env["discuss.channel.member"]
            .search_fetch(member_domain, ["partner_id", "guest_id"])
            .mapped(lambda m: email_normalize(m.partner_id.email or m.guest_id.email))
        )
        mail_body = Markup("<p>%s</p>") % self.env._(
            "%(user_name)s has invited you to the %(strong_start)s%(channel_name)s%(strong_end)s channel."
        ) % {
            "user_name": self.env.user.name,
            "channel_name": self.name,
            "strong_start": Markup("<strong>"),
            "strong_end": Markup("</strong>"),
        }
        invite_urls = self._get_invite_urls_by_emails(eligible_emails)
        to_create = []
        for addr in eligible_emails:
            body = self.env["ir.qweb"]._render(
                "mail.discuss_channel_invitation_template",
                {
                    "base_url": self.env["ir.config_parameter"].get_base_url(),
                    "channel": self,
                    "invitation_url": invite_urls[addr],
                    "mail_body": mail_body,
                    "user": self.env.user,
                },
                minimal_qcontext=True,
            )
            to_create.append(
                {
                    "body_html": body,
                    "email_from": self.env.user.partner_id.email_formatted,
                    "email_to": addr,
                    "message_type": "user_notification",
                    "model": "discuss.channel",
                    "res_id": self.id,
                    "subject": self.env._("%(author_name)s has invited you to a channel")
                    % {"author_name": self.env.user.name},
                },
            )
        if not to_create:
            return
        try:
            # sudo - mail.mail: internal users having read access to the channel can invite others.
            self.env["mail.mail"].sudo().create(to_create).send(raise_exception=True)
        except MailDeliveryException as mde:
            error_msg = self.env._(
                "There was an error when trying to deliver your Email, please check your configuration."
            )
            if len(mde.args) == 2 and isinstance(mde.args[1], ConnectionRefusedError):
                error_msg = self.env._(
                    "Could not contact the mail server, please check your outgoing email server configuration."
                )
            raise UserError(error_msg) from mde
        invited_emails = list(eligible_emails)
        found_partners = self.env["res.partner"]._find_or_create_from_emails(
            invited_emails, no_create=True
        )
        partners = self.env["res.partner"].union(*found_partners)
        guest_emails = [
            email for email, partner in zip(invited_emails, found_partners) if not partner
        ]
        guests = self.env["mail.guest"].search_fetch([("email", "in", guest_emails)])
        if guests_to_create := [
            {"email": email, "name": email}
            for email in guest_emails
            if email not in guests.mapped("email")
        ]:
            # sudo: mail.guest - internal users only have read access on guests, and the
            # invited addresses back no contact to invite under their own identity.
            guests |= self.env["mail.guest"].sudo().create(guests_to_create).sudo(False)
        invitation_sent_dt = fields.Datetime.now()
        create_member_params = {"invitation_sent_dt": invitation_sent_dt}
        new_members = self._add_members(
            guests=guests, create_member_params=create_member_params, post_joined_message=False
        )
        new_members += self._add_members(
            partners=partners, create_member_params=create_member_params
        )
        resent_members = self.env["discuss.channel.member"].sudo().search_fetch(
            Domain("channel_id", "=", self.id)
            & (Domain("guest_id", "in", guests.ids) | Domain("partner_id", "in", partners.ids))
            & Domain("id", "not in", new_members.ids),
            ["invitation_sent_dt"],
        )
        resent_members.invitation_sent_dt = invitation_sent_dt

    # ------------------------------------------------------------
    # RTC
    # ------------------------------------------------------------

    def _get_today_bounds(self):
        """Start and end of the current day of the user asking, in UTC."""
        today = fields.Date.context_today(self)
        return tuple(
            datetime.combine(today, bound, tzinfo=self.env.tz).astimezone(UTC).replace(tzinfo=None)
            for bound in (time.min, time.max)
        )

    def _get_meeting_today_domain(self):
        """Channels hosting a meeting that takes place today. An ad-hoc meeting ("Start Now")
        takes place the day its channel is created."""
        start_of_day, end_of_day = self._get_today_bounds()
        return (
            Domain("default_display_mode", "=", "video_full_screen")
            & Domain("create_date", ">=", start_of_day)
            & Domain("create_date", "<=", end_of_day)
        )

    def _get_meeting_ongoing_domain(self):
        """Channels whose meeting is not over yet. An ad-hoc meeting ("Start Now") lasts as
        long as the call it was started for."""
        return Domain("default_display_mode", "=", "video_full_screen") & Domain(
            "call_history_ids", "any", [("end_dt", "=", False)]
        )

    def _get_call_notification_tag(self):
        self.ensure_one()
        return f"call_{self.id}"

    def _has_recording_feature(self):
        """Mail has no media upload destination; cloud_storage enables it when configured."""
        return False

    def _has_transcription_feature(self):
        return False

    def _get_recording_address(self):
        """Return the recording callback URL for this channel's active call or None."""
        self.ensure_one()
        if not (self._has_recording_feature() or self._has_transcription_feature()):
            return None
        # sudo: discuss.call.history - SFU provisioning needs the current call of this accessible channel.
        call_history = (
            self.env["discuss.call.history"]
            .sudo()
            .search(
                [
                    ("channel_id", "=", self.id),
                    ("end_dt", "=", False),
                ],
                limit=1,
            )
        )
        return (
            f"{self.get_base_url()}/mail/rtc/recording/{call_history.id}"
            if call_history
            else None
        )

    def _rtc_cancel_invitations(self, member_ids=None):
        """ Cancels the invitations of the RTC call from all invited members,
            if member_ids is provided, only the invitations of the specified members are canceled.

            :param list member_ids: list of the members ids from which the invitation has to be removed
        """
        self.ensure_one()
        channel_member_domain = Domain([
            ('channel_id', '=', self.id),
            ('rtc_inviting_session_id', '!=', False),
        ])
        if member_ids:
            channel_member_domain &= Domain('id', 'in', member_ids)
        members = self.env['discuss.channel.member'].search(channel_member_domain)
        members.rtc_inviting_session_id = False
        if members:
            Store(bus_channel=self).add(
                self,
                lambda res: res.many(
                    "invited_member_ids",
                    "_store_avatar_card_fields",
                    mode="DELETE",
                    value=members,
                    version=False,
                ),
            )
            devices, private_key, public_key = self.env["mail.push.device"]._web_push_get_partners_parameters(members.partner_id.ids)
            if devices:
                devices._web_push_send_notification(private_key, public_key, payload={
                    "title": "",
                    "options": {
                        "data": {
                            "type": PUSH_NOTIFICATION_TYPE.CANCEL
                        },
                        "tag": self._get_call_notification_tag(),
                    }
                })

    # ------------------------------------------------------------
    # MAILING
    # ------------------------------------------------------------

    def _notify_get_recipients(self, message, **kwargs):
        # Override recipients computation as channel is not a standard
        # mail.thread document. Indeed there are no followers on a channel.
        # Instead of followers it has members that should be notified.

        # notify only user input (comment, whatsapp messages or incoming / outgoing emails)
        message_type = message.message_type
        if (
            message_type not in ("comment", "email", "email_outgoing", "whatsapp_message")
            and not (
                message_type == "notification"
                and message.subtype_id.id == self.env["ir.model.data"]._xmlid_to_res_id("mail.mt_important_notification")
            )
        ):
            return []

        recipients_data = []
        author_id = message.author_id.id
        pids = (message.partner_ids | message.partner_cc_ids).ids
        if pids:
            email_from = tools.email_normalize(message.email_from)
            self.env['res.partner'].flush_model(['active', 'email', 'partner_share'])
            self.env['res.users'].flush_model(['active', 'partner_id', 'share'])
            sql_query = SQL(
                """
                SELECT partner.id,
                       partner.email_normalized,
                       partner.lang,
                       partner.name,
                       partner.partner_share,
                       sub_user.uid as uid,
                       COALESCE(sub_user.share, FALSE) as ushare,
                       sub_user.uids as uids
                  FROM res_partner partner
     LEFT JOIN LATERAL (
                        SELECT users.id AS uid,
                               users.share AS share,
                               ARRAY_AGG(users.id) OVER (
                                   ORDER BY users.share ASC NULLS FIRST, users.id ASC
                                   ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
                               ) AS uids
                          FROM res_users users
                         WHERE users.partner_id = partner.id AND users.active
                      ORDER BY users.share ASC NULLS FIRST, users.id ASC
                         FETCH FIRST ROW ONLY
                       ) sub_user ON TRUE
                 WHERE partner.active IS TRUE
                       AND partner.email != %(email)s
                       AND partner.id IN %(partner_ids)s AND partner.id != %(author_id)s
                       AND partner.partner_share IS NOT TRUE
                """,
                email=email_from or "",
                partner_ids=tuple(pids),
                author_id=author_id or 0,
            )
            self.env.cr.execute(sql_query)
            for partner_id, email_normalized, lang, name, partner_share, uid, ushare, uids in self.env.cr.fetchall():
                # ocn_client: will add partners to recipient recipient_data. more ocn notifications. We neeed to filter them maybe
                recipients_data.append({
                    'active': True,
                    'email_normalized': email_normalized,
                    'id': partner_id,
                    'is_cc': False,
                    'is_follower': False,
                    'groups': [],
                    'lang': lang,
                    'name': name,
                    'notif': "inbox",
                    'share': partner_share,
                    'type': 'user',
                    'uid': uid,
                    'uids': uids or [],
                    'ushare': ushare,
                })

        domain = Domain.AND([
            [("channel_id", "=", self.id)],
            [("partner_id", "!=", author_id)],
            [("partner_id.active", "=", True)],
            [("partner_id.user_ids.manual_im_status", "!=", "busy")],
            Domain.OR([
                [("mute_until_dt", "=", False)],
                [("partner_id", "in", pids)],
            ]),
            Domain.OR([
                [("channel_id.channel_type", "!=", "channel")],
                Domain.AND([
                    [("channel_id.channel_type", "=", "channel")],
                    Domain.OR([
                        [("custom_notifications", "=", "all")],
                        Domain.AND([
                            [("custom_notifications", "=", False)],
                            [("partner_id.user_ids.res_users_settings_ids.channel_notifications", "=", "all")],
                        ]),
                        Domain.AND([
                            [("custom_notifications", "=", "mentions")],
                            [("partner_id", "in", pids)],
                        ]),
                        Domain.AND([
                            [("custom_notifications", "=", False)],
                            [("partner_id.user_ids.res_users_settings_ids.channel_notifications", "=", False)],
                            [("partner_id", "in", pids)],
                        ]),
                    ]),
                ]),
            ]),
        ])
        # sudo: discuss.channel.member - read to get the members of the channel and res.users.settings of the partners
        members = self.env["discuss.channel.member"].sudo().search(domain)
        for member in members:
            recipients_data.append({
                "active": True,
                "id": member.partner_id.id,
                "is_cc": False,
                "is_follower": False,
                "groups": [],
                "lang": member.partner_id.lang,
                "notif": "push",
                "share": member.partner_id.partner_share,
                "type": "customer",
                "uid": False,
                "uids": [],
                "ushare": False,
            })
        return recipients_data

    def _get_notify_valid_parameters(self):
        return MailThread._get_notify_valid_parameters(self) | {"silent"}

    def _notify_thread(self, message, **kwargs):
        # link message to channel
        rdata = MailThread._notify_thread(self, message, **kwargs)
        payload = {"id": self.id}
        if temporary_id := self.env.context.get("temporary_id"):
            payload["temporary_id"] = temporary_id
        if self.env.context.get("mail_keep_unread"):
            payload["keep_unread"] = True
        if kwargs.get("silent"):
            payload["silent"] = True
        store = Store(
            self,
            notification_type="discuss.channel/new_message",
            notification_payload=payload,
        ).add(message, "_store_message_fields")
        if message.channel_id.parent_channel_id:
            # Counts messages: no write_date reflects it.
            store.add(message.channel_id, lambda res: res.attr("message_count", version=False))
        self._bus_send_attachment_ownership(message)
        return rdata

    def _bus_send_attachment_ownership(self, message):
        if not message.attachment_ids:
            return
        users = message.author_id.user_ids
        if message.author_guest_id or any(not user._is_public() for user in users):
            for bus_channel in (message.author_guest_id or message.author_id)._bus_channels():
                Store(bus_channel=bus_channel).add(
                    message.attachment_ids,
                    "_store_ownership_fields",
                )

    def _notify_by_push_get_title(self, message, force_record_name=False):
        author = message.author_id or message.author_guest_id
        if self.channel_type == "chat":
            # in a DM the conversation is the author
            return author.name
        record_name = force_record_name or message.record_name
        if self.channel_type == "channel":
            return f"#{record_name}"
        return record_name or self.display_name

    def _notify_by_push_get_body_prefix(self, message):
        # in a DM the title is already the author's name
        if self.channel_type == "chat":
            return ""
        return MailThread._notify_by_push_get_body_prefix(self, message)

    def _notify_by_push_get_icon(self, message):
        if self.channel_type in ["channel", "group"]:
            return f"/web/image/discuss.channel/{self.id}/avatar_128"
        author = message.author_id or message.author_guest_id
        return f"/web/image/{author._name}/{author.id}/avatar_128"

    def _notify_by_web_push_prepare_payload(self, message, force_record_name=False):
        payload = MailThread._notify_by_web_push_prepare_payload(self, message, force_record_name=force_record_name)
        payload['options']['data']['action'] = 'mail.action_discuss'
        return payload

    def _notify_thread_by_email(self, message, recipients_data, **kwargs):
        # MailThread._notify_thread calls it whatever the recipients, and a channel has no email one
        return True

    def _notify_get_recipients_for_push(self, message, recipients_data):
        # only notify "push" recipients in discuss channels, which respects recipients' notification preferences.
        return MailThread._notify_get_recipients_for_push(
            self, message, [r for r in recipients_data if r["notif"] == "push"],
        )

    def _get_allowed_message_params(self):
        return MailThread._get_allowed_message_params(self) | {"special_mentions", "parent_id"}

    def _get_allowed_message_partner_ids(self, partner_ids):
        """Ensure only partners having access to the channel can be mentioned."""
        partners = self.env["res.partner"].browse(partner_ids)
        if self.channel_type == "channel":
            if self.group_public_id:
                partners = partners.filtered(
                    lambda p: p.user_ids.all_group_ids & self.group_public_id,
                )
        else:
            partners = (
                self.env["discuss.channel.member"]
                .search_fetch(
                    [("channel_id", "=", self.id), ("partner_id", "in", partner_ids)],
                    ["partner_id"],
                )
                .partner_id
            )
        return partners.ids

    def message_post(self, *, message_type="notification", partner_ids=None, **kwargs):
        if message_type not in ["notification", "user_notification"]:
            self._update_last_interest_dt()
        if special_mentions := kwargs.pop("special_mentions", []):
            partners = self.env['res.partner'].browse(partner_ids or [])
            partner_members = self.channel_member_ids.partner_id
            if "everyone" in special_mentions:
                partners |= partner_members
            if "here" in special_mentions:
                partners |= partner_members.filtered(
                    lambda p: any(u.im_status != "offline" for u in p.user_ids),
                )
            partner_ids = partners.ids
        if partner_ids:
            kwargs["partner_ids"] = self._get_allowed_message_partner_ids(partner_ids)
        # mail_post_autofollow=False is necessary to prevent adding followers
        # when using mentions in channels. Followers should not be added to
        # channels, and especially not automatically (because channel membership
        # should be managed with discuss.channel.member instead).
        # The current client code might be setting the key to True on sending
        # message but it is only useful when targeting customers in chatter.
        # This value should simply be set to False in channels no matter what.
        return MailThread.message_post(
            self.with_context(mail_post_autofollow_author_skip=True, mail_post_autofollow=False),
            message_type=message_type,
            **kwargs,
        )

    def _message_post_after_hook(self, message):
        # Automatically set the message posted by the current user as seen for themselves.
        if (member := self.self_member_id) and message.is_current_user_or_guest_author:
            if self.env.context.get("mail_keep_unread"):
                # Same separator: only sends the unread counter, which counts this message.
                member._set_new_message_separator(member.new_message_separator)
            else:
                member._set_last_seen_message(message, notify=False)
                member._set_new_message_separator(message.id + 1)
        # Invite mentioned partners to sub-channel.
        if self.parent_channel_id and message.partner_ids:
            members = self.env["discuss.channel.member"].search([
                ("channel_id", "=", self.parent_channel_id.id),
                ("partner_id", "in", message.partner_ids.ids),
            ])

            def wants_channel_notifications(partner):
                return not partner.user_ids or any(
                    user.res_users_settings_id.channel_notifications != "no_notif"
                    for user in partner.user_ids
                )

            to_invite = members.filtered(lambda m:
                m.custom_notifications != "no_notif" if m.custom_notifications
                else wants_channel_notifications(m.partner_id)
            ).partner_id
            if self.parent_channel_id.channel_type == "channel":
                to_invite |= (message.partner_ids - members.partner_id).filtered(
                    wants_channel_notifications
                )
            self._add_members(partners=to_invite)
        return MailThread._message_post_after_hook(self, message)

    def _message_update_content(self, message, /, *, partner_ids=None, **kwargs):
        if partner_ids:
            kwargs["partner_ids"] = self._get_allowed_message_partner_ids(partner_ids)
        MailThread._message_update_content(self, message, **kwargs)
        self._bus_send_attachment_ownership(message)

    # ------------------------------------------------------------
    # MAIL.THREAD DELEGATION
    # ------------------------------------------------------------
    # discuss.channel does not inherit mail.thread: it delegates the necessary
    # methods only, grouped by the flow that reaches them. Each group gives the
    # stack from its entry point down to the stubs, so a group goes away with
    # its entry point.

    # message_post: DiscussChannel.message_post -> MailThread.message_post,
    # which calls each of these; _message_create also calls the two
    # _get_message_create_*_field_names and _raise_for_invalid_parameters.
    def _fallback_lang(self, *args, **kwargs):
        # first call of message_post and of _notify_thread
        return MailTrackMixin._fallback_lang(self, *args, **kwargs)

    def _get_message_create_ignore_field_names(self, *args, **kwargs):
        return MailThread._get_message_create_ignore_field_names(self, *args, **kwargs)

    def _get_message_create_valid_field_names(self, *args, **kwargs):
        return MailThread._get_message_create_valid_field_names(self, *args, **kwargs)

    def _message_compute_author(self, *args, **kwargs):
        return MailThread._message_compute_author(self, *args, **kwargs)

    def _message_compute_parent_id(self, *args, **kwargs):
        return MailThread._message_compute_parent_id(self, *args, **kwargs)

    def _message_create(self, *args, **kwargs):
        return MailThread._message_create(self, *args, **kwargs)

    def _process_attachments_for_post(self, *args, **kwargs):
        return MailThread._process_attachments_for_post(self, *args, **kwargs)

    def _raise_for_invalid_parameters(self, *args, **kwargs):
        # message_post, _message_create, _notify_thread, _message_log_batch and message_post_with_source
        return MailThread._raise_for_invalid_parameters(self, *args, **kwargs)

    # _message_log: ai_session.post_agent_step (enterprise ai) logs the agent
    # step on the channel with _message_log when the user is not internal;
    # _message_log -> _message_log_batch -> _get_log_valid_parameters.
    def _get_log_valid_parameters(self, *args, **kwargs):
        return MailThread._get_log_valid_parameters(self, *args, **kwargs)

    def _message_log(self, *args, **kwargs):
        return MailThread._message_log(self, *args, **kwargs)

    def _message_log_batch(self, *args, **kwargs):
        return MailThread._message_log_batch(self, *args, **kwargs)

    # pin: DiscussChannel.set_message_pin -> message_post_with_source
    # -> _get_source_from_ref, _get_message_parameters_updated_for_rendering
    def _get_message_parameters_updated_for_rendering(self, *args, **kwargs):
        return MailThread._get_message_parameters_updated_for_rendering(self, *args, **kwargs)

    def _get_source_from_ref(self, *args, **kwargs):
        return MailThread._get_source_from_ref(self, *args, **kwargs)

    def message_post_with_source(self, *args, **kwargs):
        return MailThread.message_post_with_source(self, *args, **kwargs)

    # partner_emails: ThreadController.mail_message_post with partner_emails
    # and /mail/partner/from_email call _partner_find_from_emails_single on the
    # thread; -> _partner_find_from_emails -> _get_customer_information.
    def _get_customer_information(self, *args, **kwargs):
        return MailThread._get_customer_information(self, *args, **kwargs)

    def _partner_find_from_emails(self, *args, **kwargs):
        return MailThread._partner_find_from_emails(self, *args, **kwargs)

    def _partner_find_from_emails_single(self, *args, **kwargs):
        return MailThread._partner_find_from_emails_single(self, *args, **kwargs)

    # _notify_thread: DiscussChannel._notify_thread -> MailThread._notify_thread
    # -> _is_notification_scheduled, then the inbox, out of office and web push
    # groups below, on the recipients of _notify_get_recipients above.
    def _is_notification_scheduled(self, *args, **kwargs):
        return MailThread._is_notification_scheduled(self, *args, **kwargs)

    # inbox: _notify_thread -> _notify_thread_by_inbox, for a mentioned
    # internal partner (notif "inbox" in _notify_get_recipients).
    def _notify_thread_by_inbox(self, *args, **kwargs):
        return MailThread._notify_thread_by_inbox(self, *args, **kwargs)

    # out of office: _notify_thread -> _notify_thread_with_out_of_office for a
    # comment, -> _message_compute_real_author and
    # _notify_thread_with_out_of_office_get_additional_users. message_post
    # also calls _message_compute_real_author, under an author subscription
    # that the channel disables with mail_post_autofollow_author_skip.
    def _message_compute_real_author(self, *args, **kwargs):
        return MailThread._message_compute_real_author(self, *args, **kwargs)

    def _notify_thread_with_out_of_office(self, *args, **kwargs):
        return MailThread._notify_thread_with_out_of_office(self, *args, **kwargs)

    def _notify_thread_with_out_of_office_get_additional_users(self, *args, **kwargs):
        return MailThread._notify_thread_with_out_of_office_get_additional_users(self, *args, **kwargs)

    # web push: DiscussChannel._notify_thread_by_web_push
    # -> MailThread._notify_thread_by_web_push
    #   -> DiscussChannel._notify_get_recipients_for_push
    #     -> MailThread._notify_get_recipients_for_push
    #   -> DiscussChannel._notify_by_web_push_prepare_payload
    #     -> MailThread._notify_by_web_push_prepare_payload -> _notify_by_push_get_body
    # mail_mobile's OCN payload calls _notify_by_push_get_body too.
    def _notify_by_push_get_body(self, *args, **kwargs):
        return MailThread._notify_by_push_get_body(self, *args, **kwargs)

    def _notify_thread_by_web_push(self, *args, **kwargs):
        MailThread._notify_thread_by_web_push(self, *args, **kwargs)

    # access: ThreadController._get_thread_with_access and
    # mail.message._get_with_access call _get_thread_with_access on the thread
    # model, which filters its kwargs with _get_allowed_access_params.
    def _get_allowed_access_params(self, *args, **kwargs):
        return MailThread._get_allowed_access_params(self, *args, **kwargs)

    def _get_thread_with_access(self, *args, **kwargs):
        return MailThread._get_thread_with_access(self, *args, **kwargs)

    # Store: the "mail.thread" store handler -> _store_thread_fields
    # -> _store_pinned_messages_fields, which set_message_pin also adds by name
    # to its notification.
    def _store_thread_fields(self, *args, **kwargs):
        return MailThread._store_thread_fields(self, *args, **kwargs)

    def _store_pinned_messages_fields(self, *args, **kwargs):
        return MailThread._store_pinned_messages_fields(self, *args, **kwargs)

    def _check_can_update_message_content(self, message):
        # Don't call super in this override as we want to ignore the mail.thread behavior completely
        if not message.message_type == 'comment':
            raise UserError(_("Only messages type comment can have their content updated on model 'discuss.channel'"))

    def _mail_get_operation_for_mail_message_operation(self, message_operation):
        """Override to ensure create is not allowed in read-only channels."""
        if message_operation == "write":
            # no specific ORM rights, controllers are used instead
            return []
        if message_operation == "create":
            return [
                (
                    Domain("is_readonly", "=", False)
                    | Domain("can_self_edit_readonly_channel", "=", True),
                    "read",
                ),
            ]
        return super()._mail_get_operation_for_mail_message_operation(message_operation)

    def _create_attachments_for_post(self, values_list, extra_list):
        # Create voice metadata from meta information
        attachments = MailThread._create_attachments_for_post(self, values_list, extra_list)
        voice = attachments.env['ir.attachment']  # keep env, notably for potential sudo
        for attachment, (_cid, _name, _token, info) in zip(attachments, extra_list):
            if info.get('voice'):
                voice += attachment
        if voice:
            voice._set_voice_metadata()
        return attachments

    def _message_subscribe(self, partner_ids=None, subtype_ids=None, customer_ids=None):
        # Do not allow follower subscription on channels. Only members are considered
        raise UserError(_('Adding followers on channels is not possible. Consider adding members instead.'))

    def _should_invite_members_to_join_call(self):
        self.ensure_one()
        return len(self.rtc_session_ids) == 1 and self.channel_type != "channel"

    def _get_access_action(self, access_uid=None, force_website=False):
        """ Redirect to Discuss instead of form view. """
        self.ensure_one()
        if not self.env.user._is_internal() or force_website:
            return {
                "type": "ir.actions.act_url",
                "url": f"/discuss/channel/{self.id}",
                "target": "self",
                "target_type": "public",
            }
        return {
            "type": "ir.actions.act_url",
            "url": f"/odoo/discuss?active_id={self.id}",
            "target": "self",
        }

    # ------------------------------------------------------------
    # BROADCAST
    # ------------------------------------------------------------

    # Anonymous method
    def _broadcast(self, users):
        """ Broadcast the current channel header to the given users
            :param users : the users to notify
        """
        for user in users:
            channel = self.with_user(user).with_context(allowed_company_ids=[])
            if channel.has_access("read"):
                Store(bus_channel=user).add(channel, "_store_channel_fields")

    # ------------------------------------------------------------
    # INSTANT MESSAGING API
    # ------------------------------------------------------------
    # A channel header should be broadcasted:
    #   - when adding user to channel (only to the new added partners)
    #   - when folding/minimizing a channel (only to the user making the action)
    # A message should be broadcasted:
    #   - when a message is posted on a channel (to the channel, using _notify() method)
    # ------------------------------------------------------------

    def set_message_pin(self, message_id, pinned):
        if self.is_readonly and not self.can_self_edit_readonly_channel:
            raise UserError(self.env._("You cannot pin messages in a read-only channel."))
        result = MailThread.set_message_pin(self, message_id, pinned)
        if pinned and result:
            self.message_post_with_source(
                "mail.message_pin_notification",
                render_values={
                    "pinned_message_id": message_id,
                    "user_name": self.self_member_id._get_html_link_title(),
                },
                message_type="notification",
                subtype_xmlid="mail.mt_comment",
            )
        return result

    def _find_or_create_member_for_self(self):
        self.ensure_one()
        if self.self_member_id:
            return self.self_member_id
        if not self.env.user._is_public():
            return self._add_members(users=self.env.user)
        guest = self.env["mail.guest"]._get_guest_from_context()
        if guest:
            return self._add_members(guests=guest)
        return self.env["discuss.channel.member"]

    def _find_or_create_persona_for_channel(
        self,
        guest_name,
        timezone,
        country_code,
        create_member_params=None,
        post_joined_message=True,
    ):
        """
        :param guest_name: name of the persona
        :param post_joined_message: whether to post a message to the channel
            to notify that the persona joined

        :param dict create_member_params: optional parameters to pass to the
            channel member create function.

        :rtype: tuple[partner, guest]
        """
        self.ensure_one()
        guest = self.env["mail.guest"]
        if member := self.self_member_id:
            if member.invitation_sent_dt:
                member.invitation_sent_dt = False
            return member.partner_id, member.guest_id
        if not self.env.user._is_public():
            self._add_members(users=self.env.user, post_joined_message=post_joined_message)
        else:
            guest = guest._get_or_create_guest(
                guest_name=guest_name, country_code=country_code, timezone=timezone
            )
            self.with_context(guest=guest)._add_members(
                guests=guest,
                create_member_params=create_member_params,
                post_joined_message=post_joined_message,
            )
        return self.env.user.partner_id if not guest else self.env["res.partner"], guest

    def _store_target(self):
        return (self, None)

    def _store_rtc_update_fields(self, res: Store.FieldList, *, added=None, removed=None):
        if added:
            res.many("rtc_session_ids", "_store_rtc_session_fields", mode="ADD", value=added)
        if removed:
            res.many("rtc_session_ids", [], mode="DELETE", value=removed)

    def _store_welcome_page_fields(self, res: Store.FieldList):
        res.attr("avatar_cache_key", version=False)
        res.attr("avatar_128_access_token", lambda c: c._get_avatar_128_access_token(), version=False)
        res.attr("channel_type")
        res.many(
            "channel_name_member_ids",
            "_store_welcome_page_fields",
            sort="id",
            predicate=lambda c: c.channel_type in c._member_based_naming_channel_types(),
            version=False,
        )
        res.attr("create_uid")
        res.attr("default_display_mode")
        res.attr("description", predicate=is_channel_or_group)
        res.attr("fetchChannelInfoState", "fetched", version=False)
        res.attr("member_count", version=False)
        res.attr("name")
        res.attr("uuid")

    def _store_channel_fields(self, res: Store.FieldList):
        # As the method uses partial recordsets with filtered (that lose the prefetch ids) it is
        # best to prefetch these computed fields once to avoid doing partial queries multiple times,
        # especially because these 2 fields are used in ACL too.
        self.fetch(["is_member", "self_member_id"])
        # Avoid sending potentially a lot of members for big channels: exclude chat and other small
        # channels from this optimization because they are assumed to be smaller and it's important
        # to know the member list for them.
        channels_with_all_members = self.filtered(
            lambda channel: channel.channel_type not in channel._lazy_load_members_channel_types(),
        )
        all_members = (
            self.self_member_id
            | self.invited_member_ids
            # sudo: discuss.channel - reading sessions of accessible channel is acceptable
            | self.sudo().rtc_session_ids.channel_member_id
            | channels_with_all_members.channel_member_ids
            | self.channel_name_member_ids
        )
        # Prefetch all members at once. The first field accessed on a member will be channel_id
        # (in _store_channel_fields of livechat), but the field is known for some of the members
        # (through inverse of channels_with_all_members.channel_member_ids), so the ORM will only
        # prefetch all fields for members with unknown channel_id. The following line force a
        # single fetch for all fields of all members.
        # sudo : discuss.channel.member - prefetching member fields as sudo is acceptable,
        # and its necessary to get channel_role in the same query as the other fields.
        all_members.sudo().mapped("channel_role")
        # prefetch in batch, including nested relations (member, guest, ...).
        # `_build_result` must be called as store is lazy.
        Store(bus_channel=res.target.channel, bus_subchannel=res.target.subchannel).add(
            all_members,
            "_store_member_fields",
        )._build_result()
        res.attr("avatar_cache_key", version=False)
        res.attr("avatar_128_access_token", lambda c: c._get_avatar_128_access_token(), version=False)
        # sudo: discuss.category - guests can read categories of accessible channels
        res.one("discuss_category_id", "_store_category_fields", sudo=True)
        res.attr("channel_type")
        res.attr("create_uid")
        res.attr("create_date", predicate=is_meeting)
        res.many(
            "channel_member_ids",
            "_store_member_fields",
            only_data=True,
            sort="id",
            predicate=lambda channel: channel in channels_with_all_members,
        )
        res.attr("default_display_mode")
        res.attr("description", predicate=is_channel_or_group)
        res.one("from_message_id", "_store_message_fields", predicate=is_channel_or_group)
        # sudo: we are reading only the ids (comodel is inaccessible)
        res.many("group_ids", [], predicate=is_channel, sudo=True)
        res.one(
            "group_public_id",
            lambda res: res.attr("full_name", version=False),
            predicate=is_channel,
        )
        videocalls = self.filtered(is_videocall)
        today_meetings = self.browse()
        if videocalls:
            # sudo: discuss.channel: when an accessible video call takes place is not private
            today_meetings = videocalls.sudo().search(
                Domain("id", "in", videocalls.ids) & self._get_meeting_today_domain()
            )
        res.attr(
            "has_meeting_today",
            lambda channel: channel in today_meetings,
            predicate=is_videocall,
            version=False,
        )
        res.many("invited_member_ids", "_store_avatar_card_fields", mode="ADD", version=False)
        res.attr("is_readonly", predicate=is_channel)
        res.attr("last_interest_dt")
        res.attr("meeting_start_dt", predicate=is_meeting, version=False)
        res.attr("meeting_stop_dt", predicate=is_meeting, version=False)
        res.attr("member_count", version=False)
        res.attr("member_indices", predicate=lambda c: c.channel_type == "chat")
        res.attr("message_count", predicate=lambda c: c.parent_channel_id, version=False)
        res.attr("name")
        res.many(
            "channel_name_member_ids",
            "_store_member_fields",
            sort="id",
            predicate=lambda c: c.channel_type in c._member_based_naming_channel_types(),
            version=False,
        )
        res.one("parent_channel_id", "_store_channel_fields", predicate=is_channel_or_group)
        # sudo: discuss.channel: reading sessions of accessible channel is acceptable
        res.many("rtc_session_ids", "_store_extra_fields", mode="ADD", sudo=True)
        res.attr("uuid")
        if res.is_for_current_user():
            # sudo: bus.bus: reading non-sensitive last id
            bus_last_id = self.env["bus.bus"].sudo()._bus_last_id()
            res.attr("fetchChannelInfoState", "fetched", version=False)
            res.attr("is_editable", version=False)
            # Counters are ordered by their bus id instead.
            res.attr("message_needaction_counter", version=False)
            res.attr("message_needaction_counter_bus_id", bus_last_id, version=False)
            res.one(
                "self_member_id",
                lambda res: (
                    res.from_method("_store_member_fields"),
                    res.extend(["custom_notifications"]),
                    res.extend(["last_interest_dt"]),
                    res.attr("message_unread_counter", version=False),
                    res.attr("message_unread_counter_bus_id", bus_last_id, version=False),
                    res.extend(["mute_until_dt", "new_message_separator"]),
                    # sudo: discuss.channel.rtc.session - each member can see who is inviting them
                    res.one("rtc_inviting_session_id", "_store_rtc_session_fields", sudo=True),
                    res.attr("unpin_dt"),
                ),
                only_data=True,
                version=False,
            )

    # User methods

    def action_view_recordings(self):
        self.ensure_one()
        domain = [
            ("channel_id", "=", self.id),
            ("artifact_ids", "any", [("recording_upload_pending", "=", False)]),
        ]
        call_histories = self.env["discuss.call.history"].search(domain, limit=2)
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "mail.discuss_call_history_action",
        )
        action["domain"] = domain
        if len(call_histories) == 1:
            action["res_id"] = call_histories.id
            action["view_mode"] = "form"
            action["views"] = [view for view in action["views"] if view[1] == "form"]
        return action

    @api.model
    def _get_or_create_chat(self, partners_to):
        """ Get the canonical private channel between some partners, create it if needed.
            :param partners_to : list of res.partner ids to add to the conversation
            :param pin : True if getting the channel should pin it for the current user
            :returns: channel_info of the created or existing channel
            :rtype: dict
        """
        partners = (
            self.env["res.partner"]
            .with_context(active_test=False)
            .search([("id", "in", partners_to)])
            .with_env(self.env)
        ) | self.env.user.partner_id
        if len(partners) > 2:
            raise UserError(_("A chat should not be created with more than 2 persons. Create a group instead."))
        other_partner = partners - self.env.user.partner_id
        # sudo: discuss.channel - a chat of the current user is not readable while its members are gone
        channel = self.env["discuss.channel"].with_context(active_test=False).sudo().search_fetch(
            Domain("member_indices", "=", self._member_indices(partners, self.env["mail.guest"]))
            & Domain("channel_type", "=", "chat"),
        )
        # use the same "now" in the whole function to ensure unpin_dt > last_interest_dt
        now = fields.Datetime.now()
        last_interest_dt = now - timedelta(seconds=1)
        self_data = {
            "last_interest_dt": last_interest_dt,
            "partner_id": self.env.user.partner_id.id,
            "unpin_dt": False,
        }
        # unpin so the chat does not show up for the correspondent until a message has been sent
        other_data = {
            "last_interest_dt": last_interest_dt,
            "partner_id": other_partner.id,
            "unpin_dt": now,
        }
        create_members = []
        # pin the channel for the current partner, restore the members that are gone
        if channel.self_member_id:
            channel.self_member_id.write(self_data)
        else:
            create_members.append(self_data)
        if other_partner and other_partner not in channel.channel_member_ids.partner_id:
            create_members.append(other_data)
        if channel:
            if not channel.active:
                channel.action_unarchive()
            if create_members:
                channel.channel_member_ids = [Command.create(data) for data in create_members]
            channel = channel.with_env(self.env)
            channel._broadcast(self.env.user)
            return channel
        try:
            channel = self.create(
                {
                    "channel_member_ids": [Command.create(data) for data in create_members],
                    "channel_type": "chat",
                    "last_interest_dt": last_interest_dt,
                    "name": ", ".join(partners.mapped("name")),
                },
            )
        except psycopg2.errors.UniqueViolation as e:
            # the chat was created concurrently, let the request be retried to join
            # the chat instead.
            raise ConcurrencyError("chat created concurrently") from e
        channel._broadcast(partners.with_context(active_test=True).user_ids)
        return channel

    def _allow_invite_by_email(self):
        return self.channel_type in ("group", "chat") or (
            self.channel_type == "channel" and not self.group_public_id
        )

    def _types_allowing_seen_infos(self):
        """ Return the channel types which allow sending seen infos notification
        on the channel """
        return ["chat", "group"]

    def _types_notified_on_rename(self):
        """ Return the channel types that post a channel rename notification message
        when renamed """
        return ["channel", "group"]

    def _types_allowing_unfollow(self):
        """ Return the channel types which allow leaving the channel, channel will be unpinned
        otherwise """
        return ["channel", "group"]

    def _member_based_naming_channel_types(self):
        """ Return the channel types that use member-based naming,
            specifically the `channel_name_member_ids` field.
        """
        return ["group"]

    def _lazy_load_members_channel_types(self):
        """ Return the channel types that load members lazily. """
        return ["channel", "group"]

    def _role_allowed_channel_types(self):
        """ Return the channel types whose members can have a channel role. """
        return ["channel", "group"]

    def channel_rename(self, name):
        self.ensure_one()
        self.write({'name': name})

    def channel_change_description(self, description):
        self.ensure_one()
        self.write({'description': description})

    def channel_join(self):
        """Shortcut to add the current user as member of self channels.
        If the user is already a member, updates the last_interest_dt."""
        self.self_member_id.last_interest_dt = fields.Datetime.now()
        (self - self.self_member_id.channel_id)._add_members(users=self.env.user)

    def open_chat_window_action(self):
        """Return an action the web client can use to open this channel."""
        return Store().add(self, "_store_open_chat_window_fields").get_client_action()

    @api.model
    def _create_channel(self, name, group_id, is_readonly=False):
        """ Create a channel and add the current partner, broadcast it (to make the user directly
            listen to it when polling)
            :param name : the name of the channel to create
            :param group_id : the group allowed to join the channel.
            :return dict : channel header
        """
        # create the channel
        vals = {
            'channel_type': 'channel',
            'name': name,
            'is_readonly': is_readonly,
        }
        new_channel = self.create(vals)
        group = self.env['res.groups'].search([('id', '=', group_id)]) if group_id else None
        new_channel.group_public_id = group.id if group else None
        notification = Markup('<div class="o_mail_notification">%s</div>') % _("created this channel.")
        new_channel.message_post(body=notification, message_type="notification", subtype_xmlid="mail.mt_comment")
        return new_channel

    @api.model
    def _create_group(self, users_to, default_display_mode=False, name=''):
        """ Creates a group channel.

            :param users_to: res.users recordset to add to the conversation
            :param str default_display_mode: how the channel will be displayed by default
            :param str name: group name. default name is computed client side from the list of members if no name is set
            :returns: channel_info of the created channel
            :rtype: dict
        """
        partners = users_to.partner_id
        channel = self.create(
            {
                "channel_member_ids": [
                    Command.create(
                        {
                            "partner_id": partner.id,
                            "channel_role": "owner"
                            if partner == self.env.user.partner_id and not self.env.user._is_public()
                            else None,
                        }
                    )
                    for partner in partners
                ],
                "channel_type": "group",
                "default_display_mode": default_display_mode,
                "name": name,
            }
        )
        channel._broadcast(users_to)
        return channel

    def _create_sub_channel(self, from_message_id=None, name=None):
        self.ensure_one()
        message = self.env["mail.message"]
        if from_message_id:
            message = self.env["mail.message"].search([("id", "=", from_message_id)])
        if not name:
            name = self.env._("New Thread")
            if message:
                if message._filter_empty():
                    name = self.env._("This message has been removed")
                elif stripped := message.body and message.body.striptags():
                    name = stripped[:30]
        sub_channel = self.create(
            {
                "channel_type": self.channel_type,
                "from_message_id": message.id,
                "name": name,
                "parent_channel_id": self.id,
            }
        )
        sub_channel._add_members(
            users=self.env.user,
            partners=message.author_id,
            post_joined_message=False,
        )
        if message:
            Store(bus_channel=self).add(message, "_store_message_fields").add(
                message,
                lambda res: res.one(
                    "linkedSubChannel",
                    ["last_interest_dt", "name", "parent_channel_id"],
                    value=sub_channel,
                    version=sub_channel.create_date,
                ),
            )
        notification = Markup('<div class="o_mail_notification" data-oe-type="thread_creation" data-oe-id="%s"></div>') % sub_channel.id
        self.message_post(
            body=notification, message_type="notification", subtype_xmlid="mail.mt_comment"
        )
        return sub_channel

    def _get_message_domain(self):
        return Domain("model", "=", self._name) & Domain("res_id", "in", self.ids)

    def _get_correlated_message_domain(self, channel_id: SQL):
        # mail.message._search reads the plain `model` leaf to pick its access path
        return Domain("model", "=", self._name) & Domain.custom(
            to_sql=lambda table: SQL("%s = %s", table.res_id, channel_id),
        )

    def _get_message_sql(self, alias: SQL, channel_id: SQL):
        return SQL(
            "%(alias)s.model = %(model)s AND %(alias)s.res_id = %(channel_id)s",
            alias=alias,
            channel_id=channel_id,
            model=self._name,
        )

    def _attachment_to_html(self, attachment):
        if attachment.mimetype.startswith("image/"):
            return Markup(
                "<img src='%s?access_token=%s' alt='%s' style='max-width: 75%%; height: auto; padding: 5px;'>",
            ) % (
                attachment.image_src,
                attachment.generate_access_token()[0],
                attachment.name,
            )
        file_extension = get_extension(attachment.display_name or '')
        attachment_data = {
            "id": attachment.id,
            "access_token": attachment.generate_access_token()[0],
            "checksum": attachment.checksum,
            "extension": file_extension.lstrip("."),
            "mimetype": attachment.mimetype,
            "filename": attachment.display_name or _('File'),
            "url": attachment.url,
        }
        return Markup(
            "<div data-embedded='file' data-oe-protected='true' contenteditable='false' data-embedded-props='%s'/>",
        ) % json.dumps({"fileData": attachment_data})

    def _get_channel_history(self):
        return self._channel_history_to_html(self._get_channel_history_messages())

    def _get_channel_history_messages(self, min_date=None):
        """
        Return the messages making up the channel history.

        :param datetime min_date: if set, only messages posted from that date are included
        """
        self.ensure_one()
        message_domain = (
            Domain("model", "=", "discuss.channel")
            & Domain("res_id", "=", self.id)
            & self._get_channel_history_message_domain()
        )
        if min_date:
            message_domain &= Domain("date", ">=", min_date)
        # sudo - mail.message: users with access to the chat can read its history.
        messages = self.env["mail.message"].sudo().search(message_domain, order="id")
        return messages - messages._filter_empty()

    def _channel_history_to_html(self, messages):
        """ Converting message body back to plaintext for correct data formatting in HTML field. """
        self.ensure_one()
        previous_message_author = None
        parts = []
        for message in messages:
            # sudo - res.partner: reading the author's name to build the channel history is allowed.
            message_author = message.author_id.sudo() or message.author_guest_id
            if previous_message_author != message_author and parts:
                parts.append(Markup(""))

            parts.extend(self._get_channel_history_format_message(message, message.body, message_author, previous_message_author))
            if not tools.is_html_empty(message.body) or message.attachment_ids:
                previous_message_author = message_author

        return Markup("<br/>").join(parts)

    def _get_channel_history_message_domain(self):
        return Domain("message_type", "not in", ["notification", "user_notification"])

    def _get_channel_history_format_message(self, message, message_body, message_author, previous_message_author):
        parts = []
        if previous_message_author != message_author:
            parts.append(
                Markup("<strong>%s:</strong>")
                % self._get_channel_history_format_author(message_author),
            )
        if not tools.is_html_empty(message_body):
            parts.append(html2plaintext(message_body))

        for attachment in message.attachment_ids:
            # sudo - ir.attachment: public user can read attachment metadata
            parts.append(self._attachment_to_html(attachment.sudo()))
        return parts

    def _get_channel_history_format_author(self, message_author):
        return message_author.name

    def _get_last_messages(self):
        """ Return the last message for each of the given channels."""
        # sudo: mail.message - public has no access, restrict to shared messages
        Message = self.env["mail.message"].sudo() if self.env.user._is_public() else self.env["mail.message"]
        if not self.ids:
            return Message
        # Build the subquery, we know the model and must inject the same
        # security rules as in the `_search` method. The search is optimized to
        # return a query without executing anything if the model is fixed.
        # ``res_id in`` is copied into the message access rule subquery, which
        # would otherwise list every readable channel.
        domain = Domain("res_id", "in", self.ids) & self._get_correlated_message_domain(
            SQL("discuss_channel.id")
        )
        if not self.env.user._is_internal():
            # share users see only shared messages, even when sudo-ed (sudo means channels access is
            # checked, not messages access); private notifications are visible to their recipients
            # only, which cannot be checked in sudo
            domain &= Message._get_search_domain_share() & Domain("message_type", "!=", "user_notification")
        messages_query = Message._search(domain, order="id desc", limit=1)
        sql = SQL(
            """
                   SELECT last_message_id
                     FROM discuss_channel
        LEFT JOIN LATERAL %s AS t(last_message_id) ON TRUE
                    WHERE discuss_channel.id IN %s
                 GROUP BY discuss_channel.id, t.last_message_id
                 ORDER BY discuss_channel.id
            """,
            messages_query.subselect(),
            tuple(self.ids),
        )
        return Message.browse(mid for mid, in self.env.execute_query(sql) if mid)

    def _get_last_needaction_messages(self):
        """Return the last needaction message for each of the given channels."""
        messages = self.env["mail.message"]
        if not self.ids:
            return messages
        domain = (
            Domain("res_id", "in", self.ids)
            & self._get_correlated_message_domain(SQL("discuss_channel.id"))
            & Domain("needaction", "=", True)
        )
        messages_query = messages._search(domain, order="id desc", limit=1)
        sql = SQL(
            """
                   SELECT last_needaction_message_id
                     FROM discuss_channel
        LEFT JOIN LATERAL %s AS t(last_needaction_message_id) ON TRUE
                    WHERE discuss_channel.id IN %s
                 GROUP BY discuss_channel.id, t.last_needaction_message_id
                 ORDER BY discuss_channel.id
            """,
            messages_query.subselect(),
            tuple(self.ids),
        )
        return messages.browse(mid for mid, in self.env.execute_query(sql) if mid)

    def _clean_empty_message(self, message):
        MailThread._clean_empty_message(self, message)
        message.parent_id = False

    def _store_message_update_extra_fields(self, res: Store.FieldList):
        res.one("parent_id", "_store_message_fields")

    def _store_open_chat_window_fields(self, res: Store.FieldList):
        self._store_channel_fields(res)
        res.attr("open_chat_window", True, version=False)

    # ------------------------------------------------------------
    # COMMANDS
    # ------------------------------------------------------------

    def execute_command_help(self, **kwargs):
        self.ensure_one()
        if self.channel_type == 'channel':
            msg = _(
                "You are in %(bold_start)s#%(channel_name)s%(bold_end)s.",
                bold_start=Markup("<b>"),
                bold_end=Markup("</b>"),
                channel_name=self.name,
            )
        else:
            if members := self.channel_member_ids - self.self_member_id:
                member_names = html_escape(format_list(self.env, [f"%(member_{member.id})s" for member in members])) % {
                    f"member_{member.id}": member._get_member_html_link()
                    for member in members
                }
                msg = _(
                    "You are in a private conversation with %(member_names)s.",
                    member_names=member_names,
                )
            else:
                msg = _("You are alone in a private conversation.")
        msg += self._execute_command_help_message_extra()
        self.env.user._bus_send_transient_message(self, msg)

    def _execute_command_help_message_extra(self):
        msg = _(
            "%(new_line)s"
            "%(new_line)s%(bold_start)s@username%(bold_end)s to mention someone"
            "%(new_line)s%(bold_start)s@role%(bold_end)s to notify multiple people"
            "%(new_line)s%(bold_start)s/command%(bold_end)s to run a command"
            "%(new_line)s%(bold_start)s::shortcut%(bold_end)s to insert a canned response"
            "%(new_line)s%(bold_start)s:emoji:%(bold_end)s to insert an emoji",
            bold_start=Markup("<b>"),
            bold_end=Markup("</b>"),
            new_line=Markup("<br>"),
        )
        return msg

    def execute_command_who(self, **kwargs):
        if all_other_members := self.channel_member_ids - self.self_member_id:
            members = all_other_members[:30]
            list_params = [f"%(member_{member.id})s" for member in members]
            if len(all_other_members) != len(members):
                list_params.append(_("more"))
            else:
                list_params.append(_("you"))
            member_names = html_escape(format_list(self.env, list_params)) % {
                f"member_{member.id}": member._get_member_html_link()
                for member in members
            }
            msg = _(
                "Members of this conversation: %(members)s.",
                members=member_names,
            )
        else:
            msg = _("You are alone in this channel.")
        self.env.user._bus_send_transient_message(self, msg)

    @api.model
    def web_read_group(
        self,
        domain,
        groupby,
        aggregates=(),
        limit=None,
        offset=0,
        order=None,
        *,
        auto_unfold=False,
        opening_info=None,
        unfold_read_specification=None,
        unfold_read_default_limit=80,
        groupby_read_specification=None,
    ):
        if opening_info is None and groupby and groupby[0] == "discuss_category_id":
            # Open the "None" group initially, most of the channels aren't linked to any category.
            opening_info = [
                {
                    "value": False,
                    "folded": False,
                    "offset": 0,
                    "limit": unfold_read_default_limit,
                },
            ]
        return super().web_read_group(
            domain,
            groupby,
            aggregates,
            limit,
            offset,
            order,
            auto_unfold=auto_unfold,
            opening_info=opening_info,
            unfold_read_specification=unfold_read_specification,
            unfold_read_default_limit=unfold_read_default_limit,
            groupby_read_specification=groupby_read_specification,
        )
