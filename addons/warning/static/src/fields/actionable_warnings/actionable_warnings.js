import { registry } from "@web/core/registry";
import { Component, useProps } from "@odoo/owl";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { useService } from "@web/core/utils/hooks";
import { ViewButton } from "@web/views/view_button/view_button";

export class ActionableWarningsField extends Component {
    static template = "warning.ActionableWarnings";

    props = useProps(standardFieldProps);

    static components = { ViewButton };

    setup() {
        super.setup();
        this.actionService = useService("action");
        this.orm = useService("orm");
    }

    async handleOnClick(warningData){
        let action = warningData.action;
        if (action.type === "object") {
            const args = action.args ? JSON.parse(action.args) : [];
            action = await this.orm.call(action.res_model, action.name, [action.res_ids, ...args], {
                context: action.context,
            });
            if (!action || typeof action !== "object") {
                return this.env.model.load();
            }
        }
        return this.actionService.doAction(action, {
            onClose: (onCloseInfo) =>  {
                if (!onCloseInfo?.noReload) {
                    this.env.model.load();
                }
            }
        });
    }

    get inListView() {
        return this.env.config.viewType === "list";
    }

    get warningsByLevel() {
        const result = { danger: [], warning: [] };
        for (const [key, issues] of Object.entries(this.props.record.data[this.props.name] || {})) {
            for (const [index, issue] of [issues].flat().entries()) {
                result[issue.level].push({ ...issue, id: `${key}_${index}` });
            }
        }
        return result;
    }

    get displayedWarnings() {
        const all = [
            ...this.warningsByLevel.danger,
            ...this.warningsByLevel.warning,
        ];
        return this.inListView ? all.slice(0, 1) : all;
    }

    get remainingCount() {
        const total = this.warningsByLevel.danger.length + this.warningsByLevel.warning.length;
        return total - this.displayedWarnings.length;
    }
}

export const actionableWarningsField = {
    component: ActionableWarningsField,
};
registry.category("fields").add("actionable_warnings", actionableWarningsField);
