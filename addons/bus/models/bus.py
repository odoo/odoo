import datetime
import logging
import math
import os
from collections.abc import Iterable

import odoo
from odoo import api, fields, models
from odoo.tools import SQL, config
from odoo.tools.misc import OrderedSet

from ..bus_dispatcher import INTERNAL_CHANNEL
from ..tools.notifications import fetch_bus_notifications, json_dump

_logger = logging.getLogger(__name__)

DEFAULT_GC_RETENTION_SECONDS = 60 * 60 * 24  # 24 hours

# custom function to call instead of default PostgreSQL's `pg_notify`
ODOO_NOTIFY_FUNCTION = os.getenv('ODOO_NOTIFY_FUNCTION', 'pg_notify')


def get_notify_payload_max_length(default=8000):
    try:
        length = int(os.environ.get('ODOO_NOTIFY_PAYLOAD_MAX_LENGTH', default))
    except ValueError:
        _logger.warning("ODOO_NOTIFY_PAYLOAD_MAX_LENGTH has to be an integer, "
                        "defaulting to %d bytes", default)
        length = default
    return length


# max length in bytes for the NOTIFY query payload
NOTIFY_PAYLOAD_MAX_LENGTH = get_notify_payload_max_length()
# Sentinel used by `_prepare_payload` to indicate the notification
# creation should be aborted.
SKIP_NOTIFICATION = object()


# ---------------------------------------------------------
# Bus
# ---------------------------------------------------------
def channel_with_db(dbname, channel):
    if isinstance(channel, models.Model):
        return (dbname, channel._name, channel.id)
    if isinstance(channel, tuple) and len(channel) == 2 and isinstance(channel[0], models.Model):
        return (dbname, channel[0]._name, channel[0].id, channel[1])
    if isinstance(channel, str):
        return (dbname, channel)
    return channel


def get_notify_payloads(channels):
    """
    Generates the json payloads for the imbus NOTIFY.
    Splits recursively payloads that are too large.

    :param list channels:
    :return: list of payloads of json dumps
    :rtype: list[str]
    """
    if not channels:
        return []
    payload = json_dump(channels)
    if len(channels) == 1 or len(payload.encode()) < NOTIFY_PAYLOAD_MAX_LENGTH:
        return [payload]
    else:
        pivot = math.ceil(len(channels) / 2)
        return (get_notify_payloads(channels[:pivot]) +
                get_notify_payloads(channels[pivot:]))


