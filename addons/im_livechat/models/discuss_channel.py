# Part of Odoo. See LICENSE file for full copyright and licensing details.

import ast
import json
from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from markupsafe import Markup

from odoo import _, api, fields, models, tools
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.models import TableSQL
from odoo.tools import email_split, format_list, get_lang, html2plaintext, is_html_empty
from odoo.tools.image import hex_to_rgb
from odoo.tools.mimetypes import get_extension
from odoo.tools.sql import SQL
from odoo.tools.translate import LazyTranslate

from odoo.addons.base.models.ir_qweb_fields import nl2br
from odoo.addons.mail.tools.discuss import Store

_lt = LazyTranslate(__name__)


def is_livechat_channel(channel):
    """Predicate to filter channels for which the channel type is 'livechat'.

    :returns: Whether the channel is a live chat channel.
    :rtype: bool
    """
    return channel.channel_type == "livechat"


def _contrast_with_white(color):
    """WCAG contrast ratio of a "#rrggbb" color with white.

    See https://www.w3.org/TR/WCAG22/#dfn-relative-luminance
    and https://www.w3.org/TR/WCAG22/#dfn-contrast-ratio.
    """
    channels = (c / 255 for c in hex_to_rgb(color))
    red, green, blue = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    white_luminance = 1
    return (white_luminance + 0.05) / (luminance + 0.05)


