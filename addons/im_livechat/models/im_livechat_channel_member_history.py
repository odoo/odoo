from odoo import api, models, fields
from odoo.exceptions import ValidationError
from odoo.addons.mail.controllers.google_translate import get_google_lang_code
from odoo.addons.mail.tools.discuss import Store
from odoo.tools.misc import OrderedSet
from odoo.tools.sql import SQL


class ImLivechatChannelMemberHistory(models.Model):
    _name = "im_livechat.channel.member.history"
    _description = "Keep the channel member history"
    _rec_names_search = ("partner_id", "guest_id")

    member_id = fields.Many2one("discuss.channel.member", index="btree_not_null")
    livechat_member_type = fields.Selection(
        [("agent", "Agent"), ("visitor", "Visitor"), ("bot", "Chatbot")],
        compute="_compute_member_fields",
        store=True,
    )
    channel_id = fields.Many2one(
        "discuss.channel",
        compute="_compute_member_fields",
        index=True,
        ondelete="cascade",
        store=True,
    )
    guest_id = fields.Many2one(
        "mail.guest", compute="_compute_member_fields", index="btree_not_null", store=True
    )
    partner_id = fields.Many2one(
        "res.partner", compute="_compute_member_fields", index="btree_not_null", store=True
    )
    chatbot_script_id = fields.Many2one(
        "chatbot.script", compute="_compute_member_fields", index="btree_not_null", store=True
    )
    agent_expertise_ids = fields.Many2many(
        "im_livechat.expertise", compute="_compute_member_fields", store=True
    )
    avatar_128 = fields.Binary(compute="_compute_avatar_128")

    # REPORTING FIELDS

    session_country_id = fields.Many2one("res.country", related="channel_id.country_id")
    session_livechat_channel_id = fields.Many2one(
        "im_livechat.channel", "Live chat channel", related="channel_id.livechat_channel_id"
    )
    session_outcome = fields.Selection(related="channel_id.livechat_outcome")
    session_start_hour = fields.Float(
        "Session Start Hour",
        compute="_compute_session_start",
        compute_sql="_compute_sql_session_start_hour",
        compute_sudo=True,
    )
    session_week_day = fields.Selection(
        lambda self: (
            self.env["discuss.channel"]
            ._fields["livechat_week_day"]
            ._description_selection(self.env)
        ),
        string="Day of the Week",
        compute="_compute_session_start",
        compute_sql="_compute_sql_session_week_day",
        compute_sudo=True,
    )
    session_duration_hour = fields.Float(
        "Session Duration",
        help="Time spent by the persona in the session in hours",
        compute="_compute_session_duration_hour",
        aggregator="avg",
        store=True,
    )
    rating = fields.Selection(
        [
            ("1", "Unhappy"),
            ("3", "Neutral"),
            ("5", "Happy"),
        ],
        compute="_compute_rating",
        store=True,
        falsy_value_label="Not Rated Yet",
    )
    rating_percentage = fields.Float(
        string="Rating (%)",
        aggregator="avg",
        compute="_compute_rating_percentage",
        compute_sql="_compute_sql_rating_percentage",
        compute_sudo=True,
    )
    call_history_ids = fields.Many2many("discuss.call.history")
    has_call = fields.Float(compute="_compute_has_call", store=True)
    call_count = fields.Float("# of Sessions with Calls", related="has_call", aggregator="sum")
    call_percentage = fields.Float("Session with Calls (%)", related="has_call", aggregator="avg")
    call_duration_hour = fields.Float(
        "Call Duration", compute="_compute_call_duration_hour", aggregator="sum", store=True
    )
    message_count = fields.Integer("# of Messages per Session", aggregator="avg")
    help_status = fields.Selection(
        selection=[
            ("requested", "Help Requested"),
            ("provided", "Help Provided"),
        ],
        compute="_compute_help_status",
        store=True,
    )
    response_time_hour = fields.Float("Response Time", aggregator="avg")

    _member_id_unique = models.Constraint(
        "UNIQUE(member_id)", "Members can only be linked to one history"
    )
    _channel_id_partner_id_unique = models.UniqueIndex(
        "(channel_id, partner_id) WHERE partner_id IS NOT NULL",
        "One partner can only be linked to one history on a channel",
    )
    _channel_id_guest_id_unique = models.UniqueIndex(
        "(channel_id, guest_id) WHERE guest_id IS NOT NULL",
        "One guest can only be linked to one history on a channel",
    )
    _partner_id_or_guest_id_constraint = models.Constraint(
        "CHECK(partner_id IS NULL OR guest_id IS NULL)",
        "History should either be linked to a partner or a guest but not both",
    )

    @api.constrains("channel_id")
    def _constraint_channel_id(self):
        # sudo: im_livechat.channel.member.history - skipping ACL for
        # constraint, more performant and no sensitive information is leaked.
        if failing_histories := self.sudo().filtered(
            lambda h: h.channel_id.channel_type != "livechat"
        ):
            raise ValidationError(
                self.env._(
                    "Cannot create history as it is only available for live chats: %(histories)s.",
                    histories=failing_histories.member_id.mapped("display_name")
                )
            )

    @api.depends("member_id")
    def _compute_member_fields(self):
        for history in self:
            history.channel_id = history.channel_id or history.member_id.channel_id
            history.guest_id = history.guest_id or history.member_id.guest_id
            history.partner_id = history.partner_id or history.member_id.partner_id
            history.livechat_member_type = (
                history.livechat_member_type or history.member_id.livechat_member_type
            )
            history.chatbot_script_id = history.chatbot_script_id or history.member_id.chatbot_script_id
            history.agent_expertise_ids = (
                history.agent_expertise_ids or history.member_id.agent_expertise_ids
            )

    @api.depends("livechat_member_type", "partner_id.name", "partner_id.display_name", "guest_id.name")
    def _compute_display_name(self):
        for history in self:
            name = history.partner_id.name or history.guest_id.name
            if history.partner_id and history.livechat_member_type == "visitor":
                name = history.partner_id.display_name
            history.display_name = name or self.env._("Unknown")

    @api.depends("channel_id.livechat_rating", "channel_id.livechat_agent_partner_ids")
    def _compute_rating(self):
        agent_histories = self.filtered(
            lambda h: (
                h.id in h.channel_id.livechat_agent_history_ids.ids
                and h.livechat_member_type == "agent"
            )
            or (not h.channel_id.livechat_agent_partner_ids and h.livechat_member_type == "bot")
        )
        (self - agent_histories).rating = None
        for history in agent_histories:
            history.rating = history.channel_id.livechat_rating

    @api.depends("rating")
    def _compute_rating_percentage(self):
        for member_history in self:
            member_history.rating_percentage = (
                self.env["discuss.channel"]._rating_selection_to_percentage(member_history.rating)
            )

    def _compute_sql_rating_percentage(self, table):
        # This method allows to filter out non-rated sessions of the aggregation
        return self.env["discuss.channel"]._rating_selection_to_percentage_sql(
            SQL.identifier(table._alias, "rating")
        )

    @api.depends("partner_id.avatar_128", "guest_id.avatar_128")
    def _compute_avatar_128(self):
        for history in self:
            history.avatar_128 = history.partner_id.avatar_128 or history.guest_id.avatar_128

    # ===================================================================
    # REPORTING
    # ===================================================================

    @api.depends("call_history_ids")
    def _compute_has_call(self):
        for history in self:
            history.has_call = 1 if history.call_history_ids else 0

    @api.depends("call_history_ids.duration_hour")
    def _compute_call_duration_hour(self):
        for history in self:
            history.call_duration_hour = sum(history.call_history_ids.mapped("duration_hour"))

    @api.depends(
        "channel_id.livechat_agent_requesting_help_history",
        "channel_id.livechat_agent_providing_help_history",
    )
    def _compute_help_status(self):
        agent_histories = self.filtered(lambda h: h.livechat_member_type == "agent")
        (self - agent_histories).help_status = None
        for history in agent_histories:
            if history.channel_id.livechat_agent_requesting_help_history == history:
                history.help_status = "requested"
            elif history.channel_id.livechat_agent_providing_help_history == history:
                history.help_status = "provided"

    @api.depends("create_date", "channel_id.livechat_end_dt", "channel_id.message_ids")
    def _compute_session_duration_hour(self):
        ongoing_chats = self.channel_id.filtered(lambda c: not c.livechat_end_dt)
        last_msg_dt_by_channel_id = {
            message.res_id: message.create_date for message in ongoing_chats._get_last_messages()
        }
        for history in self:
            end = history.channel_id.livechat_end_dt or last_msg_dt_by_channel_id.get(
                history.channel_id.id, fields.Datetime.now()
            )
            history.session_duration_hour = max((end - history.create_date).total_seconds() / 3600, 0)

    @api.depends("channel_id.create_date")
    @api.depends_context("tz", "uid")
    def _compute_session_start(self):
        self.session_start_hour = False
        self.session_week_day = False
        for history in self.filtered(lambda h: h.channel_id.create_date):
            start_date = fields.Datetime.context_timestamp(history, history.channel_id.create_date)
            history.session_start_hour = start_date.hour
            history.session_week_day = str(start_date.weekday())

    def _compute_sql_session_start_hour(self, table):
        return SQL("date_part('hour', %s)", self._session_start_to_sql(table))

    def _compute_sql_session_week_day(self, table):
        return SQL("(date_part('isodow', %s)::int - 1)::text", self._session_start_to_sql(table))

    def _session_start_to_sql(self, table):
        return SQL(
            "timezone(%s, timezone('UTC', %s))",
            str(self.env.tz),
            table.channel_id.create_date,
        )

    @api.model
    def action_open_discuss_channel_view(self, domain=()):
        discuss_channels = self.search_fetch(domain, ["channel_id"]).channel_id
        action = self.env["ir.actions.act_window"]._for_xml_id("im_livechat.discuss_channel_action")
        if len(discuss_channels) == 1:
            action["res_id"] = discuss_channels.id
            action["view_mode"] = "form"
            action["views"] = [view for view in action["views"] if view[1] == "form"]
            return action
        action["context"] = {}
        action["domain"] = [("id", "in", discuss_channels.ids)]
        action["mobile_view_mode"] = "list"
        action["view_mode"] = "list"
        action["views"] = [view for view in action["views"] if view[1] in ("list", "form")]
        return action

    def _get_livechat_lang_codes(self):
        """Return the Google Translate codes of the languages the partner speaks, their main one first, none when they
        did not set their live chat languages."""
        self.ensure_one()
        # sudo: res.partner, res.users.settings - visitors can see the languages of their agents
        partner = self.sudo().partner_id
        livechat_codes = partner.user_ids.livechat_lang_ids.mapped("code")
        if not livechat_codes:
            return []
        return list(OrderedSet(get_google_lang_code(code) for code in filter(None, [partner.lang, *livechat_codes])))

    def _store_member_history_fields(self, res: Store.FieldList):
        res.attr("channel_id")
        res.one("guest_id", ["name"], predicate=lambda r: not r.partner_id)
        if not res.is_for_internal_users():
            res.attr(
                "livechat_lang_codes",
                lambda history: history._get_livechat_lang_codes(),
                predicate=lambda history: history.livechat_member_type == "agent",
                version=False,
            )
        res.attr("livechat_member_type")
        res.attr("member_id")
        # sudo: res.partner - reading partner related to an accessible channel member history is considered acceptable
        res.one(
            "partner_id",
            "_store_livechat_member_fields",
            predicate=lambda r: not r.guest_id,
            sudo=True,
        )
