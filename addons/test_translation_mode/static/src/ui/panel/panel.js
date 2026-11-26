import { useRef, useState } from "@web/owl2/utils";
import { Component } from "@odoo/owl";
import { normalizedMatch } from "@web/core/l10n/utils";
import { useService } from "@web/core/utils/hooks";
import { displayText, formatDetails, getTermState, isListedTerm } from "../display_text";
import { loadPreference, savePreference } from "../preferences";

/**
 * The categories of the list, by state. `label` is the heading of the category.
 * `progressLabel` is its name in the legend of the progress bar, for the categories counted there.
 */
const CATEGORIES = [
    { state: "untranslated", label: "Untranslated", progressLabel: "untranslated" },
    { state: "translated", label: "Translated", progressLabel: "translated" },
    { state: "unknown", label: "Not on Weblate", progressLabel: "not on Weblate" },
    { state: "pending", label: "Resolving..." },
];

export class TranslateModePanel extends Component {
    static props = {};
    static template = "test_translation_mode.TranslateModePanel";

    displayText = displayText;

    setup() {
        this.service = useService("translate_mode");
        this.serviceState = useState(this.service.state);
        this.state = useState({
            filter: "",
            // Terms not on Weblate can't be translated, so they start collapsed.
            collapsed: { unknown: true },
            warningDismissed: loadPreference("warningDismissed"),
        });
        this.listRef = useRef("list");
    }

    getCategories() {
        const filter = this.state.filter.trim();
        const isListed = (term) =>
            isListedTerm(term) && (!filter || (term && this._matches(term, filter)));
        const byState = Object.fromEntries(CATEGORIES.map(({ state }) => [state, []]));
        for (const id of this.serviceState.pageTermIds) {
            const term = this.serviceState.terms[id];
            if (isListed(term)) {
                const state = getTermState(term);
                byState[state].push({ id, term, state });
            }
        }
        return CATEGORIES.map((category) => ({
            ...category,
            items: byState[category.state],
        })).filter((category) => category.items.length);
    }

    /**
     * Number of terms in each state, for the progress bar and its legend.
     *
     * @param {ReturnType<TranslateModePanel["getCategories"]>} categories
     */
    getProgress(categories) {
        const parts = categories
            .filter(({ progressLabel }) => progressLabel)
            .map(({ state, items, progressLabel }) => ({
                state,
                count: items.length,
                label: progressLabel,
            }));
        return { parts, total: parts.reduce((total, { count }) => total + count, 0) };
    }

    /**
     * Expand a category of the list and scroll to it.
     *
     * @param {string} state
     */
    showCategory(state) {
        this.state.collapsed[state] = false;
        // Once the expanded category is rendered.
        requestAnimationFrame(() =>
            this.listRef.el
                ?.querySelector(`[data-category="${state}"]`)
                ?.scrollIntoView({ block: "start", behavior: "smooth" })
        );
    }

    dismissWarning() {
        this.state.warningDismissed = true;
        savePreference("warningDismissed", true);
    }

    /**
     * @param {{ id: string }} item
     */
    getDetails({ id }) {
        const places = this.serviceState.pageSummary.places[id] || [];
        return formatDetails(places, this.serviceState.terms[id]);
    }

    /**
     * @param {{ id: string }} item
     */
    isHidden({ id }) {
        return Boolean(this.serviceState.pageSummary.hidden[id]);
    }

    /**
     * @param {string} id
     */
    onTermRowClick(id) {
        this.service.selectTerm(this.serviceState.selectedTermId === id ? null : id);
    }

    /**
     * Rows hold a link, so they can't be buttons: they act like one with the keyboard.
     *
     * @param {KeyboardEvent} ev
     * @param {string} id
     */
    onTermRowKeydown(ev, id) {
        if (ev.target === ev.currentTarget && (ev.key === "Enter" || ev.key === " ")) {
            // Space would scroll the list.
            ev.preventDefault();
            this.onTermRowClick(id);
        }
    }

    toggleCategory(state) {
        this.state.collapsed[state] = !this.state.collapsed[state];
    }

    togglePanel() {
        this.service.setPanelOpen(!this.serviceState.panelOpen);
    }

    /**
     * @param {import("../../resolve/resolve").ResolvedTerm} term
     * @param {string} filter
     */
    _matches(term, filter) {
        return (
            normalizedMatch(term.source, filter).match ||
            (term.translation && normalizedMatch(term.translation, filter).match) ||
            normalizedMatch(term.module, filter).match
        );
    }
}
