import { Plugin } from '@html_editor/plugin';
import { BuilderAction } from '@html_builder/core/builder_action';
import { ClassAction, SetClassRangeAction } from '@html_builder/core/core_builder_action_plugin';
import { registry } from '@web/core/registry';
import {
    setDatasetIfUndefined
} from '@website/builder/plugins/options/dynamic_snippet_option_plugin';

const TEMPLATE_OPTIONS = {
    'clickable': 'website_sale.dynamic_filter_template_product_public_category_clickable_items',
    'default': 'website_sale.dynamic_filter_template_product_public_category_default',
}

const modelNameFilter = 'product.public.category';

export class DynamicSnippetCategoryOptionPlugin extends Plugin {
    static id = 'dynamicSnippetCategoryOptionPlugin';
    static dependencies = ['dynamicSnippetOption'];

    modelNameFilter = modelNameFilter;
    resources = {
        builder_actions: {
            SetCategoryLayoutClassAction,
            SetCategoryLayoutRangeAction,
            ToggleClickableAction,
        },
        on_snippet_dropped_handlers: this.onSnippetDropped.bind(this),
    };

    async onSnippetDropped({ snippetEl }) {
        if (snippetEl.matches("section.s_dynamic_snippet_category")) {
            for (const [optionName, value] of [
                ['showParent', true],
            ]) {
                setDatasetIfUndefined(snippetEl, optionName, value);
            }
            await this.dependencies.dynamicSnippetOption.setOptionsDefaultValues(
                snippetEl,
                this.modelNameFilter,
                [],
            );
        }
    }
}

export class SetCategoryLayoutClassAction extends ClassAction {
    static id = 'setCategoryLayoutClass';
    apply({ editingElement, params: { properties } }) {
        for (const [property, value] of Object.entries(properties)) {
            editingElement.style.setProperty(property, value);
        }
        super.apply(...arguments);
    }
}

export class SetCategoryLayoutRangeAction extends SetClassRangeAction {
    static id = 'setCategoryLayoutRange';
    apply({ editingElement, params: { property, values }, value: index }) {
        editingElement.style.setProperty(property, values[index]);
        super.apply(...arguments);
    }
}

export class ToggleClickableAction extends BuilderAction {
    static id = 'toggleClickable';
    apply({ editingElement }) {
        const nodeData = editingElement.dataset;
        nodeData.templateKey = nodeData.templateKey === TEMPLATE_OPTIONS['default']
            ? TEMPLATE_OPTIONS['clickable']
            : TEMPLATE_OPTIONS['default'];
    }
}

registry.category('website-plugins').add(
    DynamicSnippetCategoryOptionPlugin.id, DynamicSnippetCategoryOptionPlugin,
);
