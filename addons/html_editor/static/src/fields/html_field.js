import { DYNAMIC_FIELD_PLUGINS } from "@html_editor/backend/dynamic_field/dynamic_field_plugin";
import { HtmlViewer } from "@html_editor/components/html_viewer/html_viewer";
import { EditorVersionPlugin } from "@html_editor/core/editor_version_plugin";
import { isHtmlContentSupported } from "@html_editor/core/selection_plugin";
import { stripVersion } from "@html_editor/html_migrations/html_migrations_utils";
import { HtmlUpgradeManager } from "@html_editor/html_migrations/html_upgrade_manager";
import { stripHistoryIds } from "@html_editor/others/collaboration/collaboration_odoo_plugin";
import {
    MAIN_EMBEDDINGS,
    READONLY_MAIN_EMBEDDINGS,
} from "@html_editor/others/embedded_components/embedding_sets";
import {
    COLLABORATION_PLUGINS,
    EMBEDDED_COMPONENT_PLUGINS,
    MAIN_PLUGINS,
    NO_EMBEDDED_COMPONENTS_FALLBACK_PLUGINS,
} from "@html_editor/plugin_sets";
import { normalizeHTML } from "@html_editor/utils/html";
import { withSequence } from "@html_editor/utils/resource";
import { canRenderAsHTML, fixInvalidHTML, instanceofMarkup } from "@html_editor/utils/sanitize";
import { Wysiwyg } from "@html_editor/wysiwyg";
import {
    Component,
    markup,
    proxy,
    signal,
    t,
    useApp,
    useEffect,
    useProps,
    useScope,
} from "@odoo/owl";
import { localization } from "@web/core/l10n/localization";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { Mutex } from "@web/core/utils/concurrency";
import { useBus, useService } from "@web/core/utils/hooks";
import { useRecordObserver } from "@web/model/relational_model/utils";
import "@web/views/fields/html/html_field";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { TranslationButton } from "@web/views/fields/translation/translation";

const HTML_FIELD_METADATA_ATTRIBUTES = ["data-last-history-commits"];

/**
 * Check whether the current value contains nodes that would break
 * on insertion inside an existing body.
 *
 * @returns {boolean} true if 'this.props.value' contains a node
 * that can only exist once per document.
 */
function computeContainsComplexHTML(value) {
    const domParser = new DOMParser();
    if (!value) {
        return false;
    }
    const parsedOriginal = domParser.parseFromString(value, "text/html");
    return !!parsedOriginal.head.innerHTML.trim();
}

export const htmlFieldProps = {
    ...standardFieldProps,
    isCollaborative: t.boolean().optional(),
    collaborativeTrigger: t.string().optional(),
    dynamicField: t.boolean().optional(false),
    dynamicFieldReferenceModel: t.string().optional(),
    migrateHTML: t.boolean().optional(),
    cssReadonlyAssetId: t.string().optional(),
    sandboxedPreview: t.boolean().optional(),
    codeview: t.boolean().optional(),
    editorConfig: t.object().optional(),
    embeddedComponents: t.boolean().optional(),
};

export class HtmlField extends Component {
    static template = "html_editor.HtmlField";
    static components = {
        Wysiwyg,
        HtmlViewer,
        TranslationButton,
    };

    app = useApp();
    props = useProps(htmlFieldProps);
    codeViewRef = signal.ref();

    get classList() {
        return ["o-html-field"];
    }

