import { Component, t, useProps } from "@odoo/owl";
import { AutoComplete } from "@web/core/autocomplete/autocomplete";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/**
 * Source Document widget (char field) that also links the transfer to an order.
 *
 * - Free text can still be encoded: it is saved in the char field and unlinks
 *   the order, if any.
 * - The dropdown lists at once the sales, purchase and manufacturing orders
 *   (the selection of the `referenceField` reference field): the orders of the
 *   transfer contact first, then the other ones grouped by model.
 *   Selecting one sets the char field to its name and the reference field to it.
 */
export class OrderReferenceField extends Component {
    static template = "stock.OrderReferenceField";
    static components = { AutoComplete };
    props = useProps({
        ...standardFieldProps,
        placeholder: t.string().optional(),
        referenceField: t.string(),
    });

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.pendingText = undefined;
        this.sources = [
            {
                placeholder: _t("Loading..."),
                options: this.loadOptions.bind(this),
                optionSlot: "option",
            },
        ];
        const { bus } = this.props.record.model;
        // Commit the typed text if the record is saved while the input still has the focus
        useBus(bus, "NEED_LOCAL_CHANGES", ({ detail }) => detail.proms.push(this.commitText()));
        useBus(bus, "WILL_SAVE_URGENTLY", () => this.commitText());
    }

    get text() {
        return this.props.record.data[this.props.name] || "";
    }

    get reference() {
        return this.props.record.data[this.props.referenceField];
    }

    async loadOptions(request) {
        const { data } = this.props.record;
        const groups = await this.orm.call("stock.picking", "search_order_references", [], {
            name: request || "",
            picking_type_id: data.picking_type_id?.id || false,
            location_id: data.location_id?.id || false,
            location_dest_id: data.location_dest_id?.id || false,
            partner_id: data.partner_id?.id || false,
            company_id: data.company_id?.id || false,
        });
        const options = [];
        for (const group of groups) {
            // The contact section mixes the models: show the model of each order
            const showModel = Boolean(group.contact);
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
                    data: {
                        partner: record.partner,
                        date: record.date,
                        modelLabel: showModel ? record.model_label : "",
                    },
                    onSelect: () => this.selectOrder(record.model, record),
                });
            }
        }
        if (!options.length) {
            options.push({ label: _t("No order found: the text is kept as is") });
        }
        return options;
    }

    selectOrder(resModel, record) {
        this.pendingText = undefined;
        this.props.record.update({
            [this.props.name]: record.display_name,
            [this.props.referenceField]: {
                resModel,
                resId: record.id,
                displayName: record.display_name,
            },
        });
    }

    async setText(text) {
        this.pendingText = undefined;
        if (text === this.text) {
            return;
        }
        // Free text: the transfer is not linked to an order anymore.
        const changes = { [this.props.name]: text };
        if (this.reference) {
            changes[this.props.referenceField] = false;
        }
        await this.props.record.update(changes);
    }

    commitText() {
        if (this.pendingText !== undefined) {
            return this.setText(this.pendingText);
        }
    }

    onInput({ inputValue }) {
        this.pendingText = inputValue;
    }

    onChange({ inputValue, isOptionSelected }) {
        if (!isOptionSelected) {
            this.setText(inputValue);
        }
    }

    async openOrder() {
        const { resModel, resId } = this.reference;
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
    displayName: _t("Source Document / Order"),
    supportedOptions: [
        {
            label: _t("Order reference field"),
            name: "reference_field",
            type: "field",
            availableTypes: ["reference"],
        },
    ],
    supportedTypes: ["char"],
    fieldDependencies: ({ options }) => [
        { name: options.reference_field || "order_reference", type: "reference" },
    ],
    extractProps: ({ options, placeholder }) => ({
        placeholder,
        referenceField: options.reference_field || "order_reference",
    }),
};

registry.category("fields").add("order_reference", orderReferenceField);