class BusBus(models.Model):
    _name = 'bus.bus'

    _description = 'Communication Bus'

    channel = fields.Char('Channel')
    message = fields.Char('Message')
    create_date = fields.Datetime(index=True)

    @api.autovacuum
    def _gc_messages(self):
        gc_retention_seconds = self.env["ir.config_parameter"].sudo().get_int(
            "bus.gc_retention_seconds", DEFAULT_GC_RETENTION_SECONDS
        )
        timeout_ago = fields.Datetime.now() - datetime.timedelta(seconds=gc_retention_seconds)
        # Direct SQL to avoid ORM overhead; this way we can delete millions of rows quickly.
        # This is a low-level table with no expected references, and doing this avoids
        # the need to split or reschedule this GC job.
        self.env.cr.execute("DELETE FROM bus_bus WHERE create_date < %s", (timeout_ago,))

    @api.model
    def _sendone(self, target, notification_type, message):
        """Low-level method to send ``notification_type`` and ``message`` to ``target``.

        Using ``_bus_send()`` from ``bus.listener.mixin`` is recommended for simplicity and
        security.

        When using ``_sendone`` directly, ``target`` (if str) should not be guessable by an
        attacker.
        """
        self._ensure_hooks()
        channel = channel_with_db(self.env.cr.dbname, target)
        if isinstance(channel, tuple) and len(channel) == 3 and channel[1] == "res.partner":
            _logger.warning(
                "Sending bus notifications on res.partner records is deprecated."
                " Partners do not receive notifications unless they have dedicated user(s)."
                " So please send on the expected res.users instead.",
            )
        self.env.cr.precommit.data["bus.bus.values"].append((channel, notification_type, message))

    def _update_subscriptions(
        self,
        subscribers: models.BaseModel,
        channels: Iterable[models.BaseModel | tuple[models.BaseModel, str]],
        *,
        join: bool,
    ) -> None:
        """Make the websockets listening to the ``subscribers`` records join or leave
        ``channels``."""
        if not subscribers or not channels:
            return
        # Both sides must be channels the bus uses. A record that forwards its
        # notifications, e.g. a partner to its users, is not: joining it would listen to
        # a channel nobody sends to, and its websockets would never be found. Use its
        # `_bus_channels()` instead.
        for records in (subscribers, *(c[0] if isinstance(c, tuple) else c for c in channels)):
            assert records._bus_channels() == records, f"{records} is not a bus channel"
        self._ensure_hooks()
        self.env.cr.precommit.data["bus.bus.subscriptions"].append({
            "model": subscribers._name,
            "ids": sorted(subscribers.ids),
            "channels": [channel_with_db(self.env.cr.dbname, channel) for channel in channels],
            "join": join,
        })

    def _prepare_payload(self, payload):
        """Compute and return the final payload for a bus notification. This method is
        called **just before sending the notification**, allowing deferred computation.
        Return the `SKIP_NOTIFICATION` sentinel to cancel the creation of the notification.
        """
        return payload

    def _ensure_hooks(self):
        if "bus.bus.values" not in self.env.cr.precommit.data:
            self.env.cr.precommit.data["bus.bus.values"] = []
            self.env.cr.precommit.data["bus.bus.subscriptions"] = []

            @self.env.cr.precommit.add
            def create_bus():
                values = []
                channels = OrderedSet()
                notifications = self.env.cr.precommit.data.pop("bus.bus.values")
                if subscriptions := self.env.cr.precommit.data.pop("bus.bus.subscriptions"):
                    # First, so that a channel joined here gets this transaction's
                    # notifications: the join fetches from this row's id on.
                    notifications.insert(0, (
                        channel_with_db(self.env.cr.dbname, INTERNAL_CHANNEL),
                        "bus/subscriptions",
                        subscriptions,
                    ))
                for channel, type_, payload in notifications:
                    formatted_payload = self._prepare_payload(payload)
                    if formatted_payload is SKIP_NOTIFICATION:
                        continue
                    values.append({
                        "channel": json_dump(channel),
                        "message": json_dump({"type": type_, "payload": formatted_payload}),
                    })
                    channels.add(channel)
                if values:
                    self.sudo().create(values)
                    self._ensure_notify_hook(channels)

    def _ensure_notify_hook(self, channels):
        """Notify the given channels once the rows are committed. Called from the precommit
        hook, so that a payload skipped at that point does not notify a channel that has
        nothing to fetch."""
        if "bus.bus.channels" in self.env.cr.postcommit.data:
            self.env.cr.postcommit.data["bus.bus.channels"].update(channels)
        else:
            self.env.cr.postcommit.data["bus.bus.channels"] = OrderedSet(channels)

            # We have to wait until the notifications are commited in database.
            # When calling `NOTIFY imbus`, notifications will be fetched in the
            # bus table. If the transaction is not commited yet, there will be
            # nothing to fetch, and the websocket will return no notification.
            @self.env.cr.postcommit.add
            def notify():
                payloads = get_notify_payloads(
                    list(self.env.cr.postcommit.data.pop("bus.bus.channels"))
                )
                if len(payloads) > 1:
                    _logger.info(
                        "The imbus notification payload was too large, it's been split into %d payloads.",
                        len(payloads),
                    )
                with odoo.sql_db.db_connect(config['db_system']).cursor() as cr:
                    for payload in payloads:
                        cr.execute(
                            SQL(
                                "SELECT %s('imbus', %s)",
                                SQL.identifier(ODOO_NOTIFY_FUNCTION),
                                payload,
                            )
                        )

    @api.model
    def _poll(self, channels, last=0, ignore_ids=None):
        notifications_by_channel = fetch_bus_notifications(
            self.env.cr, {last: list(channels)}, ignore_ids
        )
        return sorted(
            (notif for notifs in notifications_by_channel.values() for notif in notifs),
            key=lambda notif: notif["id"],
        )

    def _bus_last_id(self):
        last = self.env['bus.bus'].search([], order='id desc', limit=1)
        return last.id if last else 0
