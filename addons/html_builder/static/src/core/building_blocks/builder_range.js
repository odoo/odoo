import { Component, signal, t, useEffect, useProps } from "@odoo/owl";
import {
    basicContainerBuilderComponentProps,
    useActionInfo,
    useBuilderComponent,
    useBuilderNumberInputUnits,
    useInputBuilderComponent,
    useInputDebouncedCommit,
} from "../utils";
import { BuilderComponent } from "./builder_component";
import { textInputBasePassthroughProps } from "./builder_input_base";
import { BuilderNumberInputBase } from "./builder_number_input_base";

export class BuilderRange extends Component {
    static components = { BuilderComponent, BuilderNumberInputBase };
    static template = "html_builder.BuilderRange";

    props = useProps({
        ...basicContainerBuilderComponentProps,
        min: t.number().optional(0),
        max: t.number().optional(100),
        step: t.number().optional(1),
        default: t.number().optional(0),
        unit: t.string().optional(),
        saveUnit: t.string().optional(),
        applyWithUnit: t.boolean().optional(true),
        withNumberInput: t.boolean().optional(false),
        // To forbid decimals in the number input, e.g. for an index.
        allowDecimals: t.boolean().optional(true),
        // For a slider with a limited set of values (e.g. classes): a dot is
        // drawn on the track at each value, to show these values.
        isDiscrete: t.boolean().optional(false),
        // convertorRatio: controls how values are displayed in input.
        // - Not passed: displays original value
        // - Empty object: displays normalized values from 0-100 range
        // - Custom object: uses provided toRatio/toValue functions
        convertorRatio: t
            .object({
                toRatio: t.function().optional(),
                toValue: t.function().optional(),
                ratioStep: t.number().optional(),
            })
            .optional(),
        rangeClass: t.string().optional(""),
    });
    textInputBaseProps = useProps(textInputBasePassthroughProps);

    inputRefRange = signal.ref(HTMLInputElement);
    stepsRef = signal.ref(HTMLElement);

    setup() {
        // The browser rounds both edges of each dot to the screen pixels, so
        // with a fractional zoom (e.g. 125%), the same dot gets more or less
        // screen pixels depending on its position. Moving the dots from each
        // other by whole screen pixels makes them all fall at the same place
        // within a pixel, so they render the same.
        useEffect(() => {
            const stepsEl = this.stepsRef();
            if (!stepsEl) {
                return;
            }
            const placeSteps = () => {
                const pixelRatio = window.devicePixelRatio;
                const { width } = stepsEl.getBoundingClientRect();
                for (const stepEl of stepsEl.children) {
                    const offset = (width * stepEl.dataset.position) / 100;
                    const snappedOffset = Math.round(offset * pixelRatio) / pixelRatio;
                    stepEl.style.insetInlineStart = `${snappedOffset}px`;
                }
            };
            // The window is resized when zooming, which changes the ratio.
            const observer = new ResizeObserver(placeSteps);
            observer.observe(stepsEl);
            window.addEventListener("resize", placeSteps);
            return () => {
                observer.disconnect();
                window.removeEventListener("resize", placeSteps);
            };
        });

        if (this.props.saveUnit && !this.props.unit) {
            throw new Error("'unit' must be defined to use the 'saveUnit' props");
        }

        // The dots of a discrete slider are not turned around with the input.
        if (this.props.isDiscrete && this.props.rangeClass.includes("o_we_inverted_range")) {
            throw new Error("A discrete slider cannot be inverted");
        }

        if (this.props.convertorRatio && !this.props.withNumberInput) {
            throw new Error("'withNumberInput' must be enabled to use the 'convertorRatio' prop");
        }

        if (this.props.convertorRatio) {
            if (Object.keys(this.props.convertorRatio).length === 0) {
                // When the slider is visually inverted, the displayed ratio
                // must follow the same direction (100 = strongest effect).
                const isInverted = this.props.rangeClass.includes("o_we_inverted_range");
                this.convertorObject = {
                    toRatio: (value) => {
                        const ratioValue =
                            ((parseFloat(value) - this.props.min) /
                                (this.props.max - this.props.min)) *
                                99 +
                            1;
                        return Math.round(isInverted ? 101 - ratioValue : ratioValue);
                    },
                    toValue: (ratio) => {
                        ratio = isInverted ? 101 - parseFloat(ratio) : parseFloat(ratio);
                        const originalValue =
                            ((ratio - 1) / 99) * (this.props.max - this.props.min) + this.props.min;
                        return String(originalValue.toFixed(2));
                    },
                };
            } else {
                this.convertorObject = this.props.convertorRatio;
            }
            if (!this.convertorObject.ratioStep) {
                this.convertorObject.ratioStep = Math.round(
                    (this.props.step / (this.props.max - this.props.min)) *
                        (this.maxRatio - this.minRatio)
                );
            }
        }

        const { formatRawValue, parseDisplayValue, clampValue } = useBuilderNumberInputUnits(
            this.props
        );
        this.formatRawValue = formatRawValue;
        this.parseDisplayValue = parseDisplayValue;
        this.clampValue = clampValue;

        this.info = useActionInfo(this.props);
        useBuilderComponent(this.props);
        const { state, commit, preview } = useInputBuilderComponent(this.props, {
            defaultValue: this.props.default === null ? null : this.props.default?.toString(),
            formatRawValue: this.formatRawValue.bind(this),
            parseDisplayValue: this.parseDisplayValue.bind(this),
        });

        this.debouncedCommitRangeValue = useInputDebouncedCommit(this.inputRefRange, commit);

        this.commit = commit;
        if (this.props.withNumberInput) {
            this.inputRefNumber = signal.ref(HTMLInputElement);
            this.debouncedCommitNumberValue = useInputDebouncedCommit(
                this.inputRefNumber,
                this.commitInput.bind(this)
            );
            this.preview = (value, isRatio = false) => {
                let ratio;
                if (isRatio) {
                    ratio = value;
                    value = this.convertToValue(ratio);
                } else {
                    ratio = this.convertToRatio(value);
                }
                this.inputRefNumber().value = ratio;
                // Syncronize the values of range and text inputs during preview
                this.inputRefRange().value = value || this.props.min;
                this.state.value = this.parseDisplayValue(value);
                return preview(value);
            };
        } else {
            this.preview = preview;
        }
        this.state = state;
    }

