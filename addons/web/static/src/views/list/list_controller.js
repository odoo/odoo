import {
    Component,
    onWillPatch,
    onWillStart,
    usePlugin,
    proxy,
    signal,
    t,
    useProps,
} from "@odoo/owl";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { evaluateBooleanExpr, evaluateExpr } from "@web/core/py_js/py";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { omit } from "@web/core/utils/objects";
import { useModelWithSampleData } from "@web/model/model";
import { DynamicRecordList } from "@web/model/relational_model/dynamic_record_list";
import { extractFieldsFromArchInfo } from "@web/model/relational_model/utils";
import { onWillRender, render, useLayoutEffect, useSubEnv } from "@web/owl2/utils";
import { useSetupAction } from "@web/search/action_hook";
import { ActionMenus, STATIC_ACTIONS_GROUP_NUMBER } from "@web/search/action_menus/action_menus";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { Layout } from "@web/search/layout";
import { usePager } from "@web/search/pager_hook";
import { OfflineSearchBar } from "@web/search/search_bar/offline_search_bar";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { session } from "@web/session";
import { OfflineActionHelper } from "@web/views/offline_action_helper";
import { standardViewProps } from "@web/views/standard_view_props";
import { MultiRecordViewButton } from "@web/views/view_button/multi_record_view_button";
import { ViewButton } from "@web/views/view_button/view_button";
import { executeButtonCallback, useViewButtons } from "@web/views/view_button/view_button_hook";
import { SelectionBox } from "@web/views/view_components/selection_box";
import { useDeleteRecords, useExportRecords } from "@web/views/view_hook";
import { ListConfirmationDialog } from "./list_confirmation_dialog";
import {
    FormStatusIndicator,
    useStatusIndicator,
} from "@web/views/form/form_status_indicator/form_status_indicator";

// -----------------------------------------------------------------------------

export class ListController extends Component {
    static template = `web.ListView`;
    static components = {
        OfflineActionHelper,
        ActionMenus,
        Layout,
        ViewButton,
        MultiRecordViewButton,
        SearchBar,
        OfflineSearchBar,
        CogMenu,
        DropdownItem,
        SelectionBox,
        FormStatusIndicator,
    };
    props = useProps({
        ...standardViewProps,
        allowSelectors: t.boolean().optional(true),
        onSelectionChanged: t.function().optional(),
        readonly: t.boolean().optional(),
        allowOpenAction: t.boolean().optional(true),
        Model: t.function(),
        Renderer: t.function(),
        buttonTemplate: t.string(),
        archInfo: t.object(),
        createRecord: t.function().optional(() => () => {}),
        selectRecord: t.function().optional(() => () => {}),
    });

    rootRef = signal.ref();

