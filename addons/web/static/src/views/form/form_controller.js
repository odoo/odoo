import { hasTouch } from "@web/core/browser/feature_detection";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { makeContext } from "@web/core/context";
import { useDebugCategory } from "@web/core/debug/debug_context";
import { _t } from "@web/core/l10n/translation";
import { evaluateBooleanExpr } from "@web/core/py_js/py";
import { registry } from "@web/core/registry";
import { SIZES } from "@web/core/ui/ui_utils";
import { user } from "@web/core/user";
import { useBus, useService } from "@web/core/utils/hooks";
import { omit } from "@web/core/utils/objects";
import { createElement, parseXML } from "@web/core/utils/xml";
import { useModel } from "@web/model/model";
import { addFieldDependencies, extractFieldsFromArchInfo } from "@web/model/relational_model/utils";
import { render, useSubEnv } from "@web/owl2/utils";
import { useSetupAction } from "@web/search/action_hook";
import { STATIC_ACTIONS_GROUP_NUMBER } from "@web/search/action_menus/action_menus";
import { Layout } from "@web/search/layout";
import { usePager } from "@web/search/pager_hook";
import { Field } from "@web/views/fields/field";
import { standardViewProps } from "@web/views/standard_view_props";
import { isX2Many } from "@web/views/utils";
import { ViewButton } from "@web/views/view_button/view_button";
import { executeButtonCallback, useViewButtons } from "@web/views/view_button/view_button_hook";
import { CreateChoicesDropdown } from "@web/views/view_components/create_choices_dropdown";
import { useViewCompiler } from "@web/views/view_compiler";
import { useDeleteRecords } from "@web/views/view_hook";
import { Widget } from "@web/views/widgets/widget";

import { ButtonBox } from "./button_box/button_box";
import { FormCogMenu } from "./form_cog_menu/form_cog_menu";
import { FormCompiler } from "./form_compiler";
import { FormErrorDialog } from "./form_error_dialog/form_error_dialog";
import {
    FormStatusIndicator,
    useStatusIndicator,
} from "./form_status_indicator/form_status_indicator";

import {
    Component,
    effect,
    onError,
    onMounted,
    onPatched,
    onWillDestroy,
    proxy,
    signal,
    t,
    usePlugin,
    useProps,
} from "@odoo/owl";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { FetchRecordError } from "@web/model/relational_model/errors";

const viewRegistry = registry.category("views");

export async function loadSubViews(fieldNodes, fields, context, resModel, viewService, isSmall) {
    for (const fieldInfo of Object.values(fieldNodes)) {
        const fieldName = fieldInfo.name;
        const field = fields[fieldName];
        if (!isX2Many(field)) {
            continue; // what follows only concerns x2many fields
        }
        if (fieldInfo.invisible === "True" || fieldInfo.invisible === "1") {
            continue; // no need to fetch the sub view if the field is always invisible
        }
        if (!fieldInfo.field.useSubView) {
            continue; // the FieldComponent used to render the field doesn't need a sub view
        }

        fieldInfo.views = fieldInfo.views || {};
        let viewType = fieldInfo.viewMode || "list,kanban";
        if (viewType.includes(",")) {
            viewType = isSmall ? "kanban" : "list";
        }
        fieldInfo.viewMode = viewType;
        if (fieldInfo.views[viewType]) {
            continue; // the sub view is inline in the main form view
        }

        // extract *_view_ref keys from field context, to fetch the adequate view
        const fieldContext = {};
        const regex = /'([a-z]*_view_ref)' *: *'(.*?)'/g;
        let matches;
        while ((matches = regex.exec(fieldInfo.context)) !== null) {
            fieldContext[matches[1]] = matches[2];
        }
        // filter out *_view_ref keys from general context
        const refinedContext = {};
        for (const key in context) {
            if (key.indexOf("_view_ref") === -1) {
                refinedContext[key] = context[key];
            }
        }

        const comodel = field.relation;
        const {
            fields: comodelFields,
            relatedModels,
            views,
        } = await viewService.loadViews({
            resModel: comodel,
            views: [[false, viewType]],
            context: makeContext([fieldContext, user.context, refinedContext]),
        });
        const { ArchParser } = viewRegistry.get(viewType);
        const xmlDoc = parseXML(views[viewType].arch);
        const archInfo = new ArchParser().parse(xmlDoc, relatedModels, comodel);
        fieldInfo.views[viewType] = {
            ...archInfo,
            limit: archInfo.limit || 40,
            fields: comodelFields,
        };
        fieldInfo.relatedFields = comodelFields;
    }
}

