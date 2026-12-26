import { Component, signal, proxy, useProps, types as t } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useDateTimePicker } from "@web/core/datetime/datetime_picker_hook";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

export class AccountPickCurrencyDate extends Component {
    static template = "account.AccountPickCurrencyDate";

    props = useProps({
        ...standardWidgetProps,
        record: t.object().optional(),
    });

    datetimePickerTargetRef = signal.ref();

    setup() {
        this.orm = useService("orm");
        this.dateTimePicker = useDateTimePicker({
            target: this.datetimePickerTargetRef,
            onApply: async (date) => {
                const record = this.props.record;
                const rate = await this.orm.call("account.move", "get_currency_rate", [
                    record.resId,
                    record.data.company_id.id,
                    record.data.currency_id.id,
                    date.toISODate(),
                ]);
                this.props.record.update({ invoice_currency_rate: rate });
                await this.props.record.save();
            },
            get pickerProps() {
                return {
                    type: "date",
                };
            },
        });
    }
}

export class AccountCurrencyExchangeRate extends Component {
    static template = "account.AccountCurrencyExchangeRate";
    props = useProps({
        readonly: t.boolean(),
        record: t.object(),
        rateField: t.string(),
    });

    setup() {
        this._swapKey = "account.currency_exchange_rate.swapped";
        this.state = proxy({
            swapped: localStorage.getItem(this._swapKey) === "true" 
        });
    }

    get rate() {
        return this.props.record.data[this.props.rateField];
    }

    get rateCurrency() {
        const { currency_id, company_currency_id, source_currency_id } = this.props.record.data;
        return (currency_id.id === company_currency_id.id && source_currency_id) || currency_id;
    }

    get fromCurrency() {
        return this.state.swapped
            ? this.rateCurrency
            : this.props.record.data.company_currency_id;
    }

    get toCurrency() {
        return this.state.swapped
            ? this.props.record.data.company_currency_id
            : this.rateCurrency;
    }
    get displayRate() {
        if (!this.rate) {
            return "0.000000";
        }
        return (this.state.swapped ? 1 / this.rate : this.rate).toFixed(6);
    }

    get isEditable() {
        return !this.props.readonly;
    }

    onSwap() {
        this.state.swapped = !this.state.swapped;
        localStorage.setItem(this._swapKey, this.state.swapped);
    }

    async onRateInput(ev) {
        const parsed = parseFloat(ev.target.value.replace(",", "."));
        if (isNaN(parsed) || parsed <= 0) {
            ev.target.value = this.displayRate;
            return;
        }
        const newRate = this.state.swapped ? 1 / parsed : parsed;
        await this.props.record.update({ [this.props.rateField]: newRate });
    }
}

export const accountPickCurrencyDate = {
    component: AccountPickCurrencyDate,
}

export const accountCurrencyExchangeRate = {
    component: AccountCurrencyExchangeRate,
    extractProps: ({ options }) => ({
        rateField: options.rate_field,
    }),
    fieldDependencies: ({ options }) =>
        options.rate_field === "exchange_rate"
            ? [{ name: "source_currency_id", type: "many2one" }]
            : [],
};

registry.category("view_widgets").add("account_pick_currency_date",  accountPickCurrencyDate);
registry.category("view_widgets").add("account_currency_exchange_rate", accountCurrencyExchangeRate);
