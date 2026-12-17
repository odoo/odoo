import { Component, onWillUpdateProps, proxy, signal, t, useEffect, useProps } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { getActiveHotkey } from "@web/core/hotkeys/hotkey_utils";
import { Time, parseTime } from "@web/core/l10n/time";
import { mergeClasses } from "@web/core/utils/classname";
import { useService } from "@web/core/utils/hooks";
import { range } from "@web/core/utils/numbers";

/**
 * @typedef TimePickerProps
 * @property {string} [class=""]
 * @property {string|Time} [value]
 * @property {(value: Time) => any} [onChange]
 * @property {() => {}} [onInvalid]
 * @property {boolean} [showSeconds=false]
 * @property {number} [minutesRounding=5]
 */

export const timePickerProps = {
    cssClass: t.or([t.string(), t.array(), t.object()]).optional({}),
    inputCssClass: t.or([t.string(), t.array(), t.object()]).optional({}),
    value: t
        .or([t.string(), t.instanceOf(Time), t.literal(false), t.literal(null)])
        .optional("00:00"),
    onChange: t.function().optional(() => () => {}),
    onInvalid: t.function().optional(() => () => {}),
    showSeconds: t.boolean().optional(false),
    minutesRounding: t.number().optional(5),
    placeholder: t.string().optional(),
    inputRef: t.signal().optional(),
    inputTabIndex: t.signal().optional(() => signal(-1)),
};

export class TimePicker extends Component {
    static template = "web.TimePicker";
    static components = {
        Dropdown,
        DropdownItem,
    };
    props = useProps(timePickerProps);

    inputRef = signal.ref();

    setup() {
        this.dropdownState = useDropdownState();
        this.uiService = useService("ui");

        this.state = proxy({
            value: null,
            inputValue: "",
            isValid: true,
        });

        /**@type {Time[]}*/
        this.suggestions = [];
        this.isNavigating = false;
        this.navigationOptions = this.getNavigationOptions();
        this.onPropsUpdated(this.props);

        useEffect(() => {
            const el = this.inputRef();
            if (this.props.inputRef) {
                this.props.inputRef.set(el);
            }
        });

        onWillUpdateProps((nextProps) => this.onPropsUpdated(nextProps));
    }

    get cssClass() {
        return mergeClasses(this.props.cssClass, {
            o_time_picker_seconds: this.props.showSeconds,
        });
    }

    get inputCssClass() {
        return mergeClasses(this.props.inputCssClass, {
            o_invalid: !this.state.isValid,
        });
    }

    /**
     * @returns {import("@web/core/navigation/navigation").NavigationOptions}
     */
    getNavigationOptions() {
        const handleArrow = (navigator) => {
            const value = this.suggestions[navigator.activeItemIndex];
            if (value) {
                this.state.inputValue = value.toString(this.props.showSeconds);
            }
        };

        return {
            virtualFocus: true,
            onUpdated: (navigator) => (this.navigator = navigator),
            hotkeys: {
                enter: {
                    bypassEditableProtection: true,
                    callback: (navigator) => {
                        if (!this.isNavigating) {
                            const value = parseTime(this.inputRef().value, this.props.showSeconds);
                            if (value) {
                                this.setValue(value);
                                this.close();
                            }
                        } else if (navigator.activeItem) {
                            navigator.activeItem.select();
                        }
                    },
                },
                tab: {
                    bypassEditableProtection: true,
                    callback: (navigator) => {
                        if (navigator.activeItemIndex >= 0) {
                            this.setValue(this.suggestions[navigator.activeItemIndex]);
                            this.close();
                        }
                    },
                },
                arrowdown: {
                    callback: (navigator) => {
                        navigator.next();
                        handleArrow(navigator);
                    },
                },
                arrowup: {
                    callback: (navigator) => {
                        navigator.previous();
                        handleArrow(navigator);
                    },
                },
            },
        };
    }

    /**
     * @param {TimePickerProps} props
     */
    onPropsUpdated(props) {
        if (this.suggestions.length === 0) {
            this.suggestions = this.getSuggestions(props);
        }

        this.updateStateValue(Time.from(props.value));
    }

