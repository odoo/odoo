import { Plugin } from "@html_editor/plugin";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { renderToElement } from "@web/core/utils/render";

const PAGES = [
    {
        name: "confirm",
        selector: "#oe_structure_mailing_confirm_unsubscribe_top",
        label: _t("Confirm unsubscription?"),
    },
    {
        name: "unsubscribed",
        selector: "#oe_structure_mailing_unsubscribed_top",
        label: _t("You're unsubscribed"),
    },
    {
        name: "resubscribed",
        selector: "#oe_structure_mailing_resubscribed_top",
        label: _t("You're resubscribed"),
    },
    {
        name: "preferences",
        selector: "#oe_structure_mailing_preferences_top",
        label: _t("Manage my Preferences"),
    },
    {
        name: "blocklisted",
        selector: "#oe_structure_mailing_blocklisted_top",
        label: _t("I don't want marketing emails"),
    },
];

/**
    This plugin allows website editors to quickly switch between versions of the
    mailing unsubscription/management pages.
 */
export class MailingPageEditorSwitcherPlugin extends Plugin {
    static id = "mailingPageEditorSwitcher";
    static dependencies = ["savePlugin"];

    setup() {
        this.pages = PAGES;
        const currentPage = this.pages.find((page) => this.editable.querySelector(page.selector));
        if (currentPage) {
            this.switcherEl = renderToElement("website_mass_mailing.mailingPageEditorSwitcher", {
                pages: this.pages,
                currentPageName: currentPage.name,
                onPageClick: this.onPageClick.bind(this),
            });
            this.editable.querySelector(".o_mailing_portal_body").before(this.switcherEl);
        }
    }

    destroy() {
        this.switcherEl?.remove();
        super.destroy();
    }

    async onPageClick(ev) {
        const url = ev.currentTarget.pathname;
        this.services.ui.block();
        try {
            await this.dependencies.savePlugin.save();
            await this.config.reloadEditor({ url });
        } finally {
            this.services.ui.unblock();
        }
    }
}

registry
    .category("website-plugins")
    .add(MailingPageEditorSwitcherPlugin.id, MailingPageEditorSwitcherPlugin);