    setup() {
        this.actionService = useService("action");
        this.dialogService = useService("dialog");
        this.uiService = useService("ui");
        this.orm = useService("orm");
        this.offlinePlugin = usePlugin(OfflinePlugin);

        this.archInfo = this.props.archInfo;
        this.activeActions = this.archInfo.activeActions;
        this.onOpenFormView = this.openRecord.bind(this);
        this.editable = (!this.props.readonly && this.archInfo.editable) || false;
        this.hasOpenFormViewButton = this.editable ? this.archInfo.openFormView : false;
        this.model = proxy(
            useModelWithSampleData(this.props.Model, this.modelParams, this.modelOptions)
        );

        // In multi edition, we save or notify invalidity directly when a field is updated, which
        // occurs on the change event for input fields. But we don't want to do it when clicking on
        // "Discard". So we set a flag on mousedown (which triggers the update) to block the multi
        // save or invalid notification.
        // However, if the mouseup (and click) is done outside "Discard", we finally want to do it.
        // We use `nextActionAfterMouseup` for this purpose: it registers a callback to execute if
        // the mouseup following a mousedown on "Discard" isn't done on "Discard".
        this.hasMousedownDiscard = false;
        this.nextActionAfterMouseup = null;

        this.optionalActiveFields = {};

        this.editedRecord = null;
        onWillRender(() => {
            this.editedRecord = this.model.root.editedRecord;
        });

        onWillStart(async () => {
            this.isExportEnable = await user.hasGroup("base.group_allow_export");
        });

        this.archiveEnabled =
            "active" in this.props.fields
                ? !this.props.fields.active.readonly
                : "x_active" in this.props.fields
                ? !this.props.fields.x_active.readonly
                : false;
        useSubEnv({ model: this.model }); // do this in useModelWithSampleData?
        useViewButtons(this.rootRef, {
            beforeExecuteAction: this.beforeExecuteActionButton.bind(this),
            afterExecuteAction: this.afterExecuteActionButton.bind(this),
            reload: () => this.model.load(),
        });
        const { setScrollFromState } = useSetupAction({
            rootRef: this.rootRef,
            beforeLeave: this.beforeLeave.bind(this),
            beforeUnload: this.beforeUnload.bind(this),
            getLocalState: () => {
                const renderer = this.rootRef()?.querySelector(".o_list_renderer");
                return {
                    modelState: this.model.exportState(),
                    rendererScrollPositions: {
                        left: renderer?.scrollLeft || 0,
                        top: renderer?.scrollTop || 0,
                    },
                };
            },
            getOrderBy: () => this.model.root.orderBy,
            getContext: () => {
                const optionalShow = Object.keys(this.optionalActiveFields).filter(
                    (name) => this.optionalActiveFields[name]
                );
                return optionalShow.length ? { list_optional_show: optionalShow } : {};
            },
        });

        useLayoutEffect(
            (isReady) => {
                if (!isReady) {
                    return;
                }
                if (this.uiService.isSmall) {
                    setScrollFromState();
                } else {
                    const { rendererScrollPositions } = this.props.state || {};
                    if (rendererScrollPositions) {
                        const renderer = this.rootRef().querySelector(".o_list_renderer");
                        renderer.scrollLeft = rendererScrollPositions.left;
                        renderer.scrollTop = rendererScrollPositions.top;
                    }
                }
            },
            () => [this.model.isReady()]
        );

        usePager(() => {
            if (this.model.useSampleModel) {
                return;
            }
            const { count, hasLimitedCount, isGrouped, limit, offset } = this.model.root;
            return {
                offset: offset,
                limit: limit,
                total: count,
                onUpdate: async ({ offset, limit }, hasNavigated) => {
                    if (this.editedRecord) {
                        if (!(await this.editedRecord.save())) {
                            return;
                        }
                    }
                    await this.model.root.load({ limit, offset });
                    if (hasNavigated) {
                        this.onPageChange();
                    }
                },
                updateTotal:
                    !isGrouped && hasLimitedCount ? () => this.model.root.fetchCount() : undefined,
            };
        });

        useLayoutEffect(
            () => {
                this.onSelectionChanged();
            },
            () => [this.model.root.selection.length, this.model.root.isDomainSelected]
        );
        this.searchBarToggler = useSearchBarToggler();
        this.firstLoad = true;
        onWillPatch(() => {
            this.firstLoad = false;
        });
        this.exportRecords = useExportRecords(this.env, this.props.context, () =>
            this.getExportableFields()
        );
        this.deleteRecordsWithConfirmation = useDeleteRecords(this.model);

        this.statusIndicator = useStatusIndicator(this.model, {
            save: () => this.onClickSave(),
            discard: () => this.onClickDiscard(),
            getRecord: () => this.model.root.editedRecord,
        });
    }

