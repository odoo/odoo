import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { ThemeFontFamilyOption } from "./theme_fontfamily_option";
import { ThemeFontWeightOption } from "./theme_font_weight_option";
import { ThemeAccessibilityWarning, useTargetSizeIssues } from "./theme_accessibility_warning";

export class ThemeButtonOption extends BaseOptionComponent {
    static template = "website.ThemeButtonOption";
    static components = {
        ThemeFontFamilyOption,
        ThemeFontWeightOption,
        ThemeAccessibilityWarning,
    };

    setup() {
        super.setup();
        this.targetSizeIssues = useTargetSizeIssues(this.env.editor.document, "button");
    }
}