// -----------------------------------------------------------------------------

export const formControllerProps = {
    ...standardViewProps,
    discardRecord: t.function().optional(),
    readonly: t.boolean().optional(false),
    saveRecord: t.function().optional(),
    removeRecord: t.function().optional(),
    Model: t.function(),
    Renderer: t.function(),
    Compiler: t.function(),
    archInfo: t.object(),
    buttonTemplate: t.string(),
    buttonDialogTemplate: t.string(),
    preventCreate: t.boolean().optional(false),
    preventEdit: t.boolean().optional(false),
    createContext: t.object().optional(),
    onDiscard: t.function().optional(),
    onSave: t.function().optional(() => () => {}),
    offlineId: t.string().optional(),
    createRecord: t.function().optional(() => () => {}),
    updateActionState: t.function().optional(() => () => {}),
};

export class FormController extends Component {
    static template = `web.FormView`;
    static components = {
        FormStatusIndicator,
        Layout,
        ButtonBox,
        CreateChoicesDropdown,
        ViewButton,
        Field,
        CogMenu: FormCogMenu,
        Widget,
    };

    props = useProps(formControllerProps);

    rootRef = signal.ref();
    #createContext = this.props.createContext;

    setup() {
        this.evaluateBooleanExpr = evaluateBooleanExpr;
        this.actionService = useService("action");
        this.dialogService = useService("dialog");
        this.orm = useService("orm");
        this.viewService = useService("view");
        this.ui = useService("ui");
        this.offlinePlugin = usePlugin(OfflinePlugin);
        useBus(this.ui.bus, "resize", () => render(this));

        this.archInfo = this.props.archInfo;
        const { create, edit } = this.archInfo.activeActions;
        this.canCreate = create && !this.props.preventCreate;
        this.canEdit = edit && !this.props.preventEdit;
        this.duplicateId = false;

        this.display = { ...this.props.display };
        if (this.env.inDialog) {
            this.display.controlPanel = false;
        }

        this.disableSaveOnVisibilityChange = false;

        // Wait to be mounted before displaying dialog/notification for onchange warnings returned
        // by the first onchange, for 2 reasons:
        //  1) we don't want to show twice the warning if the component is destroyed before being
        //     mounted and re-created
        //  2) for form views in dialogs, this causes an infinite loop if willStart calls dialog.add
        const mountedProm = new Promise((r) => onMounted(r));
        this.onWillDisplayOnchangeWarning = () => mountedProm;

        this.model = proxy(
            useModel(this.props.Model, this.modelParams, {
                beforeFirstLoad: this.beforeFirstLoad.bind(this),
            })
        );

        let disposeEffect = () => {};
        onMounted(() => {
            disposeEffect = effect(() => {
                this.props.updateActionState({ resId: this.model.root.resId });
            });
        });
        onWillDestroy(disposeEffect);
        let disposeOnlineEffect = () => {};
        onMounted(() => {
            disposeOnlineEffect = effect(() => {
                if (!this.offlinePlugin.isOffline()) {
                    this.model.root.runPendingOnchanges();
                }
            });
        });
        onWillDestroy(() => disposeOnlineEffect());

        onError((error) => {
            const suggestedCompany = error.data?.context?.suggested_company;
            if (
                error.data?.name === "odoo.exceptions.AccessError" &&
                suggestedCompany &&
                !this.env.inDialog
            ) {
                this.env.pushStateBeforeReload();
                const activeCompanyIds = user.activeCompanies.map((c) => c.id);
                activeCompanyIds.push(suggestedCompany.id);
                user.activateCompanies(activeCompanyIds);
            } else {
                throw error;
            }
        });

        // select footers that are not in subviews and move them to another arch
        // that will be moved to the dialog's footer (if we are in a dialog)
        const footers = [...this.archInfo.xmlDoc.querySelectorAll("footer:not(field footer)")];
        if (footers.length) {
            this.footerArchInfo = Object.assign({}, this.archInfo);
            this.footerArchInfo.xmlDoc = createElement("t");
            this.footerArchInfo.xmlDoc.append(...footers);
            this.footerArchInfo.arch = this.footerArchInfo.xmlDoc.outerHTML;
            this.archInfo.arch = this.archInfo.xmlDoc.outerHTML;
        }

        const xmlDocButtonBox = this.archInfo.xmlDoc.querySelector(
            "div[name='button_box']:not(field div)"
        );
        if (xmlDocButtonBox) {
            const buttonBoxTemplates = useViewCompiler(
                this.props.Compiler || FormCompiler,
                { ButtonBox: xmlDocButtonBox },
                { isSubView: true }
            );
            this.buttonBoxTemplate = buttonBoxTemplates.ButtonBox;
        }

        useViewButtons(this.rootRef, {
            beforeExecuteAction: this.beforeExecuteActionButton.bind(this),
            afterExecuteAction: this.afterExecuteActionButton.bind(this),
            reload: () => this.model.load(),
        });

        const state = this.props.state || {};
        const activeNotebookPages = { ...state.activeNotebookPages };
        this.onNotebookPageChange = (notebookId, page) => {
            if (page) {
                activeNotebookPages[notebookId] = page;
            }
        };

        useSetupAction({
            rootRef: this.rootRef,
            beforeVisibilityChange: () => this.beforeVisibilityChange(),
            beforeLeave: (options) => this.beforeLeave(options),
            beforeUnload: (ev) => this.beforeUnload(ev),
            getLocalState: () => ({
                activeNotebookPages: !this.model.root.isNew ? activeNotebookPages : {},
                modelState: this.model.exportState(),
                resId: this.model.root.resId,
            }),
            getGlobalState: () => this.getGlobalState(),
        });
        useDebugCategory("form", { component: this });

        usePager(() => {
            if (!this.model.root.isNew) {
                let resIds = this.model.root.resIds;
                if (this.offlinePlugin.isOffline()) {
                    const actionId = this.env.config.actionId;
                    resIds = resIds.filter(
                        (resId) =>
                            resId === this.model.root.resId ||
                            this.offlinePlugin.isAvailableOffline(actionId, "form", resId)
                    );
                }
                return {
                    offset: resIds.indexOf(this.model.root.resId),
                    limit: 1,
                    total: resIds.length,
                    onUpdate: ({ offset }) => this.onPagerUpdate({ offset, resIds }),
                };
            }
        });

        const { disableAutofocus } = this.archInfo;
        if (!disableAutofocus) {
            const focusPrimaryButton = () => {
                const rootEl = this.rootRef();
                if (
                    !this.model.root.isInEdition &&
                    !rootEl.querySelector(".o_content").contains(document.activeElement)
                ) {
                    const elementToFocus = rootEl.querySelector(".o_content button.btn-primary");
                    if (elementToFocus) {
                        elementToFocus.focus();
                    }
                }
            };
            // Deliberately lifecycle-driven rather than a `useEffect`: the
            // button to focus must be looked up in the *patched* DOM, and an
            // effect fires when `isInEdition` changes, not after the patch it
            // triggers.
            let lastIsInEdition;
            onMounted(() => {
                lastIsInEdition = this.model.root.isInEdition;
                focusPrimaryButton();
            });
            onPatched(() => {
                const isInEdition = this.model.root.isInEdition;
                if (isInEdition !== lastIsInEdition) {
                    lastIsInEdition = isInEdition;
                    focusPrimaryButton();
                }
            });
        }

        this.deleteRecordsWithConfirmation = useDeleteRecords(this.model);

        this.propertiesState = proxy({
            editable: false,
        });
        useSubEnv({ propertiesState: this.propertiesState });

        this.statusIndicator = useStatusIndicator(this.model, {
            save: () => this.saveButtonClicked(),
            discard: () => this.discard(),
        });
    }

