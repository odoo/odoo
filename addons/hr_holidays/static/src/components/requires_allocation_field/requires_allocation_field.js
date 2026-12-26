import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { BooleanField, booleanField } from "@web/views/fields/boolean/boolean_field";

/**
 * Checkbox of ``requires_allocation`` asking for a confirmation before it is unchecked when
 * employees have a negative balance of the type: saving creates allocations offsetting it.
 */
export class RequiresAllocationField extends BooleanField {
    setup() {
        super.setup();
        this.dialog = useService("dialog");
        this.orm = useService("orm");
    }

    /**
     * @override
     */
    async onChange(newValue) {
        const resId = this.props.record.resId;
        if (newValue || !resId) {
            return super.onChange(newValue);
        }
        // reflect the click until the user answers, the record stays unchanged
        this.state.value = newValue;
        const hasNegativeBalances = await this.orm.call(
            "hr.work.entry.type",
            "has_negative_balances",
            [[resId]]
        );
        if (!hasNegativeBalances) {
            return super.onChange(newValue);
        }
        this.dialog.add(ConfirmationDialog, {
            title: _t("Negative balances"),
            body: _t(
                "Some employees have negative allocation for this time type. When saving, an approved allocation will be created for every employee with a negative balance of this time type, to bring it back to zero."
            ),
            confirmLabel: _t("Continue"),
            confirm: () => super.onChange(newValue),
            cancel: () => {
                this.state.value = !newValue;
            },
        });
    }
}

export const requiresAllocationField = {
    ...booleanField,
    component: RequiresAllocationField,
};

registry.category("fields").add("requires_allocation", requiresAllocationField);
