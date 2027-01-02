import { t, Component, useProps } from "@odoo/owl";
import { deserializeDate, formatDate } from "@web/core/l10n/dates";
import { localization } from "@web/core/l10n/localization";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { registry } from "@web/core/registry";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";
import { formatMonetary } from "@web/views/fields/formatters";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

class AccountPaymentPopOver extends Component {
    static template = "account.AccountPaymentPopOver";

    props = useProps({
        _onOpenMove: t.function(),
        _onRemoveMoveReconcile: t.function(),
        amount_company_currency: t.string(),
        amount_foreign_currency: t.or([t.string(), t.literal(null)]).optional(),
        bank_label: t.string().optional(),
        can_open_move: t.boolean().optional(true),
        close: t.function(),
        company_name: t.or([t.string(), t.literal(false)]),
        date: t.string(),
        journal_name: t.string(),
        move_id: t.or([t.number(), t.literal(false)]),
        partial_id: t.or([t.number(), t.literal(false)]),
        payment_method_name: t.or([t.string(), t.literal(false)]).optional(),
        ref: t.string(),
        title: t.string(),
    });
}

export class AccountPaymentField extends Component {
    static template = "account.AccountPaymentField";

    props = useProps(standardFieldProps);

    setup() {
        const position = localization.direction === "rtl" ? "bottom" : "left";
        this.popover = usePopover(AccountPaymentPopOver, { position });
        this.orm = useService("orm");
        this.action = useService("action");
        this.addDialog = useOwnedDialogs();
    }

    getInfo() {
        const info = this.props.record.data[this.props.name] || {
            content: [],
            outstanding: false,
            title: "",
            move_id: this.props.record.resId,
            exchange_info: {},
        };

        for (const [key, value] of Object.entries(info.content)) {
            value.index = key;
            value.amount_formatted = formatMonetary(value.amount, {
                currencyId: value.currency_id,
            });
            if (value.date) {
                // value.date is a string, parse to date and format to the users date format
                value.formattedDate = formatDate(deserializeDate(value.date))
            }
        };

        return {
            lines: info.content,
            exchangeInfo: info.exchange_info,
            outstanding: info.outstanding,
            title: info.title,
            moveId: info.move_id,
            hasMoreLines: info.has_more_lines,
            domain: info.domain,
            preferredAmlContext: info.preferred_aml_context,
        };
    }

    onInfoClick(ev, line) {
        this.popover.open(ev.currentTarget, {
            title: _t("Journal Entry Info"),
            ...line,
            _onRemoveMoveReconcile: this.removeMoveReconcile.bind(this),
            _onOpenMove: this.openMove.bind(this),
        });
    }

    async onLoadMoreClick(moveId) {
        const { domain, title, preferredAmlContext } = this.getInfo();
        this.addDialog(SelectCreateDialog, {
            resModel: "account.move.line",
            title,
            domain,
            noCreate: true,
            multiSelect: true,
            context: preferredAmlContext,
            onSelected: async (resIds) => {
                await this.props.record.save();
                await this.orm.call(
                    this.props.record.resModel,
                    "js_assign_outstanding_line",
                    [moveId, resIds],
                    {}
                );
                await this.props.record.model.root.load();
            },
        });
    }

    async onExchangeInfoClick(lineIds) {
        const action = await this.orm.call(this.props.record.resModel, 'action_open_exchange_items', [lineIds], {});
        this.action.doAction(action);
    }

    async assignOutstandingCredit(moveId, id) {
        await this.props.record.save();
        await this.orm.call(this.props.record.resModel, 'js_assign_outstanding_line', [moveId, id], {});
        await this.props.record.model.root.load();
    }

    async removeMoveReconcile(moveId, partialId) {
        this.popover.close();
        await this.orm.call(this.props.record.resModel, 'js_remove_outstanding_partial', [moveId, partialId], {});
        await this.props.record.model.root.load();
    }

    async openMove(moveId) {
        const action = await this.orm.call(this.props.record.resModel, 'action_open_business_doc', [moveId], {});
        this.action.doAction(action);
    }
}

export const accountPaymentField = {
    component: AccountPaymentField,
    supportedTypes: ["json"],
};

registry.category("fields").add("payment", accountPaymentField);
