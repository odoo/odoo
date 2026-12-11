import { Builder } from "@html_builder/builder";
import { CORE_PLUGINS, MAIN_PLUGINS } from "@html_builder/core/core_plugins";
import { removePlugins } from "@html_builder/utils/utils";
import { closestElement } from "@html_editor/utils/dom_traversal";
import { Component, markup, onMounted, onWillStart, useProps, t } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { useSetupAction } from "@web/search/action_hook";
import { ThemeTab } from "./plugins/theme/theme_tab";
import { Plugin } from "@html_editor/plugin";
import { revertPreview } from "@html_builder/core/utils";
import { rpc } from "@web/core/network/rpc";
import { redirect } from "@web/core/utils/urls";
import {
    localStorageNoDialogKey,
    TranslatorInfoDialog,
} from "./translation_components/translatorInfoDialog";
import { withDraftParam } from "@website/utils/misc";

// Other Plugins depend on those 2 plugins, but they are not used in translation
// mode.
// Todo: find a better way to handle that.
class FakeClonePlugin extends Plugin {
    static id = "clone";
}
class FakeRemovePlugin extends Plugin {
    static id = "remove";
}

export class WebsiteBuilder extends Component {
    static template = "website.WebsiteBuilder";
    static components = { Builder };
    props = useProps({
        translation: t.boolean(),
        builderProps: t.object(),
    });

    setup() {
        this.websiteService = useService("website");
        this.dialog = useService("dialog");
        this.websiteEditService =
            this.websiteService.websiteRootInstance?.env.services["website_edit"];
        useBus(this.websiteService.bus, "EDIT-PAGE", ({ detail }) => this.onEditPage(detail));
        useSetupAction({
            beforeUnload: (ev) => this.onBeforeUnload(ev),
            beforeLeave: () => this.onBeforeLeave(),
        });
        onWillStart(async () => {
            [this.translatedElements, this.allowedRootAttrs] = await Promise.all([
                this.props.translation ? rpc("/website/get_translated_elements") : [],
                rpc("/website/get_allowed_root_attrs", {}, { cache: true }),
            ]);
        });
        onMounted(() => {
            if (this.props.translation && !localStorage.getItem(localStorageNoDialogKey)) {
                this.dialog.add(TranslatorInfoDialog);
            }
            this.websiteEditService?.clearRpcCache();
            this.pushHistoryState();
        });
    }

    pushHistoryState() {
        const state = { skipRouteChange: true };
        history.state?.skipRouteChange
            ? history.replaceState(state, "")
            : history.pushState(state, "");
    }

    /**
     * Edits another page of the website, without leaving the editor. The
     * changes made on the current page are saved in the draft first, so this
     * is only possible when the website has a draft.
     *
     * @param {{ url: string, isHandled: boolean }} request
     */
    async onEditPage(request) {
        const { pathname } = this.websiteService.contentWindow.location;
        if (
            !this.websiteService.isDraftEnabled ||
            this.props.translation ||
            new URL(request.url).pathname === pathname
        ) {
            return;
        }
        request.isHandled = true;
        if (this.editor.shared.history.canUndo() && !(await this.save({ shouldClose: false }))) {
            return;
        }
        await this.props.builderProps.reloadEditor(withDraftParam(request.url));
    }

    async discard() {
        await revertPreview(this.editor);
        if (this.editor.shared.history.canUndo()) {
            this.dialog.add(ConfirmationDialog, {
                title: _t("Discard all changes?"),
                body: _t(
                    "Are you sure you want to discard all your changes? Once you do, they're gone for good."
                ),
                confirmLabel: _t("Discard changes"),
                cancelLabel: _t("Keep editing"),
                confirm: () => this.props.builderProps.closeEditor(),
                cancel: () => {},
            });
        } else {
            if (history.state?.skipRouteChange) {
                history.replaceState({ ...history.state, skipRouteChange: false }, "");
            }
            this.props.builderProps.closeEditor();
        }
        this.reloadAfterTimeout();
    }

    onBeforeUnload(event) {
        if (!this.editor) {
            return;
        }
        if (this.editor.shared.history.canUndo()) {
            event.preventDefault();
            event.returnValue = "Unsaved changes";
        }
    }

    async onBeforeLeave() {
        if (!this.editor) {
            return true;
        }
        if (this.editor.shared.history.canUndo()) {
            let shouldCloseEditor = true;
            await new Promise((resolve) => {
                this.dialog.add(ConfirmationDialog, {
                    body: _t("If you proceed, your changes will be lost"),
                    confirmLabel: _t("Continue"),
                    confirm: () => resolve(),
                    cancel: () => {
                        shouldCloseEditor = false;
                        resolve();
                    },
                });
            });
            if (shouldCloseEditor) {
                this.props.builderProps.closeEditor();
            } else {
                this.pushHistoryState();
            }
            return false;
        }
        return true;
    }

    reloadAfterTimeout() {
        if (this.editor.shared.operation.hasTimedOut()) {
            const currentUrl = new URL(window.location.href);
            // A timed-out operation might still be running; reload the page to avoid side effects
            redirect(`/@${currentUrl.pathname}`);
        }
    }

