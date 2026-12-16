import { useLayoutEffect, useRef } from "@web/owl2/utils";
import { browser } from "@web/core/browser/browser";
import { getLocalYearAndWeek } from "@web/core/l10n/dates";
import { localization } from "@web/core/l10n/localization";
import { is24HourFormat } from "@web/core/l10n/time";
import { useBus } from "@web/core/utils/hooks";
import { renderToFragment, renderToString } from "@web/core/utils/render";
import { useDebounced } from "@web/core/utils/timing";
import { makeWeekColumn } from "@web/views/calendar/calendar_common/calendar_common_week_column";
import { CalendarCommonPopover } from "@web/views/calendar/calendar_common/calendar_common_popover";
import { convertRecordToEvent, getColor } from "@web/views/calendar/utils";
import { useCalendarPopover } from "@web/views/calendar/hooks/calendar_popover_hook";
import { useFullCalendar } from "@web/views/calendar/hooks/full_calendar_hook";
import { useSquareSelection } from "@web/views/calendar/hooks/square_selection_hook";
import { TOUCH_SELECTION_THRESHOLD } from "@web/views/utils";

import { Component } from "@odoo/owl";

const SCALE_TO_FC_VIEW = {
    day: "timeGridDay",
    week: "timeGridWeek",
    month: "dayGridMonth",
};
const SCALE_TO_HEADER_FORMAT = {
    day: "DDD",
    week: "EEE d",
    month: "EEEE",
};
const SHORT_SCALE_TO_HEADER_FORMAT = {
    ...SCALE_TO_HEADER_FORMAT,
    day: "D",
    month: "EEE",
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
    static props = {
        model: Object,
        initialDate: Object,
        isDisabled: { type: Boolean, optional: true },
        isWeekendVisible: { type: Boolean, optional: true },
        createRecord: Function,
        editRecord: Function,
        deleteRecord: Function,
        setDate: { type: Function, optional: true },
        callbackRecorder: Object,
        onSquareSelection: Function,
        cleanSquareSelection: Function,
    };

    setup() {
        this.fc = useFullCalendar(
            "fullCalendar",
            this.props.isDisabled ? this.disabledOptions : this.interactiveOptions
        );
        this.clickTimeoutId = null;
        this.popover = useCalendarPopover(this.constructor.components.Popover);
        this.timeFormat = is24HourFormat() ? "HH:mm" : "hh:mm a";
        this.dayHeaderListeners = {};
        useBus(this.props.model.bus, "SCROLL_TO_CURRENT_HOUR", () =>
            this.fc.api.scrollToTime(`${luxon.DateTime.local().hour - 2}:00:00`)
        );

        const fullCalendarRenderDebounced = useDebounced(() => this.fc.api.updateSize(), 100, {
            immediate: true,
            trailing: true,
        });
        const fullCalendarResizeObserver = new ResizeObserver(fullCalendarRenderDebounced);
        useLayoutEffect(
            (el) => {
                fullCalendarResizeObserver.observe(el);
                return () => fullCalendarResizeObserver.unobserve(el);
            },
            () => [this.fc.el]
        );

        this.ref = useRef("fullCalendar");
        useSquareSelection();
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
            eventClick: this.onEventClick,
            eventDragStart: this.onEventDragStart,
            eventDragStop: this.onEventDragStop,
            eventDrop: this.onEventDrop,
            eventClassNames: this.eventClassNames,
            eventDidMount: this.onEventDidMount,
            eventContent: this.onEventContent,
            eventReceive: this.onEventScheduled,
            eventResizableFromStart: true,
            eventResize: this.onEventResize,
            eventResizeStart: this.onEventResizeStart,
            longPressDelay: TOUCH_SELECTION_THRESHOLD,
            moreLinkClick: this.onEventLimitClick,
            select: this.onSelect,
            selectAllow: this.isSelectionAllowed,
            selectMinDistance: 5, // needed to not trigger select when click
            selectMirror: true,
            selectable: !this.props.model.hasMultiCreate && this.props.model.canCreate,
            unselectAuto: false,
        };
    }

    get options() {
        return {
            allDaySlot: true,
            allDayContent: "",
            dayHeaderFormat: this.env.isSmall
                ? SHORT_SCALE_TO_HEADER_FORMAT[this.props.model.scale]
                : SCALE_TO_HEADER_FORMAT[this.props.model.scale],
            dayHeaderDidMount: this.onDayHeaderDidMount,
            dayHeaderWillUnmount: this.onDayHeaderWillUnmount,
            dateClick: this.handleDateClick,
            dayCellClassNames: this.getDayCellClassNames,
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
            nowIndicatorContent: {
                html: `
                    <div class="o_calendar_time_indicator_now"></div>
                `,
            },
            showNonCurrentDates: this.props.model.monthOverflow,
            slotLabelFormat: is24HourFormat() ? HOUR_FORMATS[24] : HOUR_FORMATS[12],
            snapDuration: { minutes: 15 },
            timeZone: luxon.Settings.defaultZone.name,
            weekNumberFormat: {
                week: this.props.model.scale === "month" || this.env.isSmall ? "numeric" : "long",
            },
            weekends: this.props.isWeekendVisible,
            weekNumberCalculation: getWeekNumber,
            weekNumbers: true,
            dayHeaderContent: this.getHeaderHtml,
            eventDisplay: "block", // Restore old render in daygrid view for single-day timed events
            eventTimeFormat: is24HourFormat() ? HOUR_FORMATS[24] : HOUR_FORMATS[12],
            viewDidMount: this.viewDidMount,
            moreLinkDidMount: this.wrapMoreLink,
            fixedWeekCount: false,
        };
    }

    get customOptions() {
        return {
            weekNumbersWithinDays: !this.env.isSmall,
        };
    }

    viewDidMount({ el, view }) {
        const showWeek = view.calendar.currentData.options.weekNumbers;
        const weekText = view.calendar.currentData.options.weekText;
        const weekColumn = !this.customOptions.weekNumbersWithinDays;
        if (showWeek && weekColumn) {
            makeWeekColumn({ el, weekText });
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
        if (!info.jsEvent || info.jsEvent.defaultPrevented) {
            // The event might be fired after a touch pointerup without any jsEvent
            return;
        }
        if (!this.props.model.hasMultiCreate) {
            this.onDateClick(info);
        }
    }
    highlightEvent(event, className) {
        for (const el of this.fc.api.el.querySelectorAll(this.computeEventSelector(event))) {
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
            record,
            model: this.props.model,
            createRecord: this.props.createRecord,
            deleteRecord: this.props.deleteRecord,
            editRecord: this.props.editRecord,
        };
    }
    openPopover(target, record) {
        const color = getColor(record.colorIndex);
        this.popover.open(
            target,
            this.getPopoverProps(record),
            `o_cw_popover card o_calendar_color_${typeof color === "number" ? color : 0}`
        );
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
    eventClassNames({ el, event }) {
        const classesToAdd = [];
        classesToAdd.push("o_event");
        const record = this.props.model.records[event.id];

        if (record) {
            const color = getColor(record.colorIndex);
            if (typeof color === "number") {
                classesToAdd.push(`o_calendar_color_${color}`);
            } else if (typeof color !== "string") {
                classesToAdd.push("o_calendar_color_0");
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
    onEventDidMount({ el, event }) {
        el.dataset.eventId = event.id;
        const record = this.props.model.records[event.id];

        if (record) {
            if (record.isMonth) {
                el.querySelector(".fc-event-main").classList.add(
                    "d-flex",
                    "gap-1",
                    "text-truncate"
                );
            }
            const color = getColor(record.colorIndex);
            if (typeof color === "string") {
                el.style.backgroundColor = color;
            }

            if (!el.classList.contains("fc-bg")) {
                const bg = document.createElement("div");
                bg.classList.add("fc-bg");
                el.appendChild(bg);
            }
        }
    }
    async onSelect(info) {
        info.jsEvent.preventDefault();
        this.popover.close();
        await this.props.createRecord(this.fcEventToRecord(info));
        this.fc.api.unselect();
    }
    isSelectionAllowed(event) {
        return event.end.getDate() === event.start.getDate() || event.allDay;
    }
    onEventDragStop(info) {
        // the calendar may already be unmounted and jsEvent undefined when fullcalendar
        // interrupts the drag (e.g. swiping to another date while dragging on touch devices)
        this.ref.el?.classList.remove("o_interacting", "o_grabbing");
        if (!this.env.isSmall) {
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
        this.fc.api.unselect();
        let forceAllDay = false;
        // allDay should change if the event was dropped in an "allday" section
        // from a regular section or conversely. This ensures `allDay` fullcalendar events
        // that are not all_day in odoo keep their value when simply moved around.
        if (info.oldEvent.allDay !== info.event.allDay) {
            forceAllDay = true;
        }
        this.props.model
            .updateRecord(this.fcEventToRecord(info.event, forceAllDay))
            .catch((e) => {
                info.revert();
                throw e;
            });
    }
    onEventResize(info) {
        this.fc.api.unselect();
        this.props.model
            .updateRecord(this.fcEventToRecord(info.event))
            .catch((e) => {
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
                    if (existingRecord.end.toMillis() !== existingRecord.end.startOf("day").toMillis()) {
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
        info.el.classList.add(info.view.type);
        this.fc.api.unselect();
        this.highlightEvent(info.event, "o_cw_custom_highlight");
        this.ref.el.classList.add("o_interacting", "o_grabbing");
        if (!this.env.isSmall) {
            this.props.model.bus.trigger("CALENDAR_EVENT_DRAG", { dragging: true });
        }
    }
    onEventResizeStart(info) {
        this.props.cleanSquareSelection();
        this.fc.api.unselect();
        this.highlightEvent(info.event, "o_cw_custom_highlight");
    }
    onEventLimitClick() {
        this.fc.api.unselect();
        return "popover";
    }
    onWindowResize() {
        this.updateSize();
    }

    getHeaderHtml({ date }) {
        return {
            html: renderToString(this.constructor.headerTemplate, this.headerTemplateProps(date)),
        };
    }

    headerTemplateProps(date) {
        const scale = this.props.model.scale;
        // when rendering months, FullCalendar uses a date w/out tz
        // so use UTC instead of local tz when converting to DateTime
        const options = scale === "month" ? { zone: "UTC" } : {};
        const { weekdayShort, weekdayLong, day } = DateTime.fromJSDate(date, options).plus({ hour: 1 });
        return {
            weekdayShort,
            weekdayLong,
            day,
            scale,
        };
    }

    wrapMoreLink({ el }) {
        const wrapper = document.createElement("div");
        wrapper.classList.add("fc-more-cell");
        el.parentNode.insertBefore(wrapper, el);
        wrapper.appendChild(el);
    }
}
