import { useLayoutEffect } from "@web/owl2/utils";
import {
    Component,
    computed,
    effect,
    proxy,
    signal,
    t,
    untrack,
    useProps,
    useEffect,
    useListener,
} from "@odoo/owl";
import { useDateTimePicker } from "@web/core/datetime/datetime_picker_hook";
import { areDatesEqual, deserializeDate, deserializeDateTime, today } from "@web/core/l10n/dates";
import { localization } from "@web/core/l10n/localization";
import { _t } from "@web/core/l10n/translation";
import { Time } from "@web/core/l10n/time";
import { evaluateBooleanExpr } from "@web/core/py_js/py";
import { registry } from "@web/core/registry";
import { TimePicker } from "@web/core/time_picker/time_picker";
import { ensureArray } from "@web/core/utils/arrays";
import { FIELD_WIDTHS } from "@web/views/list/column_width_hook";
import {
    formatDate,
    formatDateTime,
    getDateWarningMessage,
    getDateWarningTooltip,
    hasDateWarning,
} from "../formatters";
import { standardFieldProps } from "../standard_field_props";
import { DateTimeOperation } from "@web/model/relational_model/operation";

const { DateTime } = luxon;

/**
 * @typedef {import("luxon").DateTime} DateTime
 *
 * @typedef {import("../standard_field_props").StandardFieldProps & {
 *  endDateField?: string;
 *  maxDate?: string;
 *  minDate?: string;
 *  placeholder?: string;
 *  required?: boolean;
 *  rounding?: number;
 *  startDateField?: string;
 *  showSeconds?: boolean;
 *  showTime?: false | "in-picker" | "inline";
 *  numeric?: boolean;
 *  minPrecision?: string;
 *  maxPrecision?: string;
 *  warning?: string;
 * }} DateTimeFieldProps
 *
 * @typedef {import("@web/core/datetime/datetime_picker").DateTimePickerProps} DateTimePickerProps
 */

export const dateTimeFieldProps = {
    ...standardFieldProps,
    endDateField: t.string().optional(),
    maxDate: t.string().optional(),
    minDate: t.string().optional(),
    alwaysRange: t.boolean().optional(),
    placeholder: t.string().optional(),
    required: t.boolean().optional(),
    rounding: t.number().optional(),
    startDateField: t.string().optional(),
    numeric: t.boolean().optional(false),
    showSeconds: t.boolean().optional(false),
    showTime: t.selection([false, "in-picker", "inline"]).optional("in-picker"),
    minPrecision: t.selection(["days", "months", "years", "decades"]).optional(),
    maxPrecision: t.selection(["days", "months", "years", "decades"]).optional(),
    warning: t.selection(["none", "future", "past"]).optional(),
};

function withUntrack(fn) {
    return (...args) => untrack(() => fn(...args));
}

/** @extends {Component<DateTimeFieldProps>} */
export class DateTimeField extends Component {
    props = useProps(dateTimeFieldProps);

    static template = "web.DateTimeField";
    static components = { TimePicker };

    rootRef = signal.ref();
    startDateRef = signal.ref();
    endDateRef = signal.ref();
    timePickerRefs = [signal.ref(), signal.ref()];
    timePickerTabIndex = signal(0);

    warnings = computed(() =>
        this.values.map((val) => hasDateWarning(val, this.field.type, this.props.warning))
    );
    warningMessage = computed(() => getDateWarningMessage(this.props.warning));

    showWeekday = signal(false);
    showTime = computed(() => this.props.showTime);
    showSeconds = computed(() => this.showTime() && this.props.showSeconds);

    isSameDateRange = computed(() => {
        const [start, end] = this.values;
        return this.endDateField && start && end && start.hasSame(end, "day");
    });

    isTimeInline = computed(() => this.field.type === "datetime" && this.showTime() === "inline");
    timeRounding = computed(() => {
        if (!isNaN(this.props.rounding)) {
            return this.props.rounding;
        }
        return this.showSeconds() ? 0 : 5;
    });

