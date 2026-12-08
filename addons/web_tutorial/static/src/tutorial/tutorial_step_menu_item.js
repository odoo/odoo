import { queryAll, queryFirst, waitUntil } from "@odoo/hoot-dom";
import { _t } from "@web/core/l10n/translation";
import { getActionMenu } from "@web_tutorial/displayed_views";
import { TutorialStep } from "@web_tutorial/tutorial/tutorial_step";

const MENU_TOGGLE = ".o_control_panel .o_cp_action_menus button[data-hotkey='u']";
/** The cell selecting a record of a list, for the actions menu to propose its items acting on the records */
const RECORD_SELECTOR = ".o_list_view .o_data_row .o_list_record_selector";

/**
 * An item of the actions menu of the view, done once clicked: a generic one
 * (`type: "generic_button"`, e.g. Delete), or a server action bound to the
 * model (`type: "server_action"`). The pointer shows the toggle of the menu
 * until it's open, and in a list, a record to select until the menu proposes
 * its items acting on the records.
 */
export class TutorialStepMenuItem extends TutorialStep {
    static clicksButton = true;

    /** The icons of the generic buttons of the actions menu */
    static ICONS = {
        Archive: "archive",
        Delete: "delete",
        Duplicate: "content_copy",
        Unarchive: "unarchive",
    };

    /** The keys of the generic buttons among the items of the actions menu of the web client */
    static STATIC_ITEMS = {
        Archive: "archive",
        Delete: "delete",
        Duplicate: "duplicate",
        Unarchive: "unarchive",
    };

    /**
     * @param {TutorialStepDefinition} definition
     * @param {boolean} done
     * @param {TutorialChapter} chapter
     */
    constructor(definition, done, chapter) {
        super(definition, done, chapter);
        this.actionName = definition.action_name;
        this.icon = TutorialStepMenuItem.ICONS[definition.name];
        this.staticItem = TutorialStepMenuItem.STATIC_ITEMS[definition.name];
    }

    /**
     * @param {ParentNode} root
     * @returns {HTMLElement | null} its item if the menu is open, the toggle
     *   of the menu otherwise, a record to select in a list without any
     *   selected; none if the menu can't propose it (e.g. Archive without
     *   active field)
     * @override
     */
    findAnchor(root) {
        const toggle = queryFirst(MENU_TOGGLE, { root, visible: true });
        const menu = getActionMenu(root);
        if (!toggle || toggle.matches(":disabled") || !menu) {
            return null;
        }
        if (this.staticItem && !menu.staticItems.has(this.staticItem)) {
            return null;
        }
        if (!menu.isShown) {
            return queryFirst(RECORD_SELECTOR, { root, visible: true });
        }
        if (toggle.ariaExpanded !== "true") {
            return toggle;
        }
        const items = queryAll(".o-dropdown--menu .o-dropdown-item", { visible: true });
        return items.find((item) => this.#isItem(item)) || null;
    }

    /**
     * @param {ParentNode} root
     * @param {Element} target
     * @returns {boolean} whether the click on the target does the step: its
     *   item of the open actions menu, not an item of another dropdown with the
     *   same icon (e.g. deleting a message of the chatter)
     */
    isDoneBy(root, target) {
        const item = target.closest(".o-dropdown--menu .o-dropdown-item");
        return Boolean(item && item === this.findAnchor(root));
    }

    /**
     * @param {HTMLElement | null} anchor
     * @returns {boolean} whether it's the toggle of the menu, closed, or a
     *   record to select
     * @override
     */
    leadsToStep(anchor) {
        return Boolean(anchor?.matches(`${MENU_TOGGLE}, ${RECORD_SELECTOR}`));
    }

    /**
     * @param {HTMLElement} anchor
     * @returns {string}
     * @override
     */
    getLeadingMessage(anchor) {
        return anchor.matches(RECORD_SELECTOR)
            ? _t("Hey, select a record first!")
            : super.getLeadingMessage(anchor);
    }

    /**
     * Selects a record and opens the menu if needed (when replayed), and
     * clicks its item
     * @param {ParentNode} root
     * @override
     */
    async perform(root) {
        if (this.skippable) {
            return;
        }
        const recordSelector = this.findAnchor(root);
        if (recordSelector?.matches(RECORD_SELECTOR)) {
            recordSelector.click();
            await waitUntil(() => getActionMenu(root)?.isShown);
        }
        const toggle = queryFirst(MENU_TOGGLE, { root, visible: true });
        if (toggle && toggle.ariaExpanded !== "true") {
            toggle.click();
            await waitUntil(() => toggle.ariaExpanded === "true");
            if (this.done || !toggle.isConnected) {
                return;
            }
        }
        super.perform(root);
    }

    /**
     * @param {Element} item
     * @returns {boolean} whether the item of the menu is the one of the step
     */
    #isItem(item) {
        return this.icon
            ? Boolean(queryFirst(`[data-icon='${this.icon}']`, { root: item }))
            : item.textContent.trim() === this.actionName;
    }
}
