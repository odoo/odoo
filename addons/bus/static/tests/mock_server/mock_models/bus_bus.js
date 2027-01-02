import { getWebSocketWorker } from "@bus/../tests/mock_websocket";
import { models } from "@web/../tests/web_test_helpers";

export class BusBus extends models.Model {
    _name = "bus.bus";

    /** @type {Record<number, string[]>} */
    channelsByUser = {};
    lastBusNotificationId = 0;
    /** @type {{ id: number, target: any, message: any }[]} */
    busNotifications = [];

    /**
     * @param {models.Model | string} channel
     * @param {string} notificationType
     * @param {any} message
     */
    _sendone(channel, notificationType, message) {
        return this._sendmany([[channel, notificationType, message]]);
    }

    /** @param {[models.Model | string, string, any][]} notifications */
    _sendmany(notifications) {
        if (!notifications.length) {
            return;
        }
        const values = notifications.map(([target, type, payload]) => ({
            id: ++this.lastBusNotificationId,
            target,
            message: { payload: JSON.parse(JSON.stringify(payload)), type },
        }));
        this.busNotifications.push(...values);
        // As the real bus, only deliver to a subscribed worker; it gets the
        // others on subscribe (see `_replayNotifications`).
        if (getWebSocketWorker()?.isSubscribed) {
            this._deliverNotifications(values);
        }
        return this.lastBusNotificationId;
    }

    /**
     * Deliver the notifications after `last` to the worker, as the server does
     * when it receives a subscription.
     *
     * @param {number} last
     */
    _replayNotifications(last) {
        if (typeof last !== "number") {
            return;
        }
        this._deliverNotifications(this.busNotifications.filter(({ id }) => id > last));
    }

    /** @param {{ id: number, target: any, message: any }[]} values */
    _deliverNotifications(values) {
        /** @type {import("mock_models").IrWebSocket} */
        const IrWebSocket = this.env["ir.websocket"];

        const authenticatedUserId =
            "res.users" in this.env
                ? this.env.cookie.get("authenticated_user_sid") ?? this.env.uid
                : null;
        const channels = [
            ...IrWebSocket._build_bus_channel_list(this.channelsByUser[authenticatedUserId] || []),
        ];
        values = values.filter(({ target }) =>
            channels.some((channel) => {
                if (typeof target === "string") {
                    return channel === target;
                }
                if (Array.isArray(target) && Array.isArray(channel)) {
                    const [target0, target1] = target;
                    const [channel0, channel1] = channel;
                    return (
                        channel0?._name === target0?.model &&
                        channel0?.id === target0?.id &&
                        channel1 === target1
                    );
                }
                return channel?._name === target?.model && channel?.id === target?.id;
            })
        );
        if (values.length === 0) {
            return;
        }
        getWebSocketWorker()._onWebsocketMessage(
            new MessageEvent("message", {
                data: JSON.stringify(values.map(({ id, message }) => ({ id, message }))),
            })
        );
    }

    /**
     * Close the current websocket with the given reason and code.
     *
     * @param {number} closeCode the code to close the connection with.
     * @param {string} [reason] the reason to close the connection with.
     */
    _simulateDisconnection(closeCode, reason) {
        getWebSocketWorker().websocket.close(closeCode, reason);
    }
}
