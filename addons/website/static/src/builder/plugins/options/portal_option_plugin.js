import { Plugin, shared } from "@html_editor/plugin";
import { registry } from "@web/core/registry";
import { StyleAction } from "@html_builder/core/core_builder_action_plugin";
import { BuilderAction } from "@html_builder/core/builder_action";

/**
 * @typedef { Object } PortalCards
 * @property {{ id: number, name: string, sequence: number, show_in_portal: boolean }[]} entries
 * @property { boolean } [hasPendingChanges]
 *
 * @typedef { Object } PortalOptionHistoryChanges
 * @property {{ before: PortalCards, after: PortalCards }} portal_cards
 * @property {{ before: string, after: string }} portal_gap
 */

export class PortalOptionPlugin extends Plugin {
    static id = "portalOption";
    static dependencies = ["customizeWebsite", "history"];
    static shared = shared(["getPortalCards", "loadPortalCards", "updatePortalCards"]);
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        history_changes_properties: {
            portal_cards: {
                apply: ({ after }) => this.setPortalCards(after),
                revert: ({ before }) => this.setPortalCards(before),
            },
            portal_gap: {
                apply: ({ after }) =>
                    this.document.documentElement.style.setProperty("--portal-card-gap", after),
                revert: ({ before }) =>
                    this.document.documentElement.style.setProperty("--portal-card-gap", before),
            },
        },
        builder_actions: {
            SetStylePortalCardAction,
            SetPortalCardGapAction,
            UpdatePortalCardListAction,
        },
        anchor_excluded_selectors: ".o_portal_index_card",
        properties: { predicate: ".o_portal_index_card > *", immutableLink: true },
        on_will_save_handlers: this.savePortalOptions.bind(this),
    };

    getPortalCards() {
        return this.portalCards;
    }

    async loadPortalCards() {
        if (!this.portalCards) {
            const entries = await this.services.orm.searchRead(
                "portal.entry",
                [["category", "!=", "alert"]],
                ["name", "id", "sequence", "show_in_portal"]
            );
            this.portalCards = entries.filter((entry) => {
                const cardEl = this.document.querySelector(
                    `.o_portal_index_card[data-id='${entry.id}']`
                );
                // Cards still hidden by business logic, such as unavailable
                // payment methods, are omitted from the option.
                return (
                    cardEl &&
                    (cardEl.dataset.hiddenByBusinessRule !== "1" ||
                        !cardEl.classList.contains("d-none"))
                );
            });
        }
        return this.portalCards;
    }

    async updatePortalCards(entries) {
        const before = { entries: this.portalCards, hasPendingChanges: this.hasPendingChanges };
        const after = { entries, hasPendingChanges: true };
        this.dependencies.history.stage("portal_cards", { before, after });
    }

    /**
     * Restore the portal card state and update the cards in the DOM.
     *
     * @param {Object} state
     * @param {{id: number, name: string, sequence: number, show_in_portal: boolean}[]} state.entries
     * @param {boolean} [state.hasPendingChanges]
     * @returns {void}
     */
    setPortalCards({ entries, hasPendingChanges }) {
        this.portalCards = entries;
        this.hasPendingChanges = hasPendingChanges;
        this.applyPortalCardsToDOM(entries);
    }

    applyPortalCardsToDOM(entries) {
        const portalCardsEl = this.document.querySelector(".o_portal_cards");
        if (!portalCardsEl) {
            return;
        }
        for (const entry of entries) {
            const cardEl = portalCardsEl.querySelector(
                `.o_portal_index_card[data-id='${entry.id}']`
            );
            if (!cardEl) {
                continue;
            }
            cardEl.dataset.showInPortal = entry.show_in_portal;
            // Use the static template attribute rather than the current d-none class,
            // which is stale on undo/redo replay.
            const hiddenByBusinessRule = cardEl.dataset.hiddenByBusinessRule === "1";
            cardEl.classList.toggle("d-none", !entry.show_in_portal || hiddenByBusinessRule);
            portalCardsEl.append(cardEl);
        }
    }

    async savePortalOptions() {
        if (this.hasPendingChanges) {
            const entries = this.portalCards;
            await this.services.orm.webSaveMulti(
                "portal.entry",
                entries.map((entry) => entry.id),
                entries.map((entry, index) => ({
                    sequence: (index + 1) * 10,
                    show_in_portal: entry.show_in_portal,
                })),
                { specification: {} }
            );
        }
        const portalCardGap =
            this.document.documentElement.style.getPropertyValue("--portal-card-gap");
        if (portalCardGap) {
            await this.dependencies.customizeWebsite.customizeWebsiteVariables(
                { "portal-card-gap": portalCardGap },
                "null",
                false,
                false
            );
        }
    }
}

export class SetPortalCardGapAction extends BuilderAction {
    static id = "setPortalCardGap";
    static dependencies = ["customizeWebsite", "history"];

    getValue() {
        return (
            this.document.documentElement.style.getPropertyValue("--portal-card-gap") ||
            this.dependencies.customizeWebsite.getWebsiteVariableValue("portal-card-gap")
        );
    }

    apply({ value }) {
        const previousValue = this.getValue();
        this.dependencies.history.stage("portal_gap", {
            before: previousValue,
            after: value,
        });
    }
}

export class SetStylePortalCardAction extends StyleAction {
    static id = "setStylePortalCard";
    static dependencies = ["customizeWebsite", "color"];

    setup() {
        this.preview = false;
        this.dependencies.customizeWebsite.withCustomHistory(this);
    }
    /**
     * Applies the specified style to portal cards.
     *
     * @param {Object} params - Contains mainParam with the CSS property name
     * @param {string} value - The value to apply for the style property
     *
     */
    async apply({ params, value }) {
        const styleName = params.mainParam;
        const variableMap = {
            "border-style": "portal-card-border-style",
            "border-radius": "portal-card-border-radius",
            "border-width": "portal-card-border-width",
            "border-color": "portal-card-border-color",
        };

        if (styleName in variableMap) {
            if (styleName === "border-color") {
                return this.dependencies.customizeWebsite.customizeWebsiteColors({
                    [variableMap[styleName]]: value,
                });
            }
            return this.dependencies.customizeWebsite.customizeWebsiteVariables({
                [variableMap[styleName]]: value,
            });
        }
    }
}

export class UpdatePortalCardListAction extends BuilderAction {
    static id = "updatePortalCardList";
    static dependencies = ["portalOption"];

    setup() {
        this.preview = false;
    }
    async prepare() {
        await this.dependencies.portalOption.loadPortalCards();
    }
    apply({ editingElement, value }) {
        return this.dependencies.portalOption.updatePortalCards(JSON.parse(value), editingElement);
    }
    getValue() {
        return JSON.stringify(this.dependencies.portalOption.getPortalCards());
    }
}

registry.category("website-plugins").add(PortalOptionPlugin.id, PortalOptionPlugin);
