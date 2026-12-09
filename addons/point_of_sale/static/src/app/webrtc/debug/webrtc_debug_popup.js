import { Component, proxy, t, usePlugin, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { LOG_TYPES } from "@point_of_sale/app/webrtc/logs/webrtc_logger";
import { WebRtcPlugin } from "@point_of_sale/app/webrtc/webrtc_plugin";

// Badge of each peer state
const STATE_BADGES = {
    connected: "text-bg-success",
    connecting: "text-bg-info",
    disconnected: "text-bg-warning",
    reconnecting: "text-bg-warning",
    failed: "text-bg-danger",
    closed: "text-bg-danger",
};

/**
 * Dialog showing the peers and logs of each WebRTC network, with test actions.
 */
export class WebRtcDebugPopup extends Component {
    static template = "point_of_sale.WebRtcDebugPopup";
    static components = { Dialog };
    props = useProps({
        close: t.function().optional(),
    });

    setup() {
        this.pos = usePos();
        this.webrtc = usePlugin(WebRtcPlugin);
        this.logTypes = Object.keys(LOG_TYPES);
        const networkName = this.networkNames.includes("config") ? "config" : this.networkNames[0];
        this.state = proxy({ tab: "actions", networkName });
    }

    get networkNames() {
        return [...this.webrtc.networks.keys()];
    }

    get network() {
        return this.webrtc.networks.get(this.state.networkName);
    }

    get logger() {
        return this.network.logger;
    }

    get peers() {
        return [...this.network.peerStates().entries()].map(([id, state]) => ({
            id,
            state,
            badgeClass: STATE_BADGES[state] || "text-bg-secondary",
        }));
    }

    logBadgeClass(type) {
        return `text-bg-${LOG_TYPES[type].badge}`;
    }

    formatTime(time) {
        return time.toLocaleTimeString([], { hour12: false });
    }

    broadcastHi() {
        this.network.broadcast({ type: "text", text: "Hi" }, { relay: false });
    }

    announce() {
        this.network.announcer.tryAnnounce();
    }

    refreshPage() {
        window.location.reload();
    }
}
