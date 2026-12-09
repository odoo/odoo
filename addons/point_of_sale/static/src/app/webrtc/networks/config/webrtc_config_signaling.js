import { rpc } from "@web/core/network/rpc";
import { WebRtcSignaling } from "@point_of_sale/app/webrtc/core/network/webrtc_signaling";
import {
    configChannel,
    configSignalType,
} from "@point_of_sale/app/webrtc/networks/config/webrtc_config_utils";

/**
 * The signaling messages between the devices of a config.
 */
export class WebRtcConfigSignaling extends WebRtcSignaling {
    configId = null;

    start({ configId }) {
        this.configId = configId;
        super.start(...arguments);
    }

    getChannel({ configId }) {
        return configChannel(configId);
    }

    getNotificationType({ configId }) {
        return configSignalType(configId);
    }

    post(message) {
        return rpc("/pos/webrtc/config/signal", { config_id: this.configId, message });
    }
}
