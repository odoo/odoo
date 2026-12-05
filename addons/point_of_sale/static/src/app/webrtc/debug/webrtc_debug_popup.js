import { Component, proxy, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { LOG_TYPES } from "@point_of_sale/app/webrtc/logs/webrtc_logger";
import { useWebRtc } from "@point_of_sale/app/webrtc/webrtc_plugin";

// Badge of each peer state
const STATE_BADGES = {
    connected: "text-bg-success",
    connecting: "text-bg-info",
    disconnected: "text-bg-warning",
    reconnecting: "text-bg-warning",
    failed: "text-bg-danger",
    closed: "text-bg-danger",
};

export class WebRtcDebugPopup extends Component {
    static template = "point_of_sale.WebRtcDebugPopup";
    static components = { Dialog };
    props = useProps({
        close: t.function().optional(),
    });

    setup() {
        this.pos = usePos();
        this.webrtc = useWebRtc();
        this.logger = this.webrtc.logger;
        this.logTypes = Object.keys(LOG_TYPES);
        this.state = proxy({ tab: "actions", enabled: this.webrtc.isEnabled() });
    }

    get peers() {
        return [...this.webrtc.peerStates().entries()].map(([id, state]) => ({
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
        this.webrtc.broadcast({ type: "text", text: "Hi" }, { relay: false });
    }

    announce() {
        this.webrtc.announcer.tryAnnounce();
    }

    setEnabled(enabled) {
        this.webrtc.setEnabled(enabled);
        this.state.enabled = enabled;
    }

    refreshPage() {
        window.location.reload();
    }
}