    setup() {
        this.htmlUpgradeManager = new HtmlUpgradeManager();
        this.mutex = new Mutex();
        this.scope = useScope();

        const { model } = this.props.record;
        useBus(model.bus, "WILL_SAVE_URGENTLY", () => {
            // An urgent save doesn't call `onWillSaveRecord`.
            this.pendingAttachmentsService.addAttachmentsIdsToContext(this.props.record);
            this.commitChanges({ urgent: true });
        });
        useBus(model.bus, "NEED_LOCAL_CHANGES", ({ detail }) =>
            detail.proms.push(this.commitChanges())
        );
        this.busService = this.env.services.bus_service;
        this.ormService = useService("orm");
        this.pendingAttachmentsService = useService("pending_attachment_service");

        this.isDirty = false;
        this.lastChangeId = 0;
        this.state = proxy({
            key: 0,
            showCodeView: false,
            containsComplexHTML: computeContainsComplexHTML(
                this.props.record.data[this.props.name]
            ),
            forceCodeView: false,
        });

        useRecordObserver((record) => {
            const key = this.state.key;
            // Reset Wysiwyg when we discard or onchange value
            const newValue = fixInvalidHTML(record.data[this.props.name]);
            if (!this.isDirty) {
                let value;
                this.state.forceCodeView = !canRenderAsHTML(newValue);
                if (this.state.forceCodeView) {
                    value = newValue;
                    this.state.showCodeView = true;
                } else {
                    value = normalizeHTML(newValue, this.clearElementToCompare.bind(this));
                }
                if (this.lastValue !== value) {
                    this.state.key++;
                    this.state.containsComplexHTML = computeContainsComplexHTML(newValue);
                    this.lastValue = value;
                }
            }
            if (key === this.state.key && record.resId !== this.props.record.resId) {
                // Ensure key is reset for 2 different records with identical html values
                this.state.key++;
            }
        });
        useEffect(() => {
            const value = this.props.record.data[this.props.dynamicFieldReferenceModel || "model"];
            // update Dynamic Placeholder reference model
            if (this.editor && this.editor.isReady) {
                this.editor.trigger("on_model_changed_handlers", value);
            }
        });

        const onRecordDiscarded = model.hooks.onRecordDiscarded;
        const onWillSaveRecord = model.hooks.onWillSaveRecord;
        const onRecordSaved = model.hooks.onRecordSaved;
        model.hooks.onRecordDiscarded = (record, ...args) => {
            if (record.isNew) {
                this.pendingAttachmentsService.unlinkPendingAttachments(record.id);
            }
            return onRecordDiscarded(record, ...args);
        };
        model.hooks.onWillSaveRecord = (record, ...args) => {
            if (record.id === this.props.record.id) {
                this.pendingAttachmentsService.addAttachmentsIdsToContext(record);
            }
            return onWillSaveRecord(record, ...args);
        };
        model.hooks.onRecordSaved = (record, ...args) => {
            if (record.id === this.props.record.id) {
                this.pendingAttachmentsService.clearPendingAttachments(record.id);
                this.pendingAttachmentsService.clearAttachmentsIdsFromContext(record);
            }
            return onRecordSaved(record, ...args);
        };
    }

    get value() {
        const value = this.props.record.data[this.props.name] || "";
        let newVal = fixInvalidHTML(value);
        if (this.props.migrateHTML && !this.state.forceCodeView) {
            newVal = this.htmlUpgradeManager.processForUpgrade(newVal, {
                containsComplexHTML: this.state.containsComplexHTML,
                env: this.env,
            });
        }
        if (instanceofMarkup(value)) {
            return markup(newVal);
        }
        return newVal;
    }

    get displayReadonly() {
        return this.props.readonly || (this.sandboxedPreview && !this.state.showCodeView);
    }

    get wysiwygKey() {
        return `${this.props.record.resId}_${this.state.key}`;
    }

    get sandboxedPreview() {
        // @todo @phoenix maybe remove containsComplexHTML and alway use sandboxedPreview options
        return this.props.sandboxedPreview || this.state.containsComplexHTML;
    }

    get isTranslatable() {
        return this.props.record.isFieldTranslatable(this.props.name);
    }

    clearElementToCompare(element) {
        if (this.props.isCollaborative) {
            stripHistoryIds(element);
        }
        stripVersion(element);
    }

    async updateValue(value, { changeId } = { changeId: this.lastChangeId }) {
        this.state.forceCodeView = !canRenderAsHTML(value);
        if (this.state.forceCodeView) {
            this.lastValue = value;
            this.state.showCodeView = true;
        } else {
            this.lastValue = normalizeHTML(value, this.clearElementToCompare.bind(this));
        }
        await this.props.record.update({ [this.props.name]: value }).then(
            () => {
                if (this.lastChangeId === changeId) {
                    this.isDirty = false;
                }
            },
            () => {}
        );
        this.props.record.model.bus.trigger("FIELD_IS_DIRTY", this.isDirty);
    }

