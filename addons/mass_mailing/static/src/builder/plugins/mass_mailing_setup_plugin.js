import { Plugin } from "@html_editor/plugin";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";

export class MassMailingSetupPlugin extends Plugin {
    static id = "mass_mailing_setup_plugin";
    resources = {
        savable_selectors: ".o_mail_wrapper_td",
        snippet_preview_dialog_bundles: ["mass_mailing.assets_inside_builder_iframe"],
        clean_for_save_processors: this.cleanForSave.bind(this),
        properties: { predicate: ".o_mail_wrapper_td", powerbox: false },
    };

    setup() {
        const wrapperTd = this.editable.querySelector(".o_mail_wrapper_td");
        wrapperTd?.classList.add("oe_empty", "oe_wrap");
        wrapperTd?.setAttribute("data-editor-message-default", true);
        wrapperTd?.setAttribute("data-editor-message", _t("Drag blocks here"));
        wrapperTd?.setAttribute("data-editor-sub-message", _t("Choose a block in the sidebar"));
    }

    cleanForSave(root) {
        const wrapperTd = root.querySelector(".o_mail_wrapper_td.oe_empty");
        wrapperTd?.classList.remove("oe_empty", "oe_wrap");
        wrapperTd?.removeAttribute("data-editor-message-default");
        wrapperTd?.removeAttribute("data-editor-message");
        wrapperTd?.removeAttribute("data-editor-sub-message");
        return root;
    }
}

registry
    .category("mass_mailing-builder-plugins")
    .add(MassMailingSetupPlugin.id, MassMailingSetupPlugin);
