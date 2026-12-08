import { registry } from "@web/core/registry";
import { session } from "@web/session";
import { uuidv4 } from "@point_of_sale/utils";
import { WebRtcNetwork } from "@point_of_sale/app/webrtc/core/network/webrtc_network";
import { WebRtcConfigRelay } from "@point_of_sale/app/webrtc/networks/config/webrtc_config_relay";
import { WebRtcConfigSignaling } from "@point_of_sale/app/webrtc/networks/config/webrtc_config_signaling";

/**
 * The network of the devices of a PoS config, with the messages relayed by the
 * server to the devices WebRTC can't reach.
 */
export class WebRtcConfigNetwork extends WebRtcNetwork {
    static Signaling = WebRtcConfigSignaling;
    static Relay = WebRtcConfigRelay;

    /**
     * A new id for this device. It ends with the tag of the session, so that
     * the server rejects messages sent with this id from another session.
     *
     * @returns {string}
     */
    generateId() {
        return `${uuidv4()}.${session.pos_webrtc_session_tag}`;
    }
}

registry.category("webrtc_networks").add("config", WebRtcConfigNetwork);
