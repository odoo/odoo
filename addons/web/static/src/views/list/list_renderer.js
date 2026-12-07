import { browser } from "@web/core/browser/browser";
import { CheckBox } from "@web/core/checkbox/checkbox";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { useHotkey } from "@web/core/hotkeys/hotkey_hook";
import { getActiveHotkey } from "@web/core/hotkeys/hotkey_utils";
import { localization } from "@web/core/l10n/localization";
import { Pager } from "@web/core/pager/pager";
import { evaluateBooleanExpr } from "@web/core/py_js/py";
import { registry } from "@web/core/registry";
import { useAutofocus, useBus, useService } from "@web/core/utils/hooks";
import { useSortable } from "@web/core/utils/sortable_owl";
import { getTabableElements } from "@web/core/utils/ui";
import { getAggregateCurrencyId } from "@web/model/currency_aggregates";
import { AGGREGATABLE_FIELD_TYPES, combineModifiers } from "@web/model/relational_model/utils";
import { onWillRender, render } from "@web/owl2/utils";
import { Field, getPropertyFieldInfo } from "@web/views/fields/field";
import { getTooltipInfo } from "@web/views/fields/field_tooltip";
import { getMultiDragRecordIds, startMultiDrag, stopMultiDrag } from "@web/views/multi_drag";
import {
    TOUCH_SELECTION_THRESHOLD,
    computeAggregatedValue,
    getClassNameFromDecoration,
    getFormattedValue,
} from "@web/views/utils";
import { ViewButton } from "@web/views/view_button/view_button";
import { useBounceButton } from "@web/views/view_hook";
import { Widget } from "@web/views/widgets/widget";
import { useMagicColumnWidths } from "./column_width_hook";

import {
    Component,
    onMounted,
    onPatched,
    onWillDestroy,
    onWillPatch,
    onWillStart,
    onWillUnmount,
    proxy,
    signal,
    t,
    useListener,
    usePlugin,
    useProps,
    useScope,
} from "@odoo/owl";
import { getCurrencyRates } from "@web/core/currency";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";
import { _t } from "@web/core/l10n/translation";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { usePopover } from "@web/core/popover/popover_hook";
import { user } from "@web/core/user";
import { odoomark } from "@web/core/utils/html";
import { exprToBoolean } from "@web/core/utils/strings";
import { MOVABLE_RECORD_TYPES } from "@web/model/relational_model/dynamic_group_list";
import { ActionHelper } from "@web/views/action_helper";
import { GroupConfigMenu } from "@web/views/view_components/group_config_menu";
import { MultiCurrencyPopover } from "@web/views/view_components/multi_currency_popover";

/**
 * @typedef {import('@web/model/relational_model/dynamic_list').DynamicList} DynamicList
 * @typedef {import('@web/model/relational_model/group').Group} Group
 * @typedef {import('@web/model/relational_model/record').Record} RelationalRecord
 * @typedef {import('@web/model/relational_model/relational_model').RelationalModel} RelationalModel
 * @typedef {import('@web/model/relational_model/static_list').StaticList} StaticList
 * @typedef {import("../view").ViewProps} ViewProps
 *
 * @typedef {{
 *  name: string;
 *  type: string;
 *  attrs: Record<string, string>;
 *  [key: string]: unknown;
 * }} Column
 *
 * @typedef {"up" | "down" | "left" | "right"} Direction
 *
 * @typedef {ViewProps & {
 *  list: DynamicList | StaticList;
 * }} ListRendererProps
 */

const formatters = registry.category("formatters");

const FIELD_CLASSES = {
    char: "o_list_char",
    float: "o_list_number",
    integer: "o_list_number",
    monetary: "o_list_number",
    text: "o_list_text",
    many2one: "o_list_many2one",
};

/**
 * @param {HTMLElement} parent
 */
function containsActiveElement(parent) {
    const { activeElement } = document;
    return parent !== activeElement && parent.contains(activeElement);
}

const READONLY_COLUMN_GROUP_FIELD =
    ".o_column_group_field.o_readonly_modifier, .o_readonly_modifier > .o_column_group_field";

/**
 * Tabable elements of a cell, or of a single one of its column group fields,
 * ignoring those of readonly column group fields, e.g. the link of a readonly
 * many2one.
 *
 * @param {HTMLElement} parent
 */
function getEditableTabableElements(parent) {
    return getTabableElements(parent).filter((el) => !el.closest(READONLY_COLUMN_GROUP_FIELD));
}

/**
 * @param {HTMLTableCellElement} cell
 * @param {number} index
 */
function getElementToFocus(cell, index) {
    return getEditableTabableElements(cell).at(index) || cell;
}

/**
 * A cell may display several fields (column group), in which case it is only
 * readonly when all of them are.
 *
 * @param {HTMLTableCellElement} cell
 */
function hasOnlyReadonlyFields(cell) {
    const fields = [...cell.children];
    return (
        fields.length > 0 &&
        fields.every(
            (el) =>
                el.classList.contains("o_readonly_modifier") ||
                el.matches(READONLY_COLUMN_GROUP_FIELD)
        )
    );
}

export const listRendererProps = {
    activeActions: t.any().optional(),
    list: t.any(),
    archInfo: t.any(),
    openRecord: t.any(),
    onAdd: t.any().optional(),
    cycleOnTab: t.any().optional(true),
    allowSelectors: t.any().optional(false),
    editable: t.any().optional(),
    onOpenFormView: t.any().optional(),
    hasOpenFormViewButton: t.any().optional(),
    noContentHelp: t.any().optional(),
    nestedKeyOptionalFieldsData: t.any().optional(),
    optionalActiveFields: t.any().optional(),
    readonly: t.any().optional(),
};

/** @extends Component<ListRendererProps, OdooEnv> */
export class ListRenderer extends Component {
    static template = "web.ListRenderer";
    static rowsTemplate = "web.ListRenderer.Rows";
    static createRowTemplate = "web.ListRenderer.CreateRow";
    static recordRowTemplate = "web.ListRenderer.RecordRow";
    static groupCreateRowTemplate = "web.ListRenderer.GroupCreateRow";
    static groupRowTemplate = "web.ListRenderer.GroupRow";
    static components = {
        DropdownItem,
        Field,
        ViewButton,
        CheckBox,
        Dropdown,
        Pager,
        Widget,
        ActionHelper,
        GroupConfigMenu,
    };

    props = useProps(listRendererProps);

    useMagicColumnWidths = true;

    rootRef = signal.ref();
    groupInputRef = signal.ref();
    tableRef = signal.ref();

    debugOpenView = signal(false);
    editedRecord = signal(null);
    optionalActiveFields = proxy(this.props.optionalActiveFields || {});

    debugMode = usePlugin(DebugModePlugin);

    scope = useScope();

