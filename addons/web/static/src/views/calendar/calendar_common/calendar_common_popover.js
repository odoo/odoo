import { _t } from "@web/core/l10n/translation";
import { is24HourFormat } from "@web/core/l10n/time";
import { createElement, createTextNode } from "@web/core/utils/xml";
import { getFormattedDateSpan, getPaletteColor } from "@web/views/calendar/utils";
import { CARD_ATTRIBUTE } from "@web/views/card/card_arch_parser";
import { CardPopover } from "@web/views/card/card_popover/card_popover";

import { Component, t, useListener, useProps } from "@odoo/owl";

export class CalendarCommonPopover extends Component {
    static template = "web.CalendarCommonPopover";
    static components = { CardPopover };
    static defaultFooterButtonsTemplate = "web.CalendarCommonPopover.DefaultFooterButtons";

    props = useProps({
        close: t.function(),
        model: t.object(),
        record: t.object(),
        openRecord: t.function().optional(() => () => {}),
        deleteRecord: t.function().optional(() => () => {}),
    });

    setup() {
        this.time = null;
        this.timeDuration = null;
        this.date = null;
        this.dateDuration = null;

        useListener(
            window,
            "pointerdown",
            (e) => {
                if (
                    !e.target.closest(`.o_calendar_event[data-event-id="${this.props.record.id}"]`)
                ) {
                    e.preventDefault();
                }
            },
            { capture: true }
        );

        this.computeDateTimeAndDuration();
    }

    get resId() {
        return this.props.record.id;
    }

    get readonly() {
        return !this.props.model.canEdit;
    }

    get cardPopoverProps() {
        const { meta } = this.props.model;
        // the popover of an event in a CSS color takes the first color of the palette
        const color = getPaletteColor(this.props.record.colorIndex) || "var(--o-colors-0)";
        const { badgeColorClass = "" } = this.props.record;
        return {
            close: this.props.close,
            fields: meta.fields,
            resModel: this.props.model.resModel,
            resId: this.resId,
            popoverNode: meta.popoverNode,
            readonly: this.readonly,
            rootClass: `o_calendar_popover o_calendar_color ${badgeColorClass}`,
            rootStyle: `--o-calendar-color: ${color};`,
            context: meta.context,
            reloadOnClose: () => this.props.model.load(),
            openRecord: this.props.openRecord,
            getDefaultPopoverBody: () => this.getDefaultPopoverBody(),
        };
    }

    get title() {
        return this.props.record.title || "";
    }

    get isEventEditable() {
        return !this.readonly;
    }

    get isEventDeletable() {
        return this.props.model.canDelete;
    }

    get isEventViewable() {
        return true;
    }

    computeDateTimeAndDuration() {
        const record = this.props.record;
        if (!record) {
            return;
        }
        const { start, end } = record;
        const isSameDay = start.hasSame(end, "day");

        if (!record.isTimeHidden && !record.isAllDay && isSameDay) {
            this.time = this.formatTimeRange(start, end, is24HourFormat() ? "HH:mm" : "hh:mm a");
            this.timeDuration = this.formatTimeDuration(end.diff(start, ["hours", "minutes"]));
        }
        if (!this.props.model.isDateHidden) {
            this.date = this.formatDateRange(start, end);
            this.dateDuration = this.formatDateDuration(start, end);
        }
    }

    formatTimeRange(start, end, timeFormat) {
        return `${start.toFormat(timeFormat)} - ${end.toFormat(timeFormat)}`;
    }

    formatTimeDuration(duration) {
        const formatParts = [];
        if (duration.hours > 0) {
            const hourString = duration.hours === 1 ? _t("hour") : _t("hours");
            formatParts.push(`h '${hourString}'`);
        }
        if (duration.minutes > 0) {
            const minuteStr = duration.minutes === 1 ? _t("minute") : _t("minutes");
            formatParts.push(`m '${minuteStr}'`);
        }
        return duration.toFormat(formatParts.join(", "));
    }

    formatDateRange(start, end) {
        return getFormattedDateSpan(start, end);
    }

    formatDateDuration(start, end) {
        if (!this.props.record.isAllDay || start.hasSame(end, "day")) {
            return null;
        }
        return end
            .plus({ day: 1 })
            .diff(start, "days")
            .toFormat(`d '${_t("days")}'`);
    }

    getDefaultPopoverBody() {
        const items = [];
        const createDateItem = (icon, value, duration, filled = false) => {
            const item = createElement("div", { class: "d-flex gap-2" }, [
                createElement("i", {
                    class: `oi oi-fw${
                        filled ? " oi-filled" : ""
                    } flex-shrink-0 align-self-start text-muted lh-base`,
                    "data-icon": icon,
                }),
                createElement("span", { class: "fw-bold" }, [createTextNode(value)]),
            ]);
            if (duration) {
                item.append(
                    createTextNode(" "),
                    createElement("small", { class: "fw-bold" }, [createTextNode(duration)])
                );
            }
            return item;
        };
        if (this.date) {
            items.push(createDateItem("calendar_today", this.date, this.dateDuration, true));
        }
        if (this.time) {
            const duration = this.timeDuration && `(${this.timeDuration})`;
            items.push(createDateItem("schedule", this.time, duration));
        }
        // Retro-compatibility layer: generate a card template from the fields in the arch
        for (const fieldNode of Object.values(this.props.model.meta.popoverFieldNodes)) {
            if (["1", "True"].includes(fieldNode.invisible)) {
                items.push(createElement("field", { name: fieldNode.name, invisible: "1" }));
                continue;
            }
            const field = createElement("field", {
                name: fieldNode.name,
                options: JSON.stringify(fieldNode.options),
                widget: fieldNode.widget || fieldNode.type,
            });
            if (fieldNode.readonly) {
                field.setAttribute("readonly", fieldNode.readonly);
            }
            const children = [field];
            if (!fieldNode.options.noLabel && fieldNode.type !== "properties") {
                const label = fieldNode.options.icon
                    ? createElement("i", {
                          class: "oi oi-fw flex-shrink-0 align-self-start text-muted lh-base",
                          title: fieldNode.string,
                          "data-icon": fieldNode.options.icon,
                      })
                    : createElement("span", { class: "fw-bold" }, [
                          createTextNode(fieldNode.string),
                      ]);
                children.unshift(label);
            }
            const item = createElement("div", { class: "d-flex gap-2" }, children);
            if (fieldNode.invisible) {
                item.setAttribute("invisible", fieldNode.invisible);
            }
            items.push(item);
        }
        return createElement("t", { "t-name": CARD_ATTRIBUTE, class: "gap-3" }, items);
    }

    onEditEvent() {
        this.props.openRecord();
        this.props.close();
    }

    onDeleteEvent() {
        this.props.deleteRecord();
        this.props.close();
    }
}
