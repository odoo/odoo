import { Component, useProps, t } from "@odoo/owl";
import { getColors } from "@pos_restaurant/app/services/floor_plan/utils/colors";
import {
    opacityToTransparency,
    transparencyToOpacity,
} from "@pos_restaurant/app/services/floor_plan/utils/utils";
import { useService } from "@web/core/utils/hooks";
import { TextInputPopup } from "@point_of_sale/app/components/popups/text_input_popup/text_input_popup";
import { _t } from "@web/core/l10n/translation";
import { FloorElement } from "@pos_restaurant/app/services/floor_plan/elements";
import { DecorColors } from "@pos_restaurant/app/screens/floor_screen/floor_plan_editor/edit_decor/decor_colors";
import { CustomColorPicker } from "@pos_restaurant/app/screens/floor_screen/floor_plan_editor/edit_decor/custom_color_picker";

export class EditDecorProperties extends Component {
    static template = "pos_restaurant.floor_editor.edit_decor_properties";
    static components = { DecorColors, CustomColorPicker };
    props = useProps({
        element: t.instanceOf(FloorElement).optional(),
        updateElement: t.function(),
        moveLayer: t.function(),
        isTextContentEditable: t.boolean().optional(),
    });

    setup() {
        this.dialog = useService("dialog");
    }

    get element() {
        return this.props.element;
    }

    getColors() {
        return getColors();
    }

    setCustomColor(prop, value, batched = false) {
        if (prop === "borderColor") {
            this.selectBorderColor(value, batched);
            return;
        }
        this.updateElement({ [prop]: value }, { batched });
    }

    get hasBorder() {
        return Boolean(this.element.borderColor && this.element.borderWidth);
    }

    selectBorderColor(color, batched = false) {
        let bgColor = this.element.color;
        if (!color && !bgColor) {
            bgColor = "black";
        }
        const values = { borderColor: color, color: bgColor };
        if (color && !this.element.borderWidth) {
            values.borderWidth = 2;
        }
        this.updateElement(values, { batched });
    }

    updateElement(values, options = {}) {
        this.props.updateElement(this.element.uuid, values, {
            setDefaultValueForGroup: true,
            ...options,
        });
    }

    toggleElementValue(key, value) {
        if (this.element[key] === value) {
            value = null;
        }
        this.updateElement({ [key]: value });
    }

    updateElementValueFromInput(baseProp, event) {
        const { value, prop } = this.formatValue(baseProp, event);
        this.updateElement(
            {
                [prop]: value,
            },
            { batched: true }
        );
    }

    commitElementValueFromInput(baseProp, event) {
        const { value, prop } = this.formatValue(baseProp, event);
        this.updateElement({
            [prop]: value,
        });
    }

    formatValue(prop, event) {
        let value = Number(event.target.value);
        if (this.element.isText && prop === "fontSize") {
            value = value / this.element.scale;
        } else if (prop === "transparency") {
            value = transparencyToOpacity(value);
            prop = "opacity";
        }
        return { prop, value };
    }

    getElementTransparency() {
        return opacityToTransparency(this.element.opacity);
    }

    formatFontSize(value) {
        return Math.round(value);
    }

    addText(prop) {
        const initialValue = this.element[prop] || "";
        const rows = Math.max(2, Math.min(4, initialValue.split(/\r\n|\r|\n/).length));

        this.dialog.add(TextInputPopup, {
            title: _t("Enter your text"),
            rows: rows,
            size: "sm",
            startingValue: initialValue,
            getPayload: async (value) => {
                if (!value.trim().length) {
                    value = null;
                }
                this.updateElement({ [prop]: value });
            },
        });
    }

    editTextOnly() {
        const text = this.element.text;

        this.dialog.add(TextInputPopup, {
            title: _t("Enter your text"),
            rows: 4,
            size: "sm",
            startingValue: text,
            getPayload: async (value) => {
                if (!value.trim().length) {
                    value = null;
                }
                this.updateElement({ text: value });
            },
        });
    }

    moveLayer(position) {
        this.props.moveLayer(this.element.uuid, position);
    }

    updateElements(updates, options) {
        for (const { uuid, data } of updates) {
            this.props.updateElement(uuid, data, options);
        }
    }
}
