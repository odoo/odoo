import { rpc } from "@web/core/network/rpc";
import { WebRtcRelay } from "@point_of_sale/app/webrtc/core/network/webrtc_relay";
import {
    configChannel,
    configRelayType,
} from "@point_of_sale/app/webrtc/networks/config/webrtc_config_utils";

/**
 * Messages relayed by the server to the devices of a config.
 */
export class WebRtcConfigRelay extends WebRtcRelay {
    configId = null;

    start({ configId }) {
        this.configId = configId;
        super.start(...arguments);
    }

    getChannel({ configId }) {
        return configChannel(configId);
    }

    getNotificationType({ configId }) {
        return configRelayType(configId);
    }

    post(payload) {
        return rpc("/pos/webrtc/config/relay", { config_id: this.configId, ...payload });
    }
}
