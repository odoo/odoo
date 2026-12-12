import { registry } from "@web/core/registry";
import { Component, t, useProps } from "@odoo/owl";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { useService } from "@web/core/utils/hooks";

const WARNING_TYPE_ORDER = ["danger", "warning", "info"];

export class ActionableErrors extends Component {
    static template = "account.ActionableErrors";

    props = useProps({
        errorData: t.object().optional(),
    });

    setup() {
        super.setup();
        this.actionService = useService("action");
        this.orm = useService("orm");
    }

    get errorData() {
        return this.props.errorData;
    }

    async handleOnClick(errorData){
        if (errorData.action?.view_mode) {
            // view_mode is not handled JS side
            errorData.action['views'] = errorData.action.view_mode.split(',').map(mode => [false, mode]);
            delete errorData.action['view_mode'];
        }
        if (errorData.action?.id && typeof errorData.action.help === "string") {
            // The action reached us through a Json field, so its help is plain
            // text. Don't trust that value as HTML: use the help of the action
            // record itself, which the web client loads as HTML, provided both
            // are the same.
            const { help } = await this.actionService.loadAction(errorData.action.id);
            if (help && help.toString() === errorData.action.help) {
                errorData.action.help = help;
            }
        }
        if (errorData.action_call) {
            const [model, method, args] = errorData.action_call;
            await this.orm.call(model, method, [args]);
            this.env.model.action.doAction("soft_reload");
        } else {
            this.env.model.action.doAction(errorData.action);
        }
    }

    get sortedActionableErrors() {
        return this.errorData && Object.fromEntries(
            Object.entries(this.errorData).sort(
                (a, b) =>
                    WARNING_TYPE_ORDER.indexOf(a[1]["level"] || "warning") -
                    WARNING_TYPE_ORDER.indexOf(b[1]["level"] || "warning"),
            ),
        );
    }
}

export class ActionableErrorsField extends ActionableErrors {
    props = useProps(standardFieldProps);

    get errorData() {
        return this.props.record.data[this.props.name];
    }
}

export const actionableErrorsField = {component: ActionableErrorsField};
registry.category("fields").add("actionable_errors", actionableErrorsField);