    setup() {
        this.uiService = useService("ui");
        this.offlinePlugin = usePlugin(OfflinePlugin);
        this.notificationService = useService("notification");
        this.orm = useService("orm");
        const key = this.createViewKey();
        this.keyOptionalFields = `optional_fields,${key}`;
        this.keyDebugOpenView = `debug_open_view,${key}`;
        this.cellClassByColumn = {};
        this.groupByButtons = this.props.archInfo.groupBy.buttons;
        const onGlobalClick = this.onGlobalClick.bind(this);
        onMounted(() => window.addEventListener("click", onGlobalClick, { capture: true }));
        onWillUnmount(() => window.removeEventListener("click", onGlobalClick, { capture: true }));
        this.odoomark = odoomark;

        this.longTouchTimer = null;
        this.touchStartMs = 0;
        this.lastOptionalShow = undefined;

        /**
         * When resizing columns, it's possible that the pointer is not above the resize
         * handle (by some few pixel difference). During this scenario, click event
         * will be triggered on the column title which will reorder the column.
         * Column resize that triggers a reorder is not a good UX and we prevent this
         * using the following state variables: `resizing` and `preventReorder` which
         * are set during the column's click (onClickSortColumn), pointerup
         * (onColumnTitleMouseUp) and onStartResize events.
         */
        this.preventReorder = false;

        this.controls = this.props.archInfo.controls.length
            ? this.props.archInfo.controls
            : [{ type: "create", string: _t("Add a line"), hotkey: "shift+l" }];
        this.deleteControl = this.controls.find((control) => control.type === "delete") || {};

        this.cellToFocus = null;
        this.activeRowId = null;
        onMounted(async () => {
            // Due to the way elements are mounted in the DOM by Owl (bottom-to-top),
            // we need to wait the next micro task tick to set the activeElement.
            await Promise.resolve();
            this.activeElement = this.uiService.activeElement;
        });
        onWillPatch(() => {
            const activeRow = document.activeElement.closest(".o_data_row.o_selected_row");
            this.activeRowId = activeRow ? activeRow.dataset.id : null;
        });
        /** @type {Column[]} */
        this.allColumns = [];
        /** @type {Column[]} */
        this.columns = [];
        onWillRender(() => {
            this.editedRecord.set(this.props.list.editedRecord);
            this.allColumns = this.processAllColumn(this.props.archInfo.columns, this.props.list);
            Object.assign(this.optionalActiveFields, this.computeOptionalActiveFields());
            this.debugOpenView.set(
                exprToBoolean(browser.localStorage.getItem(this.keyDebugOpenView))
            );
            this.columns = this.getActiveColumns();
            this.withHandleColumn = this.columns.some((col) => col.widget === "handle");
            this.aggregates = this.computeAggregates();
            this.hierarchyIndentationEnabled = this.isHierarchyIndentationEnabled();
            this.hierarchyDepths = this.hierarchyIndentationEnabled
                ? this.computeHierarchyDepths()
                : null;
        });
        this.multiCurrencyPopover = usePopover(MultiCurrencyPopover, {
            position: "right",
        });
        this.state = proxy({
            showGroupInput: false,
            altKeyMode: false,
        });
        this.currencyRates = null;
        onWillStart(async () => {
            const needsCurrencyRates = this.props.archInfo.columns.some((column) => {
                if (column.type !== "field") {
                    return false;
                }
                const field = this.props.list.fields[column.name];
                if (field.type !== "monetary" && column.widget !== "monetary") {
                    return false;
                }
                const currencyField = this.getCurrencyField(column);
                if (!(currencyField in this.props.list.activeFields)) {
                    return false;
                }
                return ["sum", "avg", "max", "min"].some((agg) => agg in column.attrs);
            });
            if (needsCurrencyRates) {
                this.currencyRates = await getCurrencyRates();
            }
        });
        useAutofocus({ ref: this.groupInputRef });
        let dataRowId;
        this.resequencePromise = Promise.resolve();
        this.multiDragRecordIds = null;
        // a record must leave the edition to be dragged along with the selection
        const getEditedRecordToDrag = (el) => {
            const editedRecord = this.props.list.editedRecord;
            const { id } = el.closest(".o_row_draggable").dataset;
            return getMultiDragRecordIds(this.props.list, id)?.includes(editedRecord?.id)
                ? editedRecord
                : null;
        };
        useSortable({
            enable: () => this.canResequenceRows,
            // Params
            ref: this.rootRef,
            elements: ".o_row_draggable",
            handle: ".o_handle_cell",
            cursor: "grabbing",
            placeholderClasses: ["d-table-row"],
            preventDrag: (el) => {
                // pending changes are the user's to commit, not the drag's
                const record = getEditedRecordToDrag(el);
                return Boolean(record && (record.dirty || this.lastIsDirty));
            },
            // Hooks
            onWillStartDrag: ({ element }) => {
                if (getEditedRecordToDrag(element)) {
                    this.props.list.leaveEditMode();
                }
            },
            onDragStart: (params) => {
                const { element } = params;
                dataRowId = element.dataset.id;
                // sets the width of the cells, so it must be done before hiding them
                this.sortStart(params);
                this.multiDragRecordIds = getMultiDragRecordIds(this.props.list, dataRowId);
                if (this.multiDragRecordIds) {
                    startMultiDrag(this.tableRef(), element, this.multiDragRecordIds, {
                        recordSelector: ".o_data_row",
                        placeholderTag: "td",
                        placeholderClass: "fw-bold d-flex align-items-center flex-fill text-nowrap",
                        leadingChildSelector: ".o_list_record_selector, .o_handle_cell",
                    });
                }
            },
            onDragEnd: (params) => this.sortStop(params),
            onDrop: (params) => this.sortDrop(dataRowId, params),
        });

        if (this.env.searchModel) {
            useBus(this.env.searchModel, "focus-view", () => {
                if (this.props.list.model.useSampleModel) {
                    return;
                }

                const nextTh = this.tableRef().querySelector("thead th");
                const toFocus = getElementToFocus(nextTh);
                this.focus(toFocus);
                this.tableRef().querySelector("tbody").classList.add("o_keyboard_navigation");
            });
        }

        useBus(this.props.list.model.bus, "FIELD_IS_DIRTY", (ev) => (this.lastIsDirty = ev.detail));

        useBounceButton(this.rootRef, () => this.showNoContentHelper);

        let isSmall = this.uiService.isSmall;
        useBus(this.uiService.bus, "resize", () => {
            if (isSmall !== this.uiService.isSmall) {
                isSmall = this.uiService.isSmall;
                render(this);
            }
        });

        this.columnWidths = useMagicColumnWidths(this.tableRef, this.useMagicColumnWidths, () => ({
            columns: this.columns,
            isEmpty: !this.props.list.records.length || this.props.list.model.useSampleModel,
            hasSelectors: this.hasSelectors,
            hasOpenFormViewColumn: this.hasOpenFormViewColumn,
            hasActionsColumn: this.hasActionsColumn,
        }));

        useListener(window, "keydown", (ev) => {
            this.state.altKeyMode = ev.altKey;
            this.shiftKeyMode = ev.shiftKey;
        });
        useHotkey("escape", () => {
            if (this.props.list.selection.length > 0) {
                this.props.list.unselectAll();
            }
        });
        useListener(window, "keyup", (ev) => {
            this.state.altKeyMode = ev.altKey;
            this.shiftKeyMode = ev.shiftKey;
            const hotkey = getActiveHotkey(ev);
            if (hotkey === "shift") {
                this.shiftKeyedRecord = undefined;
            }
        });
        useListener(window, "blur", (ev) => {
            this.shiftKeyMode = false;
        });
        onPatched(async () => {
            // HACK: we need to wait for the next tick to be sure that the Field components are patched.
            // OWL don't wait the patch for the children components if the children trigger a patch by himself.
            await Promise.resolve();
            if (this.scope.isDestroyed()) {
                return;
            }
            if (this.activeElement !== this.uiService.activeElement) {
                return;
            }
            if (this.editedRecord() && this.activeRowId !== this.editedRecord().id) {
                if (this.cellToFocus && this.cellToFocus.record === this.editedRecord()) {
                    const column = this.cellToFocus.column;
                    const forward = this.cellToFocus.forward;
                    this.focusCell(column, forward, this.cellToFocus.subFieldName);
                } else {
                    this.focusCell(this.lastEditedCell?.column || this.columns[0]);
                }
            }
            this.cellToFocus = null;
            this.lastEditedCell = null;
        });
        this.isRTL = localization.direction === "rtl";
        this.dialogClose = [];
        onWillDestroy(() => {
            this.dialogClose.forEach((close) => close());
        });
    }

    displaySaveNotification() {
        this.notificationService.add(_t("Please save your changes first"), {
            type: "danger",
        });
    }

    getActiveColumns() {
        return this.allColumns.filter((col) => {
            if (col.optional && !this.optionalActiveFields[col.name]) {
                return false;
            }
            if (
                col.type === "column_group" &&
                col.fields.every((f) => f.optional && !this.optionalActiveFields[f.name])
            ) {
                return false;
            }
            if (this.evalColumnInvisible(col.column_invisible)) {
                return false;
            }
            return true;
        });
    }

    get hasSelectors() {
        return this.props.allowSelectors && !this.uiService.isSmall;
    }

    get hasOpenFormViewColumn() {
        return this.props.hasOpenFormViewButton || this.debugOpenView();
    }

    get hasOptionalOpenFormViewColumn() {
        return (
            this.props.editable && this.debugMode.isActive() && !this.props.hasOpenFormViewButton
        );
    }

    get hasActionsColumn() {
        return !!(
            this.displayOptionalFields ||
            this.activeActions.onDelete ||
            this.hasOptionalOpenFormViewColumn ||
            // spare some space to display the cog icon in group headers
            this.props.list.isGrouped
        );
    }

    get hasInvalidOptionalFields() {
        if (!this.props.list.editedRecord || this.props.list.editedRecord.isValid) {
            return false;
        }
        return this.optionalFieldGroups.some((group) =>
            group.optionalFields
                .filter((field) => !this.optionalActiveFields[field.name])
                .some((field) => this.props.list.editedRecord?.isFieldInvalid(field.name))
        );
    }

    getOptionalDropdownItemClass(field) {
        return !this.optionalActiveFields[field.name] &&
            this.props.list.editedRecord?.isFieldInvalid(field.name)
            ? "o_invalid_dropdown_item"
            : "";
    }

    add(params) {
        if (this.canCreate) {
            this.props.onAdd(params);
        }
    }

    /**
     * @param {Group} group
     */
    async addInGroup(group) {
        const left = await this.props.list.leaveEditMode({ canAbandon: false });
        if (left) {
            group.addNewRecord(this.props.editable === "top");
        }
    }

    /**
     * @param {Column[]} allColumns
     * @param {DynamicList | StaticList} list
     */
    processAllColumn(allColumns, list) {
        return allColumns.flatMap((column) => {
            if (column.type === "field" && list.fields[column.name].type === "properties") {
                return this.getPropertyFieldColumns(column, list);
            } else {
                return [column];
            }
        });
    }

    /**
     * @param {Column} column
     * @param {DynamicList | StaticList} list
     */
    getPropertyFieldColumns(column, list) {
        return Object.values(list.fields)
            .filter(
                (field) =>
                    list.activeFields[field.name] &&
                    field.relatedPropertyField &&
                    field.relatedPropertyField.name === column.name &&
                    field.type !== "separator"
            )
            .map((propertyField) => {
                const activeField = list.activeFields[propertyField.name];
                return {
                    ...getPropertyFieldInfo(propertyField),
                    relatedPropertyField: activeField.relatedPropertyField,
                    id: `${column.id}_${propertyField.name}`,
                    column_invisible: combineModifiers(
                        propertyField.column_invisible,
                        column.column_invisible,
                        "OR"
                    ),
                    classNames: column.classNames,
                    optional: "hide",
                    type: "field",
                    hasLabel: true,
                    label: propertyField.string,
                    attrs: ["integer", "float"].includes(propertyField.type)
                        ? { sum: propertyField.string }
                        : {},
                };
            });
    }

    /**
     * @param {RelationalRecord} record
     * @param {Column} column
     */
    getFieldProps(record, column) {
        return {
            readonly:
                this.props.readonly ||
                this.isFieldReadonly(column, record) ||
                this.isRecordReadonly(record) ||
                (column.widget === "handle" && !this.canResequenceRows),
        };
    }

    get activeActions() {
        return this.props.activeActions || {};
    }

    get canCreateGroup() {
        const { archInfo, list, readonly } = this.props;
        const { activeActions, defaultGroupBy } = archInfo;
        return (
            !readonly &&
            activeActions.createGroup &&
            list.groupByField.type === "many2one" &&
            list.groupByField.name === defaultGroupBy?.[0]
        );
    }

    get canResequenceRows() {
        if (!this.props.list.canResequence() || this.props.readonly) {
            return false;
        }
        const { activeFields, groupBy, groupByField, handleField, orderBy } = this.props.list;
        if (["True", "1"].includes(activeFields[handleField]?.readonly)) {
            return false;
        }
        if (groupBy?.length > 1 || (groupByField && !this.isMovableField(groupByField))) {
            return false;
        }
        return !orderBy.length || (orderBy.length && orderBy[0].name === handleField);
    }

    get fields() {
        return this.props.list.fields;
    }

    get nbCols() {
        let nbCols = this.columns.length;
        if (this.hasSelectors) {
            nbCols++;
        }
        if (this.hasActionsColumn) {
            nbCols++;
        }
        if (this.hasOpenFormViewColumn) {
            nbCols++;
        }
        return nbCols;
    }

    /**
     * @param {Column} column
     * @param {RelationalRecord} record
     */
    canUseFormatter(column, record) {
        if (column.widget) {
            return false;
        }
        if (record.isInEdition && (record.model.multiEdit || this.isInlineEditable(record))) {
            // in a x2many non editable list, a record is in edition when it is opened in a dialog,
            // but in the list we want it to still be displayed in readonly.
            return false;
        }
        return true;
    }

    /**
     * @param {RelationalRecord} record
     */
    isRecordReadonly(record) {
        if (record.isNew) {
            return false;
        }
        if (this.props.activeActions?.edit === false) {
            return true;
        }
        if (record.isInEdition && !this.isInlineEditable(record) && !record.model.multiEdit) {
            // in a x2many non editable list, a record is in edition when it is opened in a dialog,
            // but in the list we want it to still be displayed in readonly.
            return true;
        }
        return false;
    }

    isMovableField(field) {
        return MOVABLE_RECORD_TYPES.includes(field.type);
    }

