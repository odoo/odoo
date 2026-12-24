import { _t } from "@web/core/l10n/translation";
import { usePageManager } from "./page_manager_hook";
import { PageSearchModel } from "./page_search_model";
import { registry } from "@web/core/registry";
import { listView } from "@web/views/list/list_view";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { DeletePageDialog, DuplicatePageDialog } from "@website/components/dialog/page_properties";
import { useService } from "@web/core/utils/hooks";
import { rpc } from "@web/core/network/rpc";
import { checkLinkStatus } from "@website/utils/misc";

export class PageListController extends listView.Controller {
    static components = {
        ...listView.Controller.components,
    };

    /**
     * @override
     */
    setup() {
        super.setup();
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.ui = useService("ui");
        this.pageManager = usePageManager({
            resModel: this.props.resModel,
            createAction: this.props.context.create_action,
        });
        if (this.props.resModel === "website.page") {
            this.archiveEnabled = false;
        }
    }

    /**
     * @override
     */
    onClickCreate() {
        return this.pageManager.createWebsiteContent();
    }

    /**
     * Adds a "Publish/Unpublish" button to the 'action' menu of the list view.
     *
     * @override
     */
    getStaticActionMenuItems() {
        const menuItems = super.getStaticActionMenuItems();
        if (Object.prototype.hasOwnProperty.call(this.props.fields, "is_published")) {
            menuItems.publish = {
                sequence: 15,
                icon: "public",
                description: _t("Publish"),
                callback: async () => {
                    this.dialogService.add(ConfirmationDialog, {
                        title: _t("Publish Website Content"),
                        body: _t(
                            "%s record(s) selected, are you sure you want to publish them all?",
                            this.model.root.selection.length
                        ),
                        confirm: () => this.togglePublished(true),
                    });
                },
            };
            menuItems.unpublish = {
                sequence: 16,
                icon: "link_off",
                description: _t("Unpublish"),
                callback: async () => this.togglePublished(false),
            };
        }
        if (this.props.resModel === "website.page") {
            menuItems.checkSeo = {
                sequence: 17,
                icon: "search",
                description: _t("Check SEO"),
                callback: () => this.checkSeo(),
            };
            menuItems.duplicate.callback = async (records = []) => {
                const resIds = this.model.root.selection.map((record) => record.resId);
                this.dialog.add(DuplicatePageDialog, {
                    pageIds: resIds,
                    onDuplicate: () => {
                        this.env.searchModel.refreshFilterForAllWebsites();
                    },
                });
            };
        }
        return menuItems;
    }

    async onDeleteSelectedRecords() {
        const pageIds = this.model.root.selection.map((record) => record.resId);
        const newPageTemplateRecords = await rpc("/website/get_new_pages", {
            page_ids: pageIds,
        });
        this.dialogService.add(DeletePageDialog, {
            resIds: pageIds,
            resModel: this.props.resModel,
            onDelete: () => {
                this.model.root.deleteRecords();
            },
            hasNewPageTemplate: newPageTemplateRecords.some(
                (record) => record.is_new_page_template
            ),
        });
    }

    /**
     * Check the SEO of the selected pages, store the result and show it. The
     * server checks everything but their links, which are checked here as in
     * the SEO dialog.
     */
    async checkSeo() {
        const pageIds = await this.model.root.getResIds(true);
        this.ui.block();
        try {
            // By batches, as each page is rendered on the server
            const resultsByPageId = {};
            for (let index = 0; index < pageIds.length; index += 20) {
                this.setBlockMessage(
                    _t("Checking the pages... %(count)s/%(total)s", {
                        count: index,
                        total: pageIds.length,
                    })
                );
                Object.assign(
                    resultsByPageId,
                    await rpc("/website/seo/check_pages", {
                        page_ids: pageIds.slice(index, index + 20),
                    })
                );
            }
            const brokenLinks = await this.getBrokenLinks([
                ...new Set(Object.values(resultsByPageId).flatMap(({ links }) => links)),
            ]);
            const pageIdsByState = { optimized: [], not_optimized: [] };
            for (const [pageId, result] of Object.entries(resultsByPageId)) {
                const hasBrokenLinks = result.links.some((link) => brokenLinks.has(link));
                const state = result.has_issues || hasBrokenLinks ? "not_optimized" : "optimized";
                pageIdsByState[state].push(parseInt(pageId));
            }
            for (const [state, statePageIds] of Object.entries(pageIdsByState)) {
                if (statePageIds.length) {
                    await this.orm.call("website.page", "set_seo_check_state", [
                        statePageIds,
                        state,
                    ]);
                }
            }
        } finally {
            this.ui.unblock();
        }
        await this.model.load();
    }

    /**
     * Request the given links, a few at a time, showing the progress.
     *
     * @param {string[]} links
     * @returns {Promise<Set<string>>} the broken links
     */
    async getBrokenLinks(links) {
        const brokenLinks = new Set();
        const linksToCheck = [...links];
        let checkedCount = 0;
        const checkLinks = async () => {
            while (linksToCheck.length) {
                const link = linksToCheck.shift();
                const status = await checkLinkStatus(link);
                if (status === "error" || status === "failed") {
                    brokenLinks.add(link);
                }
                checkedCount++;
                this.setBlockMessage(
                    _t("Checking the links... %(count)s/%(total)s", {
                        count: checkedCount,
                        total: links.length,
                    })
                );
            }
        };
        // Check the page local `href`s 5 at a time.
        await Promise.all(Array.from({ length: 5 }, checkLinks));
        return brokenLinks;
    }

    setBlockMessage(message) {
        this.ui.unblock();
        this.ui.block({ message });
    }

    async togglePublished(publish) {
        const resIds = this.model.root.selection.map((record) => record.resId);
        await this.orm.write(this.props.resModel, resIds, { is_published: publish });
        this.actionService.switchView("list");
    }
}

export class PageListRenderer extends listView.Renderer {
    static recordRowTemplate = "website.PageListRenderer.RecordRow";
}

export const PageListView = {
    ...listView,
    Renderer: PageListRenderer,
    Controller: PageListController,
    SearchModel: PageSearchModel,
};

registry.category("views").add("website_pages_list", PageListView);
