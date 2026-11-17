import { usePlugin } from "@odoo/owl";
import { uniqueId } from "@web/core/utils/functions";
import { LocalOverlayContainerPlugin } from "../local_overlay_container";
import { Plugin, shared } from "../plugin";

/**
 * This plugins provides a way to create a "local" overlays so that their
 * visibility is relative to the overflow of their ancestors.
 */
export class LocalOverlayPlugin extends Plugin {
    static id = "localOverlay";
    static shared = shared(["makeLocalOverlay", "createElement", "addLocalOverlay"]);

    setup() {
        this.localOverlayContainerPlugin = usePlugin(LocalOverlayContainerPlugin);
        this.localOverlayContainer = this.localOverlayContainerPlugin.localOverlayRef();
        this.localOverlays = new Set();
        this.localOverlayPrefix = uniqueId("local_overlay");
        // Lets destroy() remove the local overlays this editor still shows.
        this.localOverlayCleanups = new Set();
    }

    /**
     * Make a local container to organise floating elements inside it's own
     * box and z-index isolation.
     *
     * @param {string} containerId An id to add to the container in order to make
     *              the container more visible in the devtool and potentially
     *              add css rules for the container and it's children.
     */
    makeLocalOverlay(containerId) {
        const container = this.document.createElement("div");
        container.className = `oe-local-overlay`;
        container.setAttribute("data-oe-local-overlay-id", containerId);
        if (this.localOverlayContainer) {
            this.localOverlayContainer.append(container);
            this.localOverlays.add(container);
        }
        return container;
    }

    createElement(tagName, options) {
        const document = this.localOverlayContainer?.ownerDocument ?? window.document;
        return document.createElement(tagName, options);
    }

    /**
     * Render a component in its own local overlay. It is removed by the
     * `remove` method of the returned handle, or when the editor is destroyed.
     * Local overlays start at the top left corner of their container, so their
     * content is positioned from the `getLocalOverlayContainerRect` method of
     * the handle.
     *
     * @param {string} localOverlayId set as `data-oe-local-overlay-id` on the local overlay
     * @param {typeof import("@odoo/owl").Component} Component
     * @param {Object} [props]
     * @returns {{ remove: () => void, getLocalOverlayContainerRect: () => DOMRect }}
     */
    addLocalOverlay(localOverlayId, Component, props) {
        const localOverlayContainerPlugin = this.localOverlayContainerPlugin;
        // Same localOverlayId, same key: removing and adding a local overlay
        // again updates its component instead of mounting a new one.
        const removeLocalOverlay = localOverlayContainerPlugin.add({
            key: `${this.localOverlayPrefix}_${localOverlayId}`,
            localOverlayId,
            Component,
            props,
        });
        const remove = () => {
            removeLocalOverlay();
            this.localOverlayCleanups.delete(remove);
        };
        this.localOverlayCleanups.add(remove);
        return {
            remove,
            // An empty rect once the container is unmounted, like a removed element.
            getLocalOverlayContainerRect: () =>
                localOverlayContainerPlugin.localOverlayRef()?.getBoundingClientRect() ??
                new DOMRect(),
        };
    }

    destroy() {
        for (const container of this.localOverlays) {
            container.remove();
        }
        this.localOverlays.clear();
        for (const localOverlayCleanup of this.localOverlayCleanups) {
            localOverlayCleanup();
        }
        super.destroy();
    }
}