    focusCell(column, forward = true, targetFieldName = null) {
        const index = column
            ? this.columns.findIndex((col) => col.id === column.id && col.name === column.name)
            : -1;
        let columns;
        if (index === -1 && !forward) {
            columns = this.columns.slice(0).reverse();
        } else {
            columns = [
                ...this.columns.slice(index, this.columns.length),
                ...this.columns.slice(0, index),
            ];
        }
        for (const column of columns) {
            if (column.type === "column_group") {
                const hasEditable = column.fields.some(
                    (f) =>
                        !this.isFieldReadonly(f, this.editedRecord()) &&
                        !this.evalInvisible(f.invisible, this.editedRecord()) &&
                        (!f.optional || this.optionalActiveFields[f.name])
                );
                if (hasEditable) {
                    const cell = this.tableRef().querySelector(
                        `.o_selected_row td[data-column-id='${column.id}']`
                    );
                    let toFocus;
                    if (targetFieldName && cell) {
                        const subFieldEl = cell.querySelector(
                            `[data-field-name='${targetFieldName}']`
                        );
                        toFocus = subFieldEl && getEditableTabableElements(subFieldEl).at(0);
                    }
                    toFocus = toFocus || (cell && getElementToFocus(cell, forward ? 0 : -1));
                    if (toFocus && cell !== toFocus) {
                        this.focus(toFocus);
                        this.lastEditedCell = { column, record: this.editedRecord() };
                        break;
                    }
                }
                continue;
            }
            if (column.type !== "field") {
                continue;
            }
            // in findNextFocusableOnRow test is done by using classList
            // refactor
            if (!this.isFieldReadonly(column, this.editedRecord())) {
                const cell = this.tableRef().querySelector(
                    `.o_selected_row td[data-column-id='${column.id}']`
                );
                if (cell) {
                    const toFocus = getElementToFocus(cell);
                    if (cell !== toFocus) {
                        this.focus(toFocus);
                        this.lastEditedCell = { column, record: this.editedRecord() };
                        break;
                    }
                }
            }
        }
    }

    /**
     * @param {HTMLOrSVGElement} el
     */
    focus(el) {
        if (!el) {
            return;
        }
        el.focus();
        if (["number"].includes(el.type) && el.selectionStart === el.selectionEnd) {
            el.selectionStart = 0;
            el.selectionEnd = el.value.length;
        }
    }

    editGroupRecord(group) {
        const { resId, resModel } = group.record;
        this.env.services.action.doAction({
            context: {
                create: false,
            },
            res_model: resModel,
            res_id: resId,
            type: "ir.actions.act_window",
            views: [[false, "form"]],
        });
    }

    createViewKey() {
        let keyParts = {
            fields: this.props.list.fieldNames, // FIXME: use something else?
            model: this.props.list.resModel,
            viewMode: "list",
            viewId: this.env.config.viewId,
        };

        if (this.props.nestedKeyOptionalFieldsData) {
            keyParts = Object.assign(keyParts, {
                model: this.props.nestedKeyOptionalFieldsData.model,
                viewMode: this.props.nestedKeyOptionalFieldsData.viewMode,
                relationalField: this.props.nestedKeyOptionalFieldsData.field,
                subViewType: "list",
            });
        }

        const parts = ["model", "viewMode", "viewId", "relationalField", "subViewType"];
        const viewIdentifier = [];
        parts.forEach((partName) => {
            if (partName in keyParts) {
                viewIdentifier.push(keyParts[partName]);
            }
        });
        keyParts.fields
            .sort((left, right) => (left < right ? -1 : 1))
            .forEach((fieldName) => viewIdentifier.push(fieldName));
        return viewIdentifier.join(",");
    }

    get optionalFieldGroups() {
        const propertyGroups = {};
        const optionalFields = [];
        for (const col of this.allColumns) {
            if (this.evalColumnInvisible(col.column_invisible)) {
                continue;
            }
            if (col.type === "column_group") {
                for (const subField of col.fields) {
                    if (subField.optional) {
                        optionalFields.push({
                            label: subField.label,
                            name: subField.name,
                            value: this.optionalActiveFields[subField.name],
                        });
                    }
                }
            } else if (col.optional) {
                const optionalField = {
                    label: col.label,
                    name: col.name,
                    value: this.optionalActiveFields[col.name],
                };
                if (!col.relatedPropertyField) {
                    optionalFields.push(optionalField);
                } else {
                    const { displayName, id } = col.relatedPropertyField;
                    if (propertyGroups[id]) {
                        propertyGroups[id].optionalFields.push(optionalField);
                    } else {
                        propertyGroups[id] = { id, displayName, optionalFields: [optionalField] };
                    }
                }
            }
        }
        if (optionalFields.length) {
            return [{ optionalFields }, ...Object.values(propertyGroups)];
        }
        return Object.values(propertyGroups);
    }

    get hasOptionalFields() {
        return (
            this.allColumns.some(
                (col) => col.optional && !this.evalColumnInvisible(col.column_invisible)
            ) ||
            this.allColumns.some(
                (col) =>
                    col.type === "column_group" &&
                    !this.evalColumnInvisible(col.column_invisible) &&
                    col.fields.some((f) => f.optional)
            )
        );
    }

    get displayOptionalFields() {
        return this.hasOptionalFields;
    }

    nbRecordsInGroup(group) {
        if (group.isFolded) {
            return 0;
        } else if (group.list.isGrouped) {
            let count = 0;
            for (const gr of group.list.groups) {
                count += this.nbRecordsInGroup(gr);
            }
            return count;
        } else {
            return group.list.records.length;
        }
    }
    get selectAll() {
        const list = this.props.list;
        const nbDisplayedRecords = list.records.length;
        if (list.isDomainSelected) {
            return true;
        } else {
            return nbDisplayedRecords > 0 && list.selection.length === nbDisplayedRecords;
        }
    }

    get someSelected() {
        const list = this.props.list;
        return list.selection.length > 0 && list.selection.length < list.records.length;
    }

    computeAggregates() {
        let values;
        if (this.props.list.selection.length) {
            values = this.props.list.selection.map((r) => r.data);
        } else if (this.props.list.isGrouped) {
            values = this.props.list.groups.map((g) => g.aggregates);
        } else {
            values = this.props.list.records.map((r) => r.data);
        }
        const aggregates = {};
        for (const column of this.columns) {
            let aggColumn = column;
            if (column.type === "column_group") {
                aggColumn = column.fields.find((f) => {
                    if (!AGGREGATABLE_FIELD_TYPES.includes(this.fields[f.name].type)) {
                        return false;
                    }
                    return f.attrs.sum || f.attrs.avg || f.attrs.max || f.attrs.min;
                });
                if (!aggColumn) {
                    continue;
                }
            } else if (column.type !== "field") {
                continue;
            }
            const fieldName = aggColumn.name;
            if (fieldName in this.optionalActiveFields && !this.optionalActiveFields[fieldName]) {
                continue;
            }
            const field = this.fields[fieldName];
            const fieldValues = values.map((v) => v[fieldName]).filter((v) => v || v === 0);
            if (!fieldValues.length) {
                continue;
            }
            const type = field.type;
            if (!AGGREGATABLE_FIELD_TYPES.includes(type)) {
                continue;
            }
            const { attrs, widget } = aggColumn;
            const func =
                (attrs.sum && "sum") ||
                (attrs.avg && "avg") ||
                (attrs.max && "max") ||
                (attrs.min && "min");
            let currencyId;
            let multiCurrency = false;
            if (type === "monetary" || widget === "monetary") {
                const currencyField = this.getCurrencyField(aggColumn);
                if (currencyField in this.props.list.activeFields) {
                    const isGroupAggregate =
                        this.props.list.isGrouped && !this.props.list.selection.length;
                    if (isGroupAggregate) {
                        const group = values.find((v) => v[currencyField]?.length);
                        currencyId = group && getAggregateCurrencyId(field, group[currencyField]);
                    } else {
                        currencyId = values[0][currencyField] && values[0][currencyField].id;
                    }
                    if (func && type === "monetary") {
                        const currencies = this.getFieldCurrencies(aggColumn);
                        if (
                            isGroupAggregate &&
                            values.some(
                                (v) =>
                                    v[currencyField]?.length &&
                                    !getAggregateCurrencyId(field, v[currencyField])
                            )
                        ) {
                            // a group mixing currencies has an aggregate that can't be converted
                            currencyId = undefined;
                        } else if (currencies.size > 1) {
                            // in case of multiple currencies, convert values into default currency using conversion rates
                            multiCurrency = true;
                            currencyId = user.activeCompany.currency_id;
                            for (const i in values) {
                                const currencyValue = values[i][currencyField];
                                if (!currencyValue) {
                                    continue;
                                }
                                let currency = currencyValue.id;
                                if (isGroupAggregate) {
                                    // a group aggregate may already be converted
                                    currency = getAggregateCurrencyId(field, currencyValue);
                                }
                                if (currency !== currencyId) {
                                    fieldValues[i] *= currency
                                        ? this.currencyRates[currency]?.rate
                                        : 1;
                                }
                            }
                        }
                    }
                }
            }
            if (func) {
                const aggregatedValue = computeAggregatedValue(fieldValues, func);
                const formatter = formatters.get(widget, false) || formatters.get(type, false);
                const options = formatter.extractOptions && formatter.extractOptions(aggColumn);
                const formatOptions = {
                    ...options,
                    digits: attrs.digits ? JSON.parse(attrs.digits) : undefined,
                    escape: true,
                };
                if (currencyId) {
                    formatOptions.currencyId = currencyId;
                }
                aggregates[fieldName] = {
                    help: multiCurrency ? "" : attrs[func],
                    value: formatter ? formatter(aggregatedValue, formatOptions) : aggregatedValue,
                    multiCurrency,
                    rawValue: aggregatedValue,
                };
            }
        }
        return aggregates;
    }

    getFieldCurrencies(column) {
        const currencyField = this.getCurrencyField(column);
        let values;
        if (this.props.list.selection.length) {
            values = this.props.list.selection.map((r) => r.data);
        } else if (this.props.list.isGrouped) {
            values = this.props.list.groups.map((g) => g.aggregates);
        } else {
            values = this.props.list.records.map((r) => r.data);
        }
        if (this.props.list.isGrouped && !this.props.list.selection.length) {
            return values.reduce((set, value) => {
                value[currencyField]?.forEach((c) => {
                    set.add(c);
                });
                return set;
            }, new Set());
        }
        return values.reduce((set, value) => set.add(value[currencyField]?.id || false), new Set());
    }

    getCurrencyField(column) {
        return (
            column.options.currency_field ||
            this.fields[column.name].currency_field ||
            "currency_id"
        );
    }

    getGroupConfigMenuProps(group) {
        return {
            activeActions: this.props.activeActions,
            configItems: registry.category("group_config_items").getEntries(),
            deleteGroup: async () => await this.props.list.deleteGroups([group]),
            dialogClose: this.dialogClose,
            group,
            list: this.props.list,
        };
    }

