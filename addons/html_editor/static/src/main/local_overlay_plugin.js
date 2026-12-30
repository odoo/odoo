import { Component, providePlugins, t, usePlugin, useProps, xml } from "@odoo/owl";
import { uniqueId } from "@web/core/utils/functions";
import { useRootCreator } from "@web/core/utils/hooks";
import { LocalOverlayContainer, LocalOverlayContainerPlugin } from "../local_overlay_container";
import { Plugin, shared } from "../plugin";

/**
 * Renders the local overlays of the iframe, apart from the ones of the host.
 */
class IframeLocalOverlayContainer extends Component {
    static template = xml`<LocalOverlayContainer/>`;
    static components = { LocalOverlayContainer };
    props = useProps({ onLoad: t.function() });

    setup() {
        providePlugins([LocalOverlayContainerPlugin]);
        this.props.onLoad(usePlugin(LocalOverlayContainerPlugin));
    }
}

/**
 * This plugins provides a way to create a "local" overlays so that their
 * visibility is relative to the overflow of their ancestors.
 */
export class LocalOverlayPlugin extends Plugin {
    static id = "localOverlay";
    static shared = shared(["makeLocalOverlay", "createElement", "addLocalOverlay"]);

    // Mounts the local overlay container of the iframe.
    createRoot = useRootCreator();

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
     * @param {Object} [options]
     * @param {boolean} [options.renderInsideIframe] render it in `this.document.body`
     *        so that it scrolls with the page (e.g. inside the website iframe).
     *        The container is mounted on the next animation frame, so
     *        `getLocalOverlayContainerRect` is available from then on.
     * @returns {{ remove: () => void, getLocalOverlayContainerRect: () => DOMRect }}
     */
    addLocalOverlay(localOverlayId, Component, props, { renderInsideIframe = false } = {}) {
        const localOverlayContainerPlugin = renderInsideIframe
            ? this.getIframeLocalOverlayContainerPlugin()
            : this.localOverlayContainerPlugin;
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

    /**
     * The local overlay container of the iframe is mounted at the end of its
     * body, for the first local overlay that needs it.
     *
     * @returns {LocalOverlayContainerPlugin}
     */
    getIframeLocalOverlayContainerPlugin() {
        if (!this.iframeLocalOverlayContainerPlugin) {
            // Lets destroy() remove this container.
            this.iframeLocalOverlayRoot = this.createRoot(IframeLocalOverlayContainer, {
                props: {
                    onLoad: (localOverlayContainerPlugin) => {
                        this.iframeLocalOverlayContainerPlugin = localOverlayContainerPlugin;
                    },
                },
            });
            this.iframeLocalOverlayRoot.mount(this.document.body);
        }
        return this.iframeLocalOverlayContainerPlugin;
    }

    destroy() {
        for (const container of this.localOverlays) {
            container.remove();
        }
        this.localOverlays.clear();
        for (const localOverlayCleanup of this.localOverlayCleanups) {
            localOverlayCleanup();
        }
        this.iframeLocalOverlayRoot?.destroy();
        super.destroy();
    }
}