    async getEditorContent() {
        const content = this.editor.getElContent();
        const oldSrcToNewSrcMap = await this.editor.shared.imageSave?.savePendingImages(content);
        // Update the actual editable if still in the DOM.
        if (this.editor.editable && oldSrcToNewSrcMap) {
            this.editor.editable
                .querySelectorAll(".o_b64_image_to_save, .o_modified_image_to_save")
                .forEach((unsavedImage) => {
                    const oldSrc = unsavedImage.getAttribute("src");
                    if (oldSrcToNewSrcMap.has(oldSrc)) {
                        unsavedImage.setAttribute("src", oldSrcToNewSrcMap.get(oldSrc));
                    }
                    unsavedImage.classList.remove(
                        "o_b64_image_to_save",
                        "o_modified_image_to_save"
                    );
                });
        }
        return content;
    }

    async _commitChanges({ urgent }) {
        if (this.scope.isDestroyed() || !this.isDirty) {
            return;
        }
        if (this.state.showCodeView) {
            await this.updateValue(this.codeViewRef().value);
            return;
        }
        if (urgent) {
            await this.updateValue(this.editor.getContent());
        }
        if (this.scope.isDestroyed()) {
            return;
        }
        const changeId = this.lastChangeId;
        const el = await this.getEditorContent();
        const content = el.innerHTML;
        this.clearElementToCompare(el);
        const comparisonValue = el.innerHTML;
        if (!urgent || (urgent && this.lastValue !== comparisonValue)) {
            await this.updateValue(content, { changeId });
        }
    }

    async commitChanges({ urgent } = {}) {
        if (urgent) {
            return this._commitChanges({ urgent });
        } else {
            return this.mutex.exec(() => this._commitChanges({ urgent }));
        }
    }

    onEditorLoad(editor) {
        this.editor = editor;
    }

    onChange() {
        this.isDirty = true;
        // Keep track of every change individually to avoid resetting dirtiness
        // after committing a change if another change occurred in the meantime.
        this.lastChangeId++;
        this.props.record.model.bus.trigger("FIELD_IS_DIRTY", true);
    }

    onBlur() {
        return this.commitChanges();
    }

    async toggleCodeView() {
        await this.commitChanges();
        this.state.showCodeView = this.state.forceCodeView || !this.state.showCodeView;
        if (!this.state.showCodeView && this.editor) {
            this.editor.editable.innerHTML = this.value;
            this.editor.processThrough("html_compatibility_processors", this.editor.editable);
            this.editor.shared.history.commit();
        }
    }

    getConfig() {
        const config = {
            content: this.value,
            Plugins: [
                ...(this.props.migrateHTML ? [EditorVersionPlugin] : []),
                ...MAIN_PLUGINS,
                ...(this.props.isCollaborative ? COLLABORATION_PLUGINS : []),
                ...(this.props.dynamicField ? DYNAMIC_FIELD_PLUGINS : []),
                ...(this.props.embeddedComponents
                    ? EMBEDDED_COMPONENT_PLUGINS
                    : NO_EMBEDDED_COMPONENTS_FALLBACK_PLUGINS),
            ],
            classList: this.classList,
            onChange: this.onChange.bind(this),
            collaboration: this.props.isCollaborative && {
                busService: this.busService,
                ormService: this.ormService,
                collaborativeTrigger: this.props.collaborativeTrigger,
                collaborationChannel: {
                    collaborationModelName: this.props.record.resModel,
                    collaborationFieldName: this.props.name,
                    collaborationResId: parseInt(this.props.record.resId),
                },
                peerId: this.generateId(),
            },
            dropImageAsAttachment: true, // @todo @phoenix always true ?
            dynamicPlaceholder: this.props.dynamicField,
            dynamicResModel:
                this.props.record.data[this.props.dynamicFieldReferenceModel || "model"],
            direction: localization.direction || "ltr",
            getRecordInfo: () => {
                const { resModel, resId, data, fields, id } = this.props.record;
                return { resModel, resId, data, fields, id, fieldName: this.props.name };
            },
            resources: {},
            getPendingAttachmentsIds: () =>
                this.pendingAttachmentsService.pendingAttachmentIds[this.props.record.id] || [],
            ...this.props.editorConfig,
        };

        config.classList = [...(this.classList || []), ...(config.classList || [])];

        if (!("baseContainers" in config)) {
            config.baseContainers = ["DIV", "P"];
        }

        if (this.props.embeddedComponents) {
            config.resources.embedded_components = [...MAIN_EMBEDDINGS];
            config.embeddedComponentInfo = { app: this.app, env: this.env };
        }

        const { sanitize_tags, sanitize } = this.props.record.fields[this.props.name];
        if (
            !("allowVideo" in config) &&
            !this.props.embeddedComponents &&
            (sanitize_tags || sanitize)
        ) {
            config.allowVideo = false;
        }
        if (this.props.codeview) {
            config.resources = {
                ...config.resources,
                user_commands: [
                    {
                        id: "codeview",
                        description: _t("Code view"),
                        icon: "code",
                        run: this.toggleCodeView.bind(this),
                        isAvailable: isHtmlContentSupported,
                    },
                ],
                toolbar_groups: withSequence(100, {
                    id: "codeview",
                }),
                toolbar_items: {
                    id: "codeview",
                    groupId: "codeview",
                    commandId: "codeview",
                },
            };
        }
        return config;
    }