    formatGroupAggregate(group, column) {
        let aggColumn = column;
        if (column.type === "column_group") {
            aggColumn = column.fields.find((f) => {
                if (!AGGREGATABLE_FIELD_TYPES.includes(this.fields[f.name].type)) {
                    return false;
                }
                return f.name in group.aggregates;
            });
            if (!aggColumn) {
                return { value: "" };
            }
        }
        const { widget, attrs } = aggColumn;
        const field = this.props.list.fields[aggColumn.name];
        const aggregateValue = group.aggregates[aggColumn.name];
        if (
            !(aggColumn.name in group.aggregates) ||
            widget === "handle" ||
            !AGGREGATABLE_FIELD_TYPES.includes(field.type)
        ) {
            return {
                value: "",
            };
        }
        const formatter = formatters.get(widget, false) || formatters.get(field.type, false);
        const options = formatter.extractOptions && formatter.extractOptions(aggColumn);
        const formatOptions = {
            ...options,
            digits: attrs.digits ? JSON.parse(attrs.digits) : field.digits,
            escape: true,
        };
        if (field.type === "monetary") {
            const currencies = group.aggregates[field.currency_field];
            formatOptions.currencyId = getAggregateCurrencyId(field, currencies);
            if (formatOptions.currencyId && currencies.length > 1 && aggregateValue !== false) {
                return {
                    value: formatter ? formatter(aggregateValue, formatOptions) : aggregateValue,
                    multiCurrency: true,
                    rawValue: aggregateValue,
                };
            }
        }
        return {
            value: formatter ? formatter(aggregateValue, formatOptions) : aggregateValue,
        };
    }

    getGroupLevel(group) {
        return this.props.list.groupBy.length - group.list.groupBy.length - 1;
    }

    getColumnClass(column) {
        const classNames = ["align-middle"];
        if (this.isSortable(column)) {
            classNames.push("o_column_sortable", "position-relative", "cursor-pointer");
        } else {
            classNames.push("cursor-default");
        }
        const orderBy = this.props.list.orderBy;
        if (
            orderBy.length &&
            column.widget !== "handle" &&
            orderBy[0].name === column.name &&
            column.hasLabel
        ) {
            classNames.push("table-active");
        }
        if (this.isNumericColumn(column)) {
            classNames.push("o_list_number_th");
        }
        if (column.type === "button_group") {
            classNames.push("o_list_button");
        }
        if (column.widget) {
            classNames.push(`o_${column.widget}_cell`);
        }

        return classNames.join(" ");
    }

    /**
     *
     * @param {RelationalRecord} _record
     */
    getColumns(_record) {
        return this.columns;
    }

    // a stacked column takes the alignment of its first sub-field
    isNumericColumn(column) {
        if (column.type === "column_group") {
            return this.isNumericColumn(column.fields[0]);
        }
        return (
            column.type === "field" &&
            ["float", "integer", "monetary"].includes(this.fields[column.name].type)
        );
    }

    isRecordAvailable(record) {
        return (
            !this.offlinePlugin.isOffline() ||
            this.offlinePlugin.isAvailableOffline(this.env.config.actionId, "form", record.resId) ||
            this.isInlineEditable(record)
        );
    }

    isSortable(column) {
        const { hasLabel, name, options } = column;
        const { sortable } = this.fields[name];
        return (sortable || options.allow_order) && hasLabel;
    }

    getSortableIcon(column) {
        const { orderBy } = this.props.list;
        if (orderBy.length && orderBy[0].name === column.name) {
            return orderBy[0].asc ? "arrow_upward" : "arrow_downward";
        } else {
            return "swap_vert";
        }
    }

    getSortableIconClass(column) {
        const { orderBy } = this.props.list;
        const classNames = this.isSortable(column) ? ["oi"] : ["d-none"];
        if (!(orderBy.length && orderBy[0].name === column.name)) {
            classNames.push("opacity-0", "opacity-100-hover");
        }

        return classNames.join(" ");
    }

    /**
     * Returns the classnames to apply to the row representing the given record.
     * @param {RelationalRecord} record
     */
    getRowClass(record) {
        /**
         * Classnames coming from decorations
         * @type {string[]}
         */
        const classNames = this.props.archInfo.decorations
            .filter((decoration) =>
                evaluateBooleanExpr(decoration.condition, record.evalContextWithVirtualIds)
            )
            .map((decoration) => decoration.class);
        if (record.selected) {
            classNames.push("table-info");
        }
        // "o_selected_row" classname for the potential row in edition
        if (record.isInEdition) {
            classNames.push("o_selected_row");
        }
        if (record.selected) {
            classNames.push("o_data_row_selected");
        }
        if (this.canResequenceRows) {
            classNames.push("o_row_draggable");
        }
        if (!this.isRecordAvailable(record) && !this.props.list.model.useSampleModel) {
            classNames.push("o_disabled_offline");
        }
        return classNames.join(" ");
    }

    // -------------------------------------------------------------------------
    // Hierarchy
    // -------------------------------------------------------------------------

    isHierarchyIndentationEnabled() {
        const { archInfo, list } = this.props;
        return Boolean(
            archInfo.hierarchy &&
                !list.orderBy?.length && // avoid indentation in case of ordering
                this.isGroupByIndentationCompatible(list.groupBy || []) &&
                this.isDomainIndentationCompatible(list.domain || [])
        );
    }

    /**
     * @param {Array} domain
     * @returns {boolean}
     */
    isDomainIndentationCompatible(domain) {
        return domain.length === 0; // avoid indentation in case of filtering
    }

    /**
     * @param {string[]} groupBy
     * @returns {boolean}
     */
    isGroupByIndentationCompatible(groupBy) {
        return groupBy.length === 0; // avoid indentation in case of grouping
    }

    /**
     * @returns {Map<string, number>} depth by record id
     */
    computeHierarchyDepths() {
        const depths = new Map();
        for (const record of this.props.list.records) {
            if (record.data[this.props.archInfo.parentPath]) {
                depths.set(record.id, this.computeHierarchyDepth(record));
            }
        }
        return depths;
    }

    /**
     * @param {RelationalRecord} record
     * @returns {number}
     */
    computeHierarchyDepth(record) {
        return this.getHierarchyAncestorIds(record).length;
    }

    /**
     * @param {RelationalRecord} record
     * @returns {number[]}
     */
    getHierarchyAncestorIds(record) {
        const path = record.data[this.props.archInfo.parentPath];
        // Parent path looks like "1/4/12/": the ancestor ids then the record id.
        return path.split("/").slice(0, -2).map(Number);
    }

    /**
     * @param {RelationalRecord} record
     * @returns {number}
     */
    getHierarchyDepth(record) {
        return this.hierarchyDepths?.get(record.id) || 0;
    }

    /**
     * @param {Column} column
     * @param {RelationalRecord} record
     * @returns {boolean}
     */
    mustBeIndented(column, record) {
        return (
            column.name === this.props.archInfo.fieldToIndent && this.getHierarchyDepth(record) > 0
        );
    }

    /**
     * @param {Column} column
     * @param {RelationalRecord} record
     * @returns {string | undefined}
     */
    getCellStyle(column, record) {
        if (this.mustBeIndented(column, record)) {
            return `padding-inline-start: ${this.getHierarchyDepth(record) * 1.5}%;`;
        }
    }

    /**
     * @param {Column} column
     * @param {RelationalRecord} record
     */
    getCellClass(column, record) {
        if (column.relatedPropertyField && !(column.name in record.data)) {
            return "cursor-pointer";
        }

        if (!this.cellClassByColumn[column.id]) {
            const classNames = ["o_data_cell"];
            if (column.type === "button_group") {
                classNames.push("o_list_button");
            } else if (column.type === "column_group" || column.type === "field") {
                classNames.push("o_field_cell");
            }
            if (column.type === "column_group" && this.isNumericColumn(column)) {
                classNames.push("o_list_number");
            }
            if (column.type === "field") {
                if (column.attrs && column.attrs.class && this.canUseFormatter(column, record)) {
                    classNames.push(column.attrs.class);
                }
                const typeClass = FIELD_CLASSES[this.fields[column.name].type];
                if (typeClass) {
                    classNames.push(typeClass);
                }
                if (column.widget) {
                    classNames.push(`o_${column.widget}_cell`);
                }
            }
            this.cellClassByColumn[column.id] = classNames;
        }
        const classNames = [...this.cellClassByColumn[column.id]];
        // The cell takes the modifiers of the field it displays, a column group
        // displaying a lone field included. When it stacks several of them, the cell
        // takes none and each field styles itself (see getColumnGroupFieldClasses).
        let cellField = null;
        if (column.type === "field") {
            cellField = column;
        } else if (column.type === "column_group") {
            const visibleFields = this.getVisibleColumnGroupFields(column, record);
            if (visibleFields.length > 1) {
                classNames.push("o_stacked_fields");
            } else {
                cellField = visibleFields[0] || null;
            }
        }
        if (cellField) {
            if (evaluateBooleanExpr(cellField.required, record.evalContextWithVirtualIds)) {
                classNames.push("o_required_modifier");
            }
            if (record.isFieldInvalid(cellField.name)) {
                classNames.push("o_invalid_cell");
            }
            if (this.isFieldReadonly(cellField, record)) {
                classNames.push("o_readonly_modifier");
            }
            if (this.canUseFormatter(cellField, record)) {
                classNames.push(...this.getDecorationClassNames(cellField, record));
            }
            if (
                record.isInEdition &&
                this.editedRecord() &&
                this.isFieldReadonly(cellField, this.editedRecord())
            ) {
                classNames.push("text-muted");
            }
        }
        if (column.type === "field" || column.type === "column_group") {
            classNames.push(this.getCellCursorClass(column, record));
        }

        return classNames.join(" ");
    }

    /**
     * Where a click edits the cell, the cursor tells whether it can be edited,
     * as clicking a readonly cell does nothing (see onCellClicked). Elsewhere,
     * a click opens the record.
     *
     * @param {Column} column
     * @param {RelationalRecord} record
     */
    getCellCursorClass(column, record) {
        const clickEdits =
            this.isRecordAvailable(record) && (record.selected || this.isInlineEditable(record));
        if (!clickEdits) {
            return "cursor-pointer";
        }
        return this.isCellReadonly(column, record) ? "cursor-default" : "o_cursor_text";
    }

    /**
     * @param {Column} column
     * @param {RelationalRecord} record
     */
    isFieldReadonly(column, record) {
        return !!(
            this.isRecordReadonly(record) ||
            (column.relatedPropertyField && record.selected && record.model.multiEdit) ||
            evaluateBooleanExpr(column.readonly, record.evalContextWithVirtualIds)
        );
    }

    /**
     * A column group cell is readonly when all its visible fields are: clicking
     * one of its readonly fields focuses its first editable one instead.
     *
     * @param {Column} column
     * @param {RelationalRecord} record
     */
    isCellReadonly(column, record) {
        if (column.type !== "column_group") {
            return this.isFieldReadonly(column, record);
        }
        const visibleFields = this.getVisibleColumnGroupFields(column, record);
        return (
            visibleFields.length > 0 && visibleFields.every((f) => this.isFieldReadonly(f, record))
        );
    }

