import { Component, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

export class ApplicationCountField extends Component {
    static template = "hr_recruitment.ApplicationCountField"
    props = useProps(standardFieldProps);

    setup() {
        this.action = useService("action");
    }

    get label() {
        return _t("%s Application(s)", this.props.record.data[this.props.name]);
    }

    openApplications() {
        this.action.doActionButton({
            type: "object",
            name: "action_open_applications",
            resModel: this.props.record.resModel,
            resId: this.props.record.resId,
        });
    }
}

registry.category("fields").add("application_count", {
    component: ApplicationCountField,
    supportedTypes: ["integer"],
});
