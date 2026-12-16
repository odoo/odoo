import { browser } from "@web/core/browser/browser";
import { getLocalYearAndWeek } from "@web/core/l10n/dates";
import { localization } from "@web/core/l10n/localization";
import { is24HourFormat } from "@web/core/l10n/time";
import { useBus, useService } from "@web/core/utils/hooks";
import { renderToFragment, renderToString } from "@web/core/utils/render";
import { makeWeekColumn } from "@web/views/calendar/calendar_common/calendar_common_week_column";
import { CalendarCommonPopover } from "@web/views/calendar/calendar_common/calendar_common_popover";
import {
    convertRecordToEvent,
    getColor,
    getPaletteColor,
    getFullCalendarTimeZone,
    joinClasses,
} from "@web/views/calendar/utils";
import { useCalendarPopover } from "@web/views/calendar/hooks/calendar_popover_hook";
import { useFullCalendar } from "@web/views/calendar/hooks/full_calendar_hook";
import { useSquareSelection } from "@web/views/calendar/hooks/square_selection_hook";
import { TOUCH_SELECTION_THRESHOLD } from "@web/views/utils";

import { Component, signal, t, useProps } from "@odoo/owl";

const SCALE_TO_FC_VIEW = {
    day: "timeGridDay",
    week: "timeGridWeek",
    month: "dayGridMonth",
};
const SCALE_TO_HEADER_FORMAT = {
    day: { year: "numeric", month: "long", day: "numeric" },
    week: { weekday: "short", day: "numeric" },
    month: { weekday: "long" },
};
const SHORT_SCALE_TO_HEADER_FORMAT = {
    ...SCALE_TO_HEADER_FORMAT,
    day: { year: "numeric", month: "numeric", day: "numeric" },
    month: { weekday: "short" },
};
const HOUR_FORMATS = {
    12: {
        hour: "numeric",
        minute: "2-digit",
        omitZeroMinute: true,
        meridiem: "short",
    },
    24: {
        hour: "numeric",
        minute: "2-digit",
        hour12: false,
    },
};

const { DateTime } = luxon;

export const calendarCommonRendererProps = {
    model: t.object(),
    initialDate: t.object(),
    isDisabled: t.boolean().optional(),
    isWeekendVisible: t.boolean().optional(),
    createRecord: t.function(),
    editRecord: t.function(),
    deleteRecord: t.function(),
    setDate: t.function().optional(),
    callbackRecorder: t.object(),
    onSquareSelection: t.function(),
    cleanSquareSelection: t.function(),
};

/**
 * Defined at module level: FullCalendar keeps it in a cache that outlives
 * the renderer.
 *
 * @param {Date} date
 * @returns {number} the week number of the date, in the user's locale
 */
function getWeekNumber(date) {
    return getLocalYearAndWeek(date).week;
}

export class CalendarCommonRenderer extends Component {
    static components = {
        Popover: CalendarCommonPopover,
    };
    static template = "web.CalendarCommonRenderer";
    static eventTemplate = "web.CalendarCommonRenderer.event";
    static headerTemplate = "web.CalendarCommonRendererHeader";
    props = useProps(calendarCommonRendererProps);

    ref = signal.ref();

    setup() {
        this.uiService = useService("ui");
        this.fc = useFullCalendar(
            this.ref,
            this.props.isDisabled ? this.disabledOptions : this.interactiveOptions
        );
        this.clickTimeoutId = null;
        this.popover = useCalendarPopover(this.constructor.components.Popover);
        this.timeFormat = is24HourFormat() ? "HH:mm" : "hh:mm a";
        this.dayHeaderListeners = {};
        useBus(this.props.model.bus, "SCROLL_TO_CURRENT_HOUR", () =>
            this.fc().scrollToTime(`${Math.max(luxon.DateTime.local().hour - 2, 0)}:00:00`)
        );

        useSquareSelection(this.ref);
    }

    get disabledOptions() {
        return {
            ...this.options,
            editable: false,
            selectable: false,
            eventStartEditable: false,
            eventDurationEditable: false,
            droppable: false,
        };
    }