    getFieldClass(column) {
        return column.attrs && column.attrs.class;
    }

    /**
     * Generate field decorations classNames (only if field-specific decorations
     * have been defined in an attribute, e.g. decoration-danger="other_field = 5").
     * Only handle the text-decoration.
     *
     * @param {Column} column
     * @param {RelationalRecord} record
     */
    getDecorationClassNames(column, record) {
        const classNames = [];
        const { decorations } = column;
        for (const decoName in decorations) {
            if (evaluateBooleanExpr(decorations[decoName], record.evalContextWithVirtualIds)) {
                classNames.push(getClassNameFromDecoration(decoName));
            }
        }
        return classNames;
    }

    /**
     * Only use a tooltip template if we're in debug mode (advanced tooltip) or
     * if the field has an help message. If not, the tooltip will only display
     * the field's label. By not defining a template, we allow the tooltip
     * service to decide not to display the tooltip if its content is the same as
     * the column header.
     *
     * @param {Column} column
     * @returns {string | undefined }
     */
    getColumnTooltipTemplate(column) {
        if (this.debugMode.isActive()) {
            return "web.FieldTooltip";
        }
        // the help can be defined in the arch, or on the field itself (same
        // resolution as in getTooltipInfo)
        if (column.help ?? this.fields[column.name].help) {
            return "web.ListHeaderHelpTooltip";
        }
    }

    /**
     * Classes to apply on the element displaying a given field of a column group.
     * The modifiers and decorations only go there when several fields are stacked,
     * a lone field has them on its cell (see getCellClass). When the field is
     * displayed by the Field component, that component already applies the arch
     * class and the decorations itself.
     *
     * @param {Column} fieldInfo
     * @param {RelationalRecord} record
     * @param {boolean} isStacked
     */
    getColumnGroupFieldClasses(fieldInfo, record, isStacked) {
        const classNames = [];
        const canUseFormatter = this.canUseFormatter(fieldInfo, record);
        if (isStacked) {
            if (evaluateBooleanExpr(fieldInfo.required, record.evalContextWithVirtualIds)) {
                classNames.push("o_required_modifier");
            }
            if (record.isFieldInvalid(fieldInfo.name)) {
                classNames.push("o_invalid_cell");
            }
            if (this.isFieldReadonly(fieldInfo, record)) {
                classNames.push("o_readonly_modifier");
                if (record.isInEdition) {
                    classNames.push("text-muted");
                }
            }
            if (canUseFormatter) {
                classNames.push(...this.getDecorationClassNames(fieldInfo, record));
            }
        }
        if (canUseFormatter && this.getFieldClass(fieldInfo)) {
            classNames.push(this.getFieldClass(fieldInfo));
        }
        return classNames.join(" ");
    }

    /**
     * @param {Column} column
     * @param {RelationalRecord} record
     */
    getVisibleColumnGroupFields(column, record) {
        return column.fields.filter((fieldInfo) =>
            this.isColumnGroupFieldVisible(column, fieldInfo, record)
        );
    }

    isColumnGroupFieldVisible(column, fieldInfo, record) {
        return (
            !this.evalInvisible(fieldInfo.invisible, record) &&
            fieldInfo.name in record.data &&
            !(fieldInfo.optional && !this.optionalActiveFields[fieldInfo.name])
        );
    }

    /**
     * @param {Column} column
     * @param {RelationalRecord} record
     */
    getFormattedValue(column, record) {
        const fieldName = column.name;
        if (column.options.enable_formatting === false) {
            const value = record.data[fieldName];
            return value === false ? "" : value;
        }
        return getFormattedValue(record, fieldName, column);
    }

    /**
     * @param {string} invisible
     * @param {RelationalRecord} record
     */
    evalInvisible(invisible, record) {
        return evaluateBooleanExpr(invisible, record.evalContextWithVirtualIds);
    }

    evalColumnInvisible(columnInvisible) {
        return evaluateBooleanExpr(columnInvisible, this.props.list.evalContext);
    }

    get canCreate() {
        return "link" in this.activeActions ? this.activeActions.link : this.activeActions.create;
    }

    get isX2Many() {
        return this.activeActions.type !== "view";
    }

    get getEmptyRowIds() {
        let nbEmptyRow = Math.max(0, 4 - this.props.list.records.length);
        if (nbEmptyRow > 0 && this.displayRowCreates) {
            nbEmptyRow -= 1;
        }
        return Array.from(Array(nbEmptyRow).keys());
    }

    get displayRowCreates() {
        return this.isX2Many && this.canCreate;
    }

    /**
     * @param {Group} group
     */
    displayGroupCreateRow(group) {
        return !group.list.isGrouped && this.props.editable && this.canCreate;
    }

    /**
     * @param {RelationalRecord} record
     */
    displayDeleteIcon(record) {
        return !evaluateBooleanExpr(this.deleteControl.invisible, record.evalContext);
    }

    // Group headers logic:
    // if there are aggregates, the first th spans until the first
    // aggregate column then all cells between aggregates are rendered
    // a single cell is rendered after the last aggregated column to render the
    // pager (with adequate colspan)
    // ex:
    // TH TH TH TH TH AGG AGG TH AGG AGG TH TH TH
    // 0  1  2  3  4   5   6   7  8   9  10 11 12
    // [    TH 5    ][TH][TH][TH][TH][TH][ TH 3 ]
    // [ group name ][ aggregate cells  ][ pager]
    // TODO: move this somewhere, compute this only once (same result for each groups actually) ?
    getAggregateFieldName(column, aggregates) {
        if (column.type === "column_group") {
            const aggField = column.fields.find((f) => f.name in aggregates);
            return aggField ? aggField.name : null;
        }
        return column.type === "field" && column.name in aggregates ? column.name : null;
    }
    getFirstAggregateIndex(group) {
        const aggregates = group ? group.aggregates : this.aggregates;
        return this.columns.findIndex((col) => {
            const fieldName = this.getAggregateFieldName(col, aggregates);
            if (!fieldName) {
                return false;
            }
            if (col.widget === "handle") {
                return false;
            }
            const field = this.fields[fieldName];
            return AGGREGATABLE_FIELD_TYPES.includes(field.type);
        });
    }
    getLastAggregateIndex(group) {
        const aggregates = group ? group.aggregates : this.aggregates;
        const reversedColumns = [...this.columns].reverse(); // reverse is destructive
        const index = reversedColumns.findIndex((col) => {
            const fieldName = this.getAggregateFieldName(col, aggregates);
            if (!fieldName) {
                return false;
            }
            if (col.widget === "handle") {
                return false;
            }
            const field = this.fields[fieldName];
            return AGGREGATABLE_FIELD_TYPES.includes(field.type);
        });
        return index > -1 ? this.columns.length - index - 1 : -1;
    }
    getAggregateColumns(group) {
        const firstIndex = this.getFirstAggregateIndex(group);
        const lastIndex = this.getLastAggregateIndex(group);
        return this.columns.slice(firstIndex, lastIndex + 1);
    }
    getGroupNameCellColSpan(group) {
        // if there are aggregates, the first th spans until the first
        // aggregate column then all cells between aggregates are rendered
        const firstAggregateIndex = this.getFirstAggregateIndex(group);
        let colspan = firstAggregateIndex > -1 ? firstAggregateIndex : this.columns.length;
        if (this.hasSelectors) {
            colspan++;
        }
        return colspan;
    }

    // TODO: rename in master
    getGroupPagerCellColspan(group) {
        // this colspan is the number of columns after the last column with aggregates
        const lastIndex = this.getLastAggregateIndex(group);
        return lastIndex > -1 ? this.columns.length - lastIndex - 1 : 0;
    }

    getGroupPagerProps(group) {
        const list = group.list;
        // For a single leveled group with a countLimit, we already have the full count.
        const total = list.isGrouped ? list.count : group.count;
        return {
            offset: list.offset,
            limit: list.limit,
            total,
            onUpdate: async ({ offset, limit }) => {
                await list.load({ limit, offset });
                render(this, true);
            },
            withAccessKey: false,
        };
    }

    getGroupText(group) {
        if (group.count <= 1) {
            return `${group.count} record`;
        } else {
            return `${group.count} records`;
        }
    }

    computeOptionalActiveFields() {
        const optionalActiveFields = {};
        const localStorageValue = browser.localStorage.getItem(this.keyOptionalFields);

        const optionalColumn = [
            ...this.allColumns.filter((col) => col.optional),
            ...this.allColumns
                .filter((col) => col.type === "column_group")
                .flatMap((col) => col.fields.filter((f) => f.optional)),
        ];

        if (localStorageValue !== null) {
            const stored = localStorageValue.split(",");
            for (const col of optionalColumn) {
                optionalActiveFields[col.name] = stored.includes(col.name);
            }
        } else {
            for (const col of optionalColumn) {
                optionalActiveFields[col.name] = col.optional === "show";
            }
        }

        const optionalShow = this.props.list.context.list_optional_show;

        // if we remove a filter we have to set unset lastOptionalShow so the next time
        // we apply a filter the optional fields will be enabled
        if (!optionalShow) {
            this.lastOptionalShow = undefined;
            return optionalActiveFields;
        }

        const optionalShowChanged = JSON.stringify(optionalShow) !== this.lastOptionalShow;

        // only apply list_optional_show once when filter changes to keep it possible
        // to untoggle optional fields even if they occur in list_optional_show
        if (optionalShowChanged) {
            Object.assign(optionalActiveFields, this.optionalActiveFields);
            this.lastOptionalShow = JSON.stringify(optionalShow);
            if (optionalShow) {
                for (const fieldName of optionalShow) {
                    optionalActiveFields[fieldName] = true;
                }
                browser.localStorage.setItem(
                    this.keyOptionalFields,
                    Object.keys(optionalActiveFields)
                        .filter((fieldName) => optionalActiveFields[fieldName])
                        .join(",")
                );
            }
        }

        return optionalActiveFields;
    }

    onClickSortColumn(column) {
        if (this.preventReorder) {
            this.preventReorder = false;
            return;
        }
        if (this.editedRecord() || this.props.list.model.useSampleModel) {
            return;
        }
        const fieldName = column.name;
        const list = this.props.list;
        if (this.isSortable(column)) {
            list.sortBy(fieldName);
        }
    }

    /**
     * @param {RelationalRecord} record
     * @param {Column} column
     * @param {PointerEvent} ev
     */
    onButtonCellClicked(record, column, ev) {
        if (!ev.target.closest("button")) {
            this.onCellClicked(record, column, ev);
        }
    }

