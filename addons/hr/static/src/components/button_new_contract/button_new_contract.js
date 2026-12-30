import { useDateTimePicker } from "@web/core/datetime/datetime_picker_hook";
import { deserializeDate, serializeDate } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { Component, signal, useProps } from "@odoo/owl";

export class ButtonNewContractWidget extends Component {
    static template = "hr.ButtonNewContract";
    props = useProps(standardWidgetProps);

    datetimePickerTargetRef = signal.ref();

    /** @override **/
    setup() {
        super.setup();
        this.orm = useService("orm");

        this.dateTimePicker = useDateTimePicker({
            target: this.datetimePickerTargetRef,
            onApply: (date) => {
                if (date) {
                    this.tryAndCreateContract(serializeDate(date));
                }
            },
            get pickerProps() {
                return { type: "date" };
            },
        });
    }

    async onClickNewContractBtn() {
        this.props.record._skipContractEndDialog = true;
        try {
            await this.props.record.save();
        } finally {
            this.props.record._skipContractEndDialog = false;
        }
        await this.orm.call("hr.version", "check_contract_finished", [
            [this.props.record.data.version_id.id],
        ]);
        this.dateTimePicker.open();
    }

    async tryAndCreateContract(date) {
        await this.orm.call("hr.employee", "check_no_existing_contract", [
            [this.props.record.resId],
            date,
        ]);
        const contract = await this.orm.call("hr.employee", "create_contract", [
            [this.props.record.resId],
            date,
        ]);
        await this.loadVersion(contract);
        const { root } = this.props.record.model;
        if (!root.data.contract_date_start) {
            await root.update({ contract_date_start: deserializeDate(date) });
        }
    }

    async loadVersion(version_id) {
        const { record } = this.props;
        await record.save();
        await this.props.record.model.load({
            context: {
                ...this.props.record.model.env.searchModel.context,
                version_id: version_id,
            },
        });
    }
}

export const buttonNewContractWidget = {
    component: ButtonNewContractWidget,
};

registry.category("view_widgets").add("button_new_contract", buttonNewContractWidget);
