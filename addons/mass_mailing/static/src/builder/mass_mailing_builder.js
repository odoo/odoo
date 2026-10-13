import { Builder } from "@html_builder/builder";
import { CORE_PLUGINS } from "@html_builder/core/core_plugins";
import { AccessibilityPlugin } from "@html_editor/main/accessibility/accessibility_plugin";
import { CustomizeTab } from "@html_builder/sidebar/customize_tab";
import { removePlugins } from "@html_builder/utils/utils";
import { DYNAMIC_FIELD_PLUGINS } from "@html_editor/backend/dynamic_field/dynamic_field_plugin";
import { PowerButtonsPlugin } from "@html_editor/main/power_buttons_plugin";
import { Component, t, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { OptionsContainerWithSnippetVersionControl } from "./options/options_container";

class CustomizeTabWithSnippetVersionControl extends CustomizeTab {
    static components = {
        ...CustomizeTab.components,
        OptionsContainer: OptionsContainerWithSnippetVersionControl,
    };
}

class BuilderWithSnippetVersionControl extends Builder {
    static components = {
        ...Builder.components,
        CustomizeTab: CustomizeTabWithSnippetVersionControl,
    };
}

export class MassMailingBuilder extends Component {
    static template = "mass_mailing.MassMailingBuilder";
    static components = { Builder: BuilderWithSnippetVersionControl };

    props = useProps({
        builderProps: t.object(),
        discardAndClose: t.function(),
        saveAndClose: t.function(),
        toggleCodeView: t.function().optional(),
    });

    get builderProps() {
        const builderProps = Object.assign({}, this.props.builderProps);
        const pluginsToRemove = [
            "BuilderFontPlugin", // Makes call to Google API (can't be used for emails)
            "FontTypePlugin",
            "SavePlugin",
            "AnchorPlugin",
            "ColorUIPlugin",
            "EmbeddedFilePlugin",
            "FilePlugin",
            "AddDocumentsAttachmentPlugin",
            "BannerPlugin",
            "CTABadgeOptionPlugin",
            "OperationPlugin",
            "LinkPlugin",
        ];
        const massMailingPlugins = removePlugins(
            [
                ...registry.category("builder-plugins").getAll(),
                ...registry.category("mail-core-plugins").getAll(),
                ...registry.category("mass_mailing-builder-plugins").getAll(),
            ],
            pluginsToRemove
        );
        const builderEditorPlugins = removePlugins(
            [...CORE_PLUGINS, PowerButtonsPlugin, AccessibilityPlugin],
            pluginsToRemove
        );
        const optionalPlugins = [
            ...(this.props.builderProps.config.dynamicPlaceholder
                ? removePlugins(
                      DYNAMIC_FIELD_PLUGINS,
                      ["PromptPlugin"] // mass_mailing does not use the dependency banner plugin
                  )
                : []),
        ];
        builderProps.Plugins = [...builderEditorPlugins, ...massMailingPlugins, ...optionalPlugins];
        builderProps.config.builderOptionsTemplate = "mass_mailing.BuilderOptions";
        builderProps.config.builderOptionsRegistry = registry.category("mass_mailing-options");
        return builderProps;
    }
}

registry.category("lazy_components").add("mass_mailing.MassMailingBuilder", MassMailingBuilder);
