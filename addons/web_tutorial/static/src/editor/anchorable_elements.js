import { queryAll, queryFirst } from "@odoo/hoot-dom";
import { _t } from "@web/core/l10n/translation";
import { Tutorial } from "@web_tutorial/tutorial/tutorial";
import { TutorialStepMenuItem } from "@web_tutorial/tutorial/tutorial_step_menu_item";
import { TutorialStepNavbarItem } from "@web_tutorial/tutorial/tutorial_step_navbar_item";
import { isCovered } from "@web_tutorial/tutorial/utils";

export const ELEMENT_TYPES = {
    field: _t("Field"),
    generic_button: _t("Generic Button"),
    menu_item: _t("Menu Item"),
    method: _t("Method"),
    server_action: _t("Server Action"),
};

const ACTIONS_MENU_TOGGLE = ".o_control_panel .o_cp_action_menus button[data-hotkey='u']";

/**
 * @typedef AnchorableElement an element of the view a step can be anchored to
 * @property {string} key "type:name"
 * @property {string} label
 * @property {Object} values anchoring a step to it (type, name, label...)
 * @property {HTMLElement | null} anchor where the pointer points
 * @property {HTMLElement | null} highlighted where it's highlighted (none for a closed menu)
 * @property {boolean} isDefault whether a new step can be anchored to it (not covered, nor in a menu)
 * @property {import("@web_tutorial/tutorial/tutorial_step").TutorialStep} step
 */

export function htmlToText(html) {
    return new DOMParser().parseFromString(html || "", "text/html").body.textContent;
}

/** @returns {Tutorial} the tutorial of the steps of the editor, the ones without element as dialogs */
export function makeTutorial(steps, orm) {
    return new Tutorial(
        {
            done_steps: [],
            end_message: "",
            expand_messages: false,
            id: 0,
            steps: steps.map((step, index) => ({
                ...step,
                id: index + 1,
                message: htmlToText(step.message) || _t("What should the user do?"),
                type: step.type === "dialog" || step.name ? step.type : "dialog",
            })),
            user_expand_messages: false,
        },
        orm
    );
}

function getFieldOptions(root) {
    const options = [];
    const fields = queryAll(
        ":is(.o_form_view, .o_list_view .o_data_row.o_selected_row) .o_field_widget[name]:not(.o_field_x2many *)",
        { root, visible: true }
    );
    for (const el of fields) {
        const name = el.getAttribute("name");
        const input = queryFirst("[id]", { root: el });
        const list = el.closest(".o_data_row") && el.closest(".o_list_view");
        const labelEl = list
            ? queryFirst(`thead th[data-name="${CSS.escape(name)}"]`, { root: list })
            : input && queryFirst(`label[for="${CSS.escape(input.id)}"]`, { root });
        const text = labelEl?.textContent.trim();
        const label = text ? `${text} (${name})` : name;
        const notebook = el.closest(".o_notebook_content")?.parentElement;
        const tab = notebook && queryFirst(":scope > .o_notebook_headers .nav-link.active", { root: notebook });
        const notebookPage = tab?.getAttribute("name") || "";
        const settingsApp = el.closest(".app_settings_block")?.dataset.key || "";
        options.push({ type: "field", value: name, label, notebookPage, settingsApp });
        for (const column of queryAll(".o_field_x2many thead th[data-name]", { root: el })) {
            const columnLabel = column.textContent.trim() || column.dataset.name;
            options.push({
                type: "field",
                value: `${name}.${column.dataset.name}`,
                label: `${label} › ${columnLabel}`,
                notebookPage,
                settingsApp,
            });
        }
    }
    return options;
}

function getMethodOptions(root) {
    const options = new Map();
    for (const button of queryAll("[type='object'][name]", { root, visible: true })) {
        const name = button.getAttribute("name");
        const text = button.textContent.trim();
        if (!options.has(name)) {
            options.set(name, { type: "method", value: name, label: text ? `${text} (${name})` : name });
        }
    }
    return [...options.values()];
}

/** @returns {Object[]} the menus of the current app opening an action */
function getMenuOptions(menu) {
    const app = menu.getCurrentApp();
    const options = [];
    const addMenus = (item, section, path) => {
        const label = path ? `${path} / ${item.name}` : item.name;
        if (item.actionID && item.xmlid) {
            options.push({ type: "menu_item", value: item.xmlid, label, menuSection: section.xmlid });
        }
        for (const child of item.childrenTree) {
            addMenus(child, section, label);
        }
    };
    for (const section of app ? menu.getMenuAsTree(app.id).childrenTree : []) {
        addMenus(section, section, "");
    }
    return options;
}

function compareInPage(a, b) {
    if (a === b) {
        return 0;
    }
    return a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1;
}

/**
 * @returns {AnchorableElement[]} the elements of the view a step can be
 *   anchored to (buttons, actions menu items, app menus and fields), in the
 *   order of the page (the actions menu items at its toggle)
 */
export function getAnchorableElements(root, { genericButtons, menu, orm, serverActions, viewValues }) {
    const options = [
        ...getMethodOptions(root),
        ...genericButtons.map(([value, label]) => ({ type: "generic_button", value, label })),
        ...serverActions.map(([value, label]) => ({ type: "server_action", value, label, actionName: label })),
        ...getMenuOptions(menu),
        ...getFieldOptions(root),
    ];
    const candidates = options.map((option) => ({
        action_name: option.actionName || "",
        label: option.label,
        menu_section: option.menuSection || "",
        message: "",
        name: option.value,
        notebook_page: option.notebookPage || "",
        settings_app: option.settingsApp || "",
        skippable: false,
        type: option.type,
        ...viewValues,
    }));
    const { steps } = makeTutorial(candidates, orm);
    const toggle = queryFirst(ACTIONS_MENU_TOGGLE, { root, visible: true });
    return candidates
        .map(({ action_name, label, menu_section, name, notebook_page, settings_app, type }, index) => {
            const step = steps[index];
            const anchor = step.findAnchor(root);
            const isMenuItem = step instanceof TutorialStepMenuItem;
            const isClosedMenu =
                (isMenuItem && !anchor?.matches(".o-dropdown-item")) ||
                (step instanceof TutorialStepNavbarItem && anchor?.matches(step.toggleSelector));
            const isInput = anchor?.matches("input, select, textarea");
            return {
                anchor,
                highlighted: isClosedMenu ? null : isInput ? anchor.parentElement : anchor,
                isDefault:
                    Boolean(anchor) &&
                    !["server_action", "menu_item"].includes(type) &&
                    !(type === "generic_button" && Object.hasOwn(TutorialStepMenuItem.ICONS, name)) &&
                    !isCovered(anchor),
                key: `${type}:${name}`,
                label,
                listed: isMenuItem && anchor ? toggle : anchor,
                step,
                values: { action_name, label, menu_section, name, notebook_page, settings_app, type },
            };
        })
        .filter(({ listed }) => listed)
        .sort((a, b) => compareInPage(a.listed, b.listed));
}
