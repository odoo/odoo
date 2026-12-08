import { rpc } from "@web/core/network/rpc";
import { WebRtcSignaling } from "@point_of_sale/app/webrtc/core/network/webrtc_signaling";
import {
    webrtcChannel,
    webrtcSignalType,
} from "@point_of_sale/app/webrtc/networks/config/webrtc_config_utils";

/**
 * The signaling messages between the devices of a config.
 */
export class WebRtcConfigSignaling extends WebRtcSignaling {
    configId = null;

    /**
     * @param {Object} params
     * @param {number} params.configId
     */
    start({ configId }) {
        this.configId = configId;
        super.start(...arguments);
    }

    getChannel({ configId }) {
        return webrtcChannel(configId);
    }

    getNotificationType({ configId }) {
        return webrtcSignalType(configId);
    }

    post(message) {
        return rpc("/pos/webrtc/signal", { config_id: this.configId, message });
    }
}
