import { EMBEDDED_COMPONENT_PLUGINS, MAIN_PLUGINS } from "@html_editor/plugin_sets";
import {
    MAIN_EMBEDDINGS,
    READONLY_MAIN_EMBEDDINGS,
} from "@html_editor/others/embedded_components/embedding_sets";
import { HtmlViewer } from "@html_editor/components/html_viewer/html_viewer";
import { EditorVersionPlugin } from "@html_editor/core/editor_version_plugin";
import { localization } from "@web/core/l10n/localization";
import { patch } from "@web/core/utils/patch";
import { PropertyValue } from "@web/views/fields/properties/property_value";
import { HtmlUpgradeManager } from "@html_editor/html_migrations/html_upgrade_manager";
import { normalizeHTML } from "@html_editor/utils/html";
import { Wysiwyg } from "@html_editor/wysiwyg";
import { user } from "@web/core/user";
import { onWillStart, proxy, useApp, useEffect, usePlugin } from "@odoo/owl";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";

patch(PropertyValue.prototype, {
    setup() {
        this.debugMode = usePlugin(DebugModePlugin);
        this.app = useApp();

        this.htmlUpgradeManager = new HtmlUpgradeManager();
        this.lastHtmlValue = this.propertyValue?.toString();
        onWillStart(async () => {
            this.htmlState.isPortalUser = await user.hasGroup("base.group_portal");
        });
        this.htmlState = proxy({ isPortalUser: false, key: 0 });

        useEffect(() => {
            const newValueStr = this.props.value?.toString();
            if (this.props.type === "html" && newValueStr !== this.lastHtmlValue) {
                this.htmlState.key += 1;
                this.lastHtmlValue = newValueStr;
            }
        });

        return super.setup();
    },

    get propertyValue() {
        const value = super.propertyValue;
        return this.props.type === "html"
            ? this.htmlUpgradeManager.processForUpgrade(value || "")
            : value;
    },

    onEditorLoad(editor) {
        this.editor = editor;
    },

    async onEditorBlur() {
        const value = this.editor.getContent();
        if (normalizeHTML(value) !== normalizeHTML(this.lastHtmlValue)) {
            this.onValueChange(value);
            this.lastHtmlValue = value;
        }
    },

    onWysiwygChange() {
        if (!this.editor.editable.contains(document.activeElement)) {
            // The DOM of the Wysiwyg have been changed, while the user is not editing
            // (eg the chatgpt widget), mark the field as dirty
            this.props.record.model.bus.trigger("FIELD_IS_DIRTY", true);
            this.onEditorBlur();
        }
    },

    getConfig() {
        let plugins = [...MAIN_PLUGINS, ...EMBEDDED_COMPONENT_PLUGINS, EditorVersionPlugin];
        if (this.htmlState.isPortalUser) {
            const toRemove = ["file", "media"];
            plugins = plugins.filter(
                (plugin) =>
                    !toRemove.some((p) => plugin.id === p || plugin.dependencies.includes(p))
            );
        }

        return {
            content: this.propertyValue,
            debug: this.debugMode.isActive(),
            direction: localization.direction || "ltr",
            onChange: this.onWysiwygChange.bind(this),
            placeholder: this.props.placeholder,
            Plugins: plugins,
            resources: { embedded_components: [...MAIN_EMBEDDINGS] },
            embeddedComponentInfo: { app: this.app, env: this.env },
            dropImageAsAttachment: true,
            allowVideo: false,
            allowWhiteboard: true,
            getRecordInfo: () => {
                const { resModel, resId, data, fields, id } = this.props.record;
                return { resModel, resId, data, fields, id };
            },
        };
    },

    getReadonlyConfig() {
        return {
            value: this.propertyValue,
            hasFullHtml: false,
            cssAssetId: "web.assets_frontend",
            embeddedComponents: [...READONLY_MAIN_EMBEDDINGS],
        };
    },
});

PropertyValue.components = { ...PropertyValue.components, HtmlViewer, Wysiwyg };
