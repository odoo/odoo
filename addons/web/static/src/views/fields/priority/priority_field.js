import { useCommand } from "@web/core/commands/command_hook";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "../standard_field_props";

import { Component, proxy, t, useProps } from "@odoo/owl";

export class PriorityField extends Component {
    static template = "web.PriorityField";
    static components = {
        Dropdown,
        DropdownItem,
    };
    props = useProps({
        ...standardFieldProps,
        withCommand: t.boolean().optional(),
        isFormView: t.boolean().optional(),
    });

    setup() {
        this.ui = useService("ui");
        this.state = proxy({
            index: -1,
        });
        if (this.props.withCommand) {
            for (const command of this.commands) {
                useCommand(...command);
            }
        }
    }

    get commands() {
        const commandName = _t("Set priority...");
        return [
            [
                commandName,
                () => ({
                    placeholder: commandName,
                    providers: [
                        {
                            provide: () =>
                                this.options.map((value) => ({
                                    name: value[1],
                                    action: () => {
                                        this.updateRecord(value[0]);
                                    },
                                })),
                        },
                    ],
                }),
                { category: "smart_action", hotkey: "alt+r" },
            ],
        ];
    }

    get tooltipLabel() {
        return this.props.record.fields[this.props.name].string;
    }
    get options() {
        return Array.from(this.props.record.fields[this.props.name].selection);
    }
    get index() {
        return this.state.index > -1
            ? this.state.index
            : this.options.findIndex((o) => o[0] === this.props.record.data[this.props.name]);
    }
    get colorClass() {
        return this.index > 0 ? `o_priority_lvl_${this.index}` : "";
    }

    getTooltip(value, label) {
        if (!this.tooltipLabel || this.tooltipLabel === label) {
            return label;
        }
        const currentValue = this.props.record.data[this.props.name];
        const currentOption = this.options.find(([optionValue]) => optionValue === currentValue);
        if (this.props.readonly) {
            return currentOption ? currentOption[1] : label;
        }
        return _t("Set %(tooltipLabel)s: %(label)s", {
            tooltipLabel: this.tooltipLabel,
            label: currentValue === value ? this.options[0][1] : label,
        });
    }
    /**
     * @param {string} value
     */
    onStarClicked(value) {
        if (this.props.record.data[this.props.name] === value) {
            this.state.index = -1;
            this.updateRecord(this.options[0][0]);
        } else {
            this.updateRecord(value);
        }
    }

    async updateRecord(value) {
        await this.props.record.update({ [this.props.name]: value });
    }
}

export const priorityField = {
    component: PriorityField,
    displayName: _t("Priority"),
    supportedTypes: ["selection"],
    extractProps({ viewType }, dynamicInfo) {
        return {
            withCommand: viewType === "form",
            isFormView: viewType === "form",
            readonly: dynamicInfo.readonly,
        };
    },
};

registry.category("fields").add("priority", priorityField);
