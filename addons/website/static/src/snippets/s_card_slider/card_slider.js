import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

export class CardSlider extends Interaction {
    static selector = ".s_card_slider";
    dynamicContent = {
        // Hide the arrows when all the items fit in a single slide.
        ".s_card_slider_arrows_wrapper": {
            "t-att-class": () => ({ "d-none": !this.isScrollable() }),
        },
        // Disable the arrows at the ends, unless looping.
        ".s_card_slider_arrow_prev": {
            "t-on-click": () => this.slide(-1),
            "t-att-disabled": () => this.isPrevDisabled(),
            "t-att-class": () => ({ "opacity-25": this.isPrevDisabled() }),
        },
        ".s_card_slider_arrow_next": {
            "t-on-click": () => this.slide(1),
            "t-att-disabled": () => this.isNextDisabled(),
            "t-att-class": () => ({ "opacity-25": this.isNextDisabled() }),
        },
        // Refresh the arrows state on scroll and resize.
        ".s_card_slider_inner": { "t-on-scroll": this.throttled(() => {}) },
        _window: { "t-on-resize": this.throttled(() => {}) },
    };

    setup() {
        this.innerEl = this.el.querySelector(".s_card_slider_inner");
    }

    /**
     * Scrolls by one item, looping at both ends if enabled.
     *
     * @param {Number} direction 1 for next, -1 for previous
     */
    slide(direction) {
        const itemEl = this.innerEl.querySelector(".s_card_slider_item");
        if (!itemEl) {
            return;
        }
        if (this.isLooping()) {
            if (direction > 0 && this.isAtEnd()) {
                this.scrollToStart();
                return;
            }
            if (direction < 0 && this.isAtStart()) {
                this.scrollToEnd();
                return;
            }
        }
        const style = getComputedStyle(this.innerEl);
        const gap = parseFloat(style.columnGap) || 0;
        const rtlFactor = style.direction === "rtl" ? -1 : 1;
        this.innerEl.scrollBy({ left: direction * rtlFactor * (itemEl.offsetWidth + gap) });
    }

    isLooping() {
        return this.el.classList.contains("o_card_slider_loop");
    }

    isPrevDisabled() {
        return !this.isLooping() && this.isAtStart();
    }

    isNextDisabled() {
        return !this.isLooping() && this.isAtEnd();
    }

    isScrollable() {
        return this.innerEl.scrollWidth - this.innerEl.clientWidth > 1;
    }

    // `scrollLeft` is negative in RTL; 1px tolerance for sub-pixel rounding.
    isAtStart() {
        return Math.abs(this.innerEl.scrollLeft) <= 1;
    }

    isAtEnd() {
        const { scrollLeft, scrollWidth, clientWidth } = this.innerEl;
        return Math.abs(scrollLeft) + clientWidth >= scrollWidth - 1;
    }

    scrollToStart() {
        this.innerEl.scrollTo({ left: 0 });
    }

    scrollToEnd() {
        const { scrollWidth, clientWidth } = this.innerEl;
        const rtlFactor = getComputedStyle(this.innerEl).direction === "rtl" ? -1 : 1;
        this.innerEl.scrollTo({ left: rtlFactor * (scrollWidth - clientWidth) });
    }
}

registry.category("public.interactions").add("website.card_slider", CardSlider);

registry.category("public.interactions.edit").add("website.card_slider", {
    Interaction: CardSlider,
});
