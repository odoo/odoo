import { Component, useProps, t, usePlugin } from "@odoo/owl";
import { PosNumberBufferPlugin } from "@point_of_sale/app/plugins/pos_number_buffer_plugin";
import { localization } from "@web/core/l10n/localization";
import { UIPlugin } from "@web/core/ui/ui_plugin";

export const buttonsType = t.array(
    t.or([
        t.object({
            value: t.string(),
            text: t.string().optional(),
            class: t.string().optional(),
            disabled: t.boolean().optional(),
        }),
        t.number(),
        t.string(),
    ])
);

export const DECIMAL = {
    get value() {
        return localization.decimalPoint;
    },
    class: "o_colorlist_numpad o_colorlist_color_6",
};
export const BACKSPACE = {
    value: "Backspace",
    text: "⌫",
    class: "o_colorlist_numpad o_colorlist_color_1",
};
export const ZERO = { value: "0" };
export const SWITCHSIGN = { value: "-", text: "+/-" };
export const DEFAULT_LAST_ROW = [SWITCHSIGN, ZERO, DECIMAL];
export const EMPTY = { value: "" };

export function getButtons(lastRow, rightColumn) {
    return [
        { value: "1" },
        { value: "2" },
        { value: "3" },
        ...(rightColumn ? [rightColumn[0]] : []),
        { value: "4" },
        { value: "5" },
        { value: "6" },
        ...(rightColumn ? [rightColumn[1]] : []),
        { value: "7" },
        { value: "8" },
        { value: "9" },
        ...(rightColumn ? [rightColumn[2]] : []),
        ...lastRow,
        ...(rightColumn ? [rightColumn[3]] : []),
    ];
}

export function enhancedButtons() {
    return getButtons(DEFAULT_LAST_ROW, [
        { value: "+10" },
        { value: "+20" },
        { value: "+50" },
        BACKSPACE,
    ]);
}

export class Numpad extends Component {
    static template = "point_of_sale.Numpad";
    props = useProps({
        class: t.string().optional("numpad"),
        onClick: t.function().optional(),
        buttons: buttonsType.optional(),
    });
    get buttons() {
        return this.props.buttons || getButtons([DECIMAL, ZERO, BACKSPACE]);
    }
    setup() {
        this.ui = usePlugin(UIPlugin);
        if (!this.props.onClick) {
            this.numberBuffer = usePlugin(PosNumberBufferPlugin);
            this.onClick = (buttonValue) => this.numberBuffer.sendKey(buttonValue);
        } else {
            this.onClick = this.props.onClick;
        }
    }
}
