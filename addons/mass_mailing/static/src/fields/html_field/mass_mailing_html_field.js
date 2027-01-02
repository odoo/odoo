import { DYNAMIC_FIELD_PLUGINS } from "@html_editor/backend/dynamic_field/dynamic_field_plugin";
import { htmlField, HtmlField } from "@html_editor/fields/html_field";
import { LocalOverlayContainer } from "@html_editor/local_overlay_container";
import { MAIN_PLUGINS as MAIN_EDITOR_PLUGINS } from "@html_editor/plugin_sets";
import { normalizeHTML, parseHTML } from "@html_editor/utils/html";
import { MassMailingIframe } from "@mass_mailing/iframe/mass_mailing_iframe";
import { ThemeSelectorIframe } from "@mass_mailing/themes/theme_selector/theme_selector_iframe";
import {
    onWillUpdateProps,
    status,
    toRaw,
    useEffect,
    useExternalListener,
    useRef,
} from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { Domain } from "@web/core/domain";
import { registry } from "@web/core/registry";
import { Deferred } from "@web/core/utils/concurrency";
import { effect } from "@web/core/utils/reactive";
import { useChildRef, useService } from "@web/core/utils/hooks";
import { batched } from "@web/core/utils/timing";
import { PowerButtonsPlugin } from "@html_editor/main/power_buttons_plugin";
import { useEmailHtmlConverter } from "@mail/convert_inline/hooks";
import {
    convertWebpImages,
    WEBP_IMAGE_SELECTOR,
} from "@mail/views/web/fields/html_mail_field/convert_inline";
import { fixInvalidHTML } from "@html_editor/utils/sanitize";

function validateUrl(url) {
    return new Promise((resolve) => {
        const image = new Image();
        image.onload = () => {
            try {
                const canvas = document.createElement("canvas");
                canvas.width = image.naturalWidth || 1;
                canvas.height = image.naturalHeight || 1;
                canvas.getContext("2d").drawImage(image, 0, 0);
                canvas.toDataURL(); // throws SecurityError if tainted
                resolve(true);
            } catch {
                resolve(false);
            }
        };
        image.onerror = () => resolve(false);
        image.src = url;
    });
}

export class MassMailingHtmlField extends HtmlField {
    static template = "mass_mailing.HtmlField";
    static components = {
        ...HtmlField.components,
        LocalOverlayContainer,
        MassMailingIframe,
        ThemeSelectorIframe,
    };
    static props = {
        ...HtmlField.props,
        inlineField: { type: String },
        filterTemplates: { type: Boolean, optional: true },
    };

    setup() {
        // Keep track of the next props before other `onWillUpdateProps`
        // callbacks in super can be executed, to be able to compute the next
        // activeTheme and next themeSelector display status just before the
        // Component is patched.
        let props = this.props;
        onWillUpdateProps((nextProps) => {
            if (nextProps !== this.props) {
                props = nextProps;
            }
        });
        super.setup();
        this.converter = useEmailHtmlConverter({
            bundles: ["mass_mailing.assets_iframe_style"],
        });
        this.themeService = useService("mass_mailing.themes");
        this.ui = useService("ui");
        Object.assign(this.state, {
            showThemeSelector: this.props.record.isNew,
            activeTheme: undefined,
        });

        if (this.state.showThemeSelector) {
            // Preemptively load assets for the html Builder because
            // there is a high chance that they will be needed from the
            // Theme Selector, no need to wait for the user selection.
            loadBundle("mass_mailing.assets_builder");
        }

        this.resetIframe();
        this.iframeRef = useChildRef();
        this.iframeWrapperRef = useChildRef();
        this.codeViewButtonRef = useRef("codeViewButtonRef");

        onWillUpdateProps((nextProps) => {
            if (
                this.props.readonly !== nextProps.readonly &&
                (this.props.readonly || nextProps.readonly)
            ) {
                // Force a full reload for MassMailingIframe on readonly change
                this.state.key++;
            }
            if (nextProps.readonly) {
                toRaw(this.state).showThemeSelector = false;
            }
        });

        let currentKey = this.state.key;
        effect(
            batched((state) => {
                if (status(this) === "destroyed") {
                    return;
                }
                if (state.key !== currentKey) {
                    // html value may have been reset from the server:
                    // - await the new iframe
                    this.resetIframe();
                    // - ensure that the activeTheme is up to date with the next
                    //   record.
                    this.updateActiveTheme(props.record);
                    // - ensure that the themeSelector is displayed if necessary
                    //   for the next props.
                    this.updateThemeSelector(props);
                    currentKey = state.key;
                }
            }),
            [this.state]
        );

        useEffect(
            () => {
                if (!this.codeViewRef.el) {
                    return;
                }
                // Set the initial textArea height.
                this.codeViewRef.el.style.height = this.codeViewRef.el.scrollHeight + "px";
            },
            () => [this.codeViewRef.el]
        );

        useExternalListener(window, "pointerdown", this.onPointerDown.bind(this));
    }

