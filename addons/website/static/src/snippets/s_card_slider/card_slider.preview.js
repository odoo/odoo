import { CardSlider } from "@website/snippets/s_card_slider/card_slider";
import { registry } from "@web/core/registry";

const CardSliderPreview = (I) =>
    class extends I {
        dynamicSelectors = {
            _snippetPreviewWrapEl: () => this.el.closest(".o_snippet_preview_wrap"),
        };
        dynamicContent = {
            ...this.dynamicContent,
            // Bind events to the entire preview wrap. This ensures events
            // trigger when hovering anywhere on the snippet, even though the
            // preview containers are `inert`.
            _snippetPreviewWrapEl: {
                "t-on-mouseenter": this.mouseEnter,
                "t-on-mouseleave": this.mouseLeave,
                "t-on-focusin": this.mouseEnter,
                "t-on-focusout": this.mouseLeave,
            },
        };

        /**
         * Starts sliding the cards when the mouse/focus enters the element.
         */
        mouseEnter() {
            if (this.slideInterval) {
                return;
            }
            this.slideInterval = this.setSafeInterval(() => this.slide(1), 1000);
        }

        /**
         * Stops sliding and goes back to the first card when the mouse/focus
         * leaves the element.
         */
        mouseLeave() {
            clearInterval(this.slideInterval);
            this.slideInterval = null;
            this.innerEl.scrollTo({ left: 0 });
        }
    };

registry.category("public.interactions.preview").add("website.card_slider", {
    Interaction: CardSlider,
    mixin: CardSliderPreview,
});