    convertToRatio(value) {
        if (this.convertorObject) {
            const ratioValue = this.convertorObject.toRatio(value);
            return this.ensureFiniteValue(ratioValue);
        }
        return value;
    }

    convertToValue(ratio) {
        if (ratio && this.convertorObject) {
            const originalValue = this.convertorObject.toValue(ratio);
            return this.ensureFiniteValue(originalValue, { isRatio: false });
        }
        return ratio;
    }

    onChangeRange(e) {
        const normalizedDisplayValue = this.commit(e.target.value);
        e.target.value = normalizedDisplayValue;
    }

    onInputRange(e) {
        // Moves the fill of the track along with the thumb.
        this.state.value = this.parseDisplayValue(e.target.value);
        this.preview(e.target.value);
    }

    onKeydownRange(e) {
        if (!["ArrowLeft", "ArrowUp", "ArrowDown", "ArrowRight"].includes(e.key)) {
            return;
        }
        e.preventDefault();
        let value = parseFloat(e.target.value);
        if (e.key === "ArrowLeft" || e.key === "ArrowDown") {
            value = Math.max(this.props.min, value - this.props.step);
        } else {
            value = Math.min(this.props.max, value + this.props.step);
        }
        e.target.value = value;
        this.onInputRange(e);
        this.debouncedCommitRangeValue();
    }

    onKeydownNumber() {
        this.debouncedCommitNumberValue();
    }

    clampValueForInput(value) {
        // When convertorObject is defined, the input displays ratioed values.
        // So we simply clamp to that range. When false, use the original
        // clampValue.
        if (this.convertorObject) {
            return Math.min(this.maxRatio, Math.max(this.minRatio, value));
        }
        return this.clampValue(value);
    }

    previewInput(ratio) {
        this.preview(ratio, true);
    }

    commitInput(value) {
        const originalValue = value ? this.convertToValue(value) : this.props.min.toString();
        const committedValue = this.commit(originalValue);
        return this.convertToRatio(committedValue);
    }

    /**
     * Ensures the value is finite. If not, return min in case of -Infinity and
     * max in case of +Infinity.
     *
     * @param {number} value - The value to check.
     * @param {Object} options - Options for the check.
     * @param {boolean} options.isRatio - Whether the value is a ratio.
     * @returns {string} The clamped value as a string.
     */
    ensureFiniteValue(value, { isRatio = true } = {}) {
        if (isRatio) {
            return Math.min(this.maxRatio, Math.max(this.minRatio, value)).toString();
        } else {
            return Math.min(this.props.max, Math.max(this.props.min, value)).toString();
        }
    }

    get inputValueRange() {
        return this.formatRawValue(this.state.value || this.props.min);
    }

    get displayValueNumber() {
        return this.formatRawValue(this.convertToRatio(this.state.value || this.props.min));
    }

    /**
     * @returns {number} the position of the value between min (0) and max (1)
     */
    getRangeRatio() {
        const ratio =
            (parseFloat(this.inputValueRange) - this.props.min) / (this.props.max - this.props.min);
        return Math.min(1, Math.max(0, ratio)) || 0;
    }

    /**
     * @param {number} ratio the position of the value, from getRangeRatio
     * @returns {{ position: number, isLower: boolean, isCurrent: boolean }[]}
     * the values of a discrete slider, with their position (in % of the
     * track) and whether they are before the value or the value itself
     */
    getSteps(ratio) {
        const count = Math.round((this.props.max - this.props.min) / this.props.step);
        const currentIndex = Math.round(ratio * count);
        return Array.from({ length: count + 1 }, (_, i) => ({
            position: (100 * i) / count,
            isLower: i < currentIndex,
            isCurrent: i === currentIndex,
        }));
    }

    get className() {
        return `p-0 border-0 ${this.props.rangeClass}`.trim();
    }

    get minRatio() {
        const { toRatio } = this.convertorObject;
        return Math.min(toRatio(this.props.min), toRatio(this.props.max));
    }

    get maxRatio() {
        const { toRatio } = this.convertorObject;
        return Math.max(toRatio(this.props.min), toRatio(this.props.max));
    }

    get step() {
        return this.convertorObject ? this.convertorObject.ratioStep : this.props.step;
    }
}
