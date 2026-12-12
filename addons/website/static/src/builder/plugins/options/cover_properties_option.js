import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { useDomState } from "@html_builder/core/utils";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";

export class CoverPropertiesOption extends BaseOptionComponent {
    static id = "cover_properties_option";
    static template = "website.CoverPropertiesOption";
<<<<<<< 640a3415401cd56a1bb0884dea07134d1ef79485
||||||| 0044c2a3efc24ada5eeb1a04e07abbe715793741
    static selector = ".o_record_cover_container";
    static editableOnly = false;
=======
    static selector = ".o_record_cover_container";
    static exclude = ".s_dynamic_snippet_content .o_record_cover_container";
    static editableOnly = false;
>>>>>>> bc2d9e7fbb4f95135e36fdaa1d0e813134f42f89

    setup() {
        super.setup();
        this.state = useDomState((editingElement) => ({
            useTextAlign: editingElement.dataset.use_text_align === "True",
            useSize: editingElement.dataset.use_size === "True",
        }));
        this.coverSizeClasses = Object.keys(coverSizeClassLabels);
    }

    coverSizeLabel(className) {
        return coverSizeClassLabels[className];
    }
}

export const coverSizeClassLabels = {
    o_full_screen_height: _t("Full Screen"),
    o_half_screen_height: _t("Half Screen"),
    cover_auto: _t("Fit text"),
};

registry.category("website-options").add(CoverPropertiesOption.id, CoverPropertiesOption);
