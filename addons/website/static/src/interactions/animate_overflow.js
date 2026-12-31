import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";
import { getScrollingElement } from "@web/core/utils/scrolling";
import { blockHoverTransformSelector } from "@website/interactions/block_hover";

export class AnimateOverflow extends Interaction {
    static selector = "#wrapwrap";
    dynamicSelectors = {
        ...this.dynamicSelectors,
        _scrollingElement: () => this.scrollingElement,
    };
    dynamicContent = {
        _scrollingElement: {
            "t-att-class": () => ({
                o_wanim_overflow_xy_hidden:
                    this.forceOverflowXYHidden || this.hasAnimationInProgress,
                // Unlike animations, the hover effects can last: only clip
                // what they overflow, without making "main" a scroll container
                // on RTL pages, which would unstick its sticky elements.
                o_block_hover_overflow_x_hidden: this.blockHoverEls.size > 0,
            }),
        },
        _root: {
            "t-on-updatecontent.noUpdate": (ev) => {
                if (ev.target.classList.contains("o_animate")) {
                    this.updateContent();
                }
            },
            // Listen on the root, as hover effects can be added later in edit
            // mode, and can be removed without any transition event.
            "t-on-pointerover.noUpdate": this.updateBlockHoverEls,
            "t-on-transitionend.noUpdate": this.updateBlockHoverEls,
            "t-on-transitioncancel.noUpdate": this.updateBlockHoverEls,
        },
    };

    setup() {
        this.scrollingElement = getScrollingElement(this.el.ownerDocument);
        // Blocks that are hovered or still going back to rest, which may
        // overflow. They do not move when motion is reduced.
        this.blockHoverEls = new Set(
            this.isMotionReduced()
                ? []
                : this.el.querySelectorAll(`${blockHoverTransformSelector}:hover`)
        );
        const animatedElements = this.el.querySelectorAll(".o_animate");
        // Fix for "transform: none" not overriding keyframe transforms on
        // some iPhone using Safari. Note that all animated elements are checked
        // (not only one) as the bug is not systematic and may depend on some
        // other conditions (for example: an animated image in a block which is
        // hidden on mobile would not have the issue).
        this.forceOverflowXYHidden = [...animatedElements].some(
            (el) => window.getComputedStyle(el).transform !== "none"
        );
    }

    /**
     * @param {PointerEvent|TransitionEvent} ev
     */
    updateBlockHoverEls(ev) {
        const blockHoverEls = new Set();
        for (const blockEl of this.blockHoverEls) {
            if (
                blockEl.isConnected &&
                blockEl.matches(blockHoverTransformSelector) &&
                (blockEl.matches(":hover") || window.getComputedStyle(blockEl).transform !== "none")
            ) {
                blockHoverEls.add(blockEl);
            }
        }

        if (ev.type === "pointerover" && !this.isMotionReduced()) {
            let blockEl = ev.target.closest(blockHoverTransformSelector);
            while (blockEl) {
                blockHoverEls.add(blockEl);
                blockEl = blockEl.parentElement.closest(blockHoverTransformSelector);
            }
        }

        if (
            blockHoverEls.size !== this.blockHoverEls.size ||
            [...blockHoverEls].some((blockEl) => !this.blockHoverEls.has(blockEl))
        ) {
            this.blockHoverEls = blockHoverEls;
            this.updateContent();
        }
    }

    isMotionReduced() {
        return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    }

    get hasAnimationInProgress() {
        return this.el.querySelector(".o_animating") != null;
    }
}

registry.category("public.interactions").add("website.animate_overflow", AnimateOverflow);

registry.category("public.interactions.edit").add("website.animate_overflow", {
    Interaction: AnimateOverflow,
});