    /**
     * Saves the website builder changes and closes the builder.
     *
     * @param {Object} [options]
     * @param {boolean} [options.reloadIframe=true] - If `true`, the iframe will
     *   be reloaded after the save operation; if `false`, the iframe remains as
     *   is.
     * @param {boolean} [options.shouldClose=true] - If `true`, the builder will
     *   be closed after the save operation; if `false`, the builder remains
     *   open.
     * @returns {Promise<boolean>} whether the changes were saved
     */
    async save({ reloadIframe = true, shouldClose = true }) {
        if (this.editor.shared.operation.hasTimedOut()) {
            const shouldContinue = await new Promise((resolve) => {
                this.dialog.add(ConfirmationDialog, {
                    title: _t("Corrupted content"),
                    body: _t(
                        "This page may be corrupted if you save these changes. Are you sure you want to continue?"
                    ),
                    confirmLabel: _t("Save anyway"),
                    confirmClass: "btn-danger",
                    confirm: () => resolve(true),
                    cancel: () => resolve(false),
                    dismiss: () => resolve(false),
                });
            });
            if (!shouldContinue) {
                return false;
            }
        }

        if (!(await this.confirmLiveFields())) {
            return false;
        }

        // TODO: handle the urgent save and the fail of the save operation
        await this.editor.shared.operation.next(
            async () => {
                await this.editor.shared.savePlugin.save();
                if (shouldClose) {
                    this.props.builderProps.closeEditor(reloadIframe);
                }
            },
            { withLoadingEffect: false, canTimeout: false }
        );
        this.reloadAfterTimeout();
        return true;
    }

    /**
     * Record fields have no draft: asks before saving the edited ones on the
     * live website.
     *
     * @returns {Promise<boolean>} whether the save can go on
     */
    async confirmLiveFields() {
        if (!this.websiteService.isDraftEnabled) {
            return true;
        }
        const models = new Set(
            [
                ...this.editor.editable.querySelectorAll(
                    '[data-oe-model].o_dirty:not([data-oe-model="ir.ui.view"])'
                ),
            ].map((el) => el.dataset.oeModel)
        );
        if (!models.size) {
            return true;
        }
        const names = await Promise.all(
            [...models].map((model) => this.websiteService.getUserModelName(model))
        );
        return new Promise((resolve) => {
            this.dialog.add(ConfirmationDialog, {
                title: _t("Save on the live website?"),
                body: _t(
                    "Changes to this content are not kept in the draft:\n\n%(models)s\n\nYour visitors will see them as soon as you save.",
                    { models: markup`<b>${names.join(", ")}</b>` }
                ),
                confirmLabel: _t("Save"),
                cancelLabel: _t("Cancel"),
                confirm: () => resolve(true),
                cancel: () => resolve(false),
                dismiss: () => resolve(false),
            });
        });
    }

    get builderProps() {
        const builderProps = Object.assign({}, this.props.builderProps);
        const websitePlugins = this.props.translation
            ? [
                  FakeClonePlugin,
                  FakeRemovePlugin,
                  ...registry.category("translation-plugins").getAll(),
              ]
            : [
                  ...registry.category("builder-plugins").getAll(),
                  ...registry.category("website-plugins").getAll(),
              ];
        const builderPluginsToRemove = [
            // Currently empty.
        ];
        const pluginsBlockedInTranslationMode = [
            "PowerboxPlugin",
            "SearchPowerboxPlugin",
            "MediaUrlPastePlugin",
            "ImagePlugin",
            "AlignPlugin",
            "ListPlugin",
            "FontFamilyPlugin",
        ];
        const pluginsToRemove = this.props.translation
            ? [...builderPluginsToRemove, ...pluginsBlockedInTranslationMode]
            : builderPluginsToRemove;
        const coreBuilderPlugins = removePlugins(
            this.props.translation ? MAIN_PLUGINS : CORE_PLUGINS,
            pluginsToRemove
        );
        const Plugins = [...coreBuilderPlugins, ...(websitePlugins || [])];
        builderProps.Plugins = Plugins;
        builderProps.onEditorLoad = (editor) => {
            this.editor = editor;
        };
        builderProps.config.getRecordInfo = (editableEl) => {
            if (this.editor && !editableEl) {
                editableEl = closestElement(
                    this.editor.shared.selection.getEditableSelection().anchorNode,
                    "[data-oe-model]"
                );
            }
            if (!editableEl) {
                return {};
            }
            return {
                resModel: editableEl.dataset["oeModel"],
                resId: editableEl.dataset["oeId"],
                field: editableEl.dataset["oeField"],
                type: editableEl.dataset["oeType"],
            };
        };
        builderProps.config.translatedElements = this.translatedElements;
        builderProps.config.allowVideoFile = true;
        builderProps.config.allowedRootAttrs = this.allowedRootAttrs;
        builderProps.getThemeTab = () => this.websiteService.isDesigner && ThemeTab;
        builderProps.animateThemeTabSwitch = true;
        const installSnippetModule = builderProps.installSnippetModule;
        builderProps.installSnippetModule = (snippet) =>
            installSnippetModule(snippet, () =>
                this.save({
                    // Prevent iframe reload as reloading the iframe hides the
                    // `WebsiteLoader` prematurely. Also, after installing the
                    // module we are reloading the client anyway, so iframe
                    // reload is unnecessary.
                    reloadIframe: false,
                })
            );
        builderProps.config.builderOptionsTemplate = this.props.translation
            ? "website.TranslationBuilderOptions"
            : "website.BuilderOptions";
        builderProps.config.builderOptionsRegistry = registry.category("website-options");
        return builderProps;
    }
}

registry.category("lazy_components").add("website.WebsiteBuilder", WebsiteBuilder);
