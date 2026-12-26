import { Component, onWillStart, proxy, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { ModelFieldSelector } from "@web/core/model_field_selector/model_field_selector";
import { rpc } from "@web/core/network/rpc";

export class FieldSelectorDialog extends Component {
    static template = "website.FieldSelectorDialog";
    static components = { Dialog, ModelFieldSelector };
    props = useProps({
        records: t.object(),
        expression: t.string().optional(),
        defaultValue: t.string().optional(),
        confirm: t.function(),
        close: t.function(),
    });

    setup() {
        const [recordExpression, fieldName] = this.props.expression?.split(".") || [];
        const isCurrentFieldInScope = recordExpression in this.props.records;
        this.state = proxy({
            recordExpression: isCurrentFieldInScope
                ? recordExpression
                : Object.keys(this.props.records)[0],
            fieldName: isCurrentFieldInScope ? fieldName : "",
            defaultValue: this.props.defaultValue || "",
        });
        this.allowedFieldNames = {};
        onWillStart(async () => {
            // TO check: it can become inefficient
            const models = new Set(Object.values(this.props.records).map(({ model }) => model));
            await Promise.all(
                [...models].map(async (model) => {
                    const fieldNames = await rpc("/website/field/allowed_fields", { model });
                    this.allowedFieldNames[model] = new Set(fieldNames);
                })
            );
        });
    }

    get recordExpressions() {
        return Object.keys(this.props.records);
    }

    get resModel() {
        return this.props.records[this.state.recordExpression].model;
    }

    filterField(fieldDef, path, resModel) {
        console.log(fieldDef.type);
        return (
            ["char", "text", "binary"].includes(fieldDef.type) &&
            !!this.allowedFieldNames[resModel]?.has(fieldDef.name)
        );
    }

    onRecordExpressionChange(ev) {
        this.state.recordExpression = ev.target.value;
        this.state.fieldName = "";
    }

    onFieldChange(path) {
        this.state.fieldName = path;
    }

    onDefaultValueInput(ev) {
        this.state.defaultValue = ev.target.value;
    }

    async onConfirm() {
        await this.props.confirm(
            this.state.recordExpression,
            this.state.fieldName,
            this.state.defaultValue
        );
        this.props.close();
    }
}