    get interactiveOptions() {
        return {
            ...this.options,
            dayMaxEventRows: this.props.model.eventLimit,
            dragRevertDuration: 0,
            droppable: true,
            editable: this.props.model.canEdit,
            eventClick: this.onEventClick.bind(this),
            eventDragStart: this.onEventDragStart.bind(this),
            eventDragStop: this.onEventDragStop.bind(this),
            eventDrop: this.onEventDrop.bind(this),
            eventClass: (info) => joinClasses(this.eventClassNames(info)),
            eventInnerClass: (info) => this.eventInnerClassNames(info),
            eventDidMount: this.onEventDidMount.bind(this),
            eventContent: this.onEventContent.bind(this),
            backgroundEventClass: (info) => joinClasses(this.eventClassNames(info)),
            backgroundEventDidMount: this.onEventDidMount.bind(this),
            eventReceive: this.onEventScheduled.bind(this),
            eventResizableFromStart: true,
            eventResize: this.onEventResize.bind(this),
            eventResizeStart: this.onEventResizeStart.bind(this),
            longPressDelay: TOUCH_SELECTION_THRESHOLD,
            moreLinkClick: this.onEventLimitClick.bind(this),
            select: this.onSelect.bind(this),
            selectAllow: this.isSelectionAllowed.bind(this),
            selectMinDistance: 5, // needed to not trigger select when click
            selectMirror: true,
            selectable: !this.props.model.hasMultiCreate && this.props.model.canCreate,
            unselectAuto: false,
        };
    }

    get options() {
        return {
            allDaySlot: true,
            allDayHeaderContent: "",
            dayHeaderAlign: ({ inPopover }) =>
                inPopover || this.props.model.scale === "day" ? "start" : "center",
            dayHeaderFormat: this.uiService.isSmall
                ? SHORT_SCALE_TO_HEADER_FORMAT[this.props.model.scale]
                : SCALE_TO_HEADER_FORMAT[this.props.model.scale],
            dayHeaderDidMount: this.onDayHeaderDidMount.bind(this),
            dayHeaderWillUnmount: this.onDayHeaderWillUnmount.bind(this),
            dateClick: this.handleDateClick.bind(this),
            dayCellClass: (info) => joinClasses(this.getDayCellClassNames(info)),
            dayLaneClass: (info) => joinClasses(this.getDayCellClassNames(info)),
            events: (_, successCb) => successCb(this.mapRecordsToEvents()),
            initialDate: this.props.initialDate.toISO(),
            initialView: SCALE_TO_FC_VIEW[this.props.model.scale],
            direction: localization.direction,
            firstDay: this.props.model.firstDayOfWeek,
            headerToolbar: false,
            height: "100%",
            locale: luxon.Settings.defaultLocale,
            navLinks: false,
            nowIndicator: true,
            nowIndicatorLineContent: {
                html: `
                    <div class="o_calendar_time_indicator_now"></div>
                `,
            },
            showNonCurrentDates: this.props.model.monthOverflow,
            slotHeaderFormat: is24HourFormat() ? HOUR_FORMATS[24] : HOUR_FORMATS[12],
            slotMinHeight: this.uiService.isSmall ? 19 : 24,
            snapDuration: { minutes: 15 },
            timeZone: getFullCalendarTimeZone(),
            weekNumberFormat: {
                week:
                    this.props.model.scale === "month" || this.uiService.isSmall
                        ? "numeric"
                        : "long",
            },
            weekends: this.props.isWeekendVisible,
            weekNumberCalculation: getWeekNumber,
            weekNumbers: true,
            // the week column replaces the week numbers rendered in the days
            inlineWeekNumberClass: !this.customOptions.weekNumbersWithinDays && "d-none",
            dayHeaderContent: this.getHeaderHtml.bind(this),
            eventDisplay: "block", // Restore old render in daygrid view for single-day timed events
            eventTimeFormat: is24HourFormat() ? HOUR_FORMATS[24] : HOUR_FORMATS[12],
            viewClass: (info) => this.hasWeekColumn(info.view) && "o_calendar_week_column",
            viewDidMount: this.viewDidMount.bind(this),
            fixedWeekCount: false,
        };
    }