    get withBuilder() {
        return this.state.activeTheme !== "basic" && !this.props.readonly;
    }

    /**
     * @deprecated
     */
    resetIframe() {
        this.iframeLoaded = new Deferred();
    }

    /**
     * @deprecated
     */
    async ensureIframeLoaded() {
        const iframeLoaded = this.iframeLoaded;
        // iframeInfo is deprecated
        const iframeInfo = await iframeLoaded;
        return iframeLoaded === this.iframeLoaded ? iframeInfo : undefined;
    }

    /**
     * @deprecated
     */
    onIframeLoad(iframeLoaded) {
        this.iframeLoaded.resolve(iframeLoaded);
    }

    updateActiveTheme(record = this.props.record) {
        // This function is called in an `effect` with a dependency on
        // `state.key` which already guarantees that the Component will be
        // re-rendered. All further reads on the state should not add
        // dependencies to that effect, so it is used raw.
        const state = toRaw(this.state);
        const getThemeName = () => {
            const value = record.data[this.props.name];
            if (!value || !value.toString()) {
                return;
            }
            const fragment = parseHTML(document, value);
            const layout = fragment.querySelector(".o_layout");
            if (!layout) {
                return "unknown";
            }
            return this.themeService.getThemeName(layout.classList) || "unknown";
        };
        const activeTheme = getThemeName();
        if (state.activeTheme !== activeTheme) {
            state.activeTheme = activeTheme;
        }
    }

    updateThemeSelector(props = this.props) {
        // This function is called in an `effect` with a dependency on
        // `state.key` which already guarantees that the Component will be
        // re-rendered. All further reads on the state should not add
        // dependencies to that effect, so it is used raw.
        const state = toRaw(this.state);
        if (!state.activeTheme && !state.showThemeSelector && !props.readonly) {
            // Show the ThemeSelector when the theme is undefined and the content can be
            // changed.
            state.showThemeSelector = true;
        } else if ((state.activeTheme && state.showThemeSelector) || props.readonly) {
            state.showThemeSelector = false;
        }
        if (state.showThemeSelector && state.showCodeView) {
            // Never show the CodeView with the ThemeSelector.
            state.showCodeView = false;
        }
    }

    getMassMailingIframeProps() {
        const props = {
            config: this.getConfig(),
            iframeRef: this.iframeRef,
            iframeWrapperRef: this.iframeWrapperRef,
            onFocus: this.onFocus.bind(this),
            onBlur: this.onBlur.bind(this), // deprecated
            onEditorLoad: this.onEditorLoad.bind(this),
            onIframeLoad: this.onIframeLoad.bind(this), // deprecated
            readonly: this.props.readonly,
            showThemeSelector: this.state.showThemeSelector,
            showCodeView: this.state.showCodeView,
            withBuilder: this.withBuilder,
        };
        if (this.env.debug) {
            Object.assign(props, {
                toggleCodeView: () => this.toggleCodeView(),
            });
        }
        return props;
    }

    /**
     * Content reinsertion as done in the super method is not properly supported
     * by the editor (corrupted state). This override forces the creation of
     * a new editor instead, and all plugins will be instantiated from scratch.
     * @override
     */
    async toggleCodeView() {
        await this.commitChanges();
        this.state.showCodeView = !this.state.showCodeView;
        this.state.key++;
    }

    /**
     * @override
     */
    getConfig() {
        if (this.props.readonly) {
            return this.getReadonlyConfig();
        } else if (this.withBuilder) {
            return this.getBuilderConfig();
        } else {
            return this.getSimpleEditorConfig();
        }
    }

    /**
     * @override
     */
    getReadonlyConfig() {
        const config = super.getReadonlyConfig();
        config.value =
            config.value && config.value.toString()
                ? config.value
                : this.props.record.data[this.props.inlineField];
        return config;
    }

