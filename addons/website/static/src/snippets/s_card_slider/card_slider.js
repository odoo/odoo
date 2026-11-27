import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

export class CardSlider extends Interaction {
    static selector = ".s_card_slider";
    dynamicContent = {
        ".s_card_slider_arrow_prev": {
            "t-on-click": () => this.slide(-1),
            "t-att-disabled": () => this.isPrevDisabled,
            "t-att-class": () => ({ "opacity-25": this.isPrevDisabled }),
        },
        ".s_card_slider_arrow_next": {
            "t-on-click": () => this.slide(1),
            "t-att-disabled": () => this.isNextDisabled,
            "t-att-class": () => ({ "opacity-25": this.isNextDisabled }),
        },
        // Refresh the arrows state when sliding and resizing.
        ".s_card_slider_inner": { "t-on-scroll": this.throttled(this.refreshArrows) },
        _window: { "t-on-resize": this.throttled(this.refreshArrows) },
    };

    setup() {
        this.innerEl = this.el.querySelector(".s_card_slider_inner");
        this.isLooping = this.el.classList.contains("o_card_slider_loop");
        this.rtlFactor = getComputedStyle(this.innerEl).direction === "rtl" ? -1 : 1;
        this.refreshArrows();
    }

    /**
     * Scrolls by one item, looping at both ends if enabled.
     *
     * @param {Number} direction 1 for next, -1 for previous
     */
    slide(direction) {
        if (this.isLooping) {
            if (direction > 0 && this.isAtEnd()) {
                this.scrollToStart();
                return;
            }
            if (direction < 0 && this.isAtStart()) {
                this.scrollToEnd();
                return;
            }
        }

        const itemEl = this.innerEl.querySelector(".s_card_slider_item");
        const gap = parseFloat(getComputedStyle(this.innerEl).columnGap) || 0;
        this.innerEl.scrollBy({ left: direction * this.rtlFactor * (itemEl.offsetWidth + gap) });
    }

    /**
     * Checks if the arrows should be disabled or not, depending on the scroll
     * and if the slider is looping.
     */
    refreshArrows() {
        this.isPrevDisabled = !this.isLooping && this.isAtStart();
        this.isNextDisabled = !this.isLooping && this.isAtEnd();
    }

    /**
     * Checks if the slider is scrolled to the start.
     *
     * @returns {Boolean}
     */
    isAtStart() {
        // Using `abs` because `scrollLeft` is negative in RTL.
        // 1px tolerance for sub-pixel rounding.
        return Math.abs(this.innerEl.scrollLeft) <= 1;
    }

    /**
     * Checks if the slider is scrolled to the end.
     *
     * @returns {Boolean}
     */
    isAtEnd() {
        const { scrollLeft, scrollWidth, clientWidth } = this.innerEl;
        return Math.abs(scrollLeft) + clientWidth >= scrollWidth - 1;
    }

    /**
     * Scrolls the slider to the start.
     */
    scrollToStart() {
        this.innerEl.scrollTo({ left: 0 });
    }

    /**
     * Scrolls the slider to the end.
     */
    scrollToEnd() {
        const { scrollWidth, clientWidth } = this.innerEl;
        this.innerEl.scrollTo({ left: this.rtlFactor * (scrollWidth - clientWidth) });
    }
}

registry.category("public.interactions").add("website.card_slider", CardSlider);

registry.category("public.interactions.edit").add("website.card_slider", {
    Interaction: CardSlider,
});