    get customOptions() {
        return {
            weekNumbersWithinDays: !this.uiService.isSmall,
        };
    }

    hasWeekColumn(view) {
        // Only the month view has a row per week
        return (
            view.calendar.getOption("weekNumbers") &&
            !this.customOptions.weekNumbersWithinDays &&
            view.type === "dayGridMonth"
        );
    }

    viewDidMount({ el, view }) {
        if (this.hasWeekColumn(view)) {
            makeWeekColumn({ el, weekText: view.calendar.getOption("weekTextShort") });
        }
    }

    getStartTime(record) {
        return record.start.toFormat(this.timeFormat);
    }

    getEndTime(record) {
        return record.end.toFormat(this.timeFormat);
    }
    /**
     * Register an event listener, to create all day events when the day header is clicked in week/day view
     * @param info Object passed from the fullcalendar library. See https://fullcalendar.io/docs/day-header-render-hooks
     */
    onDayHeaderDidMount(info) {
        if (["day", "week"].includes(this.props.model.scale)) {
            const date = DateTime.fromJSDate(info.date);
            const handler = (event) => {
                this.onDateClick({
                    date: info.date,
                    dateStr: date.toISODate(),
                    allDay: true,
                    jsEvent: event,
                });
            };
            this.dayHeaderListeners[date] = handler;
            info.el.addEventListener("click", handler);
        }
    }

    onDayHeaderWillUnmount(info) {
        if (["day", "week"].includes(this.props.model.scale)) {
            const date = DateTime.fromJSDate(info.date);
            const customListener = this.dayHeaderListeners[date];
            if (customListener) {
                info.el.removeEventListener("click", customListener);
                delete this.dayHeaderListeners[date];
            }
        }
    }

    computeEventSelector(event) {
        return `[data-event-id="${event.id}"]`;
    }
    handleDateClick(info) {
        // The event might be fired after a touch pointerup without any jsEvent, or after a touch
        // taken over by another gesture (e.g. the swiper)
        if (!info.jsEvent || info.jsEvent.defaultPrevented || info.jsEvent.type === "touchcancel") {
            return;
        }
        if (!this.props.model.hasMultiCreate) {
            this.onDateClick(info);
        }
    }
    highlightEvent(event, className) {
        for (const el of this.fc().el.querySelectorAll(this.computeEventSelector(event))) {
            el.classList.add(className);
        }
    }
    mapRecordsToEvents() {
        const { records } = this.props.model.data;
        return Object.values(records).map((r) => this.convertRecordToEvent(r));
    }
    convertRecordToEvent(record) {
        return convertRecordToEvent(record);
    }
    getPopoverProps(record) {
        return {
            model: this.props.model,
            record,
            openRecord: () => this.props.editRecord(record),
            deleteRecord: () => this.props.deleteRecord(record),
        };
    }
    openPopover(target, record) {
        this.popover.open(target, this.getPopoverProps(record));
    }