    async beforeFirstLoad() {
        await loadSubViews(
            this.archInfo.fieldNodes,
            this.props.fields,
            this.props.context,
            this.props.resModel,
            this.viewService,
            this.ui.isSmall
        );
        const { activeFields, fields } = extractFieldsFromArchInfo(
            this.archInfo,
            this.props.fields
        );
        if (this.display.controlPanel) {
            addFieldDependencies(activeFields, fields, [
                { name: "display_name", type: "char", readonly: true },
            ]);
        }
        this.model.config.activeFields = activeFields;
        this.model.config.fields = fields;
    }

    get cogMenuProps() {
        return {
            getActiveIds: () => (this.model.root.isNew ? [] : [this.model.root.resId]),
            context: this.model.root.context,
            items: this.props.info.actionMenus ? this.actionMenuItems : {},
            isDomainSelected: this.model.root.isDomainSelected,
            resModel: this.model.root.resModel,
            domain: this.props.domain,
            onActionExecuted: ({ noReload } = {}) => {
                if (!noReload) {
                    const { resId, resIds } = this.model.root;
                    return this.model.load({ resId: resId, resIds: resIds });
                }
            },
            shouldExecuteAction: this.shouldExecuteAction.bind(this),
        };
    }

    get modelParams() {
        return {
            config: {
                resModel: this.props.resModel,
                resId: this.props.resId || false,
                resIds: this.props.resIds || (this.props.resId ? [this.props.resId] : []),
                fields: this.props.fields,
                activeFields: {}, // will be generated after loading sub views (see willStart)
                isMonoRecord: true,
                mode: !this.props.readonly && this.canEdit ? "edit" : "readonly",
                context: this.props.context,
            },
            state: this.props.state?.modelState,
            hooks: {
                onWillLoadRoot: this.onWillLoadRoot.bind(this),
                onWillSaveRecord: this.onWillSaveRecord.bind(this),
                onRecordChanged: this.onRecordChanged.bind(this),
                onRecordSaved: this.onRecordSaved.bind(this),
                onWillDisplayOnchangeWarning: this.onWillDisplayOnchangeWarning.bind(this),
                onRootLoaded: this.onRootLoaded.bind(this),
                onRootUpdated: this.onRootUpdated.bind(this),
            },
            useSendBeaconToSaveUrgently: true,
        };
    }

