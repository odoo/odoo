import { Plugin, shared } from "@html_editor/plugin";
import { BuilderAction } from "@html_builder/core/builder_action";
import { StyleAction } from "@html_builder/core/core_builder_action_plugin";
import { registry } from "@web/core/registry";
import { CardSliderItemHeaderMiddleButtons } from "./card_slider_item_header_buttons";

export class CardSliderOptionPlugin extends Plugin {
    static id = "cardSliderOption";
    static dependencies = ["clone", "builderOptions"];
    static shared = shared(["addItem", "updateArrowsVisibility"]);

    /** @type {import("plugins").WebsiteResources} */
    resources = {
        builder_header_middle_buttons: {
            Component: CardSliderItemHeaderMiddleButtons,
            selector: ".s_card_slider_item",
            props: {
                addItem: this.addItem.bind(this),
                removeItem: this.removeItem.bind(this),
                slide: this.slide.bind(this),
            },
        },
        container_title: {
            selector: ".s_card_slider_item",
            getTitleExtraInfo: this.getTitleExtraInfo.bind(this),
        },
        builder_actions: {
            AddCardSliderItemAction,
            SetCardSliderDisplayedItemsAction,
        },
        on_will_restore_containers_handlers: this.onRestoredContainers.bind(this),
        // Reordering.
        gallery_items_providers: this.getCardSliderItems.bind(this),
        reorder_items_processors: this.reorderCardSliderItems.bind(this),
    };

    getTitleExtraInfo(itemEl) {
        const itemEls = [...itemEl.parentElement.children];
        return ` (${itemEls.indexOf(itemEl) + 1}/${itemEls.length})`;
    }

    /**
     * Duplicates the item after itself and selects the copy.
     *
     * @param {HTMLElement} itemEl
     */
    async addItem(itemEl) {
        const newItemEl = await this.dependencies.clone.cloneElement(itemEl);
        this.scrollToItem(newItemEl);
        this.updateArrowsVisibility(newItemEl.closest(".s_card_slider"));
    }

    /**
     * Removes the given item and selects a sibling.
     *
     * @param {HTMLElement} itemEl
     */
    removeItem(itemEl) {
        const nextTargetEl = itemEl.previousElementSibling || itemEl.nextElementSibling;
        if (!nextTargetEl) {
            return;
        }
        const sliderEl = itemEl.closest(".s_card_slider");
        itemEl.remove();
        this.updateArrowsVisibility(sliderEl);
        this.scrollToItem(nextTargetEl);
        this.dependencies.builderOptions.setNextTarget(nextTargetEl);
    }

    /**
     * Scrolls to the previous/next item and selects it, looping at both ends.
     *
     * @param {HTMLElement} itemEl
     * @param {String} direction "prev" or "next"
     */
    slide(itemEl, direction) {
        const itemEls = [...itemEl.parentElement.children];
        const offset = direction === "next" ? 1 : -1;
        const index = (itemEls.indexOf(itemEl) + offset + itemEls.length) % itemEls.length;
        const nextItemEl = itemEls[index];
        this.scrollToItem(nextItemEl);
        // Only the selection changes (no DOM mutation), so there is no history
        // step to commit and so we can update the containers directly.
        this.dependencies.builderOptions.updateContainers(nextItemEl);
    }

    /**
     * Scrolls the slider to make the given item visible at the center.
     *
     * @param {HTMLElement} itemEl
     * @param {String} [behavior="smooth"] the scroll behavior, "smooth" by
     *   default, use "instant" otherwise.
     */
    scrollToItem(itemEl, behavior = "smooth") {
        // TODO: remove `block` once `container` is fully supported.
        itemEl.scrollIntoView({
            behavior,
            container: "nearest",
            inline: "center",
            block: "nearest",
        });
    }

    /**
     * Shows/hides the slider arrows depending on the number of items and the
     * number of items to display at the different breakpoints.
     *
     * @param {HTMLElement} sliderEl the slider element
     */
    updateArrowsVisibility(sliderEl) {
        const arrowsWrapperEl = sliderEl.querySelector(".s_card_slider_arrows_wrapper");
        const nbItems = sliderEl.querySelectorAll(".s_card_slider_item").length;
        const xlDisplayedItems = parseInt(
            getComputedStyle(sliderEl).getPropertyValue("--card-slider-displayed-items")
        );
        const mdDisplayedItems = Math.min(2, xlDisplayedItems);

        let hiddenClass;
        if (nbItems <= 1) {
            hiddenClass = "d-none";
        } else if (nbItems <= mdDisplayedItems) {
            hiddenClass = "d-md-none";
        } else if (nbItems <= xlDisplayedItems) {
            hiddenClass = "d-xl-none";
        }

        arrowsWrapperEl.classList.remove("d-none", "d-md-none", "d-xl-none");
        if (hiddenClass) {
            arrowsWrapperEl.classList.add(hiddenClass);
        }
    }

    /**
     * Scrolls to the active item when undoing/redoing, so it is visible.
     *
     * @param {HTMLElement} targetEl the containers target element
     */
    onRestoredContainers(targetEl) {
        const itemEl = targetEl.closest(".s_card_slider_item");
        if (!itemEl) {
            return;
        }
        this.scrollToItem(itemEl, "instant");
    }

    /**
     * Gets the card slider items to reorder.
     *
     * @param {HTMLElement} activeItemEl the current active item
     * @param {String} optionName
     * @returns {Array<HTMLElement>}
     */
    getCardSliderItems(activeItemEl, optionName) {
        let itemEls = [];
        if (optionName === "CardSlider") {
            itemEls = [...activeItemEl.parentElement.children];
        }
        return itemEls;
    }

    /**
     * Updates the DOM with the reordered card slider items.
     *
     * @param {HTMLElement} activeItemEl the active item
     * @param {Array<HTMLElement>} itemEls the reordered items
     * @param {String} optionName
     * @returns {HTMLElement}
     */
    reorderCardSliderItems(activeItemEl, itemEls, optionName) {
        if (optionName === "CardSlider") {
            activeItemEl.parentElement.replaceChildren(...itemEls);
            this.scrollToItem(activeItemEl, "instant");
        }
        return activeItemEl;
    }
}

export class AddCardSliderItemAction extends BuilderAction {
    static id = "addCardSliderItem";
    static dependencies = ["cardSliderOption"];

    async apply({ editingElement }) {
        const lastItemEl = editingElement.querySelector(".s_card_slider_item:last-child");
        await this.dependencies.cardSliderOption.addItem(lastItemEl);
    }
}

export class SetCardSliderDisplayedItemsAction extends StyleAction {
    static id = "setCardSliderDisplayedItems";
    static dependencies = ["cardSliderOption"];

    apply({ editingElement }) {
        super.apply(...arguments);
        this.dependencies.cardSliderOption.updateArrowsVisibility(editingElement);
    }
}

registry.category("website-plugins").add(CardSliderOptionPlugin.id, CardSliderOptionPlugin);
