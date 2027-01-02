import { Component, Plugin, Resource, signal, t, usePlugin } from "@odoo/owl";
import { ErrorHandler } from "@web/core/utils/components";

/**
 * The local overlays of a LocalOverlayContainer. The component rendering the
 * container provides it with `providePlugins([LocalOverlayContainerPlugin])`.
 */
export class LocalOverlayContainerPlugin extends Plugin {
    localOverlayRef = signal.ref();
    localOverlays = new Resource({
        name: "localOverlays",
        validation: t.object({
            key: t.string(),
            localOverlayId: t.string(),
            Component: t.component(),
            props: t.object().optional(),
        }),
    });

    add(localOverlay) {
        this.localOverlays.add(localOverlay);
        return () => this.localOverlays.delete(localOverlay);
    }
}

/**
 * Renders each local overlay of the LocalOverlayContainerPlugin.
 */
export class LocalOverlayContainer extends Component {
    static template = "html_editor.LocalOverlayContainer";
    static components = { ErrorHandler };

    localOverlayContainerPlugin = usePlugin(LocalOverlayContainerPlugin);

    handleComponentError(error, localOverlay) {
        // remove the faulty component and rerender without it
        this.localOverlayContainerPlugin.localOverlays.delete(localOverlay);
        /**
         * we rethrow the error to notify the user something bad happened.
         * We do it after a tick to make sure owl can properly finish its
         * rendering
         */
        Promise.resolve().then(() => {
            throw error;
        });
    }
}
