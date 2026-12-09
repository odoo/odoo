import { rpc } from "@web/core/network/rpc";
import { WebRtcRelay } from "@point_of_sale/app/webrtc/core/network/webrtc_relay";
import {
    customerDisplayChannel,
    customerDisplayRelayType,
} from "@point_of_sale/app/webrtc/networks/customer_display/webrtc_customer_display_utils";

/**
 * Messages relayed by the server from a terminal to its customer displays not
 * reached over WebRTC. Only the terminal sends: its route needs a PoS user.
 */
export class WebRtcCustomerDisplayRelay extends WebRtcRelay {
    configId = null;
    identifier = null;

    start({ configId, identifier }) {
        Object.assign(this, { configId, identifier });
        super.start(...arguments);
    }

    getChannel({ accessToken }) {
        return customerDisplayChannel(accessToken);
    }

    getNotificationType({ accessToken, identifier }) {
        return customerDisplayRelayType(accessToken, identifier);
    }

    post(payload) {
        return rpc("/pos/webrtc/customer_display_terminal/relay", {
            config_id: this.configId,
            identifier: this.identifier,
            ...payload,
        });
    }
}