    timeFields = (() => {
        const thisNames = ["startDateField", "endDateField"];
        const fieldNames = computed(() => thisNames.map((thisname) => this[thisname]));
        const recordValues = computed(() =>
            fieldNames().map((fname) => (fname ? this.props.record.data[fname] : undefined))
        );
        const timeValues = computed(() =>
            fieldNames().map((fname, index) =>
                fname ? Time.from(recordValues()[index]) : undefined
            )
        );
        const timesEqual = (t1, t2) => t1 && t1.equals(t2, this.showSeconds());

        const setValues = withUntrack((vals) => {
            const data = {};
            const currentVals = recordValues();
            fieldNames().forEach((fname, index) => {
                if (!fname) {
                    return;
                }
                const time = vals[fname];
                if (!time) {
                    return;
                }
                const date = currentVals[index] || DateTime.local().startOf("day");
                data[fname] = date.set(time.toObject());
            });
            this.props.record.update(data);
        });
        return thisNames.map((thisname, index) => {
            const fieldName = () => fieldNames()[index];
            const field = computed(() => timeValues()[index], {
                set: (val) => setValues({ [fieldName()]: val }),
                equals: timesEqual,
            });
            field.fieldName = fieldName;
            return field;
        });
    })();

    dateTimeInputStyle = computed(() => {
        if (!this.isTimeInline()) {
            return {};
        }
        let width = Math.max(FIELD_WIDTHS.date, FIELD_WIDTHS.numeric_date, -1);
        width = width > 0 ? `${width}px` : undefined;
        return { width };
    });

    //-------------------------------------------------------------------------
    // Getters
    //-------------------------------------------------------------------------

    get endDateField() {
        return this.relatedField ? this.props.endDateField || this.props.name : null;
    }

    get field() {
        return this.props.record.fields[this.props.name];
    }

    get relatedField() {
        return this.props.startDateField || this.props.endDateField;
    }

    get startDateField() {
        return this.props.startDateField || this.props.name;
    }

    get values() {
        return ensureArray(this.state.value);
    }

    //-------------------------------------------------------------------------
    // Lifecycle
    //-------------------------------------------------------------------------

    setup() {
        const getPickerProps = () => this.getPickerProps();
        const dateTimePicker = useDateTimePicker({
            target: this.rootRef,
            inputRefs: [this.startDateRef, this.endDateRef],
            showSeconds: this.showSeconds(),
            get pickerProps() {
                return getPickerProps();
            },
            onChange: () => {
                this.state.range = this.isRange(this.state.value);
            },
            onWillParseValues: (values) => {
                const parsedValues = values.map((value) => DateTimeOperation.parse(value));
                const toUpdate = {};
                if (parsedValues[0]) {
                    toUpdate[this.startDateField] = parsedValues[0];
                }
                if (parsedValues[1]) {
                    toUpdate[this.endDateField] = parsedValues[1];
                }
                if (Object.keys(toUpdate).length) {
                    this.props.record.update(toUpdate);
                    return true;
                }
                return false;
            },
            onClose: () => {
                this.picker.activeInput = "";
            },
            onApply: async () => {
                const toUpdate = {};
                let values = ensureArray(this.state.value);
                if (this.isTimeInline()) {
                    values = this.withRecordTime(values);
                }

                if (values.length > 1) {
                    [toUpdate[this.startDateField], toUpdate[this.endDateField]] = values;
                } else {
                    toUpdate[this.props.name] = values[0];
                }
                // If startDateField or endDateField are not set, delete unchanged fields
                for (const fieldName in toUpdate) {
                    if (areDatesEqual(toUpdate[fieldName], this.props.record.data[fieldName])) {
                        delete toUpdate[fieldName];
                    }
                }

                if (Object.keys(toUpdate).length) {
                    await this.props.record.update(toUpdate);
                }
            },
        });
        // Subscribes to changes made on the picker state
        this.state = proxy(dateTimePicker.state);
        this.picker = proxy({ activeInput: "" });
        this.openPicker = dateTimePicker.open.bind(dateTimePicker);
        this.isPickerOpen = dateTimePicker.isOpen.bind(dateTimePicker);

        useLayoutEffect(
            () => {
                [this.startDateRef, this.endDateRef].forEach((ref, index) => {
                    const el = ref();
                    if (el?.getAttribute("data-field") === this.picker.activeInput) {
                        el.focus();
                        // openPickerOnNextPatch is set in the template on pointerdown on the button
                        if (this.openPickerOnNextPatch) {
                            this.openPicker(index);
                            this.openPickerOnNextPatch = false;
                        }
                    }
                });
            },
            () => [
                untrack(this.startDateRef)?.tagName,
                untrack(this.endDateRef)?.tagName,
                this.picker.activeInput,
            ]
        );

        useLayoutEffect(
            () =>
                effect(() => {
                    this.state.value = this.getRecordValue();
                }),
            () => []
        );

        useEffect(() => this.triggerIsDirty());

        const onFocus = () => dateTimePicker.close();
        this.timePickerRefs.forEach((sig) => {
            useListener(sig, "focusin", onFocus);
        });
    }

