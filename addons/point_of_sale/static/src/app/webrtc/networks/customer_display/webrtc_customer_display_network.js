import { registry } from "@web/core/registry";
import { session } from "@web/session";
import { uuidv4 } from "@point_of_sale/utils";
import { WebRtcNetwork } from "@point_of_sale/app/webrtc/core/network/webrtc_network";
import { WebRtcCustomerDisplayRelay } from "@point_of_sale/app/webrtc/networks/customer_display/webrtc_customer_display_relay";
import { WebRtcCustomerDisplaySignaling } from "@point_of_sale/app/webrtc/networks/customer_display/webrtc_customer_display_signaling";

/**
 * The network of a terminal and its customer displays: the terminal connects
 * to each display, the displays don't connect to each other. One subclass per
 * role.
 */
export class WebRtcCustomerDisplayNetwork extends WebRtcNetwork {
    static Signaling = WebRtcCustomerDisplaySignaling;
    static Relay = WebRtcCustomerDisplayRelay;
    static role = null;

    start(params) {
        super.start({ ...params, role: this.constructor.role });
    }
}

/**
 * The terminal's side: a display heard from, or whose channel opens, gets
 * the current payload.
 */
export class WebRtcCustomerDisplayTerminalNetwork extends WebRtcCustomerDisplayNetwork {
    static role = "terminal";

    generateId() {
        return `${uuidv4()}.${session.pos_webrtc_session_tag}`;
    }

    start({ onDisplayNeedsUpdate, ...params }) {
        this.onDisplayNeedsUpdate = onDisplayNeedsUpdate;
        super.start(params);
    }

    onPeerOpen(peer) {
        super.onPeerOpen(peer);
        this.onDisplayNeedsUpdate();
    }

    onUnreachable(peerId) {
        super.onUnreachable(peerId);
        this.onDisplayNeedsUpdate();
    }
}

/**
 * The display's side.
 */
export class WebRtcCustomerDisplayScreenNetwork extends WebRtcCustomerDisplayNetwork {
    static role = "customer_display";
}

registry
    .category("webrtc_networks")
    .add("customer_display_terminal", WebRtcCustomerDisplayTerminalNetwork)
    .add("customer_display", WebRtcCustomerDisplayScreenNetwork);
