import { Component, onWillStart, proxy, useProps, t } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { EditInBackendSystrayItem } from "./edit_in_backend";
import { EditWebsiteSystrayItem } from "./edit_website_systray_item";
import { MobilePreviewSystrayItem } from "./mobile_preview_systray";
import { NewContentSystrayItem } from "./new_content_systray_item";
import { PublishSystrayItem } from "./publish_website_systray_item";
import { WebsiteSwitcherSystrayItem } from "./website_switcher_systray_item";
import { DraftPreviewSystrayItem } from "./draft_preview_systray_item";

export class WebsiteSystrayItem extends Component {
    static template = "website.WebsiteSystrayItem";
    props = useProps({
        onNewPage: t.function(),
        onEditPage: t.function(),
        iframeLoaded: t.promise(),
        newInstalledModule: t.string().optional(),
    });
    static components = {
        MobilePreviewSystrayItem,
        WebsiteSwitcherSystrayItem,
        EditInBackendSystrayItem,
        NewContentSystrayItem,
        EditWebsiteSystrayItem,
        PublishSystrayItem,
        DraftPreviewSystrayItem,
    };

    setup() {
        this.website = useService("website");
        this.websiteContext = proxy(this.website.context);
        onWillStart(async () => {
            this.iframeEl = await this.props.iframeLoaded;
        });
    }

    toggleVersionHistory() {
        this.websiteContext.showVersionHistory = this.websiteContext.showVersionHistory ? false : "page";
    }

    get hasMultiWebsites() {
        return this.website.websites.length > 1;
    }

    get canPublish() {
        return this.website.currentWebsite && this.website.currentWebsite.metadata.canPublish;
    }

    get isRestrictedEditor() {
        return this.website.isRestrictedEditor;
    }

    get hasEditableRecordInBackend() {
        return this.website.hasEditableRecordInBackend;
    }

    get canEdit() {
        return (
            this.website.currentWebsite &&
            (this.website.currentWebsite.metadata.editable ||
                this.website.currentWebsite.metadata.translatable)
        );
    }

    get editWebsiteSystrayItemProps() {
        return {
            onNewPage: this.props.onNewPage,
            onEditPage: this.props.onEditPage,
            iframeEl: this.iframeEl,
        };
    }
}