    //-------------------------------------------------------------------------
    // Methods
    //-------------------------------------------------------------------------

    getPickerProps() {
        const value = this.getRecordValue();
        /** @type {DateTimePickerProps} */
        const pickerProps = {
            value,
            type: this.isTimeInline() ? "date" : this.field.type,
            range: this.isRange(value),
            showRangeToggler:
                this.relatedField && !this.isRequired(this.relatedField) && !this.props.alwaysRange,
            onToggleRange: this.onToggleRange.bind(this),
        };
        if (this.props.maxDate) {
            pickerProps.maxDate = this.parseLimitDate(this.props.maxDate);
        }
        if (this.props.minDate) {
            pickerProps.minDate = this.parseLimitDate(this.props.minDate);
        }
        pickerProps.rounding = this.timeRounding();
        if (this.props.maxPrecision) {
            pickerProps.maxPrecision = this.props.maxPrecision;
        }
        if (this.props.minPrecision) {
            pickerProps.minPrecision = this.props.minPrecision;
        }
        return pickerProps;
    }

    /**
     * Returns the placeholder for the input of the given fieldName. If a placeholder has been given
     * in props, we want to always display that placeholder (on both inputs if any). If no
     * placeholder has been given, we display a technical placeholder, which is the localized date
     * or datetime format, on the focused input only. This prevent from displaying a bunch of
     * technical placeholders.
     *
     * @param {string} [fieldName]
     * @returns string
     */
    getPlaceholder(fieldName) {
        if (this.props.placeholder) {
            return this.props.placeholder;
        }
        if (this.picker.activeInput === fieldName) {
            let placeholder = localization.dateFormat.toLowerCase();
            // we purposely avoid using the dateTimeFormat because we don't want to see the `a`
            // token (which stands for AM/PM)
            if (this.field.type === "datetime" && !this.isTimeInline()) {
                placeholder += " hh:mm";
            }
            return placeholder;
        }
        return "";
    }

    onToggleRange() {
        this.state.range = !this.state.range;

        if (this.state.range) {
            let values = this.values;
            const optionalFieldIndex = values[0] ? 1 : 0;

            if (!values[0] && !values[1]) {
                values = [DateTime.local(), DateTime.local()];
            }
            values[optionalFieldIndex] = optionalFieldIndex
                ? values[0].plus({ hours: 1 })
                : values[1].minus({ hours: 1 });

            this.state.focusedDateIndex = 0;
            this.state.value = values;
        } else {
            const mainFieldIndex = this.props.name === this.startDateField ? 0 : 1;

            this.state.focusedDateIndex = mainFieldIndex;
            this.state.value[mainFieldIndex ? 0 : 1] = false;
        }
    }

    /**
     * @param {number} valueIndex
     * @param {boolean} [numeric=this.props.numeric]
     * @returns formatted date string
     */
    getFormattedValue(valueIndex, numeric = this.props.numeric) {
        const values = this.values;
        const value = values[valueIndex];
        if (!value) {
            return "";
        }
        if (this.field.type === "date" || (this.isTimeInline() && !this.props.readonly)) {
            return formatDate(value, { numeric, showWeekday: this.showWeekday() });
        } else {
            const showSeconds = this.showSeconds();
            // Inline time is displayed in its own input when editable
            const showTime = this.showTime();
            const showDate = !showTime || valueIndex !== 1 || !this.isSameDateRange();
            return formatDateTime(value, {
                numeric,
                showSeconds,
                showTime,
                showDate,
                showWeekday: showDate && this.showWeekday(),
            });
        }
    }

