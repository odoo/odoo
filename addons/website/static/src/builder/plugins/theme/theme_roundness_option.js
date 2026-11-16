import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { HighlightThemeRowPlugin } from "@html_builder/sidebar/highlight_theme_row_plugin";
import { usePlugin } from "@odoo/owl";
import { useCustomizedVariables } from "./utils";

export class ThemeRoundnessOption extends BaseOptionComponent {
    static template = "website.ThemeRoundnessOption";

    setup() {
        super.setup();
        // The "Small" and "Large" rows are only mounted once "Roundness" is expanded.
        this.expandPresets = ["border-radius-sm", "border-radius-lg"].includes(
            usePlugin(HighlightThemeRowPlugin).targetRowId()
        );
        this.state = useCustomizedVariables({
            // [grep: border-radius-multipliers] Same multipliers as the
            // $border-radius-sm/-lg fallbacks in website's
            // bootstrap_overridden.scss.
            "border-radius-sm": { derivedFrom: "border-radius", ratio: 0.75 },
            "border-radius-lg": { derivedFrom: "border-radius", ratio: 1.5 },
        });
    }
}
