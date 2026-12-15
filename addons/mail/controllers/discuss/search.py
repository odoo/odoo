# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import http
from odoo.fields import Domain
from odoo.http import request

from odoo.addons.mail.tools.discuss import Store, mail_route


class SearchController(http.Controller):
    @mail_route("/discuss/search", methods=["POST"], type="jsonrpc", auth="public")
<<<<<<< HEAD
    def search(self, term, limit=10):
        Channel = request.env["discuss.channel"]
        # Among the channels of the user, the read rule only restricts the ones of type "channel".
        readable_own_domain = (
            Domain("channel_type", "!=", "channel")
            | Domain("group_public_id", "=", False)
            | Domain("group_public_id", "in", request.env.user.all_group_ids.ids)
        )
        own_domain = Domain("channel_member_ids", "any!", [("is_self", "=", True)])
=======
    def search(self, term, limit=10, known_channel_ids=()):
>>>>>>> feac1d3dfda8 ([PERF] mail: send less channel data in the palette search)
        name_ilike_domain = Domain("name", "ilike", term)
        name_ilike_domain_for_members = name_ilike_domain
        member_based_name_types = Channel._member_based_naming_channel_types()
        if term and member_based_name_types:
            # Matched in Python: as a subquery, the names are searched over every partner and guest.
            # sudo: discuss.channel - can read the nameless channels of the user to match their member names
            unnamed_channels = Channel.sudo().search(
                own_domain & Domain("channel_type", "in", member_based_name_types) & Domain("name", "=", False),
            )
            name_ilike_domain_for_members |= Domain(
                "id",
                "in",
                unnamed_channels.filtered_domain(
                    Domain(
                        "channel_member_ids",
                        "any",
                        Domain("partner_id.name", "ilike", term) | Domain("guest_id.name", "ilike", term),
                    ),
                ).ids,
            )
        channel_type_domain = Domain("channel_type", "!=", "chat")
        base_domain = name_ilike_domain & channel_type_domain
        base_domain_for_members = name_ilike_domain_for_members & channel_type_domain & readable_own_domain
        # sudo: discuss.channel - can search the channels of the user without the membership rule, which
        # inlines the ids of all of them; readable_own_domain applies what that rule restricts
        priority_searches = [
            (
                Channel.sudo(),
                base_domain_for_members
                & Domain("channel_member_ids", "any!", [("is_self", "=", True), ("is_favorite", "=", True)]),
            ),
            (Channel.sudo(), base_domain_for_members & own_domain),
            (Channel, base_domain),
        ]
        channels = Channel
        for model, domain in priority_searches:
            remaining_limit = limit - len(channels)
            if remaining_limit <= 0:
                break
            # We are using _search to avoid the default order that is
            # automatically added by the search method. "Order by" makes the query
            # really slow.
            query = model._search(
                Domain("id", "not in", channels.ids) & domain,
                limit=remaining_limit,
            )
<<<<<<< HEAD
            channels |= Channel.browse(query)
=======
            channels |= channels.browse(query)
        known_channels = channels.browse(known_channel_ids)
        slim_channels, full_channels = (channels - known_channels).partitioned(
            lambda channel: (
                channel.channel_type == "channel"
                and not channel.self_member_id
                and not channel.message_needaction_counter
            ),
        )
        slim_parents = slim_channels.parent_channel_id - channels - known_channels
>>>>>>> feac1d3dfda8 ([PERF] mail: send less channel data in the palette search)
        store = Store()
        store.add(full_channels, "_store_channel_fields").add(channels.self_member_id, ["is_favorite"])
        store.add(slim_channels | slim_parents, "_store_channel_search_fields")
        self._store_search_channels_extra_fields(store, channels)
        request.env["res.partner"]._search_for_channel_invite(store, search_term=term, limit=limit)
        return store

    def _store_search_channels_extra_fields(self, store, channels):
        pass
