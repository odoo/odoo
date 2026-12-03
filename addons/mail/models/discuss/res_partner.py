# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.tools import email_normalize, single_email_re
from odoo.addons.mail.tools.discuss import Store
from odoo.exceptions import AccessError


class ResPartner(models.Model):
    _inherit = "res.partner"

    channel_ids = fields.Many2many(
        "discuss.channel",
        "discuss_channel_member",
        "partner_id",
        "channel_id",
        string="Channels",
        copy=False,
    )
    channel_member_ids = fields.One2many("discuss.channel.member", "partner_id")
    is_in_call = fields.Boolean(compute="_compute_is_in_call", groups="base.group_system")
    rtc_session_ids = fields.One2many("discuss.channel.rtc.session", "partner_id")

    _internal_active_idx = models.Index("(active) WHERE partner_share IS NOT TRUE")

    @api.depends("rtc_session_ids")
    def _compute_is_in_call(self):
        for partner in self:
            partner.is_in_call = bool(partner.rtc_session_ids)

    @api.depends("name", "email")
    @api.depends_context("display_email", "formatted_display_name")
    def _compute_display_name(self):
        if not self.env.context.get("display_email"):
            super()._compute_display_name()
            return
        for partner in self:
            if self.env.context.get("formatted_display_name"):
                partner.display_name = f"{partner.name}" + (f" --({partner.email})--" if partner.email else "")
            else:
                partner.display_name = f"{partner.name}" + (f" ({partner.email})" if partner.email else "")

    def _allow_channel_notifications(self):
        """Whether the partner accepts notifications of channels by default: at least one of their
        users does, or they have no user."""
        self.ensure_one()
        return not self.user_ids or any(
            user.res_users_settings_id.channel_notifications != "no_notif"
            for user in self.user_ids
        )

    @api.readonly
    @api.model
    def search_for_channel_invite(self, search_term, channel_id=None, limit=30, with_portal_users=False):
        """Returns partners matching search_term that can be invited to a channel.

        - If `channel_id` is specified, only partners that can actually be invited to the channel
          are returned (not already members, and in accordance to the channel configuration).

        - If no matching partners are found and the search term is a valid email address,
          then the method may return `selectable_email` as a fallback direct email invite, provided that
          the channel allows invites by email.

        :param with_portal_users: whether portal users may be included in the results. Should
            only be set when the channel configuration actually allows portal users to be
            invited (e.g. a "group" channel), as including them is significantly more expensive.
        """
        store = Store()
        partner_ids = self._search_for_channel_invite(
            store,
            search_term,
            channel_id,
            limit,
            with_portal_users,
        )
        selectable_email = None
        email_already_sent = None
        if not partner_ids and single_email_re.match(search_term):
            email = email_normalize(search_term)
            channel = self.env["discuss.channel"].search_fetch([("id", "=", int(channel_id))])
            member_domain = Domain("channel_id", "=", channel.id) & Domain(
                "invitation_sent_dt", "=", False
            )
            member_domain &= Domain("guest_id.email", "=", email) | Domain(
                "partner_id.email", "=", email
            )
            if channel._allow_invite_by_email() and not self.env[
                "discuss.channel.member"
            ].search_count(member_domain):
                selectable_email = email
                # sudo - mail.mail: checking mail records to determine if an email was already sent is acceptable.
                email_already_sent = (
                    self.env["mail.mail"]
                    .sudo()
                    .search_count(
                        [
                            ("email_to", "=", email),
                            ("model", "=", "discuss.channel"),
                            ("res_id", "=", channel.id),
                        ]
                    )
                    > 0
                )

        return {
            "email_already_sent": email_already_sent,
            "partner_ids": partner_ids,
            "selectable_email": selectable_email,
            "store_data": store,
        }

    @api.model
    def _get_channel_invite_domain(self, channel, with_portal_users=False):
        """Returns the domain of the partners that may be invited to ``channel``.

        Shared by the Discuss invitation panel and the back-end channel form, so
        that both propose the same candidates.

        :param channel: channel to invite to, empty recordset to only apply the
            channel independent conditions.
        :type channel: discuss.channel
        :param with_portal_users: whether portal users may be included in the results.
        """
        domain = Domain.AND(
            [
                [("active", "=", True)],
                [("user_ids", "!=", False)],
                [("user_ids.active", "=", True)],
            ],
        )
        if not with_portal_users:
            # Same as "user_ids.share = False" but the planner starts from res_partner_internal_active_idx
            # instead of walking the partners by name.
            domain &= Domain("partner_share", "=", False)
        if channel:
            domain &= Domain("channel_ids", "not in", channel.id)
            if channel.group_public_id:
                domain &= Domain("user_ids.all_group_ids", "in", channel.group_public_id.id)
        return domain

    @api.readonly
    @api.model
    def _search_for_channel_invite(
        self,
        store: Store,
        search_term,
        channel_id=None,
        limit=30,
        with_portal_users=False,
    ):
        channel = self.env["discuss.channel"]
        if channel_id:
            channel = self.env["discuss.channel"].search([("id", "=", int(channel_id))])
        domain = self._get_channel_invite_domain(channel, with_portal_users) & Domain.AND(
            [
                Domain("name", "ilike", search_term) | Domain("email", "ilike", search_term),
                [('id', '!=', self.env.user.partner_id.id)],
            ]
        )
        if not with_portal_users:
            # The planner otherwise walks every partner by name when the term is short or empty.
            # sudo: res.users - can read the internal users to start the search from their partners
            internal_partners = self.env["res.users"].sudo().search_fetch([("share", "=", False)], ["partner_id"])
            domain &= Domain("id", "in", internal_partners.partner_id.ids)
        selectable_partners = self.search(domain, limit=limit + 1, order="name, id")
        store.add(
            selectable_partners,
            "_store_channel_invite_fields",
            fields_params={"channel": channel},
        )
        return selectable_partners.ids

    def _store_channel_invite_fields(self, res: Store.FieldList, *, channel):
        self._store_partner_fields(res)

    @api.readonly
    @api.model
    def get_mention_suggestions_from_channel(self, channel_id, search, limit=8):
        """Return 'limit'-first partners' such that the name or email matches a 'search' string.
        Prioritize partners that are also (internal) users, and then extend the research to all partners.
        Only members of the given channel are returned.
        """
        channel = self.env["discuss.channel"].search([("id", "=", channel_id)])
        if not channel:
            return []
        domain = Domain([
            self._get_mention_suggestions_domain(search),
            ("channel_ids", "in", (channel.parent_channel_id | channel).ids)
        ])
        extra_domain = Domain([
            ('user_ids', '!=', False),
            ('user_ids.active', '=', True),
            ('partner_share', '=', False),
        ])
        allowed_group = (channel.parent_channel_id or channel).group_public_id
        if allowed_group:
            extra_domain &= Domain("user_ids.all_group_ids", "in", allowed_group.id)
        partners = self._search_mention_suggestions(domain, limit, extra_domain)
        members_domain = [
            ("channel_id", "in", (channel.parent_channel_id | channel).ids),
            ("partner_id", "in", partners.ids)
        ]
        members = self.env["discuss.channel.member"].search(members_domain)
        store = Store()
        store.add(members, "_store_identifying_fields")
        store.add(
            partners,
            lambda res: (
                res.from_method("_store_partner_fields"),
                res.from_method("_store_mention_fields"),
            ),
        )
        store.add(channel, ["group_public_id"])
        if allowed_group:
            for p in partners:
                store.add(
                    p,
                    lambda res: res.attr(
                        "group_ids",
                        [("ADD", (allowed_group & p.user_ids.all_group_ids).ids)],
                        version=False,
                    ),
                )
        try:
            roles = self.env["res.role"].search([("name", "ilike", search)], limit=8)
            # Counts the role members: no write_date reflects it.
            store.add(
                roles,
                lambda res: (res.attr("active"), res.attr("name"), res.attr("user_ids_count", version=False)),
            )
        except AccessError:
            pass
        return store
