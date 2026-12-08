import { Component, t, useProps } from "@odoo/owl";
import { AutoComplete } from "@web/core/autocomplete/autocomplete";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/**
 * Reference field listing at once the sales, purchase and manufacturing
 * orders (any model of the reference field selection), grouped by model.
 */
export class OrderReferenceField extends Component {
    static template = "stock.OrderReferenceField";
    static components = { AutoComplete };
    props = useProps({
        ...standardFieldProps,
        placeholder: t.string().optional(),
    });

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.sources = [
            {
                placeholder: _t("Loading..."),
                options: this.loadOptions.bind(this),
                optionSlot: "option",
            },
        ];
    }

    get value() {
        return this.props.record.data[this.props.name];
    }

    get displayName() {
        return this.value ? this.value.displayName : "";
    }

    async loadOptions(request) {
        const { data } = this.props.record;
        const groups = await this.orm.call("stock.picking", "search_order_references", [], {
            name: request || "",
            picking_type_code: data.picking_type_code || false,
            partner_id: data.partner_id?.id || false,
            company_id: data.company_id?.id || false,
        });
        const options = [];
        for (const group of groups) {
            if (!group.records.length) {
                continue;
            }
            options.push({
                label: group.label,
                cssClass: "o_order_reference_header",
                data: { header: true },
            });
            for (const record of group.records) {
                options.push({
                    label: record.display_name,
                    data: { partner: record.partner },
                    onSelect: () => this.update(group.model, record),
                });
            }
        }
        if (!options.length) {
            options.push({ label: _t("No order found") });
        }
        return options;
    }

    update(resModel, record) {
        this.props.record.update({
            [this.props.name]: { resModel, resId: record.id, displayName: record.display_name },
        });
    }

    onChange({ inputValue }) {
        if (!inputValue) {
            this.props.record.update({ [this.props.name]: false });
        }
    }

    async openRecord() {
        const { resModel, resId } = this.value;
        if (!this.props.readonly && !(await this.props.record.save())) {
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: resModel,
            res_id: resId,
            views: [[false, "form"]],
            target: "current",
        });
    }
}

export const orderReferenceField = {
    component: OrderReferenceField,
    displayName: _t("Order Reference"),
    supportedTypes: ["reference"],
    extractProps: ({ placeholder }) => ({ placeholder }),
};

registry.category("fields").add("order_reference", orderReferenceField);
