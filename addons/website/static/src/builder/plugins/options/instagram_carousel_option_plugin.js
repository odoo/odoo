import { BuilderAction } from "@html_builder/core/builder_action";
import { Plugin, shared } from "@html_editor/plugin";
import { registry } from "@web/core/registry";
import { setDatasetIfUndefined } from "./dynamic_snippet_option_plugin";
import { InstagramAccountDialog } from "./instagram_account_dialog";

export class InstagramCarouselOptionPlugin extends Plugin {
    static id = "instagramCarouselOption";
    static shared = shared(["connectAccount"]);
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        builder_actions: {
            InstagramAccountAction,
            ConnectInstagramAccountAction,
        },
        on_snippet_dropped_handlers: this.onSnippetDropped.bind(this),
        can_adapt_items_per_slide_predicates: (carouselEl) =>
            carouselEl.matches(".s_dynamic_snippet_instagram") ? false : undefined,
        // Clicking on a post or on the title selects an inner section, which
        // has no option: show the options of the snippet instead.
        auto_unfold_container_providers: {
            selector: ".s_dynamic_snippet_instagram section",
            target: ".s_dynamic_snippet_instagram",
        },
    };

    async onSnippetDropped({ snippetEl }) {
        if (snippetEl.matches(".s_dynamic_snippet_instagram")) {
            if (!snippetEl.dataset.numberOfRecords) {
                snippetEl.dataset.numberOfRecords = "8";
            }
            setDatasetIfUndefined(snippetEl, "numberOfElements", "4");
            setDatasetIfUndefined(snippetEl, "carouselInterval", "5000");
            if (snippetEl.dataset.instagramAccountId) {
                return;
            }
            const accountIds = await this.services.orm.search("website.instagram.account", [], {
                limit: 2,
            });
            let accountId;
            if (accountIds.length === 1) {
                [accountId] = accountIds;
            } else if (!accountIds.length && this.services.website.isDesigner) {
                accountId = await this.connectAccount();
            }
            if (accountId) {
                snippetEl.dataset.instagramAccountId = accountId;
            }
        }
    }

    /**
     * Open the dialog to connect an Instagram account.
     *
     * @returns {Promise<number|undefined>} the id of the connected account, if
     * any.
     */
    connectAccount() {
        return new Promise((resolve) => {
            let accountId;
            this.services.dialog.add(
                InstagramAccountDialog,
                {
                    onConnect: (connectedAccountId) => {
                        accountId = connectedAccountId;
                    },
                },
                { onClose: () => resolve(accountId) }
            );
        });
    }
}

/**
 * Select the account of the snippet, as a `BuilderMany2One` value.
 */
export class InstagramAccountAction extends BuilderAction {
    static id = "instagramAccount";
    apply({ editingElement, value }) {
        editingElement.dataset.instagramAccountId = JSON.parse(value).id;
    }
    clean({ editingElement }) {
        delete editingElement.dataset.instagramAccountId;
    }
    getValue({ editingElement }) {
        const accountId = editingElement.dataset.instagramAccountId;
        return accountId && JSON.stringify({ id: parseInt(accountId) });
    }
}

export class ConnectInstagramAccountAction extends BuilderAction {
    static id = "connectInstagramAccount";
    static dependencies = ["instagramCarouselOption"];
    load() {
        return this.dependencies.instagramCarouselOption.connectAccount();
    }
    apply({ editingElement, loadResult: accountId }) {
        if (accountId) {
            editingElement.dataset.instagramAccountId = accountId;
        }
    }
}

registry
    .category("website-plugins")
    .add(InstagramCarouselOptionPlugin.id, InstagramCarouselOptionPlugin);
