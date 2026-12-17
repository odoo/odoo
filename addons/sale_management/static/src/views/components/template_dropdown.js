import { Component, useProps, t } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { NewFromTemplateDropdown } from "@web/views/view_components/new_from_template_dropdown";

export class SaleTemplateDropdown extends Component {
    static template = "sale_management.SaleTemplateDropdown";
    static components = {
        NewFromTemplateDropdown,
    };

    props = useProps({
        hotkey: t.string().optional("c"),
        newButtonClasses: t.string().optional(),
        string: t.string().optional(_t("New")),
        // `isDisabled` was only declared in `defaultProps`, but it is used in the template
        isDisabled: t.boolean().optional(false),
        record: t.object().optional(),
        action: t.string().optional(),
    });

    setup() {
        this.action = useService("action");
    }

    loadQuotationTemplates(cachedOrm) {
        return cachedOrm
            .searchRead(
                "sale.order.template",
                [
                    ["template_type", "=", "quotation"],
                    ["company_id", "in", [false, user.activeCompany.id]],
                ],
                ["id", "name"]
            )
            .catch(() => []);
    }

    async _saveIfNeeded() {
        if (!this.saveRecord) {
            return true;
        }
        return await this.saveRecord();
    }

    get saveRecord() {
        return this.props.record?.save?.bind(this.props.record);
    }

    get isFormView() {
        return this.env.config?.viewType === "form";
    }

    async createQuotation({ additionalContext = {} } = {}) {
        const saved = await this._saveIfNeeded();
        if (!saved) {
            return;
        }

        if (!additionalContext.default_sale_order_template_id) {
            // If the user doesn't specify a template, we remove the previous one from the context
            additionalContext.default_sale_order_template_id = false;
        }

        if (this.props.action) {
            await this.action.doActionButton({
                resModel: this.props.record.resModel,
                resId: this.props.record.resId,
                name: this.props.action,
                type: "object",
                context: additionalContext,
            });
            return;
        }

        if (this.isFormView) {
            await this.props.record.model.load({
                resId: false,
                mode: "edit",
                context: additionalContext,
            });
            return;
        }

        await this.action.doAction(this.action.currentAction, {
            viewType: "form",
            additionalContext,
        });
    }
}
