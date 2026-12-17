import { Component, proxy, useProps } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { showPreview } from "@website/utils/misc";

export class DraftPreviewSystrayItem extends Component {
    static template = "website.DraftPreviewSystrayItem";
    static components = { Dropdown, DropdownItem };
    props = useProps({});

    setup() {
        this.websiteService = useService("website");
        this.ui = useService("ui");
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = proxy({
            isDraftPreview: this.websiteService.isDraftPreview,
            hasDraft: this.websiteService.hasDraft,
            changes: [],
        });
        const websiteSystrayRegistry = registry.category("website_systray");
        useBus(websiteSystrayRegistry, "CONTENT-UPDATED", () => {
            this.state.isDraftPreview = this.websiteService.isDraftPreview;
            this.state.hasDraft = this.websiteService.hasDraft;
            this.loadChanges();
        });
        this.loadChanges();
    }

    show(isDraftPreview) {
        if (isDraftPreview !== this.state.isDraftPreview) {
            this.state.isDraftPreview = isDraftPreview;
            this.reloadIframe();
        }
    }

    get pageKey() {
        return this.websiteService.currentWebsite.metadata.viewXmlid;
    }

    get hasPageChanges() {
        return this.state.changes.some((change) => change.key === this.pageKey);
    }

    get changeNames() {
        return this.state.changes.map((change) => change.name).join(", ");
    }

    async loadChanges() {
        this.state.changes = this.state.hasDraft
            ? await this.orm.call("website", "get_draft_changes", [
                  [this.websiteService.currentWebsiteId],
              ])
            : [];
    }

    /**
     * @param {boolean} isPageOnly only publish the own content of the page
     *   shown, which leaves the rest of the draft as it is
     */
    async publishDraft(isPageOnly) {
        const changesLeft = await this.orm.call(
            "website",
            "publish_draft",
            [[this.websiteService.currentWebsiteId]],
            { view_key: isPageOnly ? this.pageKey : undefined }
        );
        if (changesLeft.length) {
            this.notification.add(_t("This page is live. The rest of your draft is not."), {
                type: "success",
            });
            this.reloadIframe();
        } else {
            this.notification.add(_t("Your draft is live. Your visitors see it now."), {
                type: "success",
            });
            this.state.isDraftPreview = false;
            this.state.hasDraft = false;
            this.reloadIframe();
        }
    }

    reloadIframe() {
        const contentWindow = this.websiteService.contentWindow;
        if (!contentWindow) {
            return;
        }
        this.ui.block();
        contentWindow.frameElement.addEventListener("load", () => this.ui.unblock(), {
            once: true,
        });
        showPreview(contentWindow, { draft: this.state.isDraftPreview });
    }
}
