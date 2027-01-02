import { registry } from "@web/core/registry";
import { BackgroundZoom, getBgImageURL } from "./background_zoom";

const BackgroundZoomEdit = (I) =>
    class extends I {
        shouldStop() {
            if (
                !this.el.isConnected ||
                !this.el.matches(I.selector) ||
                getBgImageURL(this.el) !== this.url
            ) {
                return true;
            }

            if (this.isReady) {
                this.updateSize();
                this.updateContent();
            }
            return false;
        }
    };

registry.category("public.interactions.edit").add("website.background_zoom", {
    Interaction: BackgroundZoom,
    mixin: BackgroundZoomEdit,
});