    /**
     * @param {TimePickerProps} props
     * @returns {Time[]}
     */
    getSuggestions(props) {
        const suggestions = [];
        const rounding = props.minutesRounding <= 5 ? 15 : props.minutesRounding;
        const minutes = range(0, 60, rounding);
        for (const hour of range(24)) {
            for (const minute of minutes) {
                suggestions.push(new Time({ hour, minute }));
            }
        }
        return suggestions;
    }

    /**
     * @param {Time|null} newValue
     * @param {boolean} [cleanValue=true]
     */
    setValue(newValue, cleanValue = true) {
        if (newValue && cleanValue) {
            if (this.props.minutesRounding > 1) {
                newValue.roundMinutes(this.props.minutesRounding);
            }
            // If showSeconds is false, keep the seconds from
            // the original props.value
            if (!this.props.showSeconds && this.state.value) {
                newValue.second = this.state.value.second;
            }
        }

        const lastValue = this.lastValue;
        this.updateStateValue(newValue);
        if (newValue && !newValue.equals(lastValue, this.props.showSeconds)) {
            this.props.onChange(newValue.copy());
        }
    }

    /**
     * @param {Time|null} newValue
     */
    updateStateValue(newValue) {
        this.state.inputValue = this.formatInputValue(newValue);
        if (
            newValue === this.lastValue ||
            newValue?.equals(this.lastValue, this.props.showSeconds)
        ) {
            return;
        }

        this.lastValue = newValue?.copy() ?? newValue;
        this.state.value = newValue;
        this.state.isValid = true;
    }

    /**
     * @param {Time|null} value
     * @returns {string}
     */
    formatInputValue(value) {
        if (!value) {
            return "";
        }
        if (this.uiService.isSmall) {
            // Force format as defined in the doc for ´<input type="time">´
            const format = this.props.showSeconds ? "HH:mm:ss" : "HH:mm";
            return value.toDateTime().setLocale("UTC").toFormat(format);
        }
        return value.toString(this.props.showSeconds);
    }

    /**
     * @param {Time} value
     */
    onItemSelected(value) {
        this.setValue(value);
        this.close();
    }

    /**
     * @param {InputEvent} event
     */
    onInput(event) {
        this.state.inputValue = event.target.value;
        this.ensureOpen();

        const value = parseTime(this.inputRef().value, this.props.showSeconds);
        this.state.isValid = value !== null;

        if (!this.navigator) {
            return;
        }

        let index = -1;
        if (this.state.isValid) {
            index = this.suggestions.findIndex((s) => s.equals(value));
        }

        if (index === -1) {
            this.navigator.activeItem?.setInactive();
        } else {
            this.navigator.items[index]?.setActive();
        }
    }

    onChange() {
        const value = parseTime(this.inputRef().value, this.props.showSeconds);
        this.state.isValid = value !== null;
        if (this.state.isValid) {
            this.setValue(value);
            this.close();
        } else {
            this.props.onInvalid();
        }
    }

    /**
     * @param {KeyboardEvent} event
     */
    onKeydown(event) {
        this.isNavigating = ["arrowup", "arrowdown"].includes(getActiveHotkey(event));
    }

    ensureOpen() {
        if (!this.dropdownState.isOpen) {
            this.isNavigating = false;
            this.dropdownState.open();
            this.inputRef().select();
        }
    }

    close() {
        this.dropdownState.close();
    }

    /**
     * @returns {string}
     */
    getPlaceholder() {
        if (typeof this.props.placeholder === "string") {
            return this.props.placeholder;
        }
        const seconds = this.props.showSeconds ? ":ss" : "";
        return `hh:mm${seconds}`;
    }

    onDropdownOpened() {
        if (this.navigator) {
            const index = this.state.value
                ? this.suggestions.findIndex((s) =>
                      s.equals(this.state.value, this.props.showSeconds)
                  )
                : 0;
            this.navigator.items[index]?.setActive();
        }
    }
}