    get modelParams() {
        const { rawExpand } = this.archInfo;
        const { activeFields, fields } = extractFieldsFromArchInfo(
            this.archInfo,
            this.props.fields
        );
        const groupByInfo = {};
        for (const fieldName in this.archInfo.groupBy.fields) {
            const fieldNodes = this.archInfo.groupBy.fields[fieldName].fieldNodes;
            const fields = this.archInfo.groupBy.fields[fieldName].fields;
            groupByInfo[fieldName] = extractFieldsFromArchInfo({ fieldNodes }, fields);
        }

        const modelConfig = this.props.state?.modelState?.config || {
            resModel: this.props.resModel,
            fields,
            activeFields,
            openGroupsByDefault: rawExpand ? evaluateExpr(rawExpand, this.props.context) : false,
        };

        return {
            config: modelConfig,
            state: this.props.state?.modelState,
            groupByInfo,
            limit: this.archInfo.limit || this.props.limit,
            countLimit: this.archInfo.countLimit,
            defaultOrderBy: this.archInfo.defaultOrder,
            defaultGroupBy: this.archInfo.defaultGroupBy,
            groupsLimit: this.archInfo.groupsLimit,
            multiEdit: !this.props.readonly && this.archInfo.multiEdit,
            activeIdsLimit: session.active_ids_limit,
            hooks: {
                onRecordSaved: this.onRecordSaved.bind(this),
                onWillSaveRecord: this.onWillSaveRecord.bind(this),
                onWillSaveMulti: this.onWillSaveMulti.bind(this),
                onAskMultiSaveConfirmation: this.onAskMultiSaveConfirmation.bind(this),
                onWillSetInvalidField: this.onWillSetInvalidField.bind(this),
            },
            useSendBeaconToSaveUrgently: true,
        };
    }

    get modelOptions() {
        return {
            lazy:
                !this.env.config.isReloadingController &&
                !this.env.inDialog &&
                !!this.props.display.controlPanel,
        };
    }

    get actionMenuProps() {
        return {
            getActiveIds: () => this.model.root.selection.map((r) => r.resId),
            context: this.model.root.context,
            domain: this.props.domain,
            items: this.actionMenuItems,
            isDomainSelected: this.model.root.isDomainSelected,
            resModel: this.model.root.resModel,
            onActionExecuted: ({ noReload } = {}) => {
                if (!noReload) {
                    return this.model.load();
                }
            },
        };
    }

    get archiveDialogProps() {
        return {};
    }

    get deleteConfirmationDialogProps() {
        return {};
    }

    get isNewButtonAvailableOffline() {
        if (this.archInfo.editable && !this.model.root.isGrouped) {
            return this.offlinePlugin.isAvailableOffline(
                this.env.config.actionId,
                "list_quick_create",
                false
            );
        }
        return this.offlinePlugin.isAvailableOffline(this.env.config.actionId, "form", false);
    }

    getExportableFields() {
        const { activeFields, fields } = this.model.root;
        // Columns currently visible in the list (not invisible and, if optional, toggled on).
        const visibleColumns = new Set(
            this.props.archInfo.columns
                .filter((col) => col.type === "field")
                .filter((col) => !evaluateBooleanExpr(col.column_invisible, this.props.context))
                .filter((col) => !col.optional || this.optionalActiveFields[col.name])
                .map((col) => col.name)
        );
        return Object.keys(activeFields)
            .map((fieldName) => fields[fieldName])
            .filter(Boolean)
            .filter((field) => {
                // Export a sub-property only when its own optional
                // column is currently shown.
                if (field.relatedPropertyField) {
                    return this.optionalActiveFields[field.name];
                }
                return visibleColumns.has(field.name);
            })
            .filter((field) => field.exportable !== false)
            .filter((field) => field.type !== "properties");
    }

    async beforeLeave(ev) {
        return this.model.root.leaveEditMode();
    }

    async beforeUnload(ev) {
        if (this.editedRecord) {
            const isValid = await this.editedRecord.urgentSave();
            if (!isValid) {
                ev.preventDefault();
                ev.returnValue = "Unsaved changes";
            }
        }
    }

    onDeleteSelectedRecords() {
        this.deleteRecordsWithConfirmation(this.deleteConfirmationDialogProps);
    }

    /**
     * onRecordSaved is a callBack that will be executed after the save
     * if it was done. It will therefore not be executed if the record
     * is invalid or if a server error is thrown.
     * @param {Record} record
     */
    async onRecordSaved(record) {}

    async onSelectionChanged() {
        if (this.props.onSelectionChanged) {
            const resIds = await this.model.root.getResIds(true);
            this.props.onSelectionChanged(resIds);
        }
    }

