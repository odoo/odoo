import { Component, proxy, t, useProps } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { Dialog } from "@web/core/dialog/dialog";
import { Many2XAutocomplete } from "@web/views/fields/relational_utils";
import { serializeDate } from "@web/core/l10n/dates";
import { DateTimeInput } from "@web/core/datetime/datetime_input";

export class ContractEndDialog extends Component {
    static template = "hr.ContractEndDialog";
    static components = { Dialog, Many2XAutocomplete, DateTimeInput };

    props = useProps({
        close: t.function(),
        record: t.object(),
    });

    setup() {
        this.orm = useService("orm");
        this.state = proxy({
            reason: "correction",
            template: { id: false, name: "" },
            date: this.props.record.data.contract_date_end,
        });
        this.onTemplateUpdate = this.onTemplateUpdate.bind(this);
    }

    get contractTemplateDomain() {
        return [["employee_id", "=", false]];
    }

    onTemplateUpdate(records) {
        if (records && records[0]) {
            this.state.template = { id: records[0].id, name: records[0].display_name };
        } else {
            this.state.template = { id: false, name: "" };
        }
    }

    onCorrectContract() {
        this.props.close({ reason: "correction", date: this.state.date });
    }

    async onEndCollaboration() {
        const dismissalDate = this.state.date ? serializeDate(this.state.date) : false;
        const action = await this.orm.call(
            "hr.employee",
            "action_new_departure",
            [[this.props.record.resId]],
            { context: { ...this.props.record.context, default_dismissal_date: dismissalDate } },
        );
        action.views = [[false, "form"]];
        action.context = {
            ...(action.context || {}),
            default_dismissal_date: dismissalDate,
        };

        this.props.close({ reason: "end_collaboration", action, date: this.state.date });
    }

    onDiscard() {
        this.props.close({ reason: "discard" });
    }

    async onNewContract() {
        this.props.close({
            reason: "new_contract",
            date: this.state.date,
            contractTemplateId: this.state.template.id || false,
        });
    }
}
