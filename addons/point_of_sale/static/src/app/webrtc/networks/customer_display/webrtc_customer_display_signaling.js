import { rpc } from "@web/core/network/rpc";
import { WebRtcSignaling } from "@point_of_sale/app/webrtc/core/network/webrtc_signaling";
import {
    customerDisplayChannel,
    customerDisplaySignalType,
} from "@point_of_sale/app/webrtc/networks/customer_display/webrtc_customer_display_utils";

/**
 * The signaling messages between a terminal and its customer displays. The
 * server sets the `role` of the sender from the route it used: a device
 * ignores the messages of its own role.
 */
export class WebRtcCustomerDisplaySignaling extends WebRtcSignaling {
    configId = null;
    identifier = null;
    accessToken = null;
    role = null;

    start({ configId, identifier, accessToken, role }) {
        Object.assign(this, { configId, identifier, accessToken, role });
        super.start(...arguments);
    }

    getChannel({ accessToken }) {
        return customerDisplayChannel(accessToken);
    }

    getNotificationType({ accessToken, identifier }) {
        return customerDisplaySignalType(accessToken, identifier);
    }

    post(message) {
        if (this.role === "terminal") {
            return rpc("/pos/webrtc/customer_display/signal", {
                config_id: this.configId,
                identifier: this.identifier,
                message,
            });
        }
        return rpc("/pos_customer_display/webrtc/signal", {
            config_id: this.configId,
            identifier: this.identifier,
            access_token: this.accessToken,
            message,
        });
    }

    receive({ role, ...message }) {
        if (role === this.role) {
            return;
        }
        super.receive(message);
    }
}