    /**
     * onWillSaveRecord is a callBack that will be executed before the
     * record save if the record is valid if the record is valid.
     * If it returns false, it will prevent the save.
     * @param {Record} record
     */
    async onWillSaveRecord(record) {}

    async createRecord({ group, newWindow } = {}) {
        const { onCreate } = this.archInfo;
        if (onCreate) {
            return this.actionService.doAction(onCreate, {
                additionalContext: this.model.root.context,
                onClose: async ({ noReload } = {}) => {
                    if (!noReload) {
                        await this.model.load();
                    }
                },
                newWindow,
            });
        }
        if (!this.model.isReady() && !this.model.config.groupBy.length && this.editable) {
            // If the view isn't grouped and the list is editable, a new record row will be added,
            // in edition. In this situation, we must wait for the model to be ready.
            await this.model.whenReady.promise;
        }
        const list = (group && group.list) || this.model.root;
        if (this.editable && !list.isGrouped && !newWindow) {
            if (!(list instanceof DynamicRecordList)) {
                throw new Error("List should be a DynamicRecordList");
            }
            await list.leaveEditMode({ canAbandon: false });
            if (!list.editedRecord) {
                await (group || list).addNewRecord(this.editable === "top");
            }
            render(this);
        } else {
            await this.props.createRecord(newWindow);
        }
    }

    get canOpenRecords() {
        return (
            this.props.canOpenRecords || !!(this.props.allowOpenAction && this.archInfo.openAction)
        );
    }

    async openRecord(record, { force, newWindow } = { force: false }) {
        const dirty = await record.isDirty();
        if (dirty) {
            await record.save();
        }
        if (this.props.allowOpenAction && this.archInfo.openAction) {
            this.actionService.doActionButton(
                {
                    name: this.archInfo.openAction.action,
                    type: this.archInfo.openAction.type,
                    resModel: record.resModel,
                    resId: record.resId,
                    resIds: record.resIds,
                    context: record.context,
                    onClose: async () => {
                        await record.model.root.load();
                    },
                },
                {
                    newWindow,
                }
            );
        } else {
            const activeIds = this.model.root.records.map((datapoint) => datapoint.resId);
            this.props.selectRecord(record.resId, { activeIds, force, newWindow });
        }
    }

    async onClickCreate(_ev, newWindow) {
        return executeButtonCallback(this.rootRef(), () => this.createRecord({ newWindow }));
    }

    async onClickDiscard() {
        return executeButtonCallback(this.rootRef(), () =>
            this.model.root.leaveEditMode({ discard: true })
        );
    }

    async onClickSave() {
        return executeButtonCallback(this.rootRef(), async () => {
            const saved = await this.editedRecord.save();
            if (saved) {
                await this.model.root.leaveEditMode();
            }
        });
    }

    onMouseDownDiscard(mouseDownEvent) {
        this.hasMousedownDiscard = true;
        document.addEventListener(
            "mouseup",
            (mouseUpEvent) => {
                this.hasMousedownDiscard = false;
                if (mouseUpEvent.target !== mouseDownEvent.target) {
                    if (this.nextActionAfterMouseup) {
                        this.nextActionAfterMouseup();
                    }
                }
                this.nextActionAfterMouseup = null;
            },
            { capture: true, once: true }
        );
    }

    onPageChange() {
        if (this.rootRef()) {
            if (this.uiService.isSmall) {
                this.rootRef().scrollTop = 0;
            } else {
                this.rootRef().querySelector(".o_content .o_list_renderer").scrollTop = 0;
            }
        }
    }

