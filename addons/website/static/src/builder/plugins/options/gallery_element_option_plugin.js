import { Plugin } from "@html_editor/plugin";
import { registry } from "@web/core/registry";
import { BuilderAction } from "@html_builder/core/builder_action";
import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { useDomState } from "@html_builder/core/utils";

/**
 * @typedef {((
 *      activeItemEl: HTMLElement,
 *      optionName: string
 * ) => HTMLElement[])[]} gallery_items_providers
 * @typedef {((
 *      activeItemEl: HTMLElement,
 *      itemEls: HTMLElement[],
 *      optionName: string
 * ) => HTMLElement)[]} reorder_items_processors
 */

export class GalleryElementOption extends BaseOptionComponent {
    static id = "gallery_element_option";
    static template = "website.GalleryElementOption";

    setup() {
        super.setup();
        this.state = useDomState((editingElement) => {
            const sliderEl = editingElement.closest(".carousel, .s_card_slider");
            if (!sliderEl) {
                // Keep reordering enabled for galleries without a slider.
                return {
                    hasMultiItems: true,
                    isFirstItem: false,
                    isLastItem: false,
                };
            }
            const itemSelector = sliderEl.matches(".s_card_slider")
                ? ".s_card_slider_item"
                : ".carousel-item";
            const itemEls = sliderEl.querySelectorAll(itemSelector);
            const itemCount = itemEls.length;
            const currentItemEl = editingElement.closest(itemSelector);
            return {
                hasMultiItems: itemCount > 1,
                isFirstItem: currentItemEl === itemEls[0],
                isLastItem: currentItemEl === itemEls[itemCount - 1],
            };
        });
    }
}

export class GalleryElementOptionPlugin extends Plugin {
    static id = "galleryElementOption";

    /** @type {import("plugins").WebsiteResources} */
    resources = {
        builder_actions: {
            SetGalleryElementPositionAction,
        },
    };
}

export class SetGalleryElementPositionAction extends BuilderAction {
    static id = "setGalleryElementPosition";
    apply({ editingElement: activeItemEl, value: position }) {
        const optionName = activeItemEl.classList.contains("carousel-item")
            ? "Carousel"
            : activeItemEl.classList.contains("s_card_slider_item")
            ? "CardSlider"
            : "GalleryImageList";

        // Get the items to reorder.
        activeItemEl = activeItemEl.closest("a") || activeItemEl;
        const itemEls = this.getResource("gallery_items_providers").flatMap((fn) =>
            fn(activeItemEl, optionName)
        );

        // Reorder the items.
        const oldPosition = itemEls.indexOf(activeItemEl);
        if (oldPosition === 0 && position === "prev") {
            position = "last";
        } else if (oldPosition === itemEls.length - 1 && position === "next") {
            position = "first";
        }
        itemEls.splice(oldPosition, 1);
        switch (position) {
            case "first":
                itemEls.unshift(activeItemEl);
                break;
            case "prev":
                itemEls.splice(Math.max(oldPosition - 1, 0), 0, activeItemEl);
                break;
            case "next":
                itemEls.splice(oldPosition + 1, 0, activeItemEl);
                break;
            case "last":
                itemEls.push(activeItemEl);
                break;
        }

        // Update the DOM with the new items order.
        this.processThrough("reorder_items_processors", activeItemEl, itemEls, optionName);
    }
}

registry.category("website-plugins").add(GalleryElementOptionPlugin.id, GalleryElementOptionPlugin);
registry.category("website-options").add(GalleryElementOption.id, GalleryElementOption);
