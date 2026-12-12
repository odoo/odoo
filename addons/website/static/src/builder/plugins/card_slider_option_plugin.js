import { Plugin, shared } from "@html_editor/plugin";
import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { BuilderAction } from "@html_builder/core/builder_action";
import { useDomState } from "@html_builder/core/utils";
import { registry } from "@web/core/registry";
import { CardSliderItemHeaderMiddleButtons } from "./card_slider_item_header_buttons";

const itemSelector = ".s_card_slider_item";
const cardSelector = ".s_card_slider_card";
const sliderWrapperSelector = ".s_card_slider_wrapper";

export class CardSliderOptionPlugin extends Plugin {
    static id = "cardSliderOption";
    static dependencies = ["clone", "builderOptions"];
    static shared = shared(["addItem", "moveItem"]);

    /** @type {import("plugins").WebsiteResources} */
    resources = {
        builder_header_middle_buttons: {
            Component: CardSliderItemHeaderMiddleButtons,
            selector: cardSelector,
            props: {
                addItem: (cardEl) => this.addItem(cardEl.closest(itemSelector)),
                removeItem: (cardEl) => {
                    // The card may already have been removed by another option.
                    if (cardEl.isConnected) {
                        this.removeItem(cardEl.closest(itemSelector));
                    }
                },
                slide: (cardEl, direction) => {
                    if (cardEl.isConnected) {
                        this.slide(cardEl.closest(itemSelector), direction);
                    }
                },
            },
        },
        container_title: {
            selector: cardSelector,
            getTitleExtraInfo: (cardEl) => this.getTitleExtraInfo(cardEl.closest(itemSelector)),
        },
        builder_actions: {
            AddCardSliderItemAction,
            SetCardSliderItemPositionAction,
        },
        // Cards are managed through the slider options to keep their wrapper.
        is_unremovable_selectors: cardSelector,
        anchor_excluded_selectors: cardSelector,
        properties: {
            predicate: cardSelector,
            draggable: false,
        },
        on_cloned_handlers: this.onCloned.bind(this),
        on_snippet_dropped_handlers: this.onSnippetDropped.bind(this),
    };

    onCloned({ cloneEl }) {
        if (cloneEl.matches(sliderWrapperSelector)) {
            this.assignUniqueID(cloneEl);
        }
    }

    onSnippetDropped({ snippetEl }) {
        if (snippetEl.matches(sliderWrapperSelector)) {
            this.assignUniqueID(snippetEl);
        }
    }