    getStaticActionMenuItems() {
        return {
            export: {
                isAvailable: () => this.isExportEnable,
                sequence: 10,
                icon: "download",
                description: _t("Export"),
                callback: () => this.exportRecords(),
            },
            duplicate: {
                isAvailable: () => this.activeActions.duplicate,
                sequence: 30,
                icon: "content_copy",
                description: _t("Duplicate"),
                callback: () => this.model.root.duplicateRecords(),
            },
            archive: {
                isAvailable: () => this.archiveEnabled,
                availableOffline: true,
                sequence: 40,
                icon: "archive",
                description: _t("Archive"),
                callback: () =>
                    this.model.root.toggleArchiveWithConfirmation(true, this.archiveDialogProps),
            },
            unarchive: {
                isAvailable: () => this.archiveEnabled,
                availableOffline: true,
                sequence: 45,
                icon: "unarchive",
                description: _t("Unarchive"),
                callback: () => this.model.root.toggleArchiveWithConfirmation(false),
            },
            delete: {
                isAvailable: () => this.activeActions.delete,
                availableOffline: true,
                sequence: 50,
                icon: "delete",
                iconClass: "oi-filled",
                description: _t("Delete"),
                class: "text-danger",
                callback: () => this.onDeleteSelectedRecords(),
            },
        };
    }

    get actionMenuItems() {
        const { actionMenus } = this.props.info;
        const staticActionItems = Object.entries(this.getStaticActionMenuItems())
            .filter(([, item]) => item.isAvailable === undefined || item.isAvailable())
            .sort(([, item1], [, item2]) => (item1.sequence || 0) - (item2.sequence || 0))
            .map(([key, item]) =>
                Object.assign(
                    { key, groupNumber: STATIC_ACTIONS_GROUP_NUMBER },
                    omit(item, "isAvailable")
                )
            );

        return {
            action: [...staticActionItems, ...(actionMenus?.action || [])],
            print: actionMenus?.print,
        };
    }

    get hasSelectedRecords() {
        return this.model.root.selection.length || this.isDomainSelected;
    }

    get isDomainSelected() {
        return this.model.root.isDomainSelected;
    }

    evalViewModifier(modifier) {
        return evaluateBooleanExpr(modifier, this.model.root.evalContext);
    }

    get className() {
        return this.props.className;
    }

    get display() {
        const { controlPanel } = this.props.display;
        if (!controlPanel) {
            return this.props.display;
        }
        return {
            ...this.props.display,
            controlPanel: {
                ...controlPanel,
                actions: !this.hasSelectedRecords,
            },
        };
    }

    discardSelection() {
        this.model.root.records.forEach((record) => {
            record.toggleSelection(false);
        });
    }

    async beforeExecuteActionButton(clickParams) {
        if (clickParams.special !== "cancel" && this.editedRecord) {
            return this.editedRecord.save();
        }
    }

    async afterExecuteActionButton(clickParams) {}

    onAskMultiSaveConfirmation(changes, validSelectedRecords) {
        if (this.model.root.selection.length > 1 && validSelectedRecords.length > 0) {
            const record = validSelectedRecords[0];
            const { isDomainSelected, selection } = this.model.root;
            return new Promise((resolve) => {
                const dialogProps = {
                    confirm: () => resolve(true),
                    cancel: () => resolve(false),
                    isDomainSelected,
                    fields: Object.keys(changes).map((fieldName) => {
                        const fieldNode = Object.values(this.archInfo.fieldNodes).find(
                            (fieldNode) => fieldNode.name === fieldName
                        );
                        const label = fieldNode && fieldNode.string;
                        return {
                            name: fieldName,
                            label: label || record.fields[fieldName].string,
                            fieldNode,
                            widget: fieldNode && fieldNode.widget,
                        };
                    }),
                    changes,
                    nbRecords: selection.length,
                    nbValidRecords: validSelectedRecords.length,
                    record,
                };

                const focusedCellBeforeDialog = document.activeElement.closest(".o_data_cell");
                this.dialogService.add(ListConfirmationDialog, dialogProps, {
                    onClose: () => {
                        if (focusedCellBeforeDialog) {
                            focusedCellBeforeDialog.focus();
                        }
                        resolve(false);
                    },
                });
            });
        }
        return true;
    }

    onWillSaveMulti(editedRecord, changes) {
        if (this.hasMousedownDiscard) {
            this.nextActionAfterMouseup = () => this.model.root.multiSave(editedRecord, changes);
            return false;
        }
        return true;
    }

    onWillSetInvalidField(record, fieldName) {
        if (this.hasMousedownDiscard) {
            this.nextActionAfterMouseup = () => record.setInvalidField(fieldName);
            return false;
        }
        return true;
    }
}