    /**
     * @param {RelationalRecord} record
     * @param {Column} column
     * @param {PointerEvent} ev
     * @param {Boolean} newWindow
     * @param {Boolean} allowEditOnReadOnlyCells
     */
    async onCellClicked(record, column, ev, newWindow, allowEditOnReadOnlyCells) {
        if (ev.target.special_click) {
            return;
        }

        const multiEdit = this.props.list.model.multiEdit;
        const hasSelection = !!this.props.list.selection.length;
        const clickedSubFieldName = ev.target.closest("[data-field-name]")?.dataset.fieldName;
        const isCurrentCellReadonly = column && this.isCellReadonly(column, record);
        if (hasSelection && this.canSelectRecord && (!multiEdit || !record.selected)) {
            this.toggleRecordSelection(record);
        } else if (
            (multiEdit && record.selected) ||
            (this.isInlineEditable(record) && !hasSelection)
        ) {
            if (record.isInEdition && this.editedRecord() === record) {
                const cell = this.tableRef().querySelector(
                    `.o_selected_row td[name='${column.name}']`
                );
                const focusTarget = clickedSubFieldName
                    ? cell?.querySelector(`[data-field-name='${clickedSubFieldName}']`)
                    : cell;
                if (focusTarget && containsActiveElement(focusTarget)) {
                    this.lastEditedCell = { column, record };
                    return;
                }
                if (isCurrentCellReadonly && !allowEditOnReadOnlyCells) {
                    document.activeElement?.blur();
                } else {
                    this.focusCell(column, true, clickedSubFieldName);
                }
                this.cellToFocus = null;
            } else {
                const recordIndex = this.props.list.records.indexOf(record);
                await this.resequencePromise;
                // row might have changed record after resequence
                record = this.props.list.records[recordIndex] || record;
                if (isCurrentCellReadonly && !allowEditOnReadOnlyCells) {
                    return;
                }
                await this.props.list.enterEditMode(record);
                this.cellToFocus = { column, record, subFieldName: clickedSubFieldName };
                if (
                    column.type === "field" &&
                    record.fields[column.name].type === "boolean" &&
                    (!column.widget || column.widget === "boolean")
                ) {
                    if (!isCurrentCellReadonly && !this.evalInvisible(column.invisible, record)) {
                        await record.update({ [column.name]: !record.data[column.name] });
                    }
                }
            }
        } else if (this.editedRecord() && this.editedRecord() !== record) {
            this.props.list.leaveEditMode();
        } else if (!this.props.archInfo.noOpen) {
            this.props.openRecord(record, { newWindow });
        }
    }

    /**
     * @param {RelationalRecord} record
     * @param {PointerEvent} ev
     */
    async onRemoveCellClicked(record, ev) {
        const element = ev.target.closest(".o_list_record_remove");
        if (element.dataset.clicked) {
            return;
        }
        element.dataset.clicked = true;
        try {
            await this.onDeleteRecord(record, ev);
        } finally {
            delete element.dataset.clicked;
        }
    }

    openMultiCurrencyPopover(ev, value, column) {
        if (!this.multiCurrencyPopover.isOpen) {
            this.multiCurrencyPopover.open(ev.target, {
                currencyIds: Array.from(this.getFieldCurrencies(column)),
                target: ev.target,
                value,
            });
        }
    }

    /**
     * @param {RelationalRecord} record
     */
    async onDeleteRecord(record) {
        if (this.editedRecord() && this.editedRecord() !== record) {
            const left = await this.props.list.leaveEditMode();
            if (!left) {
                return;
            }
        }
        if (this.activeActions.onDelete) {
            return this.activeActions.onDelete(record);
        }
    }

    /**
     * @param {HTMLTableCellElement} cell
     * @param {boolean} cellIsInGroupRow
     * @param {Direction} direction
     */
    findFocusFutureCell(cell, cellIsInGroupRow, direction) {
        const row = cell.parentElement;
        const children = [...row.children];
        const index = children.indexOf(cell);
        let futureCell;
        let targetIndex;
        switch (direction) {
            case "up": {
                let futureRow = row.previousElementSibling;
                futureRow = futureRow || row.parentElement.previousElementSibling?.lastElementChild;

                if (futureRow) {
                    const addCell = [...futureRow.children].find((c) =>
                        c.classList.contains("o_group_field_row_add")
                    );
                    const nextIsGroup = futureRow.classList.contains("o_group_header");
                    const rowTypeSwitched = cellIsInGroupRow !== nextIsGroup;
                    const isGroupToGroup = cellIsInGroupRow && nextIsGroup;
                    if (rowTypeSwitched || isGroupToGroup) {
                        targetIndex = this.lastKnownIndex || 0;
                    } else {
                        this.lastKnownIndex = index;
                    }

                    const defaultIndex = cellIsInGroupRow ? targetIndex : 0;

                    futureCell =
                        addCell ||
                        (futureRow && futureRow.children[rowTypeSwitched ? defaultIndex : index]);
                }
                break;
            }
            case "down": {
                let futureRow = row.nextElementSibling;
                futureRow = futureRow || row.parentElement.nextElementSibling?.firstElementChild;
                if (futureRow) {
                    const addCell = [...futureRow.children].find((c) =>
                        c.classList.contains("o_group_field_row_add")
                    );
                    const nextIsGroup = futureRow.classList.contains("o_group_header");
                    const rowTypeSwitched = cellIsInGroupRow !== nextIsGroup;
                    const isGroupToGroup = cellIsInGroupRow && nextIsGroup;
                    const headerRow = this.tableRef().querySelector("thead tr");
                    if (rowTypeSwitched || isGroupToGroup) {
                        targetIndex = this.lastKnownIndex || 0;
                    } else {
                        this.lastKnownIndex = index;
                    }

                    const defaultIndex = cellIsInGroupRow ? targetIndex : 0;
                    if (headerRow == row) {
                        this.lastKnownIndex = index;
                    }

                    futureCell =
                        addCell ||
                        (futureRow && futureRow.children[rowTypeSwitched ? defaultIndex : index]);
                }
                break;
            }
            case "left": {
                futureCell = children[index - 1];
                if (futureCell) {
                    this.lastKnownIndex = index - 1;
                }
                break;
            }
            case "right": {
                futureCell = children[index + 1];
                if (futureCell) {
                    this.lastKnownIndex = index + 1;
                }
                break;
            }
        }
        return futureCell && getElementToFocus(futureCell);
    }

    /**
     * @param {RelationalRecord} _record
     */
    isInlineEditable(_record) {
        // /!\ the keyboard navigation works under the hypothesis that all or
        // none records are editable.
        return !!this.props.editable;
    }

    /**
     * @param {KeyboardEvent} ev
     * @param {Group | null} group
     * @param {RelationalRecord | null} record
     */
    onCellKeydown(ev, group = null, record = null) {
        if (this.props.list.model.useSampleModel) {
            return;
        }

        const hotkey = getActiveHotkey(ev);

        if (ev.target.tagName === "TEXTAREA" && hotkey === "enter") {
            return;
        }

        const closestCell = ev.target.closest("td, th");
        if (closestCell.querySelector(".o_select_menu [aria-expanded=true]")) {
            return;
        }

        if (this.toggleFocusInsideCell(hotkey, closestCell)) {
            return;
        }

        const handled = this.editedRecord()
            ? this.onCellKeydownEditMode(hotkey, closestCell, group, record)
            : this.onCellKeydownReadOnlyMode(hotkey, closestCell, group, record); // record is supposed to be not null here

        if (handled) {
            this.lastCreatingAction = false;
            for (const tbody of this.tableRef().getElementsByTagName("tbody")) {
                tbody.classList.add("o_keyboard_navigation");
            }
            ev.preventDefault();
            ev.stopPropagation();
        }
    }

    /**
     * @param {KeyboardEvent} ev
     */
    onGroupInputKeydown(ev) {
        const hotkey = getActiveHotkey(ev);
        if (hotkey === "enter") {
            ev.stopPropagation();
            this.addNewGroup();
        }
        if (hotkey === "escape") {
            ev.stopPropagation();
            this.state.showGroupInput = false;
        }
    }

    addNewGroup() {
        this.state.showGroupInput = false;
        const value = this.groupInputRef().value;
        if (value) {
            this.props.list.createGroup(value);
        }
    }

    /**
     * @param {HTMLElement} row
     * @param {HTMLTableCellElement} cell
     */
    findNextFocusableOnRow(row, cell) {
        const children = [...row.children];
        const index = children.indexOf(cell);
        const nextCells = children.slice(index + 1);
        for (const c of nextCells) {
            if (!c.classList.contains("o_data_cell")) {
                continue;
            }
            if (hasOnlyReadonlyFields(c)) {
                continue;
            }
            const toFocus = getElementToFocus(c, 0);
            if (toFocus !== c) {
                return toFocus;
            }
        }

        return null;
    }

    /**
     * @param {HTMLElement} row
     * @param {HTMLTableCellElement} cell
     */
    findPreviousFocusableOnRow(row, cell) {
        const children = [...row.children];
        const index = children.indexOf(cell);
        const previousCells = children.slice(0, index);
        for (const c of previousCells.reverse()) {
            if (!c.classList.contains("o_data_cell")) {
                continue;
            }
            if (hasOnlyReadonlyFields(c)) {
                continue;
            }
            const toFocus = getElementToFocus(c, -1);
            if (toFocus !== c) {
                return toFocus;
            }
        }

        return null;
    }

    /**
     * @param {RelationalRecord} record
     * @param {Direction} direction
     */
    expandCheckboxes(record, direction) {
        const { records } = this.props.list;
        if (!record && direction === "down") {
            const defaultRecord = records[0];
            this.shiftKeyedRecord = defaultRecord;
            defaultRecord.toggleSelection(true);
            return true;
        }
        const recordIndex = records.indexOf(record);
        const shiftKeyedRecordIndex = records.indexOf(this.shiftKeyedRecord);
        let nextRecord;
        let isExpanding;
        switch (direction) {
            case "up":
                if (recordIndex <= 0) {
                    return false;
                }
                nextRecord = records[recordIndex - 1];
                isExpanding = shiftKeyedRecordIndex > recordIndex - 1;
                break;
            case "down":
                if (recordIndex === records.length - 1) {
                    return false;
                }
                nextRecord = records[recordIndex + 1];
                isExpanding = shiftKeyedRecordIndex < recordIndex + 1;
                break;
        }

        if (isExpanding) {
            record.toggleSelection(true);
            nextRecord.toggleSelection(true);
        } else {
            record.toggleSelection(false);
        }

        return true;
    }

