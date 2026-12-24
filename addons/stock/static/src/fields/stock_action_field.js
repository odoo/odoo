import { Component, useProps, t, usePlugin } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { evaluateExpr } from "@web/core/py_js/py";
import { floatField, FloatField, floatFieldProps } from "@web/views/fields/float/float_field";
import {
    monetaryField,
    MonetaryField,
    monetaryFieldProps,
} from "@web/views/fields/monetary/monetary_field";
import { registry } from "@web/core/registry";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";
import { ORM } from "@web/core/orm_plugin";

const fieldRegistry = registry.category("fields");

class StockActionField extends Component {
    props = useProps({
        ...floatFieldProps,
        ...monetaryFieldProps,
        actionName: t.string().optional(),
        methodName: t.string().optional(),
        actionContext: t.string().optional(),
        disabled: t.string().optional(),
        muteEmpty: t.boolean().optional(),
    });
    static components = {
        FloatField,
        MonetaryField,
    }
    static template = "stock.actionField";

    setup() {
        super.setup();
        this.actionPlugin = usePlugin(ActionPlugin);
        this.orm = usePlugin(ORM);
        this.fieldType = this.props.record.fields[this.props.name].type;
    }
    
    extractProps () {
        const keysToRemove = ["actionName", "methodName", "actionContext", "disabled", "muteEmpty"];
        return Object.fromEntries(
         Object.entries(this.props).filter(([prop]) => !keysToRemove.includes(prop))
       );
    }

    get disabled() {
         return this.props.disabled ? evaluateExpr(this.props.disabled, this.props.record.evalContext) : false;
    }

    _onClick(ev) {
        ev.stopPropagation();
        ev.preventDefault();

        // Get the action name from props.options
        const actionName = this.props.actionName;
        const actionContext = evaluateExpr(this.props.actionContext, this.props.record.evalContext);
        if (this.props.methodName) {
            return this.actionPlugin.doActionButton({
                type: "object",
                name: this.props.methodName,
                resModel: this.props.record.resModel,
                resId: this.props.record.resId,
                context: { ...this.props.record.context, ...actionContext },
            });
        }

        // Use the action service to perform the action
        this.actionPlugin.doAction(actionName, {
            additionalContext: { ...this.props.record.context, ...actionContext },
        });
    }
}

const stockActionField = {
    ...floatField,
    ...monetaryField,
    component: StockActionField,
    supportedOptions: [
        ...Object.values(
            Object.fromEntries(
                [...floatField.supportedOptions, ...monetaryField.supportedOptions].map(
                    (option) => [option.name, option]
                )
            )
        ),
        {
            label: _t("Action Name"),
            name: "action_name",
            type: "string",
        },
    ],
    extractProps: (...args) => {
        const [{ context, fieldType, options }] = args;
        const action_props = {
            actionName: options.action_name,
            methodName: options.method_name,
            disabled: options.disabled,
            muteEmpty: options.mute_empty,
            actionContext: context,
        }
        let props = {...action_props}
        if (fieldType === "monetary") {
            props = { ...action_props, ...monetaryField.extractProps(...args) };
        } else if (fieldType === "float") {
            props = { ...action_props, ...floatField.extractProps(...args) };
        };
        return props;
    },
};

fieldRegistry.add("stock_action_field", stockActionField);
