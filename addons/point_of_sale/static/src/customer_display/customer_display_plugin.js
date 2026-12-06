import { Plugin, signal } from "@odoo/owl";
import { services } from "@web/core/services";
import { session } from "@web/session";
import { rpc } from "@web/core/network/rpc";
import { getOnNotified, uuidv4 } from "@point_of_sale/utils";
import { logPosMessage } from "@point_of_sale/app/utils/pretty_console_log";

export const CONSOLE_COLOR = "#F5B427";

/**
 * Display half of the customer display: receives the payloads a terminal sends
 * and exposes them to the UI.
 */
export class CustomerDisplayPlugin extends Plugin {
    data = signal({});

    setup() {
        this.deviceId = uuidv4();
        this.currentTheme = new URLSearchParams(location.search).get("theme") || "light";

        this.sendingAction = Promise.resolve();

        // Fallback communication channel used when the system connection is unavailable (e.g., network loss).
        // NOTE: Works only between contexts within the same browser (tabs/windows sharing the same origin).
        this.channel = new BroadcastChannel("UPDATE_CUSTOMER_DISPLAY");
        this.actionChannel = new BroadcastChannel("CUSTOMER_DISPLAY_ACTION");
    }

    /**
     * Sends an action taken by the customer to the terminal, which decides
     * what to do with it.
     *
     * @param {string} type - e.g. `"tip"`, see the terminal's `onAction`
     * @param {Object} data
     */
    sendAction(type, data) {
        // One action at a time, otherwise on a slow network an action can overtake an
        // earlier one (e.g. a Settle arriving before the percentage chosen just before).
        this.sendingAction = this.sendingAction.then(() => this._sendAction(type, data));
        return this.sendingAction;
    }

    async _sendAction(type, data) {
        const message = { type, data };
        try {
            await rpc("/pos_customer_display/action", {
                config_id: session.config_id,
                identifier: session.identifier,
                access_token: session.access_token,
                payload: message,
            });
        } catch (error) {
            logPosMessage(
                "CustomerDisplay",
                "sendAction",
                `Failed to send the ${type} action to the terminal`,
                CONSOLE_COLOR,
                [error]
            );
            this.actionChannel.postMessage(message);
        }
    }

    /**
     * @param {Object} options
     * @param {Object} options.bus - bus service, to receive payloads and pings.
     */
    init({ bus } = {}) {
        const onNotified = getOnNotified(bus, session.access_token);
        onNotified(
            `REGISTER_CUSTOMER_DISPLAY_DEVICE-${session.identifier}`,
            ({ action }) => action === "PING" && this._onPing()
        );

        onNotified(
            `UPDATE_CUSTOMER_DISPLAY-${session.identifier}`,
            this._onDataReceived.bind(this)
        );
        this.channel.onmessage = ({ data }) => this._onDataReceived(data);

        this._announce("ADD");

        // `pagehide` also covers the tab being frozen or closed on mobile.
        window.addEventListener("pagehide", () => this._announce("REMOVE", true));
    }

    _onPing() {
        // The terminal restarted: drop its tip screen, it sends it again if still open.
        if (this.data().tipScreen) {
            this.data.set({ ...this.data(), tipScreen: false });
        }
        this._announce("ADD");
    }

    _announce(action, unloading = false) {
        const params = {
            config_id: session.config_id,
            identifier: session.identifier,
            access_token: session.access_token,
            payload: { device_id: this.deviceId, action },
        };
        const registerRoute = "/pos_customer_display/register-device";
        if (unloading) {
            const data = JSON.stringify({ jsonrpc: "2.0", method: "call", id: 1, params });
            navigator.sendBeacon(registerRoute, new Blob([data], { type: "application/json" }));
            return;
        }
        rpc(registerRoute, params).catch((error) =>
            logPosMessage(
                "CustomerDisplay",
                "announce",
                `Failed to ${action} this customer display`,
                CONSOLE_COLOR,
                [error]
            )
        );
    }

    _onDataReceived(rawData) {
        if (typeof rawData !== "string") {
            return;
        }
        let parsedData;
        try {
            parsedData = JSON.parse(rawData);
        } catch (error) {
            logPosMessage(
                "CustomerDisplayPlugin",
                "_onDataReceived",
                "Failed to parse payload message",
                CONSOLE_COLOR,
                [error]
            );
            return;
        }
        // `clearData`: replace the shown data instead of merging into it.
        const { clearData, ...data } = parsedData;
        this._applyTheme(data.displayTheme);
        this.data.set(clearData ? data : { ...this.data(), ...data });
    }

    _applyTheme(theme) {
        if (!theme || this.currentTheme === theme) {
            return;
        }
        const searchParams = new URLSearchParams(location.search);
        searchParams.set("theme", theme);
        // Reload page to apply the new theme
        location.search = searchParams.toString();
    }
}

services.add(CustomerDisplayPlugin);
