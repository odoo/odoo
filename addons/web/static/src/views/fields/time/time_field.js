import { t, useListener, useProps } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { range } from "@web/core/utils/numbers";
import { DurationField, durationField, durationFieldProps } from "../duration/duration_field";
import { formatTime } from "../formatters";
import { InvalidNumberError, parseFloatHour } from "../parsers";

const { DateTime } = luxon;

const PER_HOUR = { hours: 1, minutes: 60, seconds: 3600 };
const PICKER_RANGES = [range(24), range(60)];

export class TimeField extends DurationField {
    static template = "web.TimeField";
    static components = { Dropdown };
    props = useProps({
        ...durationFieldProps,
        allowEndOfDay: t.boolean().optional(false),
        utc: t.boolean().optional(false),
        showPicker: t.boolean().optional(false),
        anyMinute: t.boolean().optional(false),
    });
    pickerRanges = PICKER_RANGES;

    setup() {
        super.setup();
        this.picker = useDropdownState();
        this.pickerNavigation = {
            virtualFocus: true, // keep the focus in the input
            onUpdated: (navigator) => (this.navigator = navigator),
            hotkeys: {
                tab: false,
                "shift+tab": false,
                // the arrows change the value of the focused select
                ...(this.props.anyMinute && { arrowup: false, arrowdown: false }),
            },
        };
        useListener(this.numpadDecimalRef, "input", () => this.picker.close());
        useListener(this.numpadDecimalRef, "keydown", ({ key }) => {
            if (key === "Tab") {
                this.picker.close();
            }
        });
    }

    get pickerItems() {
        const items = new Map(
            [...range(0, 24, 0.25), this.toHours(this.value) || 0]
                .sort((a, b) => a - b)
                .map((hour) => {
                    const label = formatTime(hour, this.props);
                    return [label, { label, onSelected: () => this.onTimePicked(hour) }];
                })
        );
        return [...items.values()];
    }

    /** The hour and the minute to select in the picker. */
    get pickedTime() {
        const minutes = Math.round(this.toHours(this.value) * 60);
        return [Math.floor(minutes / 60) % 24, minutes % 60];
    }

    /**
     * Converts a UTC time to the timezone of the user (sign = 1), or back (sign = -1).
     * It has no date, so today's offset is used.
     */
    convert(hours, sign) {
        if (!this.props.utc) {
            return hours;
        }
        const offset = DateTime.now().setZone(user.tz || "default").offset / 60;
        const converted = (hours + sign * offset) % 24;
        return converted < 0 ? converted + 24 : converted;
    }

    toHours(value) {
        return value === false ? value : this.convert(value / PER_HOUR[this.props.unit], 1);
    }

    parseValue(value) {
        if (/^\s*[-+*/]\s*=/.test(value)) {
            // "+=1h" is applied by the model to each edited record, so its result has to be a
            // time of day for all of them: the other records of a multi-edit wrap around
            // midnight, except 24:00 when it ends the day
            const operation = super.parseValue(value);
            const day = 24 * PER_HOUR[this.props.unit];
            const keepEndOfDay = this.props.allowEndOfDay && !this.props.utc;
            const compute = operation.compute.bind(operation);
            operation.compute = (v) => {
                const result = compute(v);
                return keepEndOfDay && result === day ? result : ((result % day) + day) % day;
            };
            if (!this.props.utc) {
                // the edited one is refused instead, as a time typed out of the day
                const hours = compute(this.value) / PER_HOUR[this.props.unit];
                if (!(hours >= 0 && (hours < 24 || (keepEndOfDay && hours === 24)))) {
                    throw new InvalidNumberError(`"${value}" is not a correct time`);
                }
            }
            return operation;
        }
        return this.convert(parseFloatHour(value, this.props), -1) * PER_HOUR[this.props.unit];
    }

    formatValue(value) {
        return formatTime(this.toHours(value), this.props);
    }

    onPickerOpened() {
        if (!this.navigator?.items.length) {
            return;
        }
        const index = this.pickerItems.findIndex(({ label }) => label === this.formattedValue);
        this.navigator.items[index]?.setActive();
    }

    onSelectChange(ev) {
        const [hour, minute] = [...ev.currentTarget.querySelectorAll("select")].map((select) =>
            Number(select.value)
        );
        this.onTimePicked(hour + minute / 60);
    }

    onTimePicked(hours) {
        this.numpadDecimalRef().value = formatTime(hours, this.props);
        this.props.record.update({
            [this.props.name]: this.convert(hours, -1) * PER_HOUR[this.props.unit],
        });
    }
}

export const timeField = {
    ...durationField,
    component: TimeField,
    displayName: _t("Time"),
    supportedOptions: [
        ...durationField.supportedOptions.filter((o) => ["show_seconds", "unit"].includes(o.name)),
        { label: _t("Allow 24:00"), name: "allow_end_of_day", type: "boolean" },
        { label: _t("Stored in UTC"), name: "utc", type: "boolean" },
        { label: _t("Show time picker"), name: "show_picker", type: "boolean" },
        { label: _t("Pick any minute"), name: "any_minute", type: "boolean" },
    ],
    extractProps: ({ options }) => ({
        ...durationField.extractProps({ options }),
        allowEndOfDay: Boolean(options.allow_end_of_day),
        utc: Boolean(options.utc),
        showPicker: Boolean(options.show_picker),
        anyMinute: Boolean(options.any_minute),
    }),
};

registry.category("fields").add("time", timeField);