    getBuilderConfig() {
        const config = super.getConfig();
        // All plugins for the html Builder are defined in MassMailingBuilder
        delete config.Plugins;
        return {
            ...config,
            allowChecklist: false,
            record: this.props.record,
            mobileBreakpoint: "md",
            defaultImageMimetype: "image/png",
            onEditorReady: () => this.commitChanges(),
            mediaModalParams: { ...config.mediaModalParams, validateUrl },
        };
    }

    getSimpleEditorConfig() {
        const config = super.getConfig();
        const codeViewCommand = [config.resources?.user_commands]
            .filter(Boolean)
            .flat()
            .find((cmd) => cmd.id === "codeview");
        if (codeViewCommand) {
            codeViewCommand.isAvailable = () => this.env.debug;
        }
        return {
            ...config,
            onEditorReady: () => this.commitChanges(),
            mediaModalParams: { ...config.mediaModalParams, validateUrl },
            Plugins: [
                ...MAIN_EDITOR_PLUGINS,
                ...DYNAMIC_FIELD_PLUGINS,
                ...registry.category("basic-editor-plugins").getAll(),
                PowerButtonsPlugin,
            ].filter((P) => !["banner", "prompt"].includes(P.id)),
        };
    }

    getThemeSelectorConfig() {
        return {
            setThemeHTML: (html) => {
                this.onChange();
                const changeId = this.lastChangeId;
                const record = this.props.record;
                return this.mutex.exec(() => {
                    if (this.props.record !== record) {
                        return;
                    }
                    // The inlineField can not be updated to its final value at
                    // this point since the editor is needed to process the
                    // theme template. (i.e. applying the default style).
                    // It will be updated onEditorReady since it has become empty.
                    return record
                        .update({
                            [this.props.name]: html,
                            [this.props.inlineField]: "",
                        })
                        .then(
                            () => {
                                this.state.key++;
                                this.lastValue = normalizeHTML(
                                    fixInvalidHTML(record.data[this.props.name]),
                                    this.clearElementToCompare.bind(this)
                                );
                                record.model.bus.trigger(
                                    "FIELD_IS_DIRTY",
                                    this.lastChangeId !== changeId
                                );
                            },
                            () => {}
                        );
                });
            },
            filterTemplates: this.props.filterTemplates,
            mailingModelId: this.props.record.data.mailing_model_id.id,
            mailingModelName: this.props.record.data.mailing_model_id.display_name || "",
        };
    }

    isEditorReady() {
        return this.editor && this.editor.isReady && !this.editor.isDestroyed;
    }

    onChange() {
        // Ensure that a change in the edited field will reset the validity
        // of the inlineField (since it is most likely invisible and not
        // editable directly by the user).
        this.props.record.resetFieldValidity(this.props.inlineField);
        super.onChange();
    }

    onFocus() {
        this.activeElement = this.iframeWrapperRef.el;
    }

    /**
     * Simulate a tuned down "blur", based around the edition area, comprised
     * of the edition iframe and the builder, to avoid committing changes when
     * the user is actively interacting inside that zone. Also avoid cases
     * where the user clicks inside an overlay or other element inside the
     * main component container, because the builder uses a lot of these.
     */
    onPointerDown(ev) {
        const isTargetOutsideActiveElement =
            this.activeElement && !this.activeElement.contains(ev.target);
        const ignoredTargetContainer =
            isTargetOutsideActiveElement &&
            ev.target?.closest(".o-main-components-container, .o_form_status_indicator_buttons");
        const shouldIgnoreTarget =
            ignoredTargetContainer && !ignoredTargetContainer.contains(this.activeElement);
        if (isTargetOutsideActiveElement && !shouldIgnoreTarget) {
            this.activeElement = undefined;
            this.onBlur();
        } else if (this.iframeWrapperRef.el.contains(ev.target)) {
            this.activeElement = this.iframeWrapperRef.el;
        }
    }

    onTextareaInput(ev) {
        this.onChange();
        ev.target.style.height = ev.target.scrollHeight + "px";
    }

    /**
     * @override
     */
    async getEditorContent() {
        if (this.editor.editable.querySelector(WEBP_IMAGE_SELECTOR)) {
            await convertWebpImages(this.editor.editable);
            // Save the images in place, as `super` only syncs the src of the img back.
            await this.editor.shared.imageSave?.savePendingImages(this.editor.editable);
        }
        return super.getEditorContent();
    }