    /**
     * @param {string} hotkey
     * @param {HTMLTableCellElement} cell
     * @param {Group} group
     * @param {RelationalRecord} record
     */
    applyCellKeydownMultiEditMode(hotkey, cell, group, record) {
        const { list } = this.props;
        const row = cell.parentElement;
        let toFocus, futureRecord;
        const index = list.selection.indexOf(record);
        if (this.lastIsDirty && ["tab", "shift+tab", "enter"].includes(hotkey)) {
            list.leaveEditMode();
            return true;
        }

        if (this.applyCellKeydownEditModeStayOnRow(hotkey, cell, group, record)) {
            return true;
        }

        switch (hotkey) {
            case "tab":
                futureRecord = list.selection[index + 1] || list.selection[0];
                if (record === futureRecord) {
                    // Refocus first cell of same record
                    toFocus = this.findNextFocusableOnRow(row, cell);
                    this.focus(toFocus);
                    return true;
                }
                break;

            case "shift+tab":
                futureRecord =
                    list.selection[index - 1] || list.selection[list.selection.length - 1];
                if (record === futureRecord) {
                    // Refocus last cell of same record
                    toFocus = this.findPreviousFocusableOnRow(row, cell);
                    this.focus(toFocus);
                    return true;
                }
                this.cellToFocus = { forward: false, record: futureRecord };
                break;

            case "enter":
                if (list.selection.length === 1) {
                    list.leaveEditMode();
                    return true;
                }
                futureRecord = list.selection[index + 1] || list.selection[0];
                break;
        }

        if (futureRecord) {
            list.enterEditMode(futureRecord);
            return true;
        }
        return false;
    }

    /**
     * @param {string} hotkey
     * @param {HTMLElement} _cell
     * @param {Group} group
     * @param {RelationalRecord} record
     */
    applyCellKeydownEditModeGroup(hotkey, _cell, group, record) {
        const { editable } = this.props;
        const groupIndex = group.list.records.indexOf(record);
        const isLastOfGroup = groupIndex === group.list.records.length - 1;
        const isDirty = record.dirty || this.lastIsDirty;
        const isEnterBehavior = hotkey === "enter" && (isDirty || !record.canBeAbandoned);
        const isTabBehavior = hotkey === "tab" && isDirty;
        if (
            isLastOfGroup &&
            this.canCreate &&
            editable === "bottom" &&
            (isEnterBehavior || isTabBehavior)
        ) {
            this.add({ group });
            return true;
        }
        return false;
    }

    /**
     * @param {string} hotkey
     * @param {HTMLTableCellElement} cell
     * @param {Group} _group
     * @param {RelationalRecord} _record
     */
    applyCellKeydownEditModeStayOnRow(hotkey, cell, _group, _record) {
        let toFocus;
        const row = cell.parentElement;

        switch (hotkey) {
            case "tab":
                toFocus = this.findNextFocusableOnRow(row, cell);
                break;
            case "shift+tab":
                toFocus = this.findPreviousFocusableOnRow(row, cell);
                break;
        }

        if (toFocus) {
            this.focus(toFocus);
            return true;
        }
        return false;
    }

    editNextRecord(record, group) {
        const list = this.props.list;
        const topReCreate = this.props.editable === "top" && record.isNew;
        const index = list.records.indexOf(record);
        let futureRecord = list.records[index + 1];
        if (topReCreate && index === 0) {
            futureRecord = null;
        }

        if (!futureRecord && !this.canCreate) {
            futureRecord = list.records[0];
        }

        if (futureRecord) {
            list.leaveEditMode({ validate: true }).then((canProceed) => {
                if (canProceed) {
                    list.enterEditMode(futureRecord);
                }
            });
        } else if (this.lastIsDirty || !record.canBeAbandoned || this.displayRowCreates) {
            this.add({ group });
        } else {
            futureRecord = list.records.at(0);
            list.enterEditMode(futureRecord);
        }
    }

    /**
     * @param {string} hotkey
     * @param {HTMLTableCellElement} cell
     * @param {Group | null} group
     * @param {RelationalRecord | null} record
     * @returns {boolean} true if some behavior has been taken
     */
    onCellKeydownEditMode(hotkey, cell, group, record) {
        if (!record) {
            return false;
        }

        const { cycleOnTab, list } = this.props;
        const row = cell.parentElement;
        const applyMultiEditBehavior = record.selected && list.model.multiEdit;
        const isDirty = record.dirty || this.lastIsDirty;
        const topReCreate = this.props.editable === "top" && record.isNew;

        if (
            applyMultiEditBehavior &&
            this.applyCellKeydownMultiEditMode(hotkey, cell, group, record)
        ) {
            return true;
        }

        if (this.applyCellKeydownEditModeStayOnRow(hotkey, cell, group, record)) {
            return true;
        }

        if (group && this.applyCellKeydownEditModeGroup(hotkey, cell, group, record)) {
            return true;
        }

        switch (hotkey) {
            case "tab": {
                const index = list.records.indexOf(record);
                const lastIndex = topReCreate ? 0 : list.records.length - 1;
                if (index === lastIndex) {
                    if (this.displayRowCreates) {
                        if (!isDirty && record.isNew) {
                            list.leaveEditMode();
                            return false;
                        }
                        // add a line
                        const { context } = this.controls[0];
                        this.add({ context });
                    } else if (isDirty && this.canCreate) {
                        this.add({ group });
                    } else if (cycleOnTab) {
                        if (record.canBeAbandoned) {
                            list.leaveEditMode();
                        }
                        const futureRecord = list.records[0];
                        if (record === futureRecord) {
                            // Refocus first cell of same record
                            const toFocus = this.findNextFocusableOnRow(row);
                            this.focus(toFocus);
                        } else {
                            list.enterEditMode(futureRecord);
                        }
                    } else {
                        return false;
                    }
                } else {
                    const futureRecord = list.records[index + 1];
                    list.enterEditMode(futureRecord);
                }
                break;
            }
            case "shift+tab": {
                const index = list.records.indexOf(record);
                if (index === 0) {
                    if (cycleOnTab) {
                        if (record.canBeAbandoned) {
                            list.leaveEditMode();
                        }
                        const futureRecord = list.records[list.records.length - 1];
                        if (record === futureRecord) {
                            // Refocus first cell of same record
                            const toFocus = this.findPreviousFocusableOnRow(row);
                            this.focus(toFocus);
                        } else {
                            this.cellToFocus = { forward: false, record: futureRecord };
                            list.enterEditMode(futureRecord);
                        }
                    } else {
                        list.leaveEditMode();
                        return false;
                    }
                } else {
                    const futureRecord = list.records[index - 1];
                    this.cellToFocus = { forward: false, record: futureRecord };
                    list.enterEditMode(futureRecord);
                }
                break;
            }
            case "enter": {
                this.editNextRecord(record, group);
                break;
            }
            case "escape": {
                // TODO this seems bad: refactor this
                list.leaveEditMode({ discard: true });
                const firstAddButton = this.tableRef().querySelector(
                    ".o_field_x2many_list_row_add button"
                );

                if (firstAddButton) {
                    this.focus(firstAddButton);
                } else if (group && record.isNew) {
                    const children = [...row.parentElement.children];
                    const index = children.indexOf(row);
                    for (let i = index + 1; i < children.length; i++) {
                        const row = children[i];
                        if (row.classList.contains("o_group_header")) {
                            break;
                        }
                        const addCell = [...row.children].find((c) =>
                            c.classList.contains("o_group_field_row_add")
                        );
                        if (addCell) {
                            const toFocus = addCell.querySelector("a");
                            this.focus(toFocus);
                            return true;
                        }
                    }
                    this.focus(cell);
                } else {
                    this.focus(cell);
                }
                break;
            }
            default:
                return false;
        }
        return true;
    }

    /**
     * @param {string} hotkey
     * @param {HTMLTableCellElement} cell
     * @param {Group | null} group
     * @param {RelationalRecord | null} record
     * @returns {boolean} true if some behavior has been taken
     */
    onCellKeydownReadOnlyMode(hotkey, cell, group, record) {
        const cellIsInGroupRow = Boolean(group && !record);
        const applyMultiEditBehavior = record && record.selected && this.props.list.model.multiEdit;
        let toFocus;
        switch (hotkey) {
            case "arrowup":
                toFocus = this.findFocusFutureCell(cell, cellIsInGroupRow, "up");
                if (!toFocus && this.env.searchModel) {
                    this.env.searchModel.trigger("focus-search");
                    return true;
                }
                break;
            case "arrowdown":
                toFocus = this.findFocusFutureCell(cell, cellIsInGroupRow, "down");
                break;
            case "arrowleft":
                if (cellIsInGroupRow && !group.isFolded) {
                    this.toggleGroup(group);
                    return true;
                }

                if (cell.classList.contains("o_field_x2many_list_row_add")) {
                    // to refactor
                    const a = document.activeElement;
                    toFocus = a.previousElementSibling;
                } else {
                    toFocus = this.findFocusFutureCell(cell, cellIsInGroupRow, "left");
                }
                break;
            case "arrowright":
                if (cellIsInGroupRow && group.isFolded) {
                    this.toggleGroup(group);
                    return true;
                }

                if (cell.classList.contains("o_field_x2many_list_row_add")) {
                    // This cell contains only <a/> elements, see template.
                    const a = document.activeElement;
                    toFocus = a.nextElementSibling;
                } else {
                    toFocus = this.findFocusFutureCell(cell, cellIsInGroupRow, "right");
                }
                break;
            case "tab":
                if (cellIsInGroupRow) {
                    const buttons = Array.from(cell.querySelectorAll(".o_group_buttons button"));
                    const currentButton = document.activeElement.closest("button");
                    const index = buttons.indexOf(currentButton);
                    toFocus = buttons[index + 1] || currentButton;
                }
                break;
            case "shift+tab":
                if (cellIsInGroupRow) {
                    const buttons = Array.from(cell.querySelectorAll(".o_group_buttons button"));
                    const currentButton = document.activeElement.closest("button");
                    const index = buttons.indexOf(currentButton);
                    toFocus = buttons[index - 1] || currentButton;
                }
                break;
            case "shift+arrowdown": {
                if (this.expandCheckboxes(record, "down")) {
                    toFocus = this.findFocusFutureCell(cell, cellIsInGroupRow, "down");
                }
                break;
            }
            case "shift+arrowup": {
                if (this.expandCheckboxes(record, "up")) {
                    toFocus = this.findFocusFutureCell(cell, cellIsInGroupRow, "up");
                }
                break;
            }
            case "shift+space":
                this.toggleRecordSelection(record);
                toFocus = getElementToFocus(cell);
                break;
            case "shift":
                this.shiftKeyedRecord = record;
                break;
            case "enter":
                if (!group && !record) {
                    return false;
                }

                if (cell.classList.contains("o_list_record_remove")) {
                    this.onDeleteRecord(record);
                    return true;
                }

                if (cellIsInGroupRow) {
                    const button = document.activeElement.closest("button");
                    if (button) {
                        button.click();
                    } else {
                        this.toggleGroup(group);
                    }
                    return true;
                }

                if (this.isInlineEditable(record) || applyMultiEditBehavior) {
                    const column = this.columns.find((c) => c.name === cell.getAttribute("name"));
                    this.cellToFocus = { column, record };
                    this.props.list.enterEditMode(record);
                    return true;
                }

                if (!this.props.archInfo.noOpen) {
                    this.props.openRecord(record);
                    return true;
                }
                break;
            default:
                // Return with no effect (no stop or prevent default...)
                return false;
        }

        if (toFocus) {
            this.focus(toFocus);
            return true;
        }

        return false;
    }

