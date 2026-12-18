import { t, useProps } from "@odoo/owl";
import { normalizeDecimalSeparator, toDecimalDisplay } from "../utils";
import { BuilderInputBase, textInputBaseProps } from "./builder_input_base";

export class BuilderNumberInputBase extends BuilderInputBase {
    static template = "html_builder.BuilderNumberInputBase";

    props = useProps({
        ...textInputBaseProps,
        clampValue: t.function(),
        composable: t.boolean().optional(false),
        max: t.number().optional(),
        min: t.number().optional(),
        onKeydownArrow: t.function().optional(),
        step: t.number().optional(),
        allowIncrement: t.boolean().optional(true),
    });

    onKeydown(e) {
        if (["ArrowUp", "ArrowDown"].includes(e.key)) {
            // Prevent default behavior of input number since we want to
            // debounce commit for the history
            e.preventDefault();
            if (!this.props.allowIncrement) {
                return;
            }
            const step = this.props.step || 1;
            const values = e.target.value
                .split(" ")
                .map((number) => parseFloat(normalizeDecimalSeparator(number)) || 0);
            values.forEach((value, i) => {
                values[i] = this.props.clampValue(value + (e.key === "ArrowUp" ? step : -step));
            });
            const value = toDecimalDisplay(values.join(" "));
            e.target.value = value;
            this.props.preview(value);
            this.props.onKeydownArrow?.(e);
        } else {
            super.onKeydown(...arguments);
        }
    }

    onBeforeInput(e) {
        // We prevent the input if the user write an invalid char in the input.
        // If the user paste an incorrect input, it will be fixed when parsing
        // the input after. Spaces separate values, so only composable inputs
        // accept them.
        const allowedChar = this.props.composable ? /[0-9\-.,٫\s]/ : /[0-9\-.,٫]/;
        if (!e.data || e.data.length !== 1 || allowedChar.test(e.data)) {
            return;
        }

        e.preventDefault();
    }
}