    getReadonlyConfig() {
        const config = {
            value: this.value,
            cssAssetId: this.props.cssReadonlyAssetId,
            hasFullHtml: this.sandboxedPreview,
        };
        if (this.props.embeddedComponents) {
            config.embeddedComponents = [...READONLY_MAIN_EMBEDDINGS];
        }
        return config;
    }

    generateId() {
        // No need for secure random number.
        return Math.floor(Math.random() * Math.pow(2, 52)).toString();
    }
}

export const htmlField = {
    component: HtmlField,
    displayName: _t("Html"),
    supportedTypes: ["html"],
    extractProps({ attrs, options, viewType }) {
        const editorConfig = {
            mediaModalParams: {
                useMediaLibrary: true,
            },
        };
        if (attrs.placeholder) {
            editorConfig.placeholder = attrs.placeholder;
        }
        if (options.height) {
            editorConfig.height = `${options.height}px`;
            editorConfig.classList = ["overflow-auto"];
        }
        if ("allowImage" in options) {
            editorConfig.allowImage = Boolean(options.allowImage);
        }
        if ("allowMediaDocuments" in options) {
            editorConfig.allowMediaDocuments = Boolean(options.allowMediaDocuments);
        }
        if ("allowVideo" in options) {
            editorConfig.allowVideo = Boolean(options.allowVideo);
        }
        if ("allowFile" in options) {
            editorConfig.allowFile = Boolean(options.allowFile);
        }
        if ("allowChecklist" in options) {
            editorConfig.allowChecklist = Boolean(options.allowChecklist);
        }
        if ("allowScrollableTables" in options) {
            editorConfig.allowScrollableTables = Boolean(options.allowScrollableTables);
        }
        if ("saveScrollableTables" in options) {
            editorConfig.saveScrollableTables = Boolean(options.saveScrollableTables);
        }
        if ("allowAttachmentCreation" in options) {
            editorConfig.allowImage = Boolean(options.allowAttachmentCreation);
            editorConfig.allowFile = Boolean(options.allowAttachmentCreation);
        }
        if ("baseContainers" in options) {
            editorConfig.baseContainers = options.baseContainers;
        }
        if ("cleanEmptyStructuralContainers" in options) {
            editorConfig.cleanEmptyStructuralContainers = Boolean(
                options.cleanEmptyStructuralContainers
            );
        }
        if ("debouncePowerbuttons" in options) {
            editorConfig.debouncePowerbuttons = Boolean(options.debouncePowerbuttons);
        }
        if ("debounceHints" in options) {
            editorConfig.debounceHints = Boolean(options.debounceHints);
        }
        if ("allowWhiteboard" in options) {
            editorConfig.allowWhiteboard = Boolean(options.allowWhiteboard);
        }

        const props = {
            editorConfig,
            isCollaborative: options.collaborative,
            collaborativeTrigger: options.collaborative_trigger,
            migrateHTML: "migrateHTML" in options ? Boolean(options.migrateHTML) : true,
            dynamicField: options.dynamic_placeholder,
            dynamicFieldReferenceModel: options.dynamic_placeholder_model_reference_field,
            embeddedComponents:
                "embedded_components" in options ? Boolean(options.embedded_components) : true,
            sandboxedPreview: Boolean(options.sandboxedPreview),
            cssReadonlyAssetId: options.cssReadonly,
            codeview: Boolean(odoo.debug && options.codeview),
        };

        if (viewType === "list") {
            props.readonly = true;
        }

        return props;
    },
};

