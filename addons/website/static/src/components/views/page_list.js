import { _t } from "@web/core/l10n/translation";
import { usePageManager } from "./page_manager_hook";
import { PageSearchModel } from "./page_search_model";
import { registry } from "@web/core/registry";
import { listView } from "@web/views/list/list_view";
import { AlertDialog, ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { DeletePageDialog, DuplicatePageDialog } from "@website/components/dialog/page_properties";
import { useService } from "@web/core/utils/hooks";
import { rpc } from "@web/core/network/rpc";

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

    /**
     * @override
     */
    onAskMultiSaveConfirmation(changes, validSelectedRecords) {
        if (this.props.resModel === "website.page" && "url" in changes) {
            if (this.model.root.selection.length > 1) {
                return this.preventMultiPageUrlUpdate();
            }
            return this.confirmPageUrlUpdate();
        }
        return super.onAskMultiSaveConfirmation(changes, validSelectedRecords);
    }

    /**
     * Warns the user that the URL can only be changed one page at a time, as
     * several pages cannot share the same URL.
     *
     * @returns {Promise<boolean>} always false, so that the change is discarded
     */
    preventMultiPageUrlUpdate() {
        return new Promise((resolve) => {
            this.dialog.add(
                AlertDialog,
                {
                    body: _t("The URL can only be changed for one page at a time."),
                    confirm: () => resolve(false),
                },
                { onClose: () => resolve(false) }
            );
        });
    }

    /**
     * Asks the user to confirm the update of the URL of a page, as the links
     * pointing to the old URL are not redirected.
     *
     * @returns {Promise<boolean>} true if the update is confirmed
     */
    confirmPageUrlUpdate() {
        return new Promise((resolve) => {
            this.dialog.add(
                ConfirmationDialog,
                {
                    body: _t(
                        "Some links pointing to the old URL may return a 404 error. Do you want to update it?"
                    ),
                    confirmLabel: _t("Update"),
                    confirm: () => resolve(true),
                    cancelLabel: _t("Cancel"),
                    cancel: () => resolve(false),
                },
                { onClose: () => resolve(false) }
            );
        });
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
