import { Plugin, onWillDestroy, usePlugin } from "@odoo/owl";
import { BusPlugin } from "@bus/services/bus_plugin";
import { registry } from "@web/core/registry";
import { services } from "@web/core/services";

/** @typedef {import("@point_of_sale/app/webrtc/core/network/webrtc_network").WebRtcNetwork} WebRtcNetwork */

/**
 * Holds the WebRTC networks by name (`webrtc_networks` registry), each one
 * created on first use and started by the code that has its parameters.
 */
export class WebRtcPlugin extends Plugin {
    bus = usePlugin(BusPlugin);

    setup() {
        /** @type {Map<string, WebRtcNetwork>} */
        this.networks = new Map();
        onWillDestroy(() => {
            for (const network of this.networks.values()) {
                network.destroy();
            }
        });
    }

    /**
     * The network `name`, created on first use.
     *
     * @param {string} name - key in the `webrtc_networks` registry
     * @returns {WebRtcNetwork}
     */
    getNetwork(name) {
        if (!this.networks.has(name)) {
            const Network = registry.category("webrtc_networks").get(name);
            this.networks.set(name, new Network({ bus: this.bus }));
        }
        return this.networks.get(name);
    }
}

services.add(WebRtcPlugin);

/**
 * @param {string} name - key in the `webrtc_networks` registry
 * @returns {WebRtcNetwork}
 */
export function useWebRtc(name) {
    return usePlugin(WebRtcPlugin).getNetwork(name);
}