registry.category("fields").add("html", htmlField, { force: true });

export function getHtmlFieldMetadata(content) {
    const metadata = {};
    for (const attribute of HTML_FIELD_METADATA_ATTRIBUTES) {
        const regex = new RegExp(`${attribute}\\s*=\\s*"([^"]+)"`);
        metadata[attribute] = content.match(regex)?.[1];
    }
    return metadata;
}
export function setHtmlFieldMetadata(content, metadata) {
    const htmlContent = content.toString() || "<div></div>";
    const parser = new DOMParser();
    const contentDocument = parser.parseFromString(htmlContent, "text/html");
    for (const [attribute, value] of Object.entries(metadata)) {
        if (value) {
            contentDocument.body.firstChild.setAttribute(attribute, value);
        }
    }
    return contentDocument.body.innerHTML;
}

const pendingAttachmentsService = {
    dependencies: ["orm"],
    start(env, { orm }) {
        const pendingAttachmentIds = {};
        const pendingAttachmentFields = {};
        async function unlinkPendingAttachments(recordId) {
            const ids = pendingAttachmentIds[recordId];
            clearPendingAttachments(recordId);
            if (ids?.length) {
                await orm.unlink("ir.attachment", [...new Set(ids)]);
            }
        }
        function addPendingAttachments(recordId, ids, isNewRecord, fieldName) {
            if (recordId && ids?.length && isNewRecord) {
                if (!pendingAttachmentIds[recordId]) {
                    pendingAttachmentIds[recordId] = [];
                }
                pendingAttachmentIds[recordId].push(...ids);
                if (fieldName) {
                    if (!pendingAttachmentFields[recordId]) {
                        pendingAttachmentFields[recordId] = {};
                    }
                    if (!pendingAttachmentFields[recordId][fieldName]) {
                        pendingAttachmentFields[recordId][fieldName] = [];
                    }
                    pendingAttachmentFields[recordId][fieldName].push(...ids);
                }
            }
        }
        function removePendingAttachments(recordId, attachmentId) {
            if (pendingAttachmentIds[recordId]) {
                pendingAttachmentIds[recordId] = pendingAttachmentIds[recordId].filter(
                    (pendingId) => pendingId !== attachmentId
                );
            }
            for (const fieldName in pendingAttachmentFields[recordId]) {
                pendingAttachmentFields[recordId][fieldName] = pendingAttachmentFields[recordId][
                    fieldName
                ].filter((pendingId) => pendingId !== attachmentId);
            }
        }
        function clearPendingAttachments(recordId) {
            delete pendingAttachmentIds[recordId];
            delete pendingAttachmentFields[recordId];
        }
        function addAttachmentsIdsToContext(record) {
            if (record.isNew && pendingAttachmentIds[record.id]) {
                record.context["pending_attachment_ids"] = [
                    ...new Set(pendingAttachmentIds[record.id]),
                ];
                record.context["pending_attachment_fields"] =
                    pendingAttachmentFields[record.id] || {};
            }
        }
        function clearAttachmentsIdsFromContext(record) {
            delete record.context["pending_attachment_ids"];
            delete record.context["pending_attachment_fields"];
        }
        return {
            unlinkPendingAttachments,
            addPendingAttachments,
            removePendingAttachments,
            clearPendingAttachments,
            pendingAttachmentIds,
            addAttachmentsIdsToContext,
            clearAttachmentsIdsFromContext,
        };
    },
};

registry.category("services").add("pending_attachment_service", pendingAttachmentsService);