    /**
     * onWillLoadRoot is a callback that will be executed before (re)loading the
     * data necessary for the root record datapoint. Note that this.model.root
     * may not exist yet at this point, if this is the first load.
     */
    onWillLoadRoot(config) {
        if (this.#createContext) {
            Object.assign(config.context, this.#createContext);
            this.#createContext = null;
        }
        this.duplicateId = undefined;
        if (this.propertiesState.editable) {
            // Reset properties edit mode
            this.propertiesState.editable = false;
            this.model.bus.trigger("PROPERTY_FIELD:EDIT", { editable: false });
        }
    }

    async onRootLoaded() {
        await this.model.root.setOfflineChanges(this.props.offlineId);
        this.env.config.setDisplayName(this.displayName());
    }

    onRootUpdated() {
        this.env.config.setDisplayName(this.displayName());
    }

    onRecordChanged() {
        this.disableSaveOnVisibilityChange = false;
    }

    get isNewButtonAvailableOffline() {
        if (this.offlinePlugin.isAvailableOffline(this.env.config.actionId, "form", false)) {
            return true;
        }
        return false;
    }

    /**
     * Close the dialog or go back if the root record is new (never saved,
     * or reset if there is no record left to display).
     */
    async leaveForm() {
        this.skipSaveOnLeave = this.env.inDialog || this.model.root.isNew;
        if (this.env.inDialog) {
            await this.env.dialogData.close();
        } else if (this.model.root.isNew) {
            this.env.config.historyBack();
        }
    }

    /**
     * onRecordSaved is a callBack that will be executed after the save
     * if it was done. It will therefore not be executed if the record
     * is invalid, if a server error is thrown, or if there are no
     * changes to save.
     * @param {Record} record
     */
    async onRecordSaved(record, changes) {
        if (this.duplicateId === record.id) {
            const translationChanges = {};
            for (const fieldName in changes) {
                if (record.fields[fieldName].translate) {
                    translationChanges[fieldName] = changes[fieldName];
                }
            }
            if (Object.keys(translationChanges).length) {
                await this.orm.call(this.model.root.resModel, "web_override_translations", [
                    [this.model.root.resId],
                    translationChanges,
                ]);
            }
        }
    }

    /**
     * onWillSaveRecord is a callBack that will be executed before the
     * record save if the record is valid if the record is valid.
     * If it returns false, it will prevent the save.
     * @param {Record} record
     */
    async onWillSaveRecord() {}

    async onSaveError(error, { discard, retry }, leaving) {
        const suggestedCompany = error.data?.context?.suggested_company;
        const activeCompanyIds = user.activeCompanies.map((c) => c.id);
        if (
            error.data?.name === "odoo.exceptions.AccessError" &&
            suggestedCompany &&
            !activeCompanyIds.includes(suggestedCompany.id)
        ) {
            // update the context with the needed company
            this.model.config.context.allowed_company_ids.push(suggestedCompany.id);
            // activate the company without reloading !
            activeCompanyIds.push(suggestedCompany.id);
            user.activateCompanies(activeCompanyIds, { reload: false });
            return retry();
        }
        if (leaving) {
            const proceed = await new Promise((resolve) => {
                this.model.dialog.add(FormErrorDialog, {
                    message: error.data.message,
                    data: error.data,
                    onDiscard: () => {
                        discard();
                        resolve(true);
                    },
                    onRedirect: async ({ action, additionalContext }) => {
                        try {
                            await this.actionService.doAction(action, {
                                additionalContext,
                                forceLeave: true,
                            });
                        } finally {
                            resolve(false);
                        }
                    },
                    onStayHere: () => resolve(false),
                });
            });
            return proceed;
        }
        throw error;
    }

    displayName() {
        return (
            this.model.root.data.display_name?.split("\n")[0] ||
            (this.model.root.isNew && _t("New")) ||
            ""
        );
    }

    async onPagerUpdate({ offset, resIds }) {
        const dirty = await this.model.root.isDirty();
        try {
            if (dirty) {
                await this.model.root.save({
                    onError: (error, options) => this.onSaveError(error, options, true),
                    nextId: resIds[offset],
                });
            } else {
                await this.model.load({ resId: resIds[offset] });
            }
            this.env.config.setDisplayName(this.displayName());
        } catch (e) {
            if (e instanceof FetchRecordError) {
                this.model.load({
                    resIds: this.model.config.resIds.filter((id) => !e.resIds.includes(id)),
                });
            }
            throw e;
        }
    }

    async beforeVisibilityChange() {
        const root = this.model.root;
        if (!root) {
            // the listener is active before the first load: nothing to save yet
            return;
        }
        const isEditingX2Many = Object.keys(root.activeFields).some((fieldName) => {
            const field = root.fields[fieldName];
            return (
                ["one2many", "many2many"].includes(field.type) &&
                !field.relatedPropertyField &&
                root.data[fieldName].editedRecord
            );
        });
        if (
            document.visibilityState === "hidden" &&
            !this.dialogService.hasOpenDialogs &&
            !isEditingX2Many
        ) {
            // calling isDirty forces all fields to commit their changes
            const isDirty = await this.model.root.isDirty();
            if (isDirty && !this.disableSaveOnVisibilityChange) {
                const saved = await this.model.root.save({
                    onError: (e) => {
                        this.disableSaveOnVisibilityChange = true;
                        throw e;
                    },
                });
                if (!saved) {
                    this.disableSaveOnVisibilityChange = true;
                } else {
                    this.env.config.setDisplayName(this.displayName());
                }
            }
        }
    }

    async beforeLeave({ forceLeave } = {}) {
        if (forceLeave || this.skipSaveOnLeave) {
            return true;
        }
        const isDirty = await this.model.root.isDirty();
        if (isDirty) {
            return this.save({
                reload: false,
                onError: (error, options) => this.onSaveError(error, options, true),
            });
        }
    }

    async beforeUnload(ev) {
        if (!this.model.root) {
            return;
        }
        const succeeded = await this.model.root.urgentSave();
        if (!succeeded) {
            ev.preventDefault();
            ev.returnValue = "Unsaved changes";
        }
    }

    /**
     * State to keep when leaving the action, given back as `globalState` prop when coming back.
     */
    getGlobalState() {
        return {};
    }

    getStaticActionMenuItems() {
        const { activeActions } = this.archInfo;
        return {
            addPropertyFieldValue: {
                isAvailable: () => activeActions.addPropertyFieldValue,
                sequence: 10,
                description: this.propertiesState.editable
                    ? _t("Save Properties")
                    : _t("Edit Properties"),
                icon: "settings_applications",
                callback: () => {
                    this.propertiesState.editable = !this.propertiesState.editable;
                    this.model.bus.trigger("PROPERTY_FIELD:EDIT", {
                        editable: this.propertiesState.editable,
                    });
                },
            },
            duplicate: {
                isAvailable: () => activeActions.create && activeActions.duplicate,
                sequence: 30,
                icon: "content_copy",
                description: _t("Duplicate"),
                callback: () => this.duplicateRecord(),
            },
            archive: {
                isAvailable: () => this.archiveEnabled && this.model.root.isActive,
                availableOffline: true,
                sequence: 40,
                description: _t("Archive"),
                icon: "archive",
                callback: () => {
                    this.dialogService.add(ConfirmationDialog, this.archiveDialogProps);
                },
            },
            unarchive: {
                isAvailable: () => this.archiveEnabled && !this.model.root.isActive,
                availableOffline: true,
                sequence: 45,
                icon: "unarchive",
                description: _t("Unarchive"),
                callback: () => this.model.root.unarchive(),
            },
            delete: {
                isAvailable: () => activeActions.delete && !this.model.root.isNew,
                availableOffline: true,
                sequence: 50,
                icon: "delete",
                description: _t("Delete"),
                class: "text-danger",
                callback: () => this.deleteRecord(),
                skipSave: true,
            },
        };
    }

    get archiveDialogProps() {
        return {
            body: _t("Are you sure that you want to archive this record?"),
            confirmLabel: _t("Archive"),
            confirm: () => this.model.root.archive(),
            cancel: () => {},
        };
    }

    get actionMenuItems() {
        const { actionMenus } = this.props.info;
        const staticActionItems = Object.entries(this.getStaticActionMenuItems())
            .filter(([key, item]) => item.isAvailable === undefined || item.isAvailable())
            .sort(([k1, item1], [k2, item2]) => (item1.sequence || 0) - (item2.sequence || 0))
            .map(([key, item]) =>
                Object.assign({ key }, omit(item, "isAvailable", "sequence"), {
                    groupNumber: STATIC_ACTIONS_GROUP_NUMBER,
                })
            );

        return {
            action: [...staticActionItems, ...(actionMenus.action || [])],
            print: actionMenus.print,
        };
    }

    // enable the archive feature in Actions menu only if the active field is in the view
    get archiveEnabled() {
        const root = this.model.root;
        return "active" in root.activeFields
            ? !root.fields.active.readonly
            : "x_active" in root.activeFields
            ? !root.fields.x_active.readonly
            : false;
    }

    async shouldExecuteAction(item) {
        const dirty = await this.model.root.isDirty();
        if ((dirty || this.model.root.isNew) && !item.skipSave) {
            let hasError = false;
            const isSaved = await this.model.root.save({
                onError: (error, options) => {
                    hasError = true;
                    return this.onSaveError(error, options, true);
                },
            });
            return isSaved && !hasError;
        }
        return true;
    }

    async duplicateRecord() {
        await this.model.root.duplicate();
        this.duplicateId = this.model.root.id;
    }

    get deleteConfirmationDialogProps() {
        return {
            confirm: async () => {
                await this.model.root.delete();
                if (!this.model.root.resId) {
                    this.skipSaveOnLeave = true;
                    this.env.config.historyBack();
                }
            },
        };
    }

    async deleteRecord() {
        this.deleteRecordsWithConfirmation(this.deleteConfirmationDialogProps, [this.model.root]);
    }

    async beforeExecuteActionButton(clickParams) {
        const record = this.model.root;
        if (clickParams.special !== "cancel") {
            const wasNew = record.isNew;
            let saved = false;
            if (clickParams.special === "save" && this.props.saveRecord) {
                saved = await this.props.saveRecord(record, clickParams);
            } else {
                const params = {
                    reload: !(this.env.inDialog && clickParams.close),
                    canSaveOffline: false,
                };
                saved = await record.save(params);
            }
            if (saved !== false) {
                this.env.config.setDisplayName(this.displayName());
                this.props.onSave(record, clickParams);
            }
            // an existing record becoming new means it's no longer readable after the
            // save and there's no next record to display: the root has been reset
            if (!saved && !wasNew && this.model.root.isNew) {
                await this.leaveForm();
            }
            return saved;
        } else if (this.props.onDiscard) {
            this.props.onDiscard(record);
        }
    }

    async afterExecuteActionButton(clickParams) {}

    async create(_ev, newWindow, context) {
        if (newWindow) {
            return this.props.createRecord(newWindow);
        }
        const dirty = await this.model.root.isDirty();
        const onError = (error, options) => this.onSaveError(error, options, true);
        const canProceed = !dirty || (await this.model.root.save({ onError }));
        // FIXME: disable/enable not done in onPagerUpdate
        if (canProceed) {
            const params = { resId: false };
            if (context) {
                params.context = { ...this.props.context, ...context };
            }
            await executeButtonCallback(this.ui.activeElement, () => this.model.load(params));
        }
    }

    async save(params) {
        const record = this.model.root;
        const wasNew = record.isNew;
        let saved = false;
        if (this.props.saveRecord) {
            saved = await this.props.saveRecord(record, params);
        } else {
            saved = await record.save({
                onError: (error, options) => this.onSaveError(error, options, false),
                ...params,
            });
        }
        if (saved) {
            this.env.config.setDisplayName(this.displayName());
            this.props.onSave(record, params);
        }
        // an existing record becoming new means it's no longer readable after the
        // save and there's no next record to display: the root has been reset
        if (!saved && !wasNew && this.model.root.isNew) {
            await this.leaveForm();
        }
        return saved;
    }

    saveButtonClicked(params = {}) {
        return executeButtonCallback(this.ui.activeElement, () => this.save(params));
    }

    async discard() {
        if (this.props.discardRecord) {
            this.props.discardRecord(this.model.root);
            return;
        }
        await this.model.root.discard();
        if (this.props.onDiscard) {
            this.props.onDiscard(this.model.root);
        }
        await this.leaveForm();
    }

    get className() {
        const result = {};
        const { size } = this.ui;
        if (size <= SIZES.XS) {
            result.o_xxs_form_view = true;
        } else if (!this.env.inDialog && size === SIZES.XXL) {
            result["o_xxl_form_view h-100"] = true;
        }
        if (this.props.className) {
            result[this.props.className] = true;
        }
        result["o_field_highlight"] = size < SIZES.SM || hasTouch();
        return result;
    }
}
