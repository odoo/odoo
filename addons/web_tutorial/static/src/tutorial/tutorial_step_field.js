import { queryFirst, waitUntil } from "@odoo/hoot-dom";
import { TutorialStep } from "@web_tutorial/tutorial/tutorial_step";
import { INPUT } from "@web_tutorial/tutorial/utils";

/** The first button below the lines, adding a line (not a section or a note) */
const ADD_LINE_BUTTON = ".o_field_x2many_list_row_add button:first-of-type";

/**
 * The views showing the fields of the steps: the forms (also the quick create
 * of a kanban view) and the row being edited of an editable list (but the
 * lines of a x2many field, reached through it)
 */
const FIELD_VIEWS = ":is(.o_form_view, .o_list_view .o_data_row.o_selected_row)";

/**
 * A field of the form (also of the quick create of a kanban view, or of the
 * row being edited of an editable list), done once focused by the user. On a
 * x2many field showing its lines, it's done by adding a line. The pointer
 * shows the tab of the page of the notebook (or of the app of the settings)
 * showing the field until it's open.
 */
export class TutorialStepField extends TutorialStep {
    /**
     * @param {TutorialStepDefinition} definition
     * @param {boolean} done
     * @param {TutorialChapter} chapter
     */
    constructor(definition, done, chapter) {
        super(definition, done, chapter);
        const [x2many, name] = definition.name.includes(".")
            ? definition.name.split(".")
            : [null, definition.name];
        this.selector = x2many
            ? `.o_form_view .o_field_widget[name='${x2many}'] .o_data_row [name='${name}']`
            : `${FIELD_VIEWS} .o_field_widget[name='${name}']:not(.o_field_x2many *)`;
        /**
         * The selector of the tab of the app of the settings or of the page of
         * the notebook showing the field while not open, if any
         */
        this.tabSelector = [
            definition.settings_app &&
                `.o-settings-form-view .settings_tab .tab[data-key='${definition.settings_app}']:not(.selected)`,
            definition.notebook_page &&
                `.o_form_view .o_notebook_headers .nav-link[name='${definition.notebook_page}']:not(.active)`,
        ]
            .filter(Boolean)
            .join(", ");
    }

    /**
     * @param {ParentNode} root
     * @returns {HTMLElement | null} its input, or the button adding a line to
     *   a x2many field; the tab of its page while not open
     * @override
     */
    findAnchor(root) {
        return (
            this.#findFieldAnchor(root) ||
            (this.tabSelector && queryFirst(this.tabSelector, { root, visible: true })) ||
            null
        );
    }

    /**
     * @param {HTMLElement | null} anchor
     * @returns {boolean} whether it's the tab of its page (or app) not open
     * @override
     */
    leadsToStep(anchor) {
        return Boolean(this.tabSelector && anchor?.matches(this.tabSelector));
    }

    /**
     * Opens its page if needed (when replayed), then focuses its input
     * @param {ParentNode} root
     * @override
     */
    async perform(root) {
        const anchor = this.findAnchor(root);
        if (this.skippable || !this.leadsToStep(anchor)) {
            return super.perform(root, anchor);
        }
        anchor.click();
        const fieldAnchor = await waitUntil(() => this.#findFieldAnchor(root));
        return super.perform(root, fieldAnchor);
    }

    /**
     * @param {ParentNode} root
     * @returns {HTMLElement | null} its input, or the button adding a line to
     *   a x2many field, if displayed
     */
    #findFieldAnchor(root) {
        const el = super.findAnchor(root);
        if (!el) {
            return null;
        }
        const anchorSelector = this.#isX2many(el) ? ADD_LINE_BUTTON : INPUT;
        return queryFirst(anchorSelector, { root: el, visible: true }) || el;
    }

    /**
     * @param {ParentNode} root
     * @param {Element} target
     * @returns {boolean} whether the target is in the field (its button adding
     *   a line, for a x2many field)
     */
    isDoneBy(root, target) {
        const el = target.closest(this.selector);
        if (!el || !root.contains(el)) {
            return false;
        }
        return !this.#isX2many(el) || Boolean(target.closest(ADD_LINE_BUTTON));
    }

    /**
     * @param {Element} el the element of the field
     * @returns {boolean} whether it's a x2many field showing its lines
     */
    #isX2many(el) {
        return Boolean(queryFirst(".o_field_x2many", { root: el }));
    }
}