    onClick(info) {
        this.openPopover(info.el, this.props.model.records[info.event.id]);
    }
    onDateClick(info) {
        this.props.createRecord(this.fcEventToRecord(info));
    }
    getDayCellClassNames(info) {
        const date = luxon.DateTime.fromJSDate(info.date).toISODate();
        if (this.props.model.unusualDays.includes(date)) {
            return ["o_calendar_disabled"];
        }
        return [];
    }
    onDblClick(info) {
        this.props.editRecord(this.props.model.records[info.event.id]);
    }
    onEventClick(info) {
        if (this.clickTimeoutId) {
            this.onDblClick(info);
            browser.clearTimeout(this.clickTimeoutId);
            this.clickTimeoutId = null;
        } else {
            this.clickTimeoutId = browser.setTimeout(() => {
                this.onClick(info);
                this.clickTimeoutId = null;
            }, 250);
        }
    }
    onEventContent(arg) {
        const { event } = arg;
        if (event.start && event.end) {
            const dateFmt = (date) => luxon.DateTime.fromJSDate(date).toFormat(this.timeFormat);
            arg.timeText = `${dateFmt(event.start)} - ${dateFmt(event.end)}`;
        }
        const record = this.props.model.records[event.id];
        if (record) {
            // This is needed in order to give the possibility to change the event template.
            const fragment = renderToFragment(this.constructor.eventTemplate, {
                ...record,
                startTime: this.getStartTime(record),
                endTime: this.getEndTime(record),
            });
            return { domNodes: fragment.children };
        }
        return true;
    }
    eventClassNames({ el, event, isStart, isEnd, isMirror, isDragging, view }) {
        const classesToAdd = [];
        classesToAdd.push("o_event");
        if (isStart) {
            classesToAdd.push("o_calendar_event_start");
        }
        if (isEnd) {
            classesToAdd.push("o_calendar_event_end");
        }
        if (isMirror) {
            classesToAdd.push("o_calendar_event_mirror");
        }
        if (isDragging) {
            classesToAdd.push("o_calendar_event_dragging", view.type);
        }
        const record = this.props.model.records[event.id];

        if (record) {
            if (typeof getColor(record.colorIndex) !== "string") {
                classesToAdd.push("o_calendar_color");
            }
            if (record.badgeColorClass) {
                classesToAdd.push(record.badgeColorClass);
            }

            if (record.isHatched) {
                classesToAdd.push("o_event_hatched");
            }
            if (record.isStriked) {
                classesToAdd.push("o_event_striked");
            }
            if (record.duration <= 0.25) {
                classesToAdd.push("o_event_oneliner");
            }
            if (DateTime.now() >= record.end) {
                classesToAdd.push("o_past_event");
            }

            if (!record.isAllDay && !record.isTimeHidden && record.isMonth) {
                classesToAdd.push("o_event_dot");
            } else if (record.isAllDay) {
                classesToAdd.push("o_event_allday");
            }
        }
        return classesToAdd;
    }
    eventInnerClassNames({ event }) {
        if (this.props.model.records[event.id]?.isMonth) {
            return "d-flex gap-1 text-truncate";
        }
    }
    onEventDidMount({ el, event }) {
        el.dataset.eventId = event.id;
        const record = this.props.model.records[event.id];
        if (record) {
            const bg = document.createElement("div");
            bg.classList.add("o_calendar_event_bg");
            el.appendChild(bg);
            el.style.setProperty("--o-calendar-color", getPaletteColor(record.colorIndex));
        }
    }
    async onSelect(info) {
        info.jsEvent.preventDefault();
        this.popover.close();
        await this.props.createRecord(this.fcEventToRecord(info));
        this.fc().unselect();
    }
    isSelectionAllowed(event) {
        return event.end.getDate() === event.start.getDate() || event.allDay;
    }
    onEventDragStop(info) {
        // the calendar may already be unmounted and jsEvent undefined when fullcalendar
        // interrupts the drag (e.g. swiping to another date while dragging on touch devices)
        this.ref()?.classList.remove("o_interacting", "o_grabbing");
        if (!this.uiService.isSmall) {
            const point = info.jsEvent?.changedTouches?.[0] ?? info.jsEvent;
            const x = point?.clientX;
            const y = point?.clientY;
            if (Number.isFinite(x) && Number.isFinite(y)) {
                const dropTarget = document.elementFromPoint(x, y);
                if (dropTarget && dropTarget.closest(".o_calendar_unschedule_zone")) {
                    info.event.remove();
                    this.props.model.unscheduleEvent(Number(info.event.id));
                }
            }
            this.props.model.bus.trigger("CALENDAR_EVENT_DRAG", { dragging: false });
        }
    }
    onEventDrop(info) {
        this.fc().unselect();
        let forceAllDay = false;
        // allDay should change if the event was dropped in an "allday" section
        // from a regular section or conversely. This ensures `allDay` fullcalendar events
        // that are not all_day in odoo keep their value when simply moved around.
        if (info.oldEvent.allDay !== info.event.allDay) {
            forceAllDay = true;
        }
        this.props.model.updateRecord(this.fcEventToRecord(info.event, forceAllDay)).catch((e) => {
            info.revert();
            throw e;
        });
    }
    onEventResize(info) {
        this.fc().unselect();
        this.props.model.updateRecord(this.fcEventToRecord(info.event)).catch((e) => {
            info.revert();
            throw e;
        });
    }
    async onEventScheduled(info) {
        const original = info.event;
        const date = DateTime.fromJSDate(original.start);
        const resId = Number(original.id);
        await this.props.model.scheduleEvent(resId, date);
        original.remove();
    }
    /**
     *
     * @param {object} event fullcalendar event
     * @param {boolean} forceAllDay if true, set the all_day to the value of allDay, otherwise keep the original record value
     * @returns {object} odoo record values
     */
    fcEventToRecord(event, forceAllDay = false) {
        const { id, date, start, end } = event;
        const res = {
            start: luxon.DateTime.fromJSDate(date || start),
            isAllDay: event.allDay,
        };
        if (end) {
            res.end = luxon.DateTime.fromJSDate(end);
        }
        const existingRecord = this.props.model.records[id];
        if (existingRecord) {
            res.id = existingRecord.id;
            res.isAllDay = forceAllDay ? event.allDay : existingRecord.isAllDay;
        }
        // allday fullcalendar events are start-inclusive but end-exclusive for the date (`[start, end[`)
        // whereas odoo is normally inclusive for both (`[start, end]`)
        // This means fullcalendar [2000-01-01, 2000-01-02[ is actually equivalent to odoo [2000-01-01, 2000-01-01]
        if (["week", "month"].includes(this.props.model.scale)) {
            // case where the event is only visually "allday"
            if (existingRecord && !res.isAllDay && event.allDay) {
                res.start = res.start?.set({
                    hour: existingRecord.start.hour,
                    minute: existingRecord.start.minute,
                });
                if (res.end && existingRecord.end) {
                    // exact opposite of the recordToEvent logic, for consistency
                    // original value -> fullcalendar value -> save value
                    // [X, 2000-01-01 16:00] -> [X, 2000-01-02[ -> [X, 2000-01-01 16:00]
                    // [X, 2000-01-02 00:00] -> [X, 2000-01-02[ -> [X, 2000-01-02 00:00]
                    // [X, 2000-01-02 00:01] -> [X, 2000-01-03[ -> [X, 2000-01-02 00:01]
                    if (
                        existingRecord.end.toMillis() !==
                        existingRecord.end.startOf("day").toMillis()
                    ) {
                        res.end = res.end.minus({ days: 1 });
                    }
                    res.end = res.end.set({
                        hour: existingRecord.end.hour,
                        minute: existingRecord.end.minute,
                    });
                }
            } else if (res.isAllDay && res.end) {
                res.end = res.end.minus({ days: 1 });
            }
        }
        return res;
    }
    onEventDragStart(info) {
        this.popover.close();
        this.props.cleanSquareSelection();
        this.fc().unselect();
        this.highlightEvent(info.event, "o_calendar_custom_highlight");
        this.ref().classList.add("o_interacting", "o_grabbing");
        if (!this.uiService.isSmall) {
            this.props.model.bus.trigger("CALENDAR_EVENT_DRAG", { dragging: true });
        }
    }
    onEventResizeStart(info) {
        this.props.cleanSquareSelection();
        this.fc().unselect();
        this.highlightEvent(info.event, "o_calendar_custom_highlight");
    }
    onEventLimitClick() {
        this.fc().unselect();
        return "popover";
    }

    getHeaderHtml({ date, inPopover }) {
        if (inPopover) {
            return true;
        }
        return {
            html: renderToString(this.constructor.headerTemplate, this.headerTemplateProps(date)),
        };
    }

    headerTemplateProps(date) {
        const scale = this.props.model.scale;
        // when rendering months, FullCalendar uses a date w/out tz
        // so use UTC instead of local tz when converting to DateTime
        const options = scale === "month" ? { zone: "UTC" } : {};
        const { weekdayShort, weekdayLong, day } = DateTime.fromJSDate(date, options);
        return {
            weekdayShort,
            weekdayLong,
            day,
            scale,
        };
    }
}
