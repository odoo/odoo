import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { useDomState } from "@html_builder/core/utils";
import { isImageSupportedForStyle } from "@html_builder/plugins/image/replace_media_option";
import { registry } from "@web/core/registry";
import { HighlightThemeRowPlugin } from "@html_builder/sidebar/highlight_theme_row_plugin";
import { Component, useProps, usePlugin, t } from "@odoo/owl";

export const animateOptionProps = {
    dropdownClass: t.string().optional("o_hb_select_dropdown"),
    requireAnimation: t.boolean().optional(false),
    slots: t.object().optional(),
};

class ThemeAnimationLabel extends Component {
    static template = "website.ThemeAnimationLabel";
    highlightThemeRow = usePlugin(HighlightThemeRowPlugin);

    getThemeEditAction() {
        if (!this.highlightThemeRow.openThemeTab) {
            return;
        }
        return {
            onClick: (ev) => {
                // Do not select the item: it would reset the current animation.
                ev.stopPropagation();
                this.highlightThemeRow.openThemeOption({ targetRowId: "theme-animation" });
            },
        };
    }
}

export class AnimateOption extends BaseOptionComponent {
    static id = "animate_option";
    static template = "website.AnimateOption";
    static components = { ThemeAnimationLabel };
    static dependencies = ["animateOption", "history"];
    props = useProps(animateOptionProps);

    setup() {
        super.setup();
        this.state = useDomState(async (editingElement) => {
            this.getDirectionsItems = this.dependencies.animateOption.getDirectionsItems;
            const { getEffectsItems, getAnimationClasses, canHaveThemeAnimation } =
                this.dependencies.animateOption;
            const hasThemeAnimation =
                this.dependencies.animateOption.hasThemeAnimation(editingElement);
            const isAnimated = editingElement.classList.contains("o_animate") || hasThemeAnimation;
            const animationClasses = getAnimationClasses(editingElement);

            return {
                // Changing this value resets the option: not during a preview,
                // as it would close the dropdown in use.
                expandSettings: this.dependencies.history.getIsPreviewing()
                    ? this.state.expandSettings
                    : !hasThemeAnimation,
                canHaveThemeAnimation: canHaveThemeAnimation(editingElement),
                isOptionActive: this.isOptionActive(editingElement),
                isAnimated,
                canHover: await this.dependencies.animateOption.canHaveHoverEffect(editingElement),
                canHaveScrollEffect:
                    this.dependencies.animateOption.canHaveScrollEffect(editingElement),
                isLimitedEffect: this.limitedEffects.some((className) =>
                    animationClasses.includes(className)
                ),
                showIntensity: isAnimated && this.shouldShowIntensity(animationClasses),
                effectItems: getEffectsItems(this.isActiveItem),
                directionItems: this.getDirectionsItems(animationClasses).filter(
                    (i) => !i.check || i.check()
                ),
                isInDropdown: editingElement.closest(".dropdown"),
                hasSharedTiming: editingElement.matches(".s_animated_number"),
            };
        });
    }
    get limitedEffects() {
        // Animations for which the "On Scroll" and "Direction" options are not
        // available.
        return [
            "o_anim_flash",
            "o_anim_pulse",
            "o_anim_shake",
            "o_anim_tada",
            "o_anim_flip_in_x",
            "o_anim_flip_in_y",
        ];
    }

    isOptionActive(editingElement) {
        if (editingElement.matches("img")) {
            return isImageSupportedForStyle(editingElement);
        }
        return true;
    }

    shouldShowIntensity(animationClasses) {
        if (!animationClasses.includes("o_anim_fade_in")) {
            return true;
        }

        const possibleDirections = this.getDirectionsItems()
            .map((i) => i.className)
            .filter(Boolean);
        return possibleDirections.some((direction) => animationClasses.includes(direction));
    }
}

registry.category("website-options").add(AnimateOption.id, AnimateOption);