    /**
     * Ensure that the emailHtmlConverter is kept alive (in the DOM) until the
     * change has been committed to the record (even if this component is
     * destroyed in the meantime).
     * @override
     */
    async commitChanges({ urgent } = {}) {
        if (!urgent) {
            await this.mutex.exec(() => {
                if (this.withBuilder && this.isEditorReady()) {
                    return this.editor.shared.operation.getUnlockedDef();
                }
            });
        }
        return super.commitChanges(...arguments);
    }

    /**
     * Ensure that the inlineField has its first value set (in case a template
     * was just applied or if the field value was set manually without using
     * this widget.
     * @override
     */
    async _commitChanges({ urgent }) {
        if (!this.state.showCodeView && !this.isEditorReady()) {
            return;
        }
        if (
            this.props.record.data[this.props.name].toString() !== "" &&
            this.props.record.data[this.props.inlineField].toString() === ""
        ) {
            if (!this.isDirty) {
                // Fields values are desynchronized and the inlineField
                // has to be computed, even if the user made no change. In
                // this specific case, onChange is forced.
                this.onChange();
            }
            this.lastValue = undefined;
        }
        return super._commitChanges({ urgent });
    }

    /**
     * Complete rewrite of `updateValue` to ensure that both the field and the
     * inlineField keep consistent values. Depends on the iframe to compute
     * the style of the inlineField.
     * @override
     */
    async updateValue(value, { changeId } = { changeId: this.lastChangeId }) {
        const record = this.props.record;
        // Ensure the edited value is updated immediately to avoid data loss,
        // and reset the inline field (need async computation) to avoid
        // transient state where inline data is obsolete.
        // If the following computation is aborted, at least it can be
        // recovered by reloading the field.
        const urgentUpdatePromise = record
            .update({
                [this.props.name]: value,
                [this.props.inlineField]: "",
            })
            .then(
                () => {
                    record.model.bus.trigger("FIELD_IS_DIRTY", this.lastChangeId !== changeId);
                },
                () => {}
            );
        this.lastValue = normalizeHTML(value, this.clearElementToCompare.bind(this));
        const valueFragment = parseHTML(document, value);
        let inlineValue;
        try {
            inlineValue = await this.converter.convertToEmailHtml(valueFragment, {
                preProcessCallbacks: [this.preprocessFilterDomains.bind(this)],
            });
        } catch (error) {
            if (status(this) !== "destroyed") {
                throw error;
            }
            inlineValue = null;
        }
        await urgentUpdatePromise;
        if (record.resId !== this.props.record?.resId || inlineValue === null) {
            return;
        }
        await record.update({ [this.props.inlineField]: inlineValue }).then(
            () => {
                if (this.lastChangeId === changeId) {
                    this.isDirty = false;
                }
            },
            () => {}
        );
        record.model.bus.trigger("FIELD_IS_DIRTY", this.isDirty);
    }
    /**
     * Processes the data-filter-domain to be converted to a t-if that will be interpreted on send
     * by QWeb.
     * TODO EGGMAIL: move in a convert_inline plugin when they are implemented.
     * @param {HTMLElement} htmlEl
     */
    preprocessFilterDomains(htmlEl) {
        htmlEl.querySelectorAll("[data-filter-domain]").forEach((el) => {
            let domain;
            try {
                domain = new Domain(JSON.parse(el.dataset.filterDomain));
            } catch {
                el.setAttribute("t-if", "false");
                return;
            }
            el.setAttribute("t-if", `object.filtered_domain(${domain.toString()})`);
        });
    }
}

export const massMailingHtmlField = {
    ...htmlField,
    component: MassMailingHtmlField,
    extractProps({ attrs, options }) {
        const props = htmlField.extractProps(...arguments);
        props.editorConfig.allowChecklist = false;
        props.editorConfig.allowVideo = false;
        props.editorConfig.baseContainers = ["P"];
        Object.assign(props, {
            filterTemplates: options.filterTemplates,
            inlineField: options["inline_field"],
            migrateHTML: false,
            embeddedComponents: false,
            isCollaborative: false,
            sandboxedPreview: false,
            codeview: true,
        });
        return props;
    },
    // Deprecated (to be defined in the view)
    fieldDependencies: [{ name: "body_html", type: "html", readonly: "false" }],
};

registry.category("fields").add("mass_mailing_html", massMailingHtmlField);