    /**
     * @returns {DateTimePickerProps["value"]}
     */
    getRecordValue() {
        if (this.relatedField) {
            return [
                this.props.record.data[this.startDateField],
                this.props.record.data[this.endDateField],
            ];
        } else {
            return this.props.record.data[this.props.name];
        }
    }

    /**
     * @param {number} index
     */
    hasWarning(index) {
        return this.warnings()[index];
    }

    /**
     * @param {number} index
     */
    getWarningMessage(index) {
        return this.hasWarning(index) ? this.warningMessage() : "";
    }

    /**
     * @param {number} index
     */
    getTooltip(index) {
        const formattedValue = this.getFormattedValue(index, true);
        return this.hasWarning(index)
            ? getDateWarningTooltip(formattedValue, this.props.warning)
            : formattedValue;
    }

    /**
     * @param {string} fieldName
     */
    isEmpty(fieldName) {
        return fieldName === this.startDateField ? !this.values[0] : !this.values[1];
    }

    /**
     * @param {DateTimePickerProps["value"]} value
     * @returns {boolean}
     */
    isRange(value) {
        if (!this.relatedField) {
            return false;
        }
        return (
            this.props.alwaysRange ||
            this.isRequired(this.relatedField) ||
            ensureArray(value).filter(Boolean).length === 2
        );
    }

    /**
     * @param {string} fieldName
     * @returns {boolean}
     */
    isRequired(fieldName) {
        return evaluateBooleanExpr(
            this.props.record.activeFields[fieldName].required,
            this.props.record.evalContextWithVirtualIds
        );
    }

    /**
     * @param {string} value
     */
    parseLimitDate(value) {
        if (value === "today") {
            return value;
        }
        return this.field.type === "date" ? deserializeDate(value) : deserializeDateTime(value);
    }

    /**
     * @return {boolean}
     */
    shouldShowSeparator() {
        if (this.props.readonly) {
            const hasStart = !this.isEmpty(this.startDateField);
            const hasEnd = !this.isEmpty(this.endDateField);
            return (
                (this.props.alwaysRange && (hasStart || hasEnd)) ||
                (this.state.range && (this.props.required || (hasStart && hasEnd)))
            );
        }
        return (
            this.props.alwaysRange ||
            (this.state.range && this.props.required) ||
            (Boolean(this.endDateField) &&
                this.showInputs()[this.endDateField] &&
                (!this.isEmpty(this.startDateField) || !this.isEmpty(this.endDateField)))
        );
    }

    showInputs = computed(() => {
        const mainFieldName = this.props.name;
        const isRange = this.isRange(this.values);
        const fields = [this.startDateField, this.endDateField];
        return Object.fromEntries(
            fields.flatMap((fname, index) => {
                if (!fname) {
                    return [];
                }
                const isMainField = fname === mainFieldName;
                let showInput = isRange || this.isRequired(fname) || !this.isEmpty(fname);
                if (index === 0) {
                    showInput = showInput || isMainField;
                } else {
                    showInput = showInput || (this.isEmpty(fields[0]) && isMainField);
                }
                return [[fname, showInput]];
            })
        );
    });

    /**
     * The given props are used to compute the current value and compare it to
     * the state handled by the datetime hook.
     *
     * @param {boolean} [isDirty]
     */
    triggerIsDirty(isDirty) {
        this.props.record.model.bus.trigger(
            "FIELD_IS_DIRTY",
            isDirty ?? !areDatesEqual(this.getRecordValue(), this.state.value)
        );
    }

    /**
     * Restores the time of the current record value(s) on the given value(s),
     * as the picker only handles the date part when the time is inline.
     *
     * @param {DateTimePickerProps["value"]} value
     * @returns {DateTimePickerProps["value"]}
     */
    withRecordTime(value) {
        const recordValues = ensureArray(this.getRecordValue());
        return ensureArray(value).map((val, index) => {
            const recordValue = recordValues[index];
            if (!val || !recordValue) {
                return val;
            }
            const { hour, minute, second } = recordValue;
            return val.set({ hour, minute, second });
        });
    }

