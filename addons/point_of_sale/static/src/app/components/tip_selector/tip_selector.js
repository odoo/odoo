import { Component, useProps, t } from "@odoo/owl";
import { PriceFormatter } from "@point_of_sale/app/components/price_formatter/price_formatter";

export class TipSelector extends Component {
    static template = "point_of_sale.TipSelector";
    static components = { PriceFormatter };

    props = useProps({
        title: t.string(),
        class: t.string().optional(),
        onBack: t.function().optional(),
        overallAmount: t.string(),
        tipSubText: t.string(),
        percentageTips: t.array(t.object({ percentage: t.string(), amount: t.string() })),
        selectedPercentage: t.string().optional(),
        inputValue: t.or([t.string(), t.number()]),
        currencySymbol: t.string(),
        disabled: t.boolean().optional(),
        onSelect: t.function(),
        onInput: t.function(),
        onNoTip: t.function(),
        onSettle: t.function(),
    });

    onInput(ev) {
        // A rejected value must not stay in the input while another tip is used.
        if (this.props.onInput(ev.target.value) === false) {
            ev.target.value = this.props.inputValue;
        }
    }

    get canSettle() {
        return Boolean(this.props.selectedPercentage || this.props.inputValue);
    }
}
