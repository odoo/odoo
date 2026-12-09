import { Plugin, onWillDestroy, useListener, usePlugin } from "@odoo/owl";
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
        this.networks = new Map();
        useListener(window, "pagehide", () => this.onPageHide());
        useListener(window, "pageshow", (event) => this.onPageShow(event));
        useListener(document, "visibilitychange", () => this.onVisibilityChange());
        useListener(this.bus, "BUS:DISCONNECT", () => this.onBusDisconnected());
        useListener(this.bus, "BUS:RECONNECT", () => this.onBusConnected());
        useListener(this.bus, "BUS:CONNECT", () => this.onBusConnected());
        onWillDestroy(() => this.networks.forEach((network) => network.destroy()));
    }

    onPageHide() {
        this.networks.forEach((network) => network.onPageHide());
    }

    onPageShow(event) {
        this.networks.forEach((network) => network.onPageShow(event));
    }

    onVisibilityChange() {
        this.networks.forEach((network) => network.onVisibilityChange());
    }

    onBusDisconnected() {
        this.networks.forEach((network) => network.onBusDisconnected());
    }

    onBusConnected() {
        this.networks.forEach((network) => network.onBusConnected());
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