    //-------------------------------------------------------------------------
    // Handlers
    //-------------------------------------------------------------------------

    onInput() {
        this.triggerIsDirty(true);
    }

    onInputBlured() {
        this.triggerIsDirty();
        if (!this.isPickerOpen()) {
            this.picker.activeInput = "";
        }
    }
}

const START_DATE_FIELD_OPTION = "start_date_field";
const END_DATE_FIELD_OPTION = "end_date_field";

export const dateField = {
    component: DateTimeField,
    displayName: _t("Date"),
    supportedOptions: [
        {
            label: _t("Earliest accepted date"),
            name: "min_date",
            type: "string",
            help: _t(`ISO-formatted date (e.g. "2018-12-31") or "%s".`, "today"),
        },
        {
            label: _t("Latest accepted date"),
            name: "max_date",
            type: "string",
            help: _t(`ISO-formatted date (e.g. "2018-12-31") or "%s".`, "today"),
        },
        {
            label: _t("Minimal precision"),
            name: "min_precision",
            type: "selection",
            help: _t(
                `Choose which minimal precision (days, months, ...) you want in the datetime picker.`
            ),
            choices: [
                { label: _t("Days"), value: "days" },
                { label: _t("Months"), value: "months" },
                { label: _t("Years"), value: "years" },
                { label: _t("Decades"), value: "decades" },
            ],
        },
        {
            label: _t("Maximal precision"),
            name: "max_precision",
            type: "selection",
            help: _t(
                `Choose which maximal precision (days, months, ...) you want in the datetime picker.`
            ),
            choices: [
                { label: _t("Days"), value: "days" },
                { label: _t("Months"), value: "months" },
                { label: _t("Years"), value: "years" },
                { label: _t("Decades"), value: "decades" },
            ],
        },
        {
            label: _t("Date Format"),
            name: "numeric",
            type: "selection",
            help: _t("Displays the date either in 31/01/%(year)s or in Jan 31, %(year)s", {
                year: today().year,
            }),
            placeholder: _t("Jan 31, %s", today().year),
            choices: [
                { label: _t("Jan 31, %s", today().year), value: false },
                { label: _t("31/01/%s", today().year), value: true },
            ],
        },
        {
            label: _t("Warning"),
            name: "warning",
            type: "selection",
            help: _t(`Displays a warning icon for dates in the future or in the past.`),
            default: "none",
            choices: [
                { label: _t("No warning"), value: "none" },
                { label: _t("Future date"), value: "future" },
                { label: _t("Past date"), value: "past" },
            ],
        },
        {
            label: _t("Dynamic Placeholder"),
            name: "placeholder_field",
            type: "field",
            availableTypes: ["date", "char"],
        },
    ],
    supportedTypes: ["date"],
    extractProps: ({ options, placeholder }, dynamicInfo) => ({
        endDateField: options[END_DATE_FIELD_OPTION],
        maxDate: options.max_date,
        minDate: options.min_date,
        alwaysRange: Boolean(options.always_range),
        placeholder,
        required: dynamicInfo.required,
        rounding: options.rounding && parseInt(options.rounding, 10),
        startDateField: options[START_DATE_FIELD_OPTION],
        numeric: options.numeric,
        minPrecision: options.min_precision,
        maxPrecision: options.max_precision,
        warning: options.warning ?? "none",
    }),
    listViewWidth: ({ options }) =>
        options.numeric ? FIELD_WIDTHS.numeric_date : FIELD_WIDTHS.date,
    fieldDependencies: ({ type, attrs, options }) => {
        const deps = [];
        if (options[START_DATE_FIELD_OPTION]) {
            deps.push({
                name: options[START_DATE_FIELD_OPTION],
                type,
                readonly: attrs.readonly || false,
            });
            if (options[END_DATE_FIELD_OPTION]) {
                console.warn(
                    `A field cannot have both ${START_DATE_FIELD_OPTION} and ${END_DATE_FIELD_OPTION} options at the same time`
                );
            }
        } else if (options[END_DATE_FIELD_OPTION]) {
            deps.push({
                name: options[END_DATE_FIELD_OPTION],
                type,
                readonly: attrs.readonly || false,
            });
        }
        return deps;
    },
};

