# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging

from odoo import models
from odoo.http import request
from odoo.http.session import check
from odoo.tools.misc import OrderedSet

from odoo.addons.bus.bus_dispatcher import INTERNAL_CHANNEL, dispatch
from odoo.addons.bus.models.bus import channel_with_db
from odoo.addons.bus.tools.notifications import json_dump
from odoo.addons.bus.websocket import wsrequest

_logger = logging.getLogger(__name__)


class IrWebsocket(models.AbstractModel):
    _name = 'ir.websocket'
    _description = 'websocket message handling'

    def _build_bus_channel_list(self, channels):
        """
            Return the list of channels to subscribe to. Override this
            method to add channels in addition to the ones the client
            sent.

            :param channels: The channel list sent by the client.
        """
        req = request or wsrequest
        channels.append('broadcast')
        channels.extend(self.env.user.all_group_ids)
        if req.session.uid:
            channels.append(self.env.user.partner_id)
            channels.append(self.env.user)
        return channels

    def _serve_ir_websocket(self, event_name, data):
        """Process websocket events.
        Modules can override this method to handle their own events. But overriding this method is
        not recommended and should be carefully considered, because at the time of writing this
        message, Odoo.sh does not use this method. Each new event should have a corresponding http
        route and Odoo.sh infrastructure should be updated to reflect it. On top of that, the
        event processing is very time, ressource and error sensitive."""

    def _prepare_subscribe_data(self, channels, last):
        """
        Parse the data sent by the client and return the list of channels
        and the last known notification id. This will be used both by the
        websocket controller and the websocket request class when the
        `subscribe` event is received.

        :param typing.List[str] channels: List of channels to subscribe to sent
            by the client.
        :param int last: Last known notification sent by the client.

        :return:
            A dict containing the following keys:
            - channels (set of str): The list of channels to subscribe to.
            - last (int): The last known notification id.

        :raise ValueError: If the list of channels is not a list of strings.
        """
        if not all(isinstance(c, str) for c in channels):
            e = "bus.Bus only string channels are allowed."
            raise ValueError(e)
        # sudo - bus.bus: reading non-sensitive last bus id.
        bus_last_id = self.env["bus.bus"].sudo()._bus_last_id()
        if not isinstance(last, int) or isinstance(last, bool):
            _logger.warning(
                "Missing or invalid last_id provided on subscribe: notifications created between "
                "the data fetch and the first subscription may be missed. Pass the `last_id` "
                "of the time the data was collected to avoid this gap. See `_get_bus_session_info`",
            )
            last = bus_last_id
        elif last > bus_last_id:
            last = bus_last_id
        channels = OrderedSet(
            channel_with_db(self.env.cr.dbname, c)
            for c in self._build_bus_channel_list(list(channels))
        )
        # Read by the dispatcher only: its rows hold the changes of every user.
        channels.discard(channel_with_db(self.env.cr.dbname, INTERNAL_CHANNEL))
        return {
            "channels": channels,
            "last": last,
        }

    def _subscribe(self, og_data):
        data = self._prepare_subscribe_data(og_data["channels"], og_data["last"])
        # sudo - bus.bus: checking if last received notification still exists is acceptable.
        if og_data["check_outdated"] and not self.env["bus.bus"].sudo().search(
            [("id", "=", og_data["last"])],
        ):
            wsrequest.ws.send_worker_internal_message("bus/subscription_outdated")
        if og_data["last"] != data["last"]:
            # Last was outdated, ask the worker to update its local state to the last
            # known server id.
            wsrequest.ws.send_worker_internal_message("bus/last_id_reset", data["last"])
        changes_seen = self._get_subscription_changes_seen(data["last"])
        dispatch.subscribe(data["channels"], data["last"], wsrequest.ws, changes_seen)

    def _get_subscription_changes_seen(self, last: int) -> tuple[int, frozenset[int]]:
        """Return the subscription changes this transaction sees, as the channels were
        read in it: all up to an id, and the ids above it."""
        # The older ones are all committed, see ``ChannelTopic._history``.
        seen_until = dispatch.changes_last_fetched_id(self.env.cr.dbname)
        if seen_until is None:
            seen_until = last
        # sudo - bus.bus: reading the ids of the subscription changes is acceptable.
        seen = self.env["bus.bus"].sudo().search([
            ("channel", "=", json_dump(channel_with_db(self.env.cr.dbname, INTERNAL_CHANNEL))),
            ("id", ">", seen_until),
        ])
        return seen_until, frozenset(seen.ids)

    def _on_websocket_closed(self, cookies):
        """Function invoked upon WebSocket termination.
        Modules can override this method to add custom behavior."""

    @classmethod
    def _authenticate(cls):
        if wsrequest.session.uid is not None:
            check(wsrequest.session, wsrequest)
        else:
            public_user = wsrequest.env.ref('base.public_user')
            wsrequest.update_env(user=public_user.id)
