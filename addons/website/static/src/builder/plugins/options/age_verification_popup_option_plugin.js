import { BuilderAction } from "@html_builder/core/builder_action";
import { Plugin } from "@html_editor/plugin";
import { registry } from "@web/core/registry";
import { PopupOption } from "./popup_option_plugin";

export class AgeVerificationOption extends PopupOption {
    static id = "age_verification_option";
    static template = "website.AgeVerificationOption";
}

class AgeVerificationOptionPlugin extends Plugin {
    static id = "AgeVerificationOption";
    resources = {
        builder_actions: {
            SetAgeConfirmationTemplateAction,
            SetAgeVerificationBackgroundBlurAction,
        },
        properties: { predicate: ".o_age_verification_btn", immutableLink: true },
        submit_button_selectors: [".o_age_verification_btn"],
    };
}

export class SetAgeConfirmationTemplateAction extends BuilderAction {
    static id = "setAgeConfirmationTemplate";
    static dependencies = ["websiteBridge"];
    apply({ editingElement, params: { mainParam: confirmationType } }) {
        const confirmationBlockEl = editingElement.querySelector("#age_confirmation_block");
        const renderedEl = this.dependencies.websiteBridge.renderToElement(
            `website.age_confirmation.${confirmationType}`
        );
        confirmationBlockEl.replaceChildren(renderedEl);
    }
    isApplied({ editingElement, params: { mainParam: confirmationType } }) {
        const confirmationTypeSelectors = {
            yes_or_no: ".o_age_verification_yes_btn",
            birth_year: ".o_age_verification_year_btn",
            birth_date: ".o_age_verification_date_btn",
        };
        const selector = confirmationTypeSelectors[confirmationType];
        return selector ? !!editingElement.querySelector(selector) : false;
    }
}

export class SetAgeVerificationBackgroundBlurAction extends BuilderAction {
    static id = "setAgeVerificationBackgroundBlur";

    getValue({ editingElement }) {
        const value = editingElement.dataset.blurBackground;
        if (value === undefined) {
            return "0";
        }

        // "true" (popups saved before the blur became a slider) and an empty
        // value use the default blur of the stylesheet.
        return value && value !== "true" ? value : "50";
    }

    apply({ editingElement, value }) {
        if (value === "0") {
            delete editingElement.dataset.blurBackground;
        } else {
            editingElement.dataset.blurBackground = value;
        }
    }
}

registry
    .category("website-plugins")
    .add(AgeVerificationOptionPlugin.id, AgeVerificationOptionPlugin);

registry.category("website-options").add(AgeVerificationOption.id, AgeVerificationOption);
