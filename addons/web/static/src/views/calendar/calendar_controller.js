import {
    deleteConfirmationMessage,
    ConfirmationDialog,
} from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { useBus, useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { Transition } from "@web/core/transition";
import { usePopover } from "@web/core/popover/popover_hook";
import { Layout } from "@web/search/layout";
import { useModelWithSampleData } from "@web/model/model";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { CallbackRecorder, useSetupAction } from "@web/search/action_hook";
import { CalendarMobileDatePicker } from "./mobile_date_picker/calendar_mobile_date_picker";
import { CalendarMobileFilterPanel } from "./mobile_filter_panel/calendar_mobile_filter_panel";
import { CalendarQuickCreate } from "./quick_create/calendar_quick_create";
import { CalendarSidePanel } from "@web/views/calendar/calendar_side_panel/calendar_side_panel";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { ViewScaleSelector } from "@web/views/view_components/view_scale_selector";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { browser } from "@web/core/browser/browser";
import { standardViewProps } from "@web/views/standard_view_props";
import { MultiSelectionButtons } from "@web/views/view_components/multi_selection_buttons";
import { getLocalYearAndWeek } from "@web/core/l10n/dates";
import { getDatePickerProps } from "@web/views/calendar/utils";

import { Component, proxy, signal, t, useListener, useProps, useScope } from "@odoo/owl";
import { hasTouch, isMobileOS } from "@web/core/browser/feature_detection";
import { addFieldDependencies, extractFieldsFromArchInfo } from "@web/model/relational_model/utils";
import { omit } from "@web/core/utils/objects";
import { Domain } from "@web/core/domain";

const { DateTime } = luxon;

export const SCALE_LABELS = {
    day: _t("Day"),
    week: _t("Week"),
    month: _t("Month"),
    year: _t("Year"),
};

const DATE_PICKER_MIN_SCREEN_HEIGHT = 600; // px

function useUniqueDialog() {
    const displayDialog = useOwnedDialogs();
    let close = null;
    return (...args) => {
        if (close) {
            close();
        }
        close = displayDialog(...args);
    };
}

export class CalendarController extends Component {
    static components = {
        MobileDatePicker: CalendarMobileDatePicker,
        MobileFilterPanel: CalendarMobileFilterPanel,
        QuickCreate: CalendarQuickCreate,
        QuickCreateFormView: FormViewDialog,
        Layout,
        SearchBar,
        ViewScaleSelector,
        CogMenu,
        CalendarSidePanel,
        MultiSelectionButtons,
        Transition,
    };
    static template = "web.CalendarController";
    props = useProps({
        ...standardViewProps,
        Model: t.function(),
        Renderer: t.function(),
        archInfo: t.object(),
        buttonTemplate: t.string(),
        itemCalendarProps: t.object().optional(),
    });

    isDatePickerExpanded = signal(false);
    isTallEnoughForDatePicker = signal(false);

    setup() {
        this.scope = useScope();
        this.action = useService("action");
        this.orm = useService("orm");
        this.displayDialog = useUniqueDialog();
        this.uiService = useService("ui");

        const heightQuery = window.matchMedia(`(min-height: ${DATE_PICKER_MIN_SCREEN_HEIGHT}px)`);
        this.isTallEnoughForDatePicker.set(heightQuery.matches);
        useListener(heightQuery, "change", (ev) => this.isTallEnoughForDatePicker.set(ev.matches));

        this.model = useModelWithSampleData(this.props.Model, this.modelParams, {
            getBannerDomain: (model, params) => {
                const range = model.computeRange(model.computeNextMeta(params));
                return Domain.and([params.domain, model.computeRangeDomain({ range })]).toList();
            },
        });

        useSetupAction({
            getLocalState: () => this.model.exportedState,
        });
        this.keyExpandSidebar = `calendar_sidepanel_expanded,${this.env.config.viewId},${this.env.config.actionId}`;
        this.state = proxy({
            isWeekendVisible:
                browser.localStorage.getItem("calendar.isWeekendVisible") != null
                    ? JSON.parse(browser.localStorage.getItem("calendar.isWeekendVisible"))
                    : true,
        });

        this.searchBarToggler = useSearchBarToggler();
        this.filtersBottomSheet = usePopover(this.constructor.components.CalendarSidePanel, {
            useBottomSheet: true,
            class: "px-0",
        });

        this._baseRendererProps = {
            createRecord: this.createRecord.bind(this),
            deleteRecord: this.deleteRecord.bind(this),
            editRecord: this.editRecord.bind(this),
            setDate: this.setDate.bind(this),
        };

        this.prepareSelectionFeature();
    }

    get modelParams() {
        // extract fields from schedulecard and force display_name: it is used as title
        // when dragging the records and when opening them in a dialog
        const { schedulecardArchInfo } = this.props.archInfo;
        const { activeFields, fields } = extractFieldsFromArchInfo(
            schedulecardArchInfo,
            this.props.fields
        );
        addFieldDependencies(activeFields, fields, [{ name: "display_name", type: "char" }]);
        const schedulecard = { archInfo: schedulecardArchInfo, activeFields, fields };

        return {
            ...omit(this.props.archInfo, "schedulecardArchInfo"),
            canScheduleEvents: this.canScheduleEvents,
            resModel: this.props.resModel,
            domain: this.props.domain,
            fields: this.props.fields,
            date: this.props.state?.date,
            loadSurroundings: hasTouch(),
            schedulecard,
        };
    }

    get canScheduleEvents() {
        return (
            !this.uiService.isSmall &&
            this.props.archInfo.canSchedule &&
            this.props.archInfo.canEdit
        );
    }

    get currentDate() {
        const meta = this.model.meta;
        const scale = meta.scale;
        if (this.uiService.isSmall && ["week", "month"].includes(scale)) {
            const date = meta.date || DateTime.now();
            let text = "";
            if (scale === "week") {
                const startMonth = date.startOf("week");
                const endMonth = date.endOf("week");
                if (startMonth.toFormat("LLL") !== endMonth.toFormat("LLL")) {
                    text = `${startMonth.toFormat("LLL")}-${endMonth.toFormat("LLL")}`;
                } else {
                    text = startMonth.toFormat("LLLL");
                }
            } else if (scale === "month") {
                text = date.toFormat("LLLL");
            }
            return ` - ${text} ${date.year}`;
        } else {
            return "";
        }
    }

    get date() {
        return this.model.meta.date || DateTime.now();
    }

    get today() {
        return DateTime.now().toFormat("d");
    }

    get currentYear() {
        return this.date.toFormat("y");
    }

    get dayHeader() {
        return `${this.date.toFormat("d")} ${this.date.toFormat("MMMM")} ${this.date.year}`;
    }

    get weekHeader() {
        const { start, end } = this.model.visibleRange;
        const isShort = this.uiService.isSmall || isMobileOS();
        const format = isShort ? "MMM" : "MMMM";
        if (start.year != end.year) {
            return `${start.toFormat(format)} ${start.year} - ${end.toFormat(format)} ${end.year}`;
        } else if (start.month != end.month) {
            const separator = isShort ? "-" : " - ";
            return `${start.toFormat(format)}${separator}${end.toFormat(format)} ${start.year}`;
        }
        return `${start.toFormat("MMMM")} ${start.year}`;
    }

    get currentMonth() {
        return `${this.date.toFormat("MMMM")} ${this.date.year}`;
    }

    get currentWeek() {
        return getLocalYearAndWeek(this.model.visibleRange.start).week;
    }

    get rendererProps() {
        return {
            ...this._baseRendererProps,
            model: this.model,
            isWeekendVisible: this.model.scale === "day" || this.state.isWeekendVisible,
        };
    }

    openFiltersBottomSheet(ev) {
        this.filtersBottomSheet.open(ev.currentTarget, {
            ...this.sidePanelProps,
            inBottomSheet: true,
        });
    }

    get sidePanelProps() {
        return {
            model: this.model,
            editRecord: this.editRecord.bind(this),
            initialFolded: browser.localStorage.getItem(this.keyExpandSidebar) === "false",
            onToggle: this.onToggleSidePanel.bind(this),
            inBottomSheet: false,
        };
    }

    onToggleSidePanel(folded) {
        browser.localStorage.setItem(this.keyExpandSidebar, !folded);
    }

    get datePickerProps() {
        return getDatePickerProps(this.model);
    }

    get hasCollapsibleDatePicker() {
        return (
            this.uiService.isSmall && this.isTallEnoughForDatePicker() && this.model.showDatePicker
        );
    }

    toggleDatePicker() {
        this.isDatePickerExpanded.set(!this.isDatePickerExpanded());
    }

    get hasSidePanel() {
        return this.model.showDatePicker || this.model.filterSections.length > 0;
    }

    showFiltersButton() {
        return this.model.filterSections.some(
            (section) => section.filters.length || section.canAddFilter
        );
    }

    hasActiveFilter() {
        return this.model.filterSections.some((section) =>
            section.filters.some((filter) => filter.active)
        );
    }

    get className() {
        return this.props.className;
    }

    get editRecordDefaultDisplayText() {
        return _t("New Event");
    }

    prepareMultiSelectionButtonsReactive() {
        return proxy({
            onCancel: this.cleanSquareSelection.bind(this),
            onAdd: (multiCreateData) => {
                this.onMultiCreate(multiCreateData, this.selectedCells);
                this.cleanSquareSelection();
            },
            onDelete: () => {
                this.onMultiDelete(this.selectedCells);
                this.cleanSquareSelection();
            },
            nbSelected: 0,
            multiCreateView: this.model.meta.multiCreateView || "",
            resModel: this.model.meta.resModel,
            multiCreateValues: this.props.state?.multiCreateValues,
            showMultiCreateTimeRange: this.model.showMultiCreateTimeRange,
            visible: false,
            context: this.props.context,
        });
    }

    prepareSelectionFeature() {
        this.selectedCells = null;
        this.multiSelectionButtonsReactive = this.prepareMultiSelectionButtonsReactive();
        this.callbackRecorder = new CallbackRecorder();
        this._baseRendererProps.callbackRecorder = this.callbackRecorder;
        this._baseRendererProps.onSquareSelection = this.updateMultiSelection.bind(this);
        this._baseRendererProps.cleanSquareSelection = this.cleanSquareSelection.bind(this);

        useBus(this.model.bus, "update", this.cleanSquareSelection.bind(this));
    }

    updateMultiSelection(selectedCells) {
        this.selectedCells = selectedCells;
        this.multiSelectionButtonsReactive.visible = true;
        this.multiSelectionButtonsReactive.nbSelected = this.getSelectedRecordIds(
            this.selectedCells
        ).length;
    }

    cleanSquareSelection() {
        this.selectedCells = null;
        this.multiSelectionButtonsReactive.visible = false;
        this.callbackRecorder.callbacks.forEach((fn) => fn());
    }

    getQuickCreateProps(record) {
        return {
            record,
            model: this.model,
            editRecord: this.editRecordInCreation.bind(this),
            title: this.props.context.default_name,
        };
    }

    getQuickCreateFormViewProps(record) {
        const rawRecord = this.model.buildRawRecord(record);
        const context = this.model.makeContextDefaults(rawRecord);
        context.is_quick_create_form = true;
        return {
            resModel: this.model.resModel,
            viewId: this.model.quickCreateFormViewId,
            title: _t("New Event"),
            context,
            onRecordSaved: () => this.model.load(),
        };
    }

    createRecord(record) {
        if (!this.model.canCreate) {
            return;
        }
        if (this.model.hasQuickCreate) {
            if (this.model.quickCreateFormViewId) {
                return new Promise((resolve) => {
                    this.displayDialog(
                        this.constructor.components.QuickCreateFormView,
                        this.getQuickCreateFormViewProps(record),
                        {
                            onClose: () => resolve(),
                        }
                    );
                });
            }

            return new Promise((resolve) => {
                this.displayDialog(
                    this.constructor.components.QuickCreate,
                    this.getQuickCreateProps(record),
                    {
                        onClose: () => resolve(),
                    }
                );
            });
        } else {
            return this.editRecordInCreation(record);
        }
    }
    async editRecord(record, context = {}) {
        if (this.model.hasEditDialog) {
            return new Promise((resolve) => {
                this.displayDialog(
                    FormViewDialog,
                    {
                        resModel: this.model.resModel,
                        resId: record.id || false,
                        context,
                        title: record.id
                            ? _t("Open: %s", record.title)
                            : this.editRecordDefaultDisplayText,
                        viewId: this.model.formViewId,
                    },
                    {
                        onClose: async () => {
                            await Promise.resolve();
                            if (!this.scope.isDestroyed()) {
                                await this.model.load();
                            }
                            resolve();
                        },
                    }
                );
            });
        } else {
            const action = {
                type: "ir.actions.act_window",
                res_model: this.model.resModel,
                views: [[this.model.formViewId || false, "form"]],
                target: "current",
                context,
            };
            if (record.id) {
                action.res_id = record.id;
            }
            this.action.doAction(action);
        }
    }
    editRecordInCreation(record) {
        const rawRecord = this.model.buildRawRecord(record);
        const context = this.model.makeContextDefaults(rawRecord);
        return this.editRecord(record, context);
    }

    deleteConfirmationDialogProps(record) {
        return {
            title: _t("Bye-bye, record!"),
            body: deleteConfirmationMessage,
            confirm: () => {
                this.model.unlinkRecord(record.id);
            },
            confirmLabel: _t("Delete"),
            confirmClass: "btn-danger",
            cancel: () => {
                // `ConfirmationDialog` needs this prop to display the cancel
                // button but we do nothing on cancel.
            },
            cancelLabel: _t("No, keep it"),
        };
    }

    deleteRecord(record) {
        this.displayDialog(ConfirmationDialog, this.deleteConfirmationDialogProps(record));
    }

    getDates(selectedCells) {
        const dates = [];
        for (const element of selectedCells) {
            const date = luxon.DateTime.fromISO(element.dataset.date);
            if (!date.invalid) {
                dates.push(date);
            }
        }
        return dates;
    }

    onMultiCreate(multiCreateData, selectedCells) {
        const dates = this.getDates(selectedCells);
        return this.model.multiCreateRecords(multiCreateData, dates);
    }

    getSelectedRecordIds(selectedCells) {
        const ids = [];
        for (const element of selectedCells) {
            for (const event of [...element.querySelectorAll(".o_calendar_event")]) {
                ids.push(parseInt(event.dataset.eventId, 10));
            }
        }
        return ids;
    }

    onMultiDelete(selectedCells) {
        const ids = this.getSelectedRecordIds(selectedCells);
        return this.model.unlinkRecords(ids);
    }

    setDate(move) {
        let date = null;
        switch (move) {
            case "next":
                date = this.model.date.plus({ [`${this.model.scale}s`]: 1 });
                break;
            case "previous":
                date = this.model.date.minus({ [`${this.model.scale}s`]: 1 });
                break;
            case "today":
                date = luxon.DateTime.local().startOf("day");
                if (date.ts === this.date.startOf("day").ts) {
                    this.model.bus.trigger("SCROLL_TO_CURRENT_HOUR", false);
                }
                break;
        }
        this.model.load({ date });
    }

    get scales() {
        return Object.fromEntries(
            this.model.scales.map((s) => [s, { description: SCALE_LABELS[s] }])
        );
    }

    async setScale(scale) {
        await this.model.load({ scale });
    }

    toggleWeekendVisibility() {
        this.state.isWeekendVisible = !this.state.isWeekendVisible;
        browser.localStorage.setItem("calendar.isWeekendVisible", this.state.isWeekendVisible);
    }
}
