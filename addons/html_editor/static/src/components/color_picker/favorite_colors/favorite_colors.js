import { Component, proxy, signal, t, usePlugin, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { convertCSSColorToRgba, convertRgbaToCSSColor } from "@web/core/utils/colors";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { CustomColorPicker, DEFAULT_COLOR } from "../custom_color_picker/custom_color_picker";
import { FavoriteColorsPlugin } from "../favorite_colors_plugin";

/**
 * Sub panel to select a new favorite color.
 */
export class FavoriteColorAdder extends Component {
    static template = "html_editor.FavoriteColorAdder";
    static components = { CustomColorPicker };
    props = useProps({
        initialColor: t.string(),
        onAdd: t.function(),
    });

    setup() {
        this.state = proxy({ color: this.props.initialColor });
    }

    /**
     * @param {Object} colorComponents
     * @param {string} colorComponents.hex
     */
    onColorChange({ hex }) {
        this.state.color = hex;
    }
}

/**
 * Section of the color picker with the favorite colors of the company, hidden
 * when there is no favorite color and no right to add one.
 */
export class FavoriteColors extends Component {
    static template = "html_editor.FavoriteColors";
    props = useProps({
        onColorClick: t.function(),
        onColorPointerOver: t.function(),
        onColorPointerOut: t.function(),
        onFocusin: t.function(),
        onFocusout: t.function(),
        openSubPanel: t.function(),
        closeSubPanel: t.function(),
        currentCustomColor: t.string().optional(),
    });
    addButtonRef = signal.ref();

    setup() {
        this.favoriteColors = usePlugin(FavoriteColorsPlugin);
        this.notification = usePlugin(NotificationPlugin);
    }

    onAddButtonClick() {
        // Start from the current color, as it is likely the one to keep, but
        // without its transparency: favorite colors are opaque.
        const rgba = convertCSSColorToRgba(this.props.currentCustomColor);
        const initialColor = rgba
            ? convertRgbaToCSSColor(rgba.red, rgba.green, rgba.blue)
            : DEFAULT_COLOR;
        this.props.openSubPanel(
            FavoriteColorAdder,
            {
                initialColor,
                onAdd: this.addColor.bind(this),
            },
            _t("Add a company color")
        );
    }

    /**
     * @param {string} color
     */
    async addColor(color) {
        color = color.toUpperCase();
        if (this.favoriteColors.getColors().includes(color)) {
            this.notification.add(_t("This color is already in the company colors."), {
                type: "warning",
            });
            return;
        }
        this.props.closeSubPanel();
        await this.favoriteColors.add(color);
    }

    /**
     * Moves the focus to the add button before removing the focused element,
     * as losing the focus would close the color picker in the editor.
     */
    focusAddButton() {
        this.addButtonRef()?.focus();
    }

    /**
     * @param {string} color
     */
    async onRemoveClick(color) {
        this.focusAddButton();
        await this.favoriteColors.remove(color);
    }
}
