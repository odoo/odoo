import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

export function getBgImageURL(el) {
    return getComputedStyle(el).backgroundImage.match(/url\(["']?(.*?)["']?\)/)?.[1];
}

export class BackgroundZoom extends Interaction {
    static selector = ".o_bg_img_opt_zoom";
    dynamicContent = {
        _window: { "t-on-resize.passive": this.throttled(this.updateSize) },
        _root: { "t-att-style": () => ({ "--o-bg-zoom-size": this.size }) },
    };

    setup() {
        this.size = undefined;
    }

    async willStart() {
        this.url = getBgImageURL(this.el);
        if (this.url) {
            const imageEl = new Image();
            imageEl.src = this.url;
            await imageEl.decode().catch(() => {});
            this.imageEl = imageEl;
        }
    }

    start() {
        this.updateSize();
        this.updateContent();
        // Catches height changes from content, carousels or parallax layers.
        const observer = new ResizeObserver(() => {
            this.updateSize();
            this.updateContent();
        });
        observer.observe(this.el);
        this.registerCleanup(() => observer.disconnect());
    }

    updateSize() {
        const { naturalWidth, naturalHeight } = this.imageEl || {};
        if (!naturalWidth || !naturalHeight) {
            return;
        }
        const style = getComputedStyle(this.el);
        // A fixed background ("Fixed" scroll effect) is sized against the
        // viewport. Otherwise use the border box (background-origin:
        // border-box); offset sizes ignore the zoom scroll effects transforms.
        const [width, height] = style.backgroundAttachment.startsWith("fixed")
            ? [document.documentElement.clientWidth, document.documentElement.clientHeight]
            : [this.el.offsetWidth, this.el.offsetHeight];
        const zoom = (parseFloat(style.getPropertyValue("--o-bg-zoom")) || 100) / 100;
        const scale = Math.max(width / naturalWidth, height / naturalHeight) * zoom;
        this.size = `${naturalWidth * scale}px ${naturalHeight * scale}px`;
    }
}

registry.category("public.interactions").add("website.background_zoom", BackgroundZoom);
