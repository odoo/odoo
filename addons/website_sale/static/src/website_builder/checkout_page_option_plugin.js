import { BuilderAction } from "@html_builder/core/builder_action";
import { Plugin, shared } from "@html_editor/plugin";
import { closestElement } from "@html_editor/utils/dom_traversal";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { WebsiteConfigAction } from "@website/builder/plugins/customize_website_plugin";

export class CheckoutPageOptionPlugin extends Plugin {
    static id = "checkoutPageOption";
    static shared = shared(["loadSelectedCategories"]);
    resources = {
        builder_actions: {
            SetExtraStepAction,
            SetExtraStepCategoriesAction,
            SetCompanyDetailsAction,
        },
        // The edit mode representations of the cart components (`.o_wsale_edit_mode`) only
        // let edit the texts passed to the components (`.o_wsale_edit_mode_text`): their
        // structure and placeholders are rendered by the components. The saved elements they
        // contain must be listed too, as they are otherwise made editable.
        content_not_editable_selectors: [
            ".o_wsale_edit_mode",
            ".o_wsale_edit_mode .o_savable:not(.o_wsale_edit_mode_text)",
        ],
        content_editable_selectors: [".o_wsale_edit_mode .o_wsale_edit_mode_text"],
        // These texts are single lines: Enter and Shift+Enter, also used to paste line breaks,
        // don't insert anything in them.
        split_element_block_overrides: ({ targetNode }) => this.isEditModeText(targetNode),
        insert_line_break_element_overrides: ({ targetNode }) => this.isEditModeText(targetNode),
    };

    /**
     * Whether the given node is in a text of the edit mode representation of a cart component.
     *
     * @param {Node} node
     * @returns {Boolean}
     */
    isEditModeText(node) {
        return !!closestElement(node, ".o_wsale_edit_mode .o_wsale_edit_mode_text");
    }

    async loadSelectedCategories() {
        const websiteId = this.services.website.currentWebsite.id;
        const [website] = await this.services.orm.webRead("website", [websiteId], {
            specification: { extra_step_category_ids: { fields: { name: {} } } },
        });
        return website.extra_step_category_ids;
    }
}

export class SetExtraStepAction extends WebsiteConfigAction {
    static id = "setExtraStep";
    async apply(context) {
        await Promise.all([
            super.apply(context),
            rpc("/shop/config/website", { extra_step: "true" }),
        ]);
    }
    async clean(context) {
        await Promise.all([
            super.clean(context),
            rpc("/shop/config/website", { extra_step: "false" }),
        ]);
    }
}

export class SetExtraStepCategoriesAction extends BuilderAction {
    static id = "setExtraStepCategories";

    getValue({ editingElement }) {
        return editingElement.dataset.extraStepCategoryIds || "[]";
    }

    async apply({ editingElement, value }) {
        const selection = JSON.parse(value || "[]");
        const categoryIds = selection.map((c) => c.id);
        editingElement.dataset.extraStepCategoryIds = value;
        await rpc("/shop/config/website", {
            extra_step_category_ids: categoryIds,
        });
    }
}

// Disable the "Required" sub-toggle when Company Details is turned off, so
// re-enabling Company Details starts with Required off.
export class SetCompanyDetailsAction extends WebsiteConfigAction {
    static id = "setCompanyDetails";

    async clean(action) {
        (action.params.views ??= []).push("website_sale.required_attributes");
        return super.clean(action);
    }
}


registry.category("website-plugins").add(CheckoutPageOptionPlugin.id, CheckoutPageOptionPlugin);