class DiscussChannel(models.Model):
    """ Chat Session
        Reprensenting a conversation between users.
        It extends the base method for anonymous usage.
    """

    _name = 'discuss.channel'
    _inherit = ['discuss.channel']

    channel_type = fields.Selection(selection_add=[("livechat", "Live Chat")], ondelete={"livechat": "cascade"})
    duration = fields.Float(
        "Duration",
        aggregator="avg",
        compute="_compute_duration",
        compute_sql="_compute_sql_duration",
        compute_sudo=True,
        help="Duration of the session in hours",
    )
    livechat_lang_id = fields.Many2one("res.lang", string="Language", help="Lang of the visitor of the channel.")
    livechat_end_dt = fields.Datetime(
        "Session end date",
        help="Session is closed when either the visitor or the last agent leaves the conversation.",
    )
    livechat_channel_id = fields.Many2one('im_livechat.channel', 'Channel', index='btree_not_null')
    livechat_channel_member_history_ids = fields.One2many("im_livechat.channel.member.history", "channel_id")
    livechat_expertise_ids = fields.Many2many(
        "im_livechat.expertise",
        "discuss_channel_im_livechat_expertise_rel",
        "discuss_channel_id",
        "im_livechat_expertise_id",
        store=True,
    )
    livechat_agent_history_ids = fields.One2many(
        "im_livechat.channel.member.history",
        string="Agents (History)",
        compute="_compute_livechat_agent_history_ids",
        search="_search_livechat_agent_history_ids",
    )
    livechat_bot_history_ids = fields.One2many(
        "im_livechat.channel.member.history",
        string="Bots (History)",
        compute="_compute_livechat_bot_history_ids",
        search="_search_livechat_bot_history_ids",
    )
    livechat_customer_history_ids = fields.One2many(
        "im_livechat.channel.member.history",
        string="Customers (History)",
        compute="_compute_livechat_customer_history_ids",
        search="_search_livechat_customer_history_ids",
    )
    livechat_agent_partner_ids = fields.Many2many(
        "res.partner",
        "im_livechat_channel_member_history_discuss_channel_agent_rel",
        string="Agents",
        compute="_compute_livechat_agent_partner_ids",
        store=True,
    )
    livechat_bot_partner_ids = fields.Many2many(
        "res.partner",
        "im_livechat_channel_member_history_discuss_channel_bot_rel",
        string="Bots",
        compute="_compute_livechat_bot_partner_ids",
        context={"active_test": False},
        store=True,
    )
    livechat_customer_partner_ids = fields.Many2many(
        "res.partner",
        "im_livechat_channel_member_history_discuss_channel_customer_rel",
        string="Customers (Partners)",
        compute="_compute_livechat_customer_partner_ids",
        store=True,
    )
    livechat_customer_guest_ids = fields.Many2many(
        "mail.guest",
        string="Customers (Guests)",
        compute="_compute_livechat_customer_guest_ids",
    )
    livechat_agent_requesting_help_history = fields.Many2one(
        "im_livechat.channel.member.history",
        string="Help Requested (Agent)",
        compute="_compute_livechat_agent_requesting_help_history",
        store=True,
    )
    livechat_agent_providing_help_history = fields.Many2one(
        "im_livechat.channel.member.history",
        string="Help Provided (Agent)",
        compute="_compute_livechat_agent_providing_help_history",
        store=True,
    )
    livechat_note = fields.Html(
        "Live Chat Note",
        sanitize_style=True,
        groups="base.group_user",
        help="Note about the session, visible to all internal users having access to the session.",
    )
    livechat_status = fields.Selection(
        selection=[
            ("in_progress", "In progress"),
            ("need_help", "Looking for help"),
        ],
        compute="_compute_livechat_status",
        groups="base.group_user",
        readonly=False,
        store=True,
    )
    livechat_looking_for_help_since_dt = fields.Datetime(
        compute="_compute_livechat_looking_for_help_since_dt",
        help="Datetime when the chat entered the 'Looking for help' status.",
        string="Requested At",
        store=True,
    )
    livechat_outcome = fields.Selection(
        [
            ("no_answer", "Never Answered"),
            ("no_agent", "No one Available"),
            ("no_failure", "Success"),
            ("escalated", "Escalated"),
        ],
        compute="_compute_livechat_outcome",
        store=True,
    )
    livechat_start_hour = fields.Float(
        "Session Start Hour",
        compute="_compute_livechat_start",
        compute_sql="_compute_sql_livechat_start_hour",
        compute_sudo=True,
    )
    livechat_week_day = fields.Selection(
        [
            ("0", "Monday"),
            ("1", "Tuesday"),
            ("2", "Wednesday"),
            ("3", "Thursday"),
            ("4", "Friday"),
            ("5", "Saturday"),
            ("6", "Sunday"),
        ],
        string="Day of the Week",
        compute="_compute_livechat_start",
        compute_sql="_compute_sql_livechat_week_day",
        compute_sudo=True,
    )
    livechat_matches_self_lang = fields.Boolean(
        compute="_compute_livechat_matches_self_lang",
        search="_search_livechat_matches_self_lang",
    )
    livechat_matches_self_expertise = fields.Boolean(
        compute="_compute_livechat_matches_self_expertise",
        search="_search_livechat_matches_self_expertise",
    )
    chatbot_current_step_id = fields.Many2one('chatbot.script.step', string='Chatbot Current Step')
    chatbot_message_ids = fields.One2many('chatbot.message', 'discuss_channel_id', string='Chatbot Messages', groups='im_livechat.im_livechat_group_manager')
    country_id = fields.Many2one('res.country', string="Country", help="Country of the visitor of the channel")
    livechat_failure = fields.Selection(
        selection=[
            ("no_answer", "Never Answered"),
            ("no_agent", "No one Available"),
            ("no_failure", "No Failure"),
        ],
        string="Live Chat Session Failure",
    )
    livechat_is_escalated = fields.Boolean("Is session escalated", compute="_compute_livechat_is_escalated", store=True)
    livechat_rating = fields.Selection(
        selection=[
            ("1", "Unhappy"),
            ("3", "Neutral"),
            ("5", "Happy"),
        ],
        string="Livechat Rating Text",
        falsy_value_label="Not Rated Yet",
    )
    livechat_rating_percentage = fields.Float(
        string="Rating (%)",
        aggregator="avg",
        compute="_compute_livechat_rating_percentage",
        compute_sql="_compute_sql_livechat_rating_percentage",
        compute_sudo=True,
    )

    livechat_call_count = fields.Float(
        "# of Sessions with calls", related="livechat_has_call", aggregator="sum"
    )
    livechat_call_duration_hour = fields.Float(
        "Call Duration",
        aggregator="avg",
        compute="_compute_livechat_call_duration_hour",
        compute_sql="_compute_sql_livechat_call_duration_hour",
        compute_sudo=True,
    )
    livechat_call_percentage = fields.Float(
        "Session with Calls (%)", related="livechat_has_call", aggregator="avg"
    )
    livechat_chatbot_answers_path = fields.Char(
        "Chatbot Answers",
        compute="_compute_livechat_chatbot_answers_path",
        compute_sql="_compute_sql_livechat_chatbot_answers_path",
        compute_sudo=True,
        groups="im_livechat.im_livechat_group_manager",
    )
    livechat_chatbot_answers_path_str = fields.Char(
        "Chatbot Answers (String)",
        compute="_compute_livechat_chatbot_answers_path",
        compute_sql="_compute_sql_livechat_chatbot_answers_path_str",
        compute_sudo=True,
        groups="im_livechat.im_livechat_group_manager",
    )
    livechat_chatbot_script_id = fields.Many2one(
        "chatbot.script",
        string="Chatbot",
        compute="_compute_livechat_handler",
        compute_sql="_compute_sql_livechat_chatbot_script_id",
        compute_sudo=True,
    )
    livechat_handled_by_agent = fields.Integer(
        "Handled by Agent",
        aggregator="sum",
        compute="_compute_livechat_handler",
        compute_sql="_compute_sql_livechat_handled_by_agent",
        compute_sudo=True,
    )
    livechat_handled_by_bot = fields.Integer(
        "Handled by Bot",
        aggregator="sum",
        compute="_compute_livechat_handler",
        compute_sql="_compute_sql_livechat_handled_by_bot",
        compute_sudo=True,
    )
    livechat_handler_partner_id = fields.Many2one(
        "res.partner",
        string="Agent",
        compute="_compute_livechat_handler",
        compute_sql="_compute_sql_livechat_handler_partner_id",
        compute_sudo=True,
    )
    livechat_has_call = fields.Float(
        "Whether the session had a call",
        compute="_compute_livechat_call_duration_hour",
        compute_sql="_compute_sql_livechat_has_call",
        compute_sudo=True,
    )
    livechat_message_count = fields.Integer(
        "Messages per Session",
        aggregator="avg",
        compute="_compute_livechat_message_count",
        compute_sql="_compute_sql_livechat_message_count",
        compute_sudo=True,
        help="Number of messages in the conversation",
    )
    livechat_response_time_hour = fields.Float(
        "Response Time",
        aggregator="avg",
        compute="_compute_livechat_response_time_hour",
        compute_sql="_compute_sql_livechat_response_time_hour",
        compute_sudo=True,
        help="Time in hours to give the first answer to the visitor",
    )
    livechat_start_date_minutes = fields.Char(
        "Start Date of session, truncated to minutes",
        compute="_compute_livechat_start",
        compute_sql="_compute_sql_livechat_start_date_minutes",
        compute_sudo=True,
    )
    livechat_visitor_partner_id = fields.Many2one(
        "res.partner",
        string="Customer",
        compute="_compute_livechat_visitor_partner_id",
        compute_sql="_compute_sql_livechat_visitor_partner_id",
        compute_sudo=True,
    )

    _livechat_end_dt_status_constraint = models.Constraint(
        "CHECK(livechat_end_dt IS NULL or livechat_status IS NULL)",
        "Closed Live Chat session should not have a status.",
    )
    _livechat_looking_for_help_since_dt_constraint = models.Constraint(
        """
        CHECK (
            CASE
                WHEN livechat_status = 'need_help' THEN livechat_looking_for_help_since_dt IS NOT NULL
                ELSE livechat_looking_for_help_since_dt IS NULL
            END
        )
        """,
        "Looking for help date should only be set if the channel is looking for help and must be empty otherwise.",
    )
    _livechat_rating_constraint = models.Constraint(
        """
        CHECK (
            livechat_rating IS NULL
            OR (channel_type = 'livechat' AND livechat_rating IN ('1', '3', '5'))
        )
        """,
        """
        Live chat rating should be either 1 (Unhappy), 3 (Neutral), 5 (Happy)
        or empty and can only be set on live chat channels.
        """,
    )
    _livechat_end_dt_idx = models.Index("(livechat_end_dt) WHERE livechat_end_dt IS NULL")
    _livechat_failure_idx = models.Index(
        "(livechat_failure) WHERE livechat_failure IN ('no_answer', 'no_agent')",
    )
    _livechat_status_need_help_idx = models.Index(
        "(livechat_status) WHERE livechat_status = 'need_help'",
    )
    _livechat_is_escalated_idx = models.Index(
        "(livechat_is_escalated) WHERE livechat_is_escalated IS TRUE",
    )
    _livechat_channel_type_create_date_idx = models.Index(
        "(channel_type, create_date) WHERE channel_type = 'livechat'",
    )

    def write(self, vals):
        if (
            self.filtered(
                lambda c: (
                    "livechat_rating" in vals
                    and c.livechat_rating != vals["livechat_rating"]
                    and c.self_member_id.livechat_member_type != "visitor"
                ),
            )
        ) and not self.env.user.has_group("base.group_system"):
            raise UserError(self.env._("Only customers can rate a live chat conversation."))
        if "livechat_status" not in vals and "livechat_expertise_ids" not in vals:
            return super().write(vals)
        need_help_before = self.filtered(lambda c: c.livechat_status == "need_help")
        result = super().write(vals)
        need_help_after = self.filtered(lambda c: c.livechat_status == "need_help")
        group_livechat_user = self.env.ref("im_livechat.im_livechat_group_user")
        store = Store(bus_channel=group_livechat_user, bus_subchannel="LOOKING_FOR_HELP")
        new_need_help = need_help_after - need_help_before
        store.add(new_need_help, "_store_channel_fields")
        # the last message gives the chat its time and preview in the messaging menu
        store.add(new_need_help._get_last_messages(), "_store_message_fields")
        store.add(new_need_help, lambda res: res.attr("last_message_fetched", True, version=False))
        store.add(need_help_before - need_help_after, ["livechat_status"])
        if "livechat_expertise_ids" in vals:
            store.add(need_help_after, lambda res: res.many("livechat_expertise_ids", ["name", "color"]))
        return result

    def channel_change_description(self, description):
        self.ensure_one()
        if self.channel_type == "livechat" and self.env.user.has_access_livechat:
            # sudo: discuss.channel - live chat users can update description of accessible live chat channels.
            return super(DiscussChannel, self.sudo()).channel_change_description(description)
        return super().channel_change_description(description)

    @api.depends("livechat_end_dt")
    def _compute_duration(self):
        for record in self:
            end = record.livechat_end_dt or fields.Datetime.now()
            start = record.create_date or fields.Datetime.now()
            record.duration = (end - start).total_seconds() / 3600

    def _compute_sql_duration(self, table: TableSQL) -> SQL:
        return SQL(
            "EXTRACT(EPOCH FROM COALESCE(%s, NOW() AT TIME ZONE 'utc') - %s) / 3600",
            table.livechat_end_dt,
            table.create_date,
        )

    @api.depends("livechat_end_dt")
    def _compute_livechat_status(self):
        for channel in self.filtered(lambda c: c.livechat_end_dt):
            channel.livechat_status = False

    @api.depends("livechat_agent_history_ids")
    def _compute_livechat_is_escalated(self):
        for channel in self:
            channel.livechat_is_escalated = len(channel.livechat_agent_history_ids) > 1

    @api.model
    def _rating_selection_to_percentage(self, rating):
        if not rating:
            return False
        return (float(rating) - 1.0) * 100.0 / 4.0

    @api.model
    def _rating_selection_to_percentage_sql(self, rating_field):
        return SQL(
            "((%(rating_field)s::double precision) - 1.0) * 100.0 / 4.0",
            rating_field=rating_field,
        )

    @api.depends("livechat_rating")
    def _compute_livechat_rating_percentage(self):
        for channel in self:
            channel.livechat_rating_percentage = self._rating_selection_to_percentage(
                channel.livechat_rating,
            )

    def _compute_sql_livechat_rating_percentage(self, table):
        # This method allows to filter out non-rated sessions of the aggregation
        return self._rating_selection_to_percentage_sql(
            SQL.identifier(table._alias, "livechat_rating"),
        )

    @api.depends("livechat_channel_member_history_ids.livechat_member_type")
    def _compute_livechat_agent_history_ids(self):
        for channel in self:
            channel.livechat_agent_history_ids = (
                channel.livechat_channel_member_history_ids.filtered(
                    lambda h: h.livechat_member_type == "agent",
                )
            )

    @api.depends("livechat_channel_member_history_ids.livechat_member_type")
    def _compute_livechat_bot_history_ids(self):
        for channel in self:
            channel.livechat_bot_history_ids = channel.livechat_channel_member_history_ids.filtered(
                lambda h: h.livechat_member_type == "bot",
            )

    def _search_livechat_bot_history_ids(self, operator, value):
        if operator != "in":
            return NotImplemented
        bot_history_query = self.env["im_livechat.channel.member.history"]._search(
            [
                ("livechat_member_type", "=", "bot"),
                ("id", "in", value),
            ],
        )
        return [("id", "in", bot_history_query.subselect(bot_history_query.table.channel_id))]

    @api.depends("livechat_channel_member_history_ids.livechat_member_type")
    def _compute_livechat_customer_history_ids(self):
        for channel in self:
            channel.livechat_customer_history_ids = (
                channel.livechat_channel_member_history_ids.filtered(
                    lambda h: h.livechat_member_type == "visitor",
                )
            )

    def _search_livechat_customer_history_ids(self, operator, value):
        if operator != "in":
            return NotImplemented
        customer_history_query = self.env["im_livechat.channel.member.history"]._search(
            [
                ("livechat_member_type", "=", "visitor"),
                ("id", "in", value),
            ],
        )
        return [("id", "in", customer_history_query.subselect(customer_history_query.table.channel_id))]

    @api.depends("livechat_agent_history_ids.partner_id")
    def _compute_livechat_agent_partner_ids(self):
        for channel in self:
            channel.livechat_agent_partner_ids = (
                channel.livechat_agent_history_ids.partner_id
            )

    def _search_livechat_agent_history_ids(self, operator, value):
        if operator not in ("any", "in"):
            return NotImplemented
        if operator == "in" and len(value) == 1 and not next(iter(value)):
            return [
                (
                    "id",
                    "not in",
                    self.env["im_livechat.channel.member.history"]
                    ._search([("livechat_member_type", "=", "agent")])
                    .subselect(SQL("channel_id")),
                ),
            ]
        query = (
            self.env["im_livechat.channel.member.history"]._search(value)
            if isinstance(value, fields.Domain)
            else value
        )
        agent_history_query = self.env["im_livechat.channel.member.history"]._search(
            [
                ("livechat_member_type", "=", "agent"),
                ("id", "in", query),
            ],
        )
        return [("id", "in", agent_history_query.subselect(agent_history_query.table.channel_id))]

    @api.depends("livechat_bot_history_ids.partner_id")
    def _compute_livechat_bot_partner_ids(self):
        for channel in self:
            channel.livechat_bot_partner_ids = (
                channel.livechat_bot_history_ids.partner_id
            )

    @api.depends("livechat_customer_history_ids.partner_id")
    def _compute_livechat_customer_partner_ids(self):
        for channel in self:
            channel.livechat_customer_partner_ids = (
                channel.livechat_customer_history_ids.partner_id
            )

    # @api.depends("livechat_customer_history_ids.guest_id")
    def _compute_livechat_customer_guest_ids(self):
        for channel in self:
            channel.livechat_customer_guest_ids = (
                channel.livechat_customer_history_ids.guest_id
            )

    @api.depends("livechat_agent_history_ids")
    def _compute_livechat_agent_requesting_help_history(self):
        for channel in self:
            channel.livechat_agent_requesting_help_history = (
                channel.livechat_agent_history_ids.sorted(lambda h: (h.create_date, h.id))[0]
                if channel.livechat_is_escalated
                else None
            )

    @api.depends("livechat_agent_history_ids")
    def _compute_livechat_agent_providing_help_history(self):
        for channel in self:
            channel.livechat_agent_providing_help_history = (
                channel.livechat_agent_history_ids.sorted(
                    lambda h: (h.create_date, h.id),
                    reverse=True,
                )[0]
                if channel.livechat_is_escalated
                else None
            )

    @api.depends("livechat_is_escalated", "livechat_failure")
    def _compute_livechat_outcome(self):
        for channel in self:
            channel.livechat_outcome = (
                "escalated" if channel.livechat_is_escalated else channel.livechat_failure
            )

    @api.depends_context("user")
    def _compute_livechat_matches_self_lang(self):
        for channel in self:
            channel.livechat_matches_self_lang = (
                channel.livechat_lang_id in self.env.user.livechat_lang_ids
                or channel.livechat_lang_id.code == self.env.user.lang
            )

    def _search_livechat_matches_self_lang(self, operator, value):
        if operator != "in" or value not in ({True}, {False}):
            return NotImplemented
        operator = "in" if value == {True} else "not in"
        lang_codes = self.env.user.livechat_lang_ids.mapped("code")
        lang_codes.append(self.env.user.lang)
        return [("livechat_lang_id.code", operator, lang_codes)]

    @api.depends_context("user")
    def _compute_livechat_matches_self_expertise(self):
        for channel in self:
            channel.livechat_matches_self_expertise = bool(
                channel.livechat_expertise_ids & self.env.user.livechat_expertise_ids,
            )

    def _search_livechat_matches_self_expertise(self, operator, value):
        if operator != "in" or value not in ({True}, {False}):
            return NotImplemented
        operator = "in" if value == {True} else "not in"
        return [("livechat_expertise_ids", operator, self.env.user.livechat_expertise_ids.ids)]

    @api.depends("create_date")
    @api.depends_context("tz", "uid")
    def _compute_livechat_start(self):
        self.livechat_start_date_minutes = False
        self.livechat_start_hour = False
        self.livechat_week_day = False
        for channel in self.filtered("create_date"):
            start_date = fields.Datetime.context_timestamp(channel, channel.create_date)
            channel.livechat_start_date_minutes = start_date.strftime("%Y-%m-%d %H:%M:00")
            channel.livechat_start_hour = start_date.hour
            channel.livechat_week_day = str(start_date.weekday())

    def _livechat_start_to_sql(self, table: TableSQL) -> SQL:
        return SQL("timezone(%s, timezone('UTC', %s))", str(self.env.tz), table.create_date)

    def _compute_sql_livechat_start_date_minutes(self, table: TableSQL) -> SQL:
        return SQL(
            "to_char(date_trunc('minute', %s), 'YYYY-MM-DD HH24:MI:SS')",
            self._livechat_start_to_sql(table),
        )

    def _compute_sql_livechat_start_hour(self, table: TableSQL) -> SQL:
        return SQL("date_part('hour', %s)", self._livechat_start_to_sql(table))

    def _compute_sql_livechat_week_day(self, table: TableSQL) -> SQL:
        return SQL("(date_part('isodow', %s)::int - 1)::text", self._livechat_start_to_sql(table))

    @api.depends("livechat_status")
    def _compute_livechat_looking_for_help_since_dt(self):
        for channel in self:
            channel.livechat_looking_for_help_since_dt = (
                fields.Datetime.now() if channel.livechat_status == "need_help" else None
            )

    # ===================================================================
    # REPORTING
    # ===================================================================

    @property
    def _unknown_chatbot_answer_name(self):
        return self.env._("Unknown")

    def _livechat_first_history(self, member_type):
        """Return the member that joined the session first among the given type.

        :param str member_type: One of the ``livechat_member_type`` values.
        """
        self.ensure_one()
        return self.livechat_channel_member_history_ids.filtered(
            lambda h: h.livechat_member_type == member_type,
        ).sorted(lambda h: (h.create_date, h.id))[:1]

    def _livechat_first_history_sql(self, table: TableSQL, member_type: str, column: str) -> SQL:
        """Return the SQL of a column of the member that joined the session first.

        :param str member_type: One of the ``livechat_member_type`` values.
        :param str column: Column of ``im_livechat_channel_member_history`` to read.
        """
        return SQL(
            """(
                SELECT H.%(column)s
                  FROM im_livechat_channel_member_history H
                 WHERE H.channel_id = %(channel_id)s
                   AND H.livechat_member_type = %(member_type)s
              ORDER BY H.create_date, H.id
                 LIMIT 1
            )""",
            channel_id=table.id,
            column=SQL.identifier(column),
            member_type=member_type,
        )

    @api.depends("call_history_ids.end_dt", "call_history_ids.start_dt")
    def _compute_livechat_call_duration_hour(self):
        for channel in self:
            durations = [
                (history.end_dt - history.start_dt).total_seconds() / 3600
                for history in channel.call_history_ids
                if history.end_dt
            ]
            channel.livechat_call_duration_hour = sum(durations)
            channel.livechat_has_call = 1 if durations else 0

    def _compute_sql_livechat_call_duration_hour(self, table: TableSQL) -> SQL:
        return SQL(
            """(
                SELECT SUM(
                           CASE
                               WHEN discuss_call_history.end_dt IS NOT NULL
                               THEN EXTRACT(EPOCH FROM discuss_call_history.end_dt - discuss_call_history.start_dt) / 3600
                           END
                       )
                  FROM discuss_call_history
                 WHERE discuss_call_history.channel_id = %s
            )""",
            table.id,
        )

    def _compute_sql_livechat_has_call(self, table: TableSQL) -> SQL:
        return SQL(
            "CASE WHEN %s IS NOT NULL THEN 1 ELSE 0 END",
            self._compute_sql_livechat_call_duration_hour(table),
        )

    @api.depends("chatbot_message_ids.user_raw_script_answer_id")
    def _compute_livechat_chatbot_answers_path(self):
        answers = self.env["chatbot.script.answer"].browse(
            {
                message.user_raw_script_answer_id
                for message in self.chatbot_message_ids
                if message.user_raw_script_answer_id
            },
        ).exists()
        name_by_answer_id = {answer.id: answer.name for answer in answers}
        for channel in self:
            answer_ids = [
                message.user_raw_script_answer_id
                for message in channel.chatbot_message_ids.sorted("id")
                if message.user_raw_script_answer_id
            ]
            channel.livechat_chatbot_answers_path = (
                " - ".join(str(answer_id) for answer_id in answer_ids) or False
            )
            channel.livechat_chatbot_answers_path_str = (
                " - ".join(
                    name_by_answer_id.get(answer_id) or self._unknown_chatbot_answer_name
                    for answer_id in answer_ids
                )
                or False
            )

    def _compute_sql_livechat_chatbot_answers_path(self, table: TableSQL) -> SQL:
        return SQL(
            """(
                SELECT STRING_AGG(chatbot_message.user_raw_script_answer_id::TEXT, ' - ' ORDER BY chatbot_message.id)
                  FROM chatbot_message
                 WHERE chatbot_message.user_raw_script_answer_id IS NOT NULL
                   AND chatbot_message.discuss_channel_id = %s
            )""",
            table.id,
        )

    def _compute_sql_livechat_chatbot_answers_path_str(self, table: TableSQL) -> SQL:
        return SQL(
            """(
                SELECT STRING_AGG(
                           COALESCE(
                               chatbot_script_answer.name->>%(lang)s,
                               chatbot_script_answer.name->>'en_US',
                               fallback.value,
                               %(unknown)s
                           ),
                           ' - ' ORDER BY chatbot_message.id
                       )
                  FROM chatbot_message
             LEFT JOIN chatbot_script_answer
                    ON chatbot_message.user_raw_script_answer_id = chatbot_script_answer.id
             LEFT JOIN LATERAL
                  (
                      SELECT value
                        FROM jsonb_each_text(chatbot_script_answer.name)
                       LIMIT 1
                  ) AS fallback ON TRUE
                 WHERE chatbot_message.user_raw_script_answer_id IS NOT NULL
                   AND chatbot_message.discuss_channel_id = %(channel_id)s
            )""",
            channel_id=table.id,
            lang=self.env.lang,
            unknown=self._unknown_chatbot_answer_name,
        )

    @api.depends(
        "livechat_channel_member_history_ids.chatbot_script_id",
        "livechat_channel_member_history_ids.livechat_member_type",
        "livechat_channel_member_history_ids.partner_id",
    )
    def _compute_livechat_handler(self):
        for channel in self:
            agent_partner = channel._livechat_first_history("agent").partner_id
            bot_history = channel._livechat_first_history("bot")
            channel.livechat_chatbot_script_id = (
                False if agent_partner else bot_history.chatbot_script_id
            )
            channel.livechat_handled_by_agent = 1 if agent_partner else 0
            channel.livechat_handled_by_bot = (
                1 if bot_history.partner_id and not agent_partner else 0
            )
            channel.livechat_handler_partner_id = agent_partner or bot_history.partner_id

    def _compute_sql_livechat_chatbot_script_id(self, table: TableSQL) -> SQL:
        return SQL(
            "CASE WHEN %(script_id)s IS NOT NULL AND %(agent_partner_id)s IS NULL THEN %(script_id)s END",
            agent_partner_id=self._livechat_first_history_sql(table, "agent", "partner_id"),
            script_id=self._livechat_first_history_sql(table, "bot", "chatbot_script_id"),
        )

    def _compute_sql_livechat_handled_by_agent(self, table: TableSQL) -> SQL:
        return SQL(
            "CASE WHEN %s IS NOT NULL THEN 1 ELSE 0 END",
            self._livechat_first_history_sql(table, "agent", "partner_id"),
        )

    def _compute_sql_livechat_handled_by_bot(self, table: TableSQL) -> SQL:
        return SQL(
            "CASE WHEN %s IS NOT NULL AND %s IS NULL THEN 1 ELSE 0 END",
            self._livechat_first_history_sql(table, "bot", "partner_id"),
            self._livechat_first_history_sql(table, "agent", "partner_id"),
        )

    def _compute_sql_livechat_handler_partner_id(self, table: TableSQL) -> SQL:
        return SQL(
            "COALESCE(%s, %s)",
            self._livechat_first_history_sql(table, "agent", "partner_id"),
            self._livechat_first_history_sql(table, "bot", "partner_id"),
        )

    @api.depends("message_ids")
    def _compute_livechat_message_count(self):
        count_by_channel_id = dict(
            self.env["mail.message"]._read_group(
                [("model", "=", self._name), ("res_id", "in", self.ids)],
                ["res_id"],
                ["__count"],
            ),
        )
        for channel in self:
            channel.livechat_message_count = count_by_channel_id.get(channel.id, 0)

    def _compute_sql_livechat_message_count(self, table: TableSQL) -> SQL:
        return SQL(
            "(SELECT COUNT(*) FROM mail_message M WHERE %s)",
            self._get_message_sql(SQL("M"), table.id),
        )

    @api.depends(
        "create_date",
        "livechat_channel_member_history_ids.guest_id",
        "livechat_channel_member_history_ids.livechat_member_type",
        "livechat_channel_member_history_ids.partner_id",
        "livechat_end_dt",
        "message_ids",
    )
    def _compute_livechat_response_time_hour(self):
        message_dates_by_channel_id = defaultdict(list)
        for channel_id, partner, guest, first_dt, last_dt in self.env["mail.message"]._read_group(
            [("model", "=", self._name), ("res_id", "in", self.ids)],
            ["res_id", "author_id", "author_guest_id"],
            ["create_date:min", "create_date:max"],
        ):
            message_dates_by_channel_id[channel_id].append((partner, guest, first_dt, last_dt))
        for channel in self:
            channel.livechat_response_time_hour = False
            histories = channel.livechat_channel_member_history_ids
            type_by_partner_id = {
                h.partner_id.id: h.livechat_member_type for h in histories if h.partner_id
            }
            type_by_guest_id = {
                h.guest_id.id: h.livechat_member_type for h in histories if h.guest_id
            }
            first_agent_dt = last_bot_dt = None
            for partner, guest, first_dt, last_dt in message_dates_by_channel_id[channel.id]:
                member_type = type_by_partner_id.get(partner.id) or type_by_guest_id.get(guest.id)
                if member_type == "agent" and (first_agent_dt is None or first_dt < first_agent_dt):
                    first_agent_dt = first_dt
                elif member_type == "bot" and (last_bot_dt is None or last_dt > last_bot_dt):
                    last_bot_dt = last_dt
            if not first_agent_dt or not channel._livechat_first_history("agent").partner_id:
                continue
            if channel.livechat_end_dt and first_agent_dt > channel.livechat_end_dt:
                continue
            start_dt = (
                last_bot_dt
                if channel._livechat_first_history("bot").partner_id
                else channel.create_date
            )
            if start_dt:
                channel.livechat_response_time_hour = (
                    first_agent_dt - start_dt
                ).total_seconds() / 3600

    def _compute_sql_livechat_response_time_hour(self, table: TableSQL) -> SQL:
        return SQL(
            """(
                SELECT CASE
                           WHEN message_vals.first_agent_message_dt > %(end_dt)s THEN NULL
                           WHEN %(agent_partner_id)s IS NOT NULL AND %(bot_partner_id)s IS NOT NULL
                               THEN EXTRACT(EPOCH FROM message_vals.first_agent_message_dt - message_vals.last_bot_message_dt)
                           WHEN %(agent_partner_id)s IS NOT NULL
                               THEN EXTRACT(EPOCH FROM message_vals.first_agent_message_dt - %(create_date)s)
                       END / 3600
                  FROM (
                        SELECT MIN(CASE WHEN H.livechat_member_type = 'agent' THEN M.create_date END) AS first_agent_message_dt,
                               MAX(CASE WHEN H.livechat_member_type = 'bot' THEN M.create_date END) AS last_bot_message_dt
                          FROM mail_message M
                     LEFT JOIN im_livechat_channel_member_history H
                            ON H.channel_id = %(channel_id)s
                           AND (M.author_id = H.partner_id OR M.author_guest_id = H.guest_id)
                         WHERE %(message_condition)s
                       ) AS message_vals
            )""",
            agent_partner_id=self._livechat_first_history_sql(table, "agent", "partner_id"),
            bot_partner_id=self._livechat_first_history_sql(table, "bot", "partner_id"),
            channel_id=table.id,
            create_date=table.create_date,
            end_dt=table.livechat_end_dt,
            message_condition=self._get_message_sql(SQL("M"), table.id),
        )

    @api.depends(
        "livechat_channel_member_history_ids.livechat_member_type",
        "livechat_channel_member_history_ids.partner_id",
    )
    def _compute_livechat_visitor_partner_id(self):
        for channel in self:
            channel.livechat_visitor_partner_id = channel._livechat_first_history(
                "visitor",
            ).partner_id

    def _compute_sql_livechat_visitor_partner_id(self, table: TableSQL) -> SQL:
        return self._livechat_first_history_sql(table, "visitor", "partner_id")

    @api.model
    def formatted_read_group(self, domain, groupby=(), aggregates=(), having=(), offset=0, limit=None, order=None):
        result = super().formatted_read_group(
            domain, groupby, aggregates, having=having, offset=offset, limit=limit, order=order
        )
        if "livechat_chatbot_answers_path" not in groupby:
            return result
        # Answer ids are used for grouping but names should be displayed.
        answer_ids = {
            int(answer_id.strip())
            for entry in result
            if entry.get("livechat_chatbot_answers_path")
            for answer_id in entry["livechat_chatbot_answers_path"].split("-")
        }
        answer_name_by_id = {
            answer.id: answer.name
            for answer in self.env["chatbot.script.answer"].search_fetch(
                [("id", "in", answer_ids)],
                ["name"],
            )
        }
        for entry in result:
            if not (path := entry.get("livechat_chatbot_answers_path")):
                continue
            id_list = [int(answer_id.strip()) for answer_id in path.split("-")]
            entry["livechat_chatbot_answers_path"] = " - ".join(
                answer_name_by_id.get(answer_id, self._unknown_chatbot_answer_name)
                for answer_id in id_list
            )
        return result

    def _read_group_orderby(self, table: TableSQL, order: str, groupby_terms: dict[str, SQL]) -> SQL:
        if "livechat_week_day" not in groupby_terms:
            return super()._read_group_orderby(table, order, groupby_terms)
        if not order:
            order = ",".join(groupby_terms)
        order_parts = [part.strip() for part in order.split(",")]
        week_day_part = next((part for part in order_parts if part.startswith("livechat_week_day")), None)
        other_parts = [part for part in order_parts if not part.startswith("livechat_week_day")]
        other_groupby_terms = {k: v for k, v in groupby_terms.items() if k != "livechat_week_day"}
        other_order = ",".join(other_parts) if other_parts else None
        other_orderby = None
        if other_order or other_groupby_terms:
            other_orderby = super()._read_group_orderby(table, other_order, other_groupby_terms)
            groupby_terms.update(other_groupby_terms)
            if table._query._order_groupby:
                groupby_terms["livechat_week_day"] = SQL(", ").join([groupby_terms["livechat_week_day"], *table._query._order_groupby])
                table._query._order_groupby.clear()
        if not week_day_part:
            return other_orderby
        parts = [p.upper() for p in week_day_part.split()]
        direction = next((p for p in parts if p in ("ASC", "DESC")), "ASC")
        nulls_parts = [p for p in parts if p in ("NULLS", "FIRST", "LAST")]
        sql_direction = SQL("ASC") if direction == "ASC" else SQL("DESC")
        if "NULLS" in nulls_parts and "FIRST" in nulls_parts:
            sql_nulls = SQL("NULLS FIRST")
        elif "NULLS" in nulls_parts and "LAST" in nulls_parts:
            sql_nulls = SQL("NULLS LAST")
        else:
            sql_nulls = SQL()
        # Monday is 0 in livechat_week_day while res.lang.week_start starts at 1.
        first_week_day = int(get_lang(self.env).week_start)
        week_day_orderby = SQL(
            "mod((%s)::int + 8 - %s, 7) %s %s",
            groupby_terms["livechat_week_day"],
            first_week_day,
            sql_direction,
            sql_nulls,
        )
        return SQL(", ").join([week_day_orderby, other_orderby]) if other_orderby else week_day_orderby

    @api.model
    def action_open_discuss_channel_view(self, domain=()):
        return self.search(domain)._action_open_discuss_channel_view()

    def _action_open_discuss_channel_view(self):
        action = self.env["ir.actions.act_window"]._for_xml_id("im_livechat.discuss_channel_action")
        if len(self) == 1:
            action["res_id"] = self.id
            action["view_mode"] = "form"
            action["views"] = [view for view in action["views"] if view[1] == "form"]
            return action
        action["context"] = {}
        action["domain"] = [("id", "in", self.ids)]
        action["mobile_view_mode"] = "list"
        action["view_mode"] = "list"
        action["views"] = [view for view in action["views"] if view[1] in ("list", "form")]
        return action

    def _sync_field_names(self, res):
        super()._sync_field_names(res)
        res[None].attr("livechat_end_dt", predicate=is_livechat_channel)
        res[None].one("chatbot_current_step_id", [], predicate=is_livechat_channel)
        res["internal_users"].attr("description", predicate=is_livechat_channel)
        res["internal_users"].one("livechat_lang_id", ["name", "code"], predicate=is_livechat_channel)
        res["internal_users"].attr("livechat_note", predicate=is_livechat_channel)
        res["internal_users"].attr("livechat_status", predicate=is_livechat_channel)
        res["internal_users"].attr("livechat_looking_for_help_since_dt", predicate=is_livechat_channel)
        res["internal_users"].many(
            "livechat_expertise_ids",
            ["name", "color"],
            predicate=is_livechat_channel,
        )

    def _store_channel_fields(self, res: Store.FieldList):
        super()._store_channel_fields(res)
        res.one("country_id", ["code", "name"], predicate=is_livechat_channel)
        res.attr("livechat_end_dt", predicate=is_livechat_channel)
        # sudo - visitor can access to the channel member history of an accessible channel
        res.many(
            "livechat_channel_member_history_ids",
            "_store_member_history_fields",
            predicate=is_livechat_channel,
            sudo=True,
        )
        if res.is_for_internal_users():
            res.one("livechat_channel_id", ["name"], predicate=is_livechat_channel, sudo=True)
            res.attr("description", predicate=is_livechat_channel)
            res.one("livechat_lang_id", ["name", "code"], predicate=is_livechat_channel)
            res.attr("livechat_note", predicate=is_livechat_channel)
            res.attr("livechat_outcome", predicate=is_livechat_channel)
            res.attr("livechat_status", predicate=is_livechat_channel)
            res.attr("livechat_looking_for_help_since_dt", predicate=is_livechat_channel)
            res.many("livechat_expertise_ids", ["name", "color"], predicate=is_livechat_channel)

        lang = self.env["chatbot.script"]._get_chatbot_language()

        def chatbot_data(channel):
            if not channel.chatbot_current_step_id:
                return False
            # sudo: chatbot.script.step - returning the current script/step of the channel
            current_step_sudo = channel.chatbot_current_step_id.sudo().with_context(lang=lang)
            chatbot_script = current_step_sudo.chatbot_script_id
            step_message = self.env["chatbot.message"]
            if current_step_sudo.step_type != "forward_operator":
                step_message = channel.sudo().chatbot_message_ids.filtered(
                    lambda m: (
                        m.script_step_id == current_step_sudo
                        and m.mail_message_id.author_id == chatbot_script.operator_partner_id
                    ),
                )[:1]
            current_step = {
                "scriptStep": current_step_sudo.id,
                "message": step_message.mail_message_id.id,
                "operatorFound": current_step_sudo.step_type == "forward_operator"
                # sudo: discuss.channel - visitors/guests can check if an operator exists
                and bool(channel.sudo().livechat_agent_partner_ids),
            }
            return {
                "script": chatbot_script.id,
                "steps": [current_step],
                "currentStep": current_step,
            }
        res.attr("chatbot", chatbot_data, predicate=is_livechat_channel, version=False)
        res.one(
            "chatbot_current_step_id",
            lambda res: (
                res.from_method("_store_script_step_fields"),
                res.one("chatbot_script_id", "_store_script_fields"),
            ),
            value=lambda c: c.chatbot_current_step_id.sudo().with_context(lang=lang),
            predicate=is_livechat_channel,
            version=lambda c: c.write_date,
        )

    @api.autovacuum
    def _gc_empty_livechat_sessions(self):
        hours = 1  # never remove empty session created within the last hour
        self.env.cr.execute(SQL("""
            SELECT id as id
            FROM discuss_channel C
            WHERE NOT EXISTS (
                SELECT 1
                FROM mail_message M
                WHERE %s
            ) AND C.channel_type = 'livechat' AND livechat_channel_id IS NOT NULL AND
                COALESCE(write_date, create_date, (now() at time zone 'UTC'))::timestamp
                < ((now() at time zone 'UTC') - interval %s)""",
            self._get_message_sql(SQL("M"), SQL("C.id")),
            "%s hours" % hours,
        ))
        empty_channel_ids = [item['id'] for item in self.env.cr.dictfetchall()]
        self.browse(empty_channel_ids).unlink()

    @api.autovacuum
    def _gc_bot_only_ongoing_sessions(self):
        """Garbage collect bot-only livechat sessions with no activity for over 1 day."""
        stale_sessions = self.search([
            ("channel_type", "=", "livechat"),
            ("livechat_end_dt", "=", False),
            ("last_interest_dt", "<=", fields.Datetime.now() - timedelta(days=1)),
            ("livechat_agent_partner_ids", "=", False),
        ])
        stale_sessions.livechat_end_dt = fields.Datetime.now()

    def execute_command_history(self, **kwargs):
        self._bus_send(
            "im_livechat.history_command",
            {"id": self.id, "partner_id": self.env.user.partner_id.id},
        )

    def _get_visitor_leave_message(self, correspondents=False, cancel=False):
        """ Return the message to post when the visitor leaves the conversation.

        :param correspondents: partners with whom the visitor was chatting
        :type correspondents: recordset of res.partner
        :param cancel: whether the chat request has been cancelled
        :type cancel: bool
        """
        return _('Visitor left the conversation.')

    def _close_livechat_session(self, message):
        """ Set deactivate the livechat channel and notify (the operator) the reason of closing the session."""
        self.ensure_one()
        if not self.livechat_end_dt:
            if self.self_member_id:
                # sudo: discuss.channel.rtc.session - member of current user can leave call
                self.self_member_id.sudo()._rtc_leave_call()
            # sudo: discuss.channel - visitor left the conversation, state must be updated
            self.sudo().livechat_end_dt = fields.Datetime.now()
            # avoid useless notification if the channel is empty
            if not self.message_ids:
                return
            # Notify that the visitor has left the conversation
            # sudo: mail.message - posting visitor leave message is allowed
            self.sudo().message_post(
                author_id=self.env.ref("base.partner_root").id,
                body=Markup('<div class="o_mail_notification o_hide_author">%s</div>') % message,
                message_type="notification",
                subtype_xmlid="mail.mt_comment",
            )

    def _get_livechat_customer_timezone(self):
        """Return the customer's timezone"""
        self.ensure_one()
        # sudo: discuss.channel - access partner's/guest's timezone from customer history.
        tz_name = next(
            (
                tz
                for customer in self.sudo().livechat_customer_history_ids
                if (tz := customer.partner_id.tz or customer.guest_id.timezone)
            ),
            "UTC",
        )
        return ZoneInfo(tz_name)

    def _get_livechat_transcript_color(self):
        """Color of the names in the transcript: the primary color of the live chat, or the
        default text color when it is under 4.5:1 on white (the WCAG ratio for text)."""
        # sudo: visitors can access the colors of the live chat channel.
        color = self.livechat_channel_id.sudo()._get_livechat_colors()["primary_color"]
        return color if _contrast_with_white(color) >= 4.5 else "#212529"

    def _email_livechat_transcript(self, email):
        company = self.env.user.company_id
        tz = self._get_livechat_customer_timezone()
        lang = next((lang
                     for customer in self.sudo().livechat_customer_history_ids
                     if (lang := customer.partner_id.lang or customer.guest_id.lang)), self.env.lang)
        # sudo: res.partner - visitors can access livechat agent/bot names
        correspondent_names = format_list(
            self.env,
            (self.sudo().livechat_agent_partner_ids or self.sudo().livechat_bot_partner_ids).mapped(
                lambda p: p.user_livechat_username or p.name,
            ),
        )
        render_context = {
            "company": company,
            "channel": self,
            "is_html_empty": is_html_empty,
            "tz": tz,
            "correspondent_names": correspondent_names,
        }
        mail_body = self.env['ir.qweb'].with_context(lang=lang)._render(
            'im_livechat.livechat_email_template', render_context, minimal_qcontext=True)
        mail_body = self.env['mail.render.mixin']._replace_local_links(mail_body)
        mail_body_html = self.env['mail.render.mixin'].with_context(lang=lang)._render_encapsulate(
            'mail.mail_notification_layout', mail_body, context_record=self,
            add_context={
                'email_notification_force_header': True,
                'email_notification_force_footer': True,
                'subtitles': [_lt('Live Chat Conversation'), company.name],
                'subtitles_highlight_index': 1,
            })
        mail = self.env['mail.mail'].sudo().create({
            'author_id': self.env.user.partner_id.id,
            'body': mail_body,
            'body_html': mail_body_html,
            'email_from': company.catchall_formatted or company.email_formatted,
            'email_to': email_split(email)[0],
            'subject': self.env._('Conversation with %s', correspondent_names),
        })
        mail.send()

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
            & Domain("message_type", "not in", ["notification", "user_notification"])
        )
        # sudo - chatbot.message: visitors can access messages on chats they have access to
        if first_chatbot_message := self.sudo().chatbot_message_ids.sorted("id")[:1]:
            message_domain &= Domain("id", ">=", first_chatbot_message.mail_message_id.id)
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
            message_author = message.author_id.sudo() or message.author_guest_id
            if previous_message_author != message_author and parts:
                parts.append(Markup(""))

            parts.extend(self._get_channel_history_format_message(message, message.body, message_author, previous_message_author))
            if not tools.is_html_empty(message.body) or message.attachment_ids:
                previous_message_author = message_author

        return Markup("<br/>").join(parts)

    def _get_channel_history_format_message(self, message, message_body, message_author, previous_message_author):
        # sudo - res.partner: accessing livechat username or name is allowed to visitor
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
        self.ensure_one()
        return (
            username
            if message_author._name == "res.partner" and (username := message_author.user_livechat_username)
            else message_author.name
        )

    def _store_livechat_extra_fields(self, res: Store.FieldList):
        answered_domain = Domain("user_script_answer_id", "!=", False) | Domain("user_raw_answer", "!=", False)
        # sudo - chatbot.message: can access chatbot answers of accessible channels.
        chatbot_messages = self.env["chatbot.message"].sudo().search_fetch(
            Domain("discuss_channel_id", "in", self.ids) & answered_domain,
            ["discuss_channel_id", "script_step_id", "user_script_answer_id", "user_raw_answer"],
        )
        messages_by_channel = chatbot_messages.grouped("discuss_channel_id")
        res.many(
            "chatbot_message_ids",
            "_store_chatbot_message_fields",
            value=lambda channel: messages_by_channel.get(channel, self.env["chatbot.message"]),
        )

    def _get_same_visitor_domain(self):
        self.ensure_one()
        return Domain(
            "livechat_channel_member_history_ids",
            "any",
            Domain("livechat_member_type", "=", "visitor")
            & (
                Domain("partner_id", "in", self.livechat_customer_history_ids.partner_id.ids)
                | Domain("guest_id", "in", self.livechat_customer_history_ids.guest_id.ids)
            ),
        )

    def _get_recent_channels_domain(self):
        self.ensure_one()
        return (
            Domain("id", "!=", self.id)
            & Domain("channel_type", "=", "livechat")
            & Domain("last_interest_dt", ">=", "now -7d")
            & self._get_same_visitor_domain()
        )

    def action_recent_channels(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("im_livechat.discuss_channel_action")
        action["context"] = {
            **ast.literal_eval(action["context"].strip()),
            "search_default_filter_session_date": None,
        }
        action["domain"] = self._get_recent_channels_domain()
        action["name"] = self.env._("Recent conversations")
        return action

    def _apply_livechat_feedback(self, rate, reason=None):
        """Post customer feedback and apply its rating to the live chat session.

        :param rate: Rate given by the customer.
        :type rate: int
        :param reason: Feedback received from the customer.
        :type reason: str
        """
        self.ensure_one()
        user, guest = self.env["res.users"]._get_current_persona()
        rated_partner = self.sudo().livechat_agent_partner_ids[:1]
        # sudo: discuss.channel - visitor giving a rating to the session is allowed
        self.sudo().write({"livechat_rating": str(rate)})
        rating_url = f"/rating/static/src/img/rating_{rate}.png"
        rating_body = Markup(
            """<div class="o_mail_notification o_hide_author">"""
            """%(rating)s: <img class="o_livechat_emoji_rating" src="%(rating_url)s" alt="rating"/>%(reason)s"""
            """</div>""",
        ) % {
            "rating": self.env._("Rating"),
            "rating_url": rating_url,
            "reason": nl2br("\n" + reason) if reason else "",
        }
        # sudo: discuss.channel - live chat customers can post the rating message
        self.sudo().message_post(
            body=rating_body,
            message_type="notification",
            subtype_xmlid="mail.mt_comment",
        )
        if rated_partner not in self.channel_member_ids.partner_id:
            store = Store(
                rated_partner.sudo().user_ids,
                notification_type="livechat_rating_notification",
                notification_payload={
                    "guest_id": guest.id,
                    "user_id": user.id,
                    "feedback": reason,
                    "rating_image_url": rating_url,
                    "channel_id": self.id,
                },
            )
            store.add(user, lambda res: res.one("partner_id", ["name"])).add(guest, ["name"])
            store.add(self, [])

    # =======================
    # Chatbot
    # =======================

    def _chatbot_find_customer_values_in_messages(self, step_type_to_field):
        """
        Look for user's input in the channel's messages based on a dictionary
        mapping the step_type to the field name of the model it will be used on.

        :param dict step_type_to_field: a dict of step types to customer fields
            to fill, like : {'question_email': 'email_from', 'question_phone': 'mobile'}
        """
        values = {}
        for message_id in self.sudo().chatbot_message_ids:
            step_type = message_id.script_step_id.step_type
            if step_type not in step_type_to_field:
                continue
            field_name = step_type_to_field[step_type]
            if not values.get(field_name):
                values[field_name] = html2plaintext(message_id.user_raw_answer or '')

        return values

    def _get_customer_country(self):
        self.ensure_one()
        return self.country_id

    def _chatbot_post_message(self, chatbot_script, body):
        """ Small helper to post a message as the chatbot operator

        :param record chatbot_script
        :param string body: message HTML body """
        # sudo: mail.message - chat bot is allowed to post a message which
        # requires reading its partner among other things.
        return self.with_context(mail_post_autofollow_author_skip=True).sudo().message_post(
            author_id=chatbot_script.sudo().operator_partner_id.id,
            body=body,
            message_type='comment',
            subtype_xmlid='mail.mt_comment',
        )

    def _add_members(self, **kwargs):
        all_new_members = super()._add_members(**kwargs)
        skip_chatbot_current_step_reset = kwargs.pop("skip_chatbot_current_step_reset", False)
        if not skip_chatbot_current_step_reset and (
            first_agents := all_new_members.filtered(
                lambda m: m.livechat_member_type == "agent"
                # sudo: discuss.channel - reading the current chatbot step
                # when an agent joins is acceptable.
                and m.channel_id.sudo().chatbot_current_step_id,
            )

        ):
            store = Store.Stores()
            for channel in first_agents.channel_id:
                channel._notify_current_step_is_last(store[channel])
            # Clearing the current step id to flag the end of the chatbot script
            #
            # In case of a concurrent step trigger of a chatbot and a new agent joining,
            # - either the trigger is committed first, updating the current step id
            #   the agent joining will fail to write the current step id,
            #   and therefore fail to join, retry and be added to the channel.
            #   any subsequent trigger will see the new agent and stop the script.
            # - or the agent joining is committed first,
            #   the trigger will fail, retry (with user action),
            #   see the new agent and stop the script.
            # sudo: discuss.channel - writing the current chatbot step
            # when an agent joins is acceptable.
            first_agents.channel_id.sudo().chatbot_current_step_id = False
        for channel in all_new_members.channel_id:
            # sudo: discuss.channel - accessing livechat_status in internal code is acceptable
            if channel.sudo().livechat_status == "need_help":
                # sudo: discuss.channel - writing livechat_status when a new operator joins is acceptable
                channel.sudo().livechat_status = "in_progress"
        return all_new_members

    def _get_member_join_notification(self, member):
        if self.channel_type == "livechat":
            if member.is_self:
                return self.env._("joined the conversation")
            return self.env._("invited %s to the conversation", member._get_member_html_link())
        return super()._get_member_join_notification(member)

    def _message_post_after_hook(self, message):
        """
        This method is called just before _notify_thread() method which is sending the message data.
        We need a 'chatbot.message' record before it happens to correctly display the message.
        It's created only if the mail channel is linked to a chatbot step. We also need to save the
        user answer if the current step is a question selection.
        """
        if self.chatbot_current_step_id and not self.livechat_agent_history_ids:
            selected_answer = (
                self.env["chatbot.script.answer"]
                .browse(self.env.context.get("selected_answer_id"))
                .exists()
            )
            if selected_answer and selected_answer in self.chatbot_current_step_id.answer_ids:
                # sudo - chatbot.message: finding the question message to update the user answer is allowed.
                question_msg = (
                    self.env["chatbot.message"]
                    .sudo()
                    .search(
                        [
                            ("discuss_channel_id", "=", self.id),
                            ("script_step_id", "=", self.chatbot_current_step_id.id),
                        ],
                        order="id DESC",
                        limit=1,
                    )
                )
                question_msg.user_script_answer_id = selected_answer
                question_msg.user_raw_script_answer_id = selected_answer.id
                if store := self.env.context.get("message_post_store"):
                    store.add(message, "_store_message_fields")
                    store.add(question_msg.mail_message_id, "_store_message_fields")
                user, guest = self.env["res.users"]._get_current_persona()
                Store(bus_channel=user or guest).add_model_values(
                    "ChatbotStep",
                    {
                        "id": (self.chatbot_current_step_id.id, question_msg.mail_message_id.id),
                        "scriptStep": self.chatbot_current_step_id.id,
                        "message": question_msg.mail_message_id.id,
                        "selectedAnswer": selected_answer.id,
                    },
                )

            chatbot_message_vals = {
                "mail_message_id": message.id,
                "discuss_channel_id": self.id,
                "script_step_id": self.chatbot_current_step_id.id,
            }
            # Free inputs need no validation: save each customer message as an answer
            if (
                self.chatbot_current_step_id.step_type in ("free_input_single", "free_input_multi")
                and message.message_type == "comment"
                and (
                    message.author_id in self.livechat_customer_partner_ids
                    or message.author_guest_id in self.livechat_customer_guest_ids
                )
            ):
                chatbot_message_vals["user_raw_answer"] = message.body
            self.env["chatbot.message"].sudo().create(chatbot_message_vals)

        author_history = self.env["im_livechat.channel.member.history"]
        # sudo - discuss.channel: accessing history to update its state is acceptable
        if message.author_id or message.author_guest_id:
            author_history = self.sudo().livechat_channel_member_history_ids.filtered(
                lambda h: (
                    h.partner_id == message.author_id
                    if message.author_id
                    else h.guest_id == message.author_guest_id
                ),
            )
        if author_history:
            if message.message_type not in ("notification", "user_notification"):
                author_history.message_count += 1
        if author_history.livechat_member_type == "agent" and not author_history.response_time_hour:
            author_history.response_time_hour = (
                fields.Datetime.now() - author_history.create_date
            ).total_seconds() / 3600
        if (
            not self.livechat_end_dt
            and author_history.livechat_member_type == "agent"
            and self.livechat_failure != "no_failure"
        ):
            self.livechat_failure = "no_failure"
        return super()._message_post_after_hook(message)

    def _chatbot_restart(self, chatbot_script):
        # sudo: discuss.channel - visitor can clear current step to restart the script
        self.sudo().chatbot_current_step_id = False
        # sudo: discuss.channel - visitor can reactivate livechat
        self.sudo().livechat_end_dt = False
        # sudo: chatbot.message - visitor can clear chatbot messages to restart the script
        self.sudo().chatbot_message_ids.unlink()
        return self._chatbot_post_message(
            chatbot_script,
            Markup('<div class="o_mail_notification">%s</div>') % _('Restarting conversation...'),
        )

    def _get_allowed_channel_member_create_params(self):
        return super()._get_allowed_channel_member_create_params() + [
            "chatbot_script_id",
            "livechat_member_type",
        ]

    def _types_allowing_seen_infos(self):
        return super()._types_allowing_seen_infos() + ["livechat"]

    def _types_allowing_unfollow(self):
        return super()._types_allowing_unfollow() + ["livechat"]

    def _role_allowed_channel_types(self):
        return super()._role_allowed_channel_types() + ["livechat"]

    def livechat_join_channel_needing_help(self):
        """Join a live chat for which help was requested.

        :returns: Whether the live chat was joined. False if the live chat could not
            be joined because another agent already joined the channel in the meantime.
        :rtype: bool
        """
        self.ensure_one()
        if self.livechat_status != "need_help":
            return False
        self._add_members(users=self.env.user)
        return True

    def _forward_human_operator(self, chatbot_script_step=None, users=None):
        """Hand the conversation off from the bot to a human operator.

        The conversation with the chatbot (scripted chatbot or AI agent) is
        stopped and the visitor continues with a real person. If no operator is
        available, no message is posted and the chat with the bot continues
        normally, which allows extra steps to run afterwards (e.g. asking for
        the visitor's email and creating a lead).

        :param chatbot_script_step: The "forward to operator" chatbot script
            step, when forwarding is done through a scripted chatbot. Unused
            when forwarding is done through an AI agent.
        :type chatbot_script_step: chatbot.script.step or None
        :param users: Recordset of candidate operators. If not provided, the
            currently available users of the livechat channel are used as
            candidates instead.
        :type users: res.users or None
        """

        human_operator = False
        posted_message = self.env['mail.message']
        if chatbot_script_step is None:
            chatbot_script_step = self.env['chatbot.script.step']

        if self.livechat_channel_id:
            human_operator = self._get_human_operator(users, chatbot_script_step)

        # handle edge case where we found yourself as available operator -> don't do anything
        # it will act as if no-one is available (which is fine)
        if human_operator and human_operator != self.env.user:

            # first post the message of the step (if we have one)
            posted_message = self._post_current_chatbot_step_message(chatbot_script_step)

            # sudo - discuss.channel: let the chat bot proceed to the forward step (change channel operator, add human operator
            # as member, remove bot from channel, rename channel and finally broadcast the channel to the new operator).
            channel_sudo = self.sudo()
            bot_member = channel_sudo.channel_member_ids.filtered(lambda m: m.livechat_member_type == "bot")
            # read before adding the operator: overrides of _add_members may remove the bot
            bot_partner = bot_member.partner_id

            # next, add the human_operator to the channel and post a "Operator invited to the channel" notification
            create_member_params = {'livechat_member_type': 'agent'}
            if chatbot_script_step.operator_expertise_ids:
                create_member_params['agent_expertise_ids'] = chatbot_script_step.operator_expertise_ids.ids
                channel_sudo.livechat_expertise_ids |= chatbot_script_step.operator_expertise_ids
            agent_member = channel_sudo._add_members(
                create_member_params=create_member_params,
                inviting_partner=bot_partner,
                post_joined_message=False,
                users=human_operator,
                skip_chatbot_current_step_reset=True,
            )
            channel_sudo.message_post(
                author_id=bot_partner.id,
                body=Markup('<div class="o_mail_notification" data-oe-type="channel-joined">%s</div>')
                % channel_sudo._get_member_join_notification(agent_member),
                message_type="notification",
                subtype_xmlid="mail.mt_important_notification",
            )
            bot_member.exists().unlink()

            # finally, rename the channel to include the operator's name
            channel_sudo._update_forwarded_channel_data(
                livechat_failure="no_answer",
                operator_name=human_operator.livechat_username if human_operator.livechat_username else human_operator.name,
            )
            channel_sudo._add_next_step_message_to_store(chatbot_script_step)
            channel_sudo._broadcast(human_operator)
            self.self_member_id.last_interest_dt = fields.Datetime.now()
        else:
            # sudo: discuss.channel - visitor tried getting operator, outcome must be updated
            self.sudo().livechat_failure = "no_agent"

        return {"message": posted_message, "agent": human_operator}

    def _get_human_operator(self, users, chatbot_script_step):
        operator_params = {
            "lang": self.env.context.get("lang"),
            "country_id": self.country_id.id,
            "users": users,
        }
        if chatbot_script_step:
            operator_params['expertises'] = chatbot_script_step.operator_expertise_ids
        # sudo: res.users - visitor can access operator of their channel
        return self.livechat_channel_id.sudo()._get_operator(**operator_params)

    def _post_current_chatbot_step_message(self, chatbot_script_step):
        posted_message = self.env['mail.message']
        if chatbot_script_step and chatbot_script_step.message:
            posted_message = self._chatbot_post_message(chatbot_script_step.chatbot_script_id, chatbot_script_step.message)
        return posted_message

    def _update_forwarded_channel_data(self, /, *, livechat_failure, operator_name):
        self.write(
            {
                "livechat_failure": livechat_failure,
                "name": " ".join(
                    [
                        self.env.user.display_name
                        if not self.env.user._is_public()
                        else self.sudo().self_member_id.guest_id.name,
                        operator_name,
                    ],
                ),
            },
        )

    def _add_next_step_message_to_store(self, chatbot_script_step):
        if chatbot_script_step:
            step_message = next((
                # sudo - chatbot.message.id: visitor can access chat bot messages.
                m.mail_message_id for m in self.sudo().chatbot_message_ids.sorted("id")
                if m.script_step_id == chatbot_script_step
                and m.mail_message_id.author_id == chatbot_script_step.chatbot_script_id.operator_partner_id
            ), self.env["mail.message"])
            Store(bus_channel=self).add_model_values(
                "ChatbotStep",
                {
                    "id": (chatbot_script_step.id, step_message.id),
                    "scriptStep": chatbot_script_step.id,
                    "message": step_message.id,
                    "operatorFound": True,
                },
            )

    def _allow_invite_by_email(self):
        return self.channel_type == "livechat" or super()._allow_invite_by_email()

    def _notify_current_step_is_last(self, store):
        self.ensure_one()
        step_message = next((
            # sudo - chatbot.message.id: visitor can access chat bot messages.
            m.mail_message_id for m in self.sudo().chatbot_message_ids.sorted("id")
            if m.script_step_id == self.chatbot_current_step_id
        ), self.env["mail.message"])
        store.add_model_values(
            "ChatbotStep",
            {
                "id": (self.chatbot_current_step_id.id, step_message.id),
                "scriptStep": self.chatbot_current_step_id.id,
                "message": step_message.id,
                "isLast": True,
            },
        )

    @api.model
    def _process_extra_channel_params(self, **kwargs):
        # non_persisted_channel_params, persisted_channel_params
        return {}, {}
