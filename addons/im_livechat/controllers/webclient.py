# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.http import request, route

from odoo.addons.mail.controllers.webclient import WebclientController
from odoo.addons.mail.tools.discuss import Store
from odoo.addons.mail.tools.store_handler import store_handler

RECENT_CHANNELS_LIMIT = 5


class WebClient(WebclientController):
    def _process_request_loop(self, store: Store, fetch_params):
        super()._process_request_loop(store, fetch_params)
        self._store_livechat_translations(
            store,
            request.env.context["messages"].filtered(
                lambda message: message.channel_id.channel_type == "livechat",
            ),
        )

    def _store_livechat_translations(self, store: Store, messages):
        """Add the stored translations of the given messages in the language of the current user
        or guest."""
        # sudo: ir.config_parameter - reading hard-coded config param to check the feature is enabled
        if not messages or not request.env["ir.config_parameter"].sudo().get_bool(
            "mail.use_google_translate_api",
        ):
            return
        Translation = request.env["mail.message.translation"]
        request_lang = Translation._get_request_lang(request.cookies.get("frontend_lang"))
        if not request_lang:
            return
        store.add(
            messages,
            "_store_livechat_translation_fields",
            fields_params={"request_lang": request_lang},
        )

    @route("/web/tests/livechat", type="http", auth="user")
    def test_external_livechat(self, **kwargs):
        return request.render(
            "im_livechat.unit_embed_suite",
            {
                "server_url": request.env["ir.config_parameter"].get_base_url(),
                "session_info": {"view_info": request.env["ir.ui.view"].get_view_info()},
            },
        )

    @store_handler("im_livechat.channel")
    def store_im_livechat_channel(self, store: Store):
        store.add(
            request.env["im_livechat.channel"].search([]),
            lambda res: (res.attr("are_you_inside", version=False), res.attr("name")),
        )

    @store_handler("/im_livechat/session/data")
    def store_im_livechat_session_data(self, store: Store, channel_id):
        if not channel_id:
            return
        channel = request.env["discuss.channel"].search([("id", "=", channel_id)])
        store.add(channel, "_store_livechat_extra_fields")

    @store_handler("/im_livechat/fetch_self_expertise")
    def store_im_livechat_fetch_self_expertise(self, store: Store):
        store.add(request.env.user, lambda res: res.many("livechat_expertise_ids", ["name"]))

    @store_handler("/im_livechat/recent_channels")
    def store_im_livechat_recent_channels(self, store: Store, channel_id):
        if not channel_id:
            return
        source_channel = self.env["discuss.channel"].search(
            [("id", "=", channel_id), ("channel_type", "=", "livechat")],
        )
        if not source_channel:
            return
        channel_fields = ["description", "last_interest_dt", "livechat_end_dt"]
        recent_channels = self.env["discuss.channel"].search_fetch(
            source_channel._get_recent_channels_domain(),
            channel_fields,
            limit=RECENT_CHANNELS_LIMIT + 1,
            order="livechat_end_dt DESC NULLS FIRST, last_interest_dt DESC, id DESC",
        )
        store.add(
            source_channel,
            lambda res: (
                res.many(
                    "recent_channel_ids",
                    channel_fields,
                    value=recent_channels[:RECENT_CHANNELS_LIMIT],
                ),
                res.attr(
                    "has_more_recent_channels",
                    len(recent_channels) > RECENT_CHANNELS_LIMIT,
                    version=False,
                ),
            ),
        )

    @store_handler("init_livechat", audience="everyone", readonly=False)
    def store_init_livechat(self, store: Store, livechat_channel_id=None):
        store.add_global_values(
            lambda res: self._store_init_livechat_fields(res, livechat_channel_id),
        )

    @classmethod
    def _store_init_livechat_fields(cls, res: Store.FieldList, params):
        # sudo: ir.config_parameter - reading hard-coded config param to check the feature is enabled
        res.attr(
            "hasMessageTranslationFeature",
            request.env["ir.config_parameter"].sudo().get_bool("mail.use_google_translate_api"),
        )
        user = request.env.user
        if user and not user._is_public():
            res.one(
                "self_user",
                lambda res: res.one(
                    "partner_id",
                    lambda res: (
                        res.from_method("_store_partner_fields"),
                        res.attr("email"),
                    ),
                ),
                value=user,
            )
        if guest := request.env["mail.guest"]._get_guest_from_context():
            res.one(
                "self_guest",
                lambda res: (
                    res.from_method("_store_avatar_fields"),
                    res.from_method("_store_im_status_fields"),
                ),
                value=guest,
            )
        # sudo - im_livechat.channel: allow access to live chat channel to
        # check if operators are available.
        channel = request.env["im_livechat.channel"].sudo().search([("id", "=", params)])
        if not channel:
            return
        country_id = (
            # sudo - res.country: accessing user country is allowed.
            request.env["res.country"].sudo().search([("code", "=", code)]).id
            if (code := request.geoip.country_code)
            else None
        )
        url = request.httprequest.headers.get("Referer")
        if (
            # sudo - im_livechat.channel.rule: getting channel's rule is allowed.
            matching_rule := request.env["im_livechat.channel.rule"]
            .sudo()
            .match_rule(params, url, country_id)
        ):
            matching_rule = matching_rule.with_context(
                lang=request.env["chatbot.script"]._get_chatbot_language(),
            )
            res.one("livechat_rule", "_store_channel_rule_fields", value=matching_rule)
        res.attr(
            "livechat_available",
            matching_rule.action != "hide_button"
            and bool(matching_rule._is_bot_configured() or channel.available_operator_ids),
        )
        res.attr(
            "can_download_transcript",
            bool(request.env.ref("im_livechat.action_report_livechat_conversation", False)),
        )
