import { Plugin, signal } from "@odoo/owl";
import { services } from "@web/core/services";
import { session } from "@web/session";
import { useWebRtc } from "@point_of_sale/app/webrtc/webrtc_plugin";

/**
 * Display half of the customer display: receives the payloads its terminal
 * sends (over WebRTC or through the server) and exposes them to the UI.
 */
export class CustomerDisplayPlugin extends Plugin {
    data = signal({});
    network = useWebRtc("customer_display");

    setup() {
        this.currentTheme = new URLSearchParams(location.search).get("theme") || "light";
        this.lastUpdate = { from: null, sequence: 0 };
    }

    /**
     * Joins the network of the terminal of this display.
     */
    init() {
        if (this.initialized) {
            return;
        }
        this.initialized = true;
        this.network.addMessageHandler("customer_display_update", (message, from) =>
            this._onUpdateMessage(message, from)
        );
        this.network.start({
            configId: session.config_id,
            identifier: session.identifier,
            accessToken: session.access_token,
        });
    }

    /**
     * Applies an update from the terminal `from`, unless not newer than the
     * last one applied from it (e.g. a relayed copy after the WebRTC one).
     *
     * @param {Object} message
     * @param {Object} message.payload
     * @param {number} message.sequence - number of the update, per sender
     * @param {string} from
     */
    _onUpdateMessage({ payload, sequence }, from) {
        if (!Number.isInteger(sequence) || typeof payload !== "object" || payload === null) {
            const sender = this.network.logger.shortId(from);
            this.network.logger.log("message", `ignored invalid update from ${sender}`, from);
            return;
        }
        if (from === this.lastUpdate.from && sequence <= this.lastUpdate.sequence) {
            return;
        }
        this.lastUpdate = { from, sequence };
        this._onDataReceived(payload);
    }

    _onDataReceived(payload) {
        if (payload.clearData) {
            this.data.set({});
            return;
        }
        this._applyTheme(payload.displayTheme);
        this.data.set({ ...this.data(), ...payload });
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
