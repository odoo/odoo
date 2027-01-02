import { formatDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { pick } from "@web/core/utils/objects";
import { Component, useProps } from "@odoo/owl";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { useViewButtonHandler } from "@web/views/view_button/view_button_hook";

/**
 * SEO status of a page, from its last SEO check, which opens the page with the
 * SEO optimizer.
 */
class SeoCheckField extends Component {
    static template = "website.SeoCheckField";
    props = useProps({ ...standardFieldProps });

    handleViewButton = useViewButtonHandler();

    get checkState() {
        return this.props.record.data[this.props.name];
    }

    get tooltip() {
        if (!this.checkState) {
            return _t("SEO not checked yet");
        }
        return _t("Last check on %s", formatDateTime(this.props.record.data.seo_check_date));
    }

    get ariaLabel() {
        if (this.checkState === "optimized") {
            return _t("SEO optimized. %s", this.tooltip);
        }
        if (this.checkState === "not_optimized") {
            return _t("SEO needs attention. %s", this.tooltip);
        }
        return this.tooltip;
    }

    onClick() {
        this.handleViewButton({
            clickParams: {
                type: "object",
                name: "action_optimize_seo",
            },
            getResParams: () =>
                pick(this.props.record, "context", "evalContext", "resModel", "resId", "resIds"),
        });
    }
}

registry.category("fields").add("website_seo_check", {
    component: SeoCheckField,
    fieldDependencies: [{ name: "seo_check_date", type: "datetime" }],
});