    saveOptionalActiveFields() {
        browser.localStorage.setItem(
            this.keyOptionalFields,
            Object.keys(this.optionalActiveFields).filter(
                (fieldName) => this.optionalActiveFields[fieldName]
            )
        );
    }

    get showNoContentHelper() {
        const { model } = this.props.list;
        const hasHelp = this.props.noContentHelp || this.env.config.noContentHelpArchInfo;
        return hasHelp && (model.useSampleModel || !model.hasData());
    }

    /**
     * @param {Group} group
     */
    showGroupPager(group) {
        return !group.isFolded && group.list.limit < group.list.count;
    }

    /**
     * @param {Group} group
     */
    showGroupConfigMenu(group) {
        return group.value && ["many2one", "many2many"].includes(group.groupByField.type);
    }

    /**
     * Returns true if the focus was toggled inside the same cell.
     *
     * @param {string} hotkey
     * @param {HTMLTableCellElement} cell
     */
    toggleFocusInsideCell(hotkey, cell) {
        if (!["tab", "shift+tab"].includes(hotkey) || !containsActiveElement(cell)) {
            return false;
        }
        const focusableEls = getTabableElements(cell).filter(
            (el) =>
                el === document.activeElement ||
                ["INPUT", "BUTTON", "TEXTAREA"].includes(el.tagName)
        );
        const index = focusableEls.indexOf(document.activeElement);
        return (
            (hotkey === "tab" && index < focusableEls.length - 1) ||
            (hotkey === "shift+tab" && index > 0)
        );
    }

    /**
     * @param {PointerEvent} _ev
     * @param {Group} group
     */
    async onGroupHeaderClicked(_ev, group) {
        const left = await this.props.list.leaveEditMode();
        if (left) {
            if (this.state.altKeyMode) {
                group.toggleAll();
            } else {
                this.toggleGroup(group);
            }
        }
    }

    /**
     * @param {Group} group
     */
    toggleGroup(group) {
        group.toggle();
    }

    get canSelectRecord() {
        return !this.editedRecord() && !this.props.list.model.useSampleModel;
    }

    toggleSelection() {
        const list = this.props.list;
        if (!this.canSelectRecord) {
            return;
        }
        return list.toggleSelection();
    }

    /**
     * @param {RelationalRecord} record
     * @param {PointerEvent} _ev
     */
    toggleRecordSelection(record, _ev) {
        if (!this.canSelectRecord) {
            return;
        }
        const isRecordPresent = this.props.list.records.includes(this.lastCheckedRecord);
        if (this.shiftKeyMode && isRecordPresent) {
            this.toggleRangeSelection(record);
        } else {
            record.toggleSelection();
        }
        this.lastCheckedRecord = record;
    }

    /**
     * @param {RelationalRecord} record
     */
    toggleRangeSelection(record) {
        const { records } = this.props.list;
        const recordIndex = records.indexOf(record);
        const lastCheckedRecordIndex = records.indexOf(this.lastCheckedRecord);
        const start = Math.min(recordIndex, lastCheckedRecordIndex);
        const end = Math.max(recordIndex, lastCheckedRecordIndex);
        for (let i = start; i <= end; i++) {
            records[i].toggleSelection(!record.selected);
        }
    }

    /**
     * @param {string} fieldName
     */
    async toggleOptionalField(fieldName) {
        this.optionalActiveFields[fieldName] = !this.optionalActiveFields[fieldName];
        this.saveOptionalActiveFields(
            this.allColumns.filter((col) => this.optionalActiveFields[col.name] && col.optional)
        );
    }

    /**
     * @param {string} groupId
     */
    toggleOptionalFieldGroup(groupId) {
        const fieldNames = this.allColumns
            .filter(
                (col) =>
                    col.type === "field" &&
                    col.relatedPropertyField &&
                    col.relatedPropertyField.id === groupId
            )
            .map((col) => col.name);
        const active = !fieldNames.every((fieldName) => this.optionalActiveFields[fieldName]);
        for (const fieldName of fieldNames) {
            this.optionalActiveFields[fieldName] = active;
        }
        this.saveOptionalActiveFields(
            this.allColumns.filter((col) => this.optionalActiveFields[col.name] && col.optional)
        );
    }

    toggleDebugOpenView() {
        this.debugOpenView.set(!this.debugOpenView());
        browser.localStorage.setItem(this.keyDebugOpenView, this.debugOpenView());
    }

    /**
     * @param {PointerEvent} ev
     */
    onGlobalClick(ev) {
        if (!(this.editedRecord() || this.state.showGroupInput)) {
            return; // there's no row or group in edition
        }

        this.tableRef().querySelector("tbody").classList.remove("o_keyboard_navigation");

        const target = ev.target;
        if (this.state.showGroupInput && this.groupInputRef() !== target) {
            this.state.showGroupInput = false;
        }
        if (this.tableRef().contains(target) && target.closest(".o_data_row")) {
            // ignore clicks inside the table that are originating from a record row
            // as they are handled directly by the renderer.
            return;
        }
        if (this.activeElement !== this.uiService.activeElement) {
            return;
        }
        // DateTime picker
        if (target.closest(".o_datetime_picker")) {
            return;
        }
        // Save, Discard, Add
        if (
            target.closest(".o_list_button_save") ||
            target.closest(".o_list_button_discard") ||
            target.closest(".o_list_button_add") ||
            target.closest(".o_form_status_indicator_buttons")
        ) {
            return;
        }
        // Add row
        if (target.closest(".o_field_x2many_list_row_add button")) {
            return;
        }
        // Optional columns
        if (target.closest(".o_optional_columns")) {
            return;
        }
        // Overlay
        if (this.rootRef().closest(".o-overlay-item") !== target.closest(".o-overlay-item")) {
            return;
        }
        // Specific data attribute to explicitly ignore clicks
        if (target.closest("[data-list-ignore-click]")) {
            return;
        }
        this.props.list.leaveEditMode();
    }

    /**
     * @param {Column} column
     */
    makeTooltip(column) {
        return getTooltipInfo({
            viewMode: "list",
            resModel: this.props.list.resModel,
            field: this.fields[column.name],
            fieldInfo: column,
        });
    }

    onColumnTitleMouseUp() {
        if (this.columnWidths.resizing) {
            this.preventReorder = true;
        }
    }

    resetLongTouchTimer() {
        if (this.longTouchTimer) {
            browser.clearTimeout(this.longTouchTimer);
            this.longTouchTimer = null;
        }
    }

    /**
     * @param {RelationalRecord} record
     * @param {TouchEvent} ev
     */
    onRowTouchStart(record, ev) {
        if (!this.props.allowSelectors) {
            return;
        }
        if (this.props.list.selection.length) {
            ev.stopPropagation(); // This is done in order to prevent the tooltip from showing up
        }
        this.touchStartMs = Date.now();
        if (this.longTouchTimer === null) {
            this.longTouchTimer = browser.setTimeout(() => {
                this.toggleRecordSelection(record);
                this.resetLongTouchTimer();
            }, TOUCH_SELECTION_THRESHOLD);
        }
    }

    /**
     * @param {RelationalRecord} _record
     */
    onRowTouchEnd(_record) {
        const elapsedTime = Date.now() - this.touchStartMs;
        if (elapsedTime < TOUCH_SELECTION_THRESHOLD) {
            this.resetLongTouchTimer();
        }
    }

    /**
     * @param {RelationalRecord} _record
     */
    onRowTouchMove(_record) {
        this.resetLongTouchTimer();
    }

    /**
     * @param {string} dataRowId
     * @param {Object} params
     * @param {HTMLElement} params.element
     * @param {HTMLElement} [params.group]
     * @param {HTMLElement} [params.next]
     * @param {HTMLElement} [params.parent]
     * @param {HTMLElement} [params.previous]
     */
    async sortDrop(dataRowId, { element, previous }) {
        element.classList.remove("o_row_draggable");
        const recordIds = this.multiDragRecordIds || [dataRowId];
        // rows hidden by this same multi drag are still in the DOM, but can't be a reference
        while (previous && recordIds.includes(previous.dataset.id)) {
            previous = previous.previousElementSibling;
        }
        const refId = previous ? previous.dataset.id : null;
        try {
            if (this.props.list.isGrouped) {
                if (!previous?.dataset?.groupId) {
                    return;
                }
                this.resequencePromise = this.props.list.moveRecords(
                    recordIds,
                    refId,
                    previous.dataset.groupId
                );
            } else {
                this.resequencePromise = this.props.list.resequence(recordIds, refId);
            }
            await this.resequencePromise;
        } finally {
            element.classList.add("o_row_draggable");
            await this.props.list.leaveEditMode();
        }
    }

    /**
     * @param {Object} params
     * @param {HTMLElement} params.element
     * @param {HTMLElement} [params.group]
     */
    sortStart({ element }) {
        const table = this.tableRef();
        const headers = [...table.querySelectorAll("thead th")];
        const cells = [...element.querySelectorAll("td")];
        let headerIndex = 0;
        for (const cell of cells) {
            let width = 0;
            for (let i = 0; i < cell.colSpan; i++) {
                const header = headers[headerIndex + i];
                const style = getComputedStyle(header);
                width += parseFloat(style.width);
            }
            cell.style.width = `${width}px`;
            headerIndex += cell.colSpan;
        }
    }

    /**
     * @param {Object} params
     * @param {HTMLElement} params.element
     * @param {HTMLElement} [params.group]
     */
    sortStop({ element }) {
        if (this.multiDragRecordIds) {
            this.multiDragRecordIds = null;
            // `onDrop` isn't awaited before `onDragEnd`, so this runs right after the
            // synchronous part of `sortDrop`: the rows are back in their new position
            // in the model by then, and all reappear there at the next render
            stopMultiDrag(this.tableRef());
        }
        for (const cell of element.querySelectorAll("td")) {
            cell.style.width = null;
        }
    }

    /**
     * @param {MouseEvent} ev
     */
    ignoreEventInSelectionMode(ev) {
        const { list } = this.props;
        if (this.uiService.isSmall && list.selection.length) {
            // in selection mode, only selection is allowed.
            ev.stopPropagation();
            ev.preventDefault();
        }
    }

    /**
     * @param {RelationalRecord} record
     * @param {PointerEvent} ev
     */
    onClickCapture(record, ev) {
        const { list } = this.props;
        if (this.uiService.isSmall && list.selection.length) {
            ev.stopPropagation();
            ev.preventDefault();
            this.toggleRecordSelection(record);
        }
    }
}
