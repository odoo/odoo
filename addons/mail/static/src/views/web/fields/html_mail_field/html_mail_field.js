import { HtmlField, htmlField, htmlFieldProps } from "@html_editor/fields/html_field";
import { registry } from "@web/core/registry";
import { getCSSRules, toInline } from "./convert_inline";
import { ColumnPlugin } from "@html_editor/main/column_plugin";
import { MoveNodePlugin } from "@html_editor/main/movenode_plugin";
import { user } from "@web/core/user";
import { t, usePlugin, useProps } from "@odoo/owl";
import { AllowedQwebExpressionsPlugin } from "@web/views/fields/allowed_qweb_expressions_plugin";

const cssRulesByElement = new WeakMap();

export class HtmlMailField extends HtmlField {
    props = useProps({
        ...htmlFieldProps,
        disableMoveNodePlugin: t.boolean().optional(),
    });
    allowedQwebExpressionsPlugin = usePlugin(AllowedQwebExpressionsPlugin);

    /**
     * @param {WeakMap} cssRulesByElement
     * @param {Editor} editor
     * @param {HTMLElement} el
     */
    static async getInlinedEditorContent(cssRulesByElement, editor, el) {
        if (!cssRulesByElement.has(editor.editable)) {
            cssRulesByElement.set(editor.editable, getCSSRules(editor.document));
        }
        const cssRules = cssRulesByElement.get(editor.editable);
        // Insert the cloned element inside an DOM so we can get its computed style.
        // Keep the clone invisible and out of the flow, so it does not resize its container
        // while images load. Only its content is used, so these styles do not reach the email.
        Object.assign(el.style, {
            position: "fixed",
            top: "0",
            left: "0",
            width: `${editor.editable.getBoundingClientRect().width}px`,
            visibility: "hidden",
            pointerEvents: "none",
        });
        editor.editable.after(el);
        el.classList.remove("odoo-editor-editable");
        await toInline(el, cssRules);
        el.remove();
    }

    async getEditorContent() {
        const el = await super.getEditorContent();
        if (!this.scope.isDestroyed()) {
            await HtmlMailField.getInlinedEditorContent(cssRulesByElement, this.editor, el);
        }
        return el;
    }

    getConfig() {
        const config = super.getConfig();
        config.dropImageAsAttachment = false;
        config.defaultLinkAttributes = { target: "_blank", rel: "noreferrer noopener" };
        const disabledPlugins = new Set([ColumnPlugin]);
        if (this.props.disableMoveNodePlugin) {
            disabledPlugins.add(MoveNodePlugin);
        }
        config.Plugins = config.Plugins.filter((plugin) => !disabledPlugins.has(plugin));
        config.dynamicFieldFilter = this.dynamicFieldFilter.bind(this);
        config.dynamicFieldPreprocess = ({ resModel }) => this.loadAllowedExpressions(resModel);
        config.dynamicFieldPostprocess = this.dynamicFieldPostprocess.bind(this);
        return config;
    }

    dynamicFieldFilter(fieldDef, path) {
        const fullPath = `object${path ? `.${path}` : ""}.${fieldDef.name}`;
        if (!this.isTemplateEditor && !this.allowedQwebExpressions.includes(fullPath)) {
            return false;
        }
        return !["one2many", "boolean", "many2many"].includes(fieldDef.type) && fieldDef.searchable;
    }

    async dynamicFieldPostprocess({ path, label, fieldInfo, resModel, element }) {
        if (fieldInfo.type !== "datetime") {
            return;
        }

        const partnerFields = await this.ormService.call(resModel, "mail_get_partner_fields", [[]]);

        let out = partnerFields.length
            ? `format_datetime(${path}, tz=object.${partnerFields[0]}.tz)`
            : `format_datetime(${path})`;

        if (label) {
            const safeDefaultValue = label.replace(/'/g, "\\'");
            out += ` or '${safeDefaultValue}'`;
        }

        element.setAttribute("t-out", out);
        element.removeAttribute("t-field");
    }

    async loadAllowedExpressions(resModel) {
        [this.isTemplateEditor, this.allowedQwebExpressions] = await Promise.all([
            user.hasGroup("mail.group_mail_template_editor"),
            this.allowedQwebExpressionsPlugin.getAllowedQwebExpressions(resModel),
        ]);
    }
}

export const htmlMailField = {
    ...htmlField,
    component: HtmlMailField,
    additionalClasses: ["o_field_html"],
    extractProps({ attrs, options }, dynamicInfo) {
        const props = htmlField.extractProps({ attrs, options }, dynamicInfo);
        if ("no_move_node_plugin" in options && Boolean(options.no_move_node_plugin)) {
            props.disableMoveNodePlugin = true;
        }
        props.embeddedComponents = false;
        return props;
    },
};

registry.category("fields").add("html_mail", htmlMailField);
