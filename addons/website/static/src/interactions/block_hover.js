import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

export const blockHoverTransformSelector =
    ".o_block_hover:is(.o_block_hover_slide, .o_block_hover_zoom_in, .o_block_hover_zoom_out)";

/**
 * Keeps a block moved or shrunk by its hover effect hovered while the pointer
 * stays where it is at rest. With `:hover`, a pointer near its edge would end
 * the hover, and the block would come back under it and flicker.
 */
export class BlockHover extends Interaction {
    static selector = blockHoverTransformSelector;
    dynamicContent = {
        _document: {
            "t-on-pointerover.noUpdate": this.updateHover,
            "t-on-pointermove.noUpdate": this.updateHover,
            "t-on-pointerout.noUpdate": this.updateHover,
        },
        _root: {
            "t-att-class": () => ({ o_block_hovered: this.isHovered }),
        },
    };

    setup() {
        this.isHovered = false;
    }

    /**
     * @param {PointerEvent} ev
     */
    updateHover(ev) {
        let isHovered;
        if (ev.type === "pointerout") {
            // A lifted touch pointer leaves the page, but keeps the hover, as
            // with `:hover`.
            if (ev.relatedTarget || ev.pointerType !== "mouse") {
                return;
            }
            isHovered = false;
        } else if (this.el.contains(ev.target)) {
            isHovered = true;
        } else if (this.isHovered) {
            // The transform origin is the center of the block.
            const rect = this.el.getBoundingClientRect();
            const { a, d, e, f } = new DOMMatrix(window.getComputedStyle(this.el).transform);
            isHovered =
                Math.abs(ev.clientX - (rect.left + rect.width / 2 - e)) <= rect.width / a / 2 &&
                Math.abs(ev.clientY - (rect.top + rect.height / 2 - f)) <= rect.height / d / 2;
        } else {
            return;
        }

        if (isHovered !== this.isHovered) {
            this.isHovered = isHovered;
            this.updateContent();
        }
    }
}

registry.category("public.interactions").add("website.block_hover", BlockHover);
