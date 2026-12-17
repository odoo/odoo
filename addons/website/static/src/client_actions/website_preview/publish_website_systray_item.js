import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { CheckBox } from "@web/core/checkbox/checkbox";
import { useService, useBus } from "@web/core/utils/hooks";
import { Component, proxy, useProps } from "@odoo/owl";
import { RelativePublishTime } from "./relative_publish_time";

const websiteSystrayRegistry = registry.category("website_systray");

export class PublishSystrayItem extends Component {
    static template = "website.PublishSystrayItem";
    static components = {
        CheckBox,
        RelativePublishTime,
    };
    props = useProps({});

    setup() {
        this.website = useService("website");
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.websiteCustomMenus = useService("website_custom_menus");

        this.state = proxy({
            published: false,
            scheduled: false,
            publishOn: false,
            formattedPublishAt: false,
            processing: false,
            isDraftPreview: this.website.isDraftPreview,
        });
        this.updateState();

        // TODO: website service should share a reactive
        useBus(websiteSystrayRegistry, "CONTENT-UPDATED", this.updateState.bind(this));
    }

    get label() {
        return this.state.published ? _t("Published") : _t("Unpublished");
    }

    onContainerClick() {
        if (this.state.scheduled) {
            return;
        }
        this.publishContent();
    }

    async publishContent() {
        if (this.state.processing) {
            return;
        }
        this.state.published = !this.state.published;
        const {
            metadata: { mainObject },
        } = this.website.currentWebsite;
        this.state.processing = true;
        try {
            const published = await this.orm.call(mainObject.model, "website_publish_button", [
                [mainObject.id],
            ]);
            this.state.published = published;
            if (this.state.published) {
                this.state.scheduled = false;
                this.state.publishOn = false;
                this.state.formattedPublishAt = false;
            }
            return published;
        } catch (err) {
            this.state.published = !this.state.published;
            throw err;
        } finally {
            this.state.processing = false;
        }
    }

    updateState = () => {
        const metadata = this.website.currentWebsite?.metadata || {};
        this.state.published = !!metadata.isPublished;
        const publishOn = metadata.publishOn;
        this.state.scheduled = !!publishOn;
        this.state.publishOn = publishOn
            ? deserializeDateTime(publishOn, {
                  tz: this.website.currentWebsite.metadata?.mainObject?.tz,
              })
            : false;
        this.state.formattedPublishAt = formatDateTime(this.state.publishOn) || false;
        this.state.isDraftPreview = this.website.isDraftPreview;
    };

    triggerPublish() {
        this.state.published = true;
        this.state.scheduled = false;
        this.state.publishOn = false;
        this.state.formattedPublishAt = false;
    }

    editInBackend() {
        const {
            metadata: { mainObject },
        } = this.website.currentWebsite;
        if (mainObject.model === "website.page") {
            this.websiteCustomMenus.open({
                xmlid: "website.menu_page_properties",
            });
        } else {
            this.actionService.doAction({
                res_model: mainObject.model,
                res_id: mainObject.id,
                views: [[false, "form"]],
                type: "ir.actions.act_window",
                view_mode: "form",
            });
        }
    }
}