export const dateTimeField = {
    ...dateField,
    displayName: _t("Date & Time"),
    supportedOptions: [
        ...dateField.supportedOptions.filter((o) => o.name !== "placeholder_field"),
        {
            label: _t("Time interval"),
            name: "rounding",
            type: "number",
            default: 5,
            help: _t(
                `Control the number of minutes in the time selection. E.g. set it to 15 to work in quarters.`
            ),
        },
        {
            label: _t("Show time"),
            name: "show_time",
            type: "selection",
            choices: [
                { label: _t("In picker"), value: "in-picker" },
                { label: _t("Inline"), value: "inline" },
                { label: _t("Hidden"), value: false },
            ],
            default: "in-picker",
            help: _t(`How the time value is displayed`),
        },
        {
            label: _t("Show seconds"),
            name: "show_seconds",
            type: "boolean",
            default: false,
            help: _t(
                `Displays or hides the seconds in the datetime value. Affect only the readable datetime format.`
            ),
        },
        {
            label: _t("Dynamic Placeholder"),
            name: "placeholder_field",
            type: "field",
            availableTypes: ["datetime", "char"],
        },
    ],
    extractProps: (fieldInfo, dynamicInfo) => ({
        ...dateField.extractProps(fieldInfo, dynamicInfo),
        showSeconds: fieldInfo.options.show_seconds ?? false,
        showTime: fieldInfo.options.show_time ?? "in-picker",
    }),
    supportedTypes: ["datetime"],
    listViewWidth: ({ options }) => {
        if (!(options.show_time ?? true)) {
            return dateField.listViewWidth({ options });
        }
        return options.numeric ? FIELD_WIDTHS.numeric_datetime : FIELD_WIDTHS.datetime;
    },
};

export const dateRangeField = {
    ...dateTimeField,
    displayName: _t("Date Range"),
    supportedOptions: [
        ...dateTimeField.supportedOptions.filter((o) => o.name !== "placeholder_field"),
        {
            label: _t("Start date field"),
            name: START_DATE_FIELD_OPTION,
            type: "field",
            availableTypes: ["date", "datetime"],
        },
        {
            label: _t("End date field"),
            name: END_DATE_FIELD_OPTION,
            type: "field",
            availableTypes: ["date", "datetime"],
        },
        {
            label: _t("Always range"),
            name: "always_range",
            type: "boolean",
            default: false,
            help: _t(
                `Set to true the full range input has to be display by default, even if empty.`
            ),
        },
        {
            label: _t("Dynamic Placeholder"),
            name: "placeholder_field",
            type: "field",
            availableTypes: ["date", "datetime", "char"],
        },
    ],
    supportedTypes: ["date", "datetime"],
    listViewWidth: ({ type, options }) => {
        const width =
            type === "datetime"
                ? dateTimeField.listViewWidth({ options })
                : dateField.listViewWidth({ options });
        return 2 * width + 30; // 30px for the arrow and the gaps
    },
    isValid: (record, fieldname, fieldInfo) => {
        if (fieldInfo.widget === "daterange") {
            if (
                !record.data[fieldInfo.options[END_DATE_FIELD_OPTION]] !==
                    !record.data[fieldname] &&
                evaluateBooleanExpr(
                    record.activeFields[fieldInfo.options[END_DATE_FIELD_OPTION]]?.required,
                    record.evalContextWithVirtualIds
                )
            ) {
                return false;
            }
            if (
                !record.data[fieldInfo.options[START_DATE_FIELD_OPTION]] !==
                    !record.data[fieldname] &&
                evaluateBooleanExpr(
                    record.activeFields[fieldInfo.options[START_DATE_FIELD_OPTION]]?.required,
                    record.evalContextWithVirtualIds
                )
            ) {
                return false;
            }
        }
        return !record.isFieldInvalid(fieldname);
    },
};

registry
    .category("fields")
    .add("date", dateField)
    .add("daterange", dateRangeField)
    .add("datetime", dateTimeField);