    /**
     * Creates a unique ID for the slider and reassigns the ids and
     * `aria-controls` that depend on it.
     *
     * @param {HTMLElement} editingElement the slider wrapper element.
     */
    assignUniqueID(editingElement) {
        const preExistingId = editingElement.querySelector(".s_card_slider").id;
        const id = "myCardSlider" + Date.now();
        // Update ids of .s_card_slider, .s_card_slider_inner, .s_card_slider_item
        for (const el of editingElement.querySelectorAll(`[id^=${preExistingId}]`)) {
            const currentId = el.id;
            const newId = currentId.replace(preExistingId, id);
            el.setAttribute("id", newId);
            for (const controlEl of editingElement.querySelectorAll(
                `[aria-controls='${currentId}']`
            )) {
                controlEl.setAttribute("aria-controls", newId);
            }
        }
    }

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
        const newItemEl = await this.dependencies.clone.cloneElement(itemEl, {
            activateClone: false,
        });
        const sliderId = itemEl.closest(".s_card_slider").id;
        newItemEl.id = `${sliderId}_${Date.now().toString(36)}`;
        this.activateItem(newItemEl);
    }

    /**
     * Removes the item (unless it is the last one) and selects a sibling.
     *
     * @param {HTMLElement} itemEl
     */
    removeItem(itemEl) {
        const siblingItemEl = itemEl.previousElementSibling || itemEl.nextElementSibling;
        if (!siblingItemEl) {
            return;
        }
        itemEl.remove();
        this.activateItem(siblingItemEl);
    }

    /**
     * Selects the previous/next card, looping at both ends. The containers are
     * updated directly: without DOM change, a history commit would be dropped.
     *
     * @param {HTMLElement} itemEl
     * @param {"prev"|"next"} direction
     */
    slide(itemEl, direction) {
        const itemEls = [...itemEl.parentElement.children];
        const offset = direction === "next" ? 1 : -1;
        const index = (itemEls.indexOf(itemEl) + offset + itemEls.length) % itemEls.length;
        const newItemEl = itemEls[index];
        this.scrollToItem(newItemEl);
        this.dependencies.builderOptions.updateContainers(this.getCardEl(newItemEl));
    }

    /**
     * Moves the item, "prev"/"next" looping at both ends.
     *
     * @param {HTMLElement} itemEl
     * @param {"first"|"prev"|"next"|"last"} position
     */
    moveItem(itemEl, position) {
        const innerEl = itemEl.parentElement;
        if (position === "prev" && !itemEl.previousElementSibling) {
            position = "last";
        } else if (position === "next" && !itemEl.nextElementSibling) {
            position = "first";
        }
        switch (position) {
            case "first":
                innerEl.prepend(itemEl);
                break;
            case "prev":
                itemEl.previousElementSibling.before(itemEl);
                break;
            case "next":
                itemEl.nextElementSibling.after(itemEl);
                break;
            case "last":
                innerEl.append(itemEl);
                break;
        }
        this.activateItem(itemEl);
    }

    /**
     * Scrolls to the item and selects its card.
     *
     * @param {HTMLElement} itemEl
     */
    activateItem(itemEl) {
        this.scrollToItem(itemEl);
        this.dependencies.builderOptions.setNextTarget(this.getCardEl(itemEl));
    }

    /**
     * Scrolls only the slider, aligning the item on the padding edge.
     *
     * @param {HTMLElement} itemEl
     */
    scrollToItem(itemEl) {
        const innerEl = itemEl.parentElement;
        const innerRect = innerEl.getBoundingClientRect();
        const itemRect = itemEl.getBoundingClientRect();
        const style = getComputedStyle(innerEl);
        const delta =
            style.direction === "rtl"
                ? itemRect.right - (innerRect.right - parseFloat(style.paddingRight))
                : itemRect.left - (innerRect.left + parseFloat(style.paddingLeft));
        innerEl.scrollTo({ left: innerEl.scrollLeft + delta, behavior: "smooth" });
    }

    /**
     * @param {HTMLElement} itemEl
     * @returns {HTMLElement} the item card (or the item itself)
     */
    getCardEl(itemEl) {
        return itemEl.querySelector(":scope > .s_card_slider_card") || itemEl;
    }
}

export class AddCardSliderItemAction extends BuilderAction {
    static id = "addCardSliderItem";
    static dependencies = ["cardSliderOption"];
    setup() {
        this.preview = false;
    }
    async apply({ editingElement }) {
        const lastItemEl = editingElement.querySelector(`${itemSelector}:last-child`);
        if (lastItemEl) {
            await this.dependencies.cardSliderOption.addItem(lastItemEl);
        }
    }
}

export class SetCardSliderItemPositionAction extends BuilderAction {
    static id = "setCardSliderItemPosition";
    static dependencies = ["cardSliderOption"];
    apply({ editingElement: cardEl, value: position }) {
        this.dependencies.cardSliderOption.moveItem(cardEl.closest(itemSelector), position);
    }
}

export class CardSliderItemOption extends BaseOptionComponent {
    static id = "card_slider_item_option";
    static template = "website.CardSliderItemOption";

    setup() {
        super.setup();
        this.state = useDomState((cardEl) => {
            const itemEl = cardEl.closest(itemSelector);
            return {
                hasMultiItems: itemEl.parentElement.children.length > 1,
                isFirstItem: !itemEl.previousElementSibling,
                isLastItem: !itemEl.nextElementSibling,
            };
        });
    }
}

registry.category("website-plugins").add(CardSliderOptionPlugin.id, CardSliderOptionPlugin);
registry.category("website-options").add(CardSliderItemOption.id, CardSliderItemOption);
