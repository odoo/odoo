import { usePlugin, Plugin, onWillDestroy, useScope, proxy, signal, EventBus } from "@odoo/owl";
import { services } from "@web/core/services";
import { BarcodePlugin } from "@barcodes/barcode_plugin";
import { session } from "@web/session";
import { parseFloat as oParseFloat } from "@web/views/fields/parsers";
import { SoundEffectsPlugin } from "@mail/core/common/sound_effects_plugin";
import { OverlayPlugin } from "@web/core/overlay/overlay_plugin";
import { localization } from "@web/core/l10n/localization";

const INPUT_KEYS = new Set(
    ["Delete", "Backspace", "+1", "+2", "+5", "+10", "+20", "+50"].concat(
        "0123456789+-.,".split("")
    )
);
const CONTROL_KEYS = new Set(["Enter", "Esc"]);
const ALLOWED_KEYS = new Set([...INPUT_KEYS, ...CONTROL_KEYS]);
const getDecimalPoint = () => localization.decimalPoint;
/**
 * This is a singleton.
 *
 * Only one component can `use` the buffer at a time.
 * This is done by keeping track of each component (and its
 * corresponding state and config) using a stack (bufferHolderStack).
 * The component on top of the stack is the one that currently
 * `holds` the buffer.
 *
 * When the current component is unmounted, the top of the stack
 * is popped and NumberBuffer is set up again for the new component
 * on top of the stack.
 *
 * Usage
 * =====
 * - Use the buffer in a child component by calling `NumberBuffer.use(<config>)`
 *   in the constructor of the child component.
 * - The component that `uses` the buffer has access to the following instance
 *   methods of the NumberBuffer:
 *   - get()
 *   - set(val)
 *   - reset()
 *   - getFloat()
 *   - capture()
 *
 * Note
 * ====
 * - No need to instantiate as it is a singleton created before exporting in this module.
 *
 * Possible Improvements
 * =====================
 * - Relieve the buffer from responsibility of handling `Enter` and other control keys.
 * - Make the constants (ALLOWED_KEYS, etc.) more configurable.
 * - Write more integration tests. NumberPopup can be used as test component.
 */
export class PosNumberBufferPlugin extends Plugin {
    state = proxy({});
    isReset = signal(false);
    // Whether a keystroke is queued, waiting for useWithBarcode's delay (or a manual
    // capture()) before it reaches the buffer. A signal so components basing a render
    // (e.g. disabling an action button) on it re-render as soon as it changes.
    hasPendingInput = signal(false);
    soundEffects = usePlugin(SoundEffectsPlugin);
    overlay = usePlugin(OverlayPlugin);
    bufferHolderStack = [];

    setup() {
        this.bus = new EventBus();
        window.addEventListener("keyup", this._onKeyboardInput.bind(this));
    }

    /**
     * @returns {String} value of the buffer, e.g. '-95.79'
     */
    get() {
        return this.state ? this.state.buffer : null;
    }
    /**
     * Takes a string that is convertible to float, and set it as
     * value of the buffer. e.g. val = '2.99';
     *
     * @param {String} val
     */
    set(val) {
        this.state.lastSet = val;
        this.state.buffer = !isNaN(parseFloat(val)) ? val : "";
        this.bus.trigger("buffer-update", this.state.buffer);
    }
    /**
     * Resets the buffer to empty string.
     */
    reset() {
        this.isReset.set(true);
        this.state.buffer = "";
        this.bus.trigger("buffer-update", this.state.buffer);
    }
    /**
     * Calling this function, we immediately invoke the `handler` method
     * that handles the contents of the input events buffer (`eventsBuffer`).
     * This is helpful when we don't want to wait for the timeout that
     * is supposed to invoke the handler.
     */
    capture() {
        if (this.handler) {
            clearTimeout(this._timeout);
            this.handler(true);
            delete this.handler;
            this.hasPendingInput.set(false);
        }
    }
    /**
     * @returns {number} float equivalent of the value of buffer
     */
    getFloat() {
        return oParseFloat(this.get());
    }
    /**
     * @param {Object} config Use to setup the buffer
     * @param {String|null} config.decimalPoint The decimal character.
     * @param {String|null} config.triggerAtEnter Event triggered when 'Enter' key is pressed.
     * @param {String|null} config.triggerAtEsc Event triggered when 'Esc' key is pressed.
     * @param {String|null} config.triggerAtInput Event triggered for every accepted input.
     *      that carries a payload of { key }. The key is checked if it is a valid input. If valid,
     *      the number buffer is modified just as it is modified when a keyboard key is pressed.
     * @param {Boolean} config.useWithBarcode Whether this buffer is used with barcode.
     * @emits config.triggerAtEnter when 'Enter' key is pressed.
     * @emits config.triggerAtEsc when 'Esc' key is pressed.
     * @emits config.triggerAtInput when an input is accepted.
     */
    use(config) {
        this.eventsBuffer = [];
        const scope = useScope();
        config = Object.assign(
            {
                decimalPoint: false,
                triggerAtEnter: false,
                triggerAtEsc: false,
                triggerAtInput: false,
                useWithBarcode: false,
            },
            config
        );

        this.bufferHolderStack.push({
            scope,
            state: config.state ? config.state : { buffer: "", toStartOver: false },
            config,
        });
        this._setUp();
        onWillDestroy(() => {
            const index = this.bufferHolderStack.findIndex((holder) => holder.scope === scope);
            this.bufferHolderStack.splice(index, 1);
            this._setUp();
        });
    }
    get _currentBufferHolder() {
        return this.bufferHolderStack[this.bufferHolderStack.length - 1];
    }
    _setUp() {
        if (!this._currentBufferHolder) {
            return;
        }
        const { state, config } = this._currentBufferHolder;
        this.state = state;
        this.config = config;
        this.decimalPoint = config.decimalPoint || getDecimalPoint();
        this.maxTimeBetweenKeys = this.config.useWithBarcode
            ? BarcodePlugin.maxTimeBetweenKeysInMs
            : 0;
    }
    _onKeyboardInput(event) {
        const overlays = this.overlay.overlays();
        if (
            overlays.length &&
            !overlays.some((overlay) => overlay.props.subComponent?.name === "NumberPopup")
        ) {
            return;
        }
        return (
            this._currentBufferHolder &&
            this._bufferEvents(this._onInput((event) => event.key))(event)
        );
    }
    sendKey(key) {
        const event = new CustomEvent("", {
            detail: {
                key: key,
            },
        });
        Object.defineProperty(event, "target", { value: {} });
        return this._bufferEvents(this._onInput((event) => event.detail.key))(event);
    }
    _bufferEvents(handler) {
        return (event) => {
            if (["INPUT", "TEXTAREA"].includes(event.target.tagName) || !this.eventsBuffer) {
                return;
            }
            // Ignore any input if combined with Ctrl, Cmd, or Alt
            if (event.ctrlKey || event.metaKey || event.altKey) {
                return;
            }
            clearTimeout(this._timeout);
            this.eventsBuffer.push(event);
            const timedHandler = (...args) => {
                this.hasPendingInput.set(false);
                handler(...args);
            };
            this._timeout = setTimeout(timedHandler, this.maxTimeBetweenKeys);
            this.handler = timedHandler;
            this.hasPendingInput.set(true);
        };
    }
    _onInput(keyAccessor) {
        return (manualCapture = false) => {
            // More than 2 fast keys is treated as a barcode scan and dropped. capture() keeps them
            // only for screen numpad clicks: a scanner types as a keyboard.
            const fromScreenNumpad = this.eventsBuffer.every(
                (event) => !(event instanceof KeyboardEvent)
            );
            if (
                (manualCapture && fromScreenNumpad) ||
                session.test_mode ||
                this.eventsBuffer.length <= 2
            ) {
                // Check first the buffer if its contents are all valid
                // number input.
                for (const event of this.eventsBuffer) {
                    if (!ALLOWED_KEYS.has(keyAccessor(event))) {
                        this.eventsBuffer = [];
                        return;
                    }
                }
                // At this point, all the events in buffer
                // contains number input. It's now okay to handle
                // each input.
                for (const event of this.eventsBuffer) {
                    this._handleInput(keyAccessor(event));
                    event.preventDefault();
                    event.stopPropagation();
                }
            }
            this.eventsBuffer = [];
        };
    }
    _handleInput(key) {
        if (key === "Enter" && this.config.triggerAtEnter) {
            this.config.triggerAtEnter(this.state);
        } else if (key === "Esc" && this.config.triggerAtEsc) {
            this.config.triggerAtEsc(this.state);
        } else if (INPUT_KEYS.has(key)) {
            this._updateBuffer(key);
            if (this.config.triggerAtInput) {
                this.config.triggerAtInput({
                    buffer: this.state.buffer,
                    key,
                });
            }
        }
    }
    /**
     * Updates the current buffer state using the given input.
     * @param {String} input valid input
     */
    _updateBuffer(input) {
        const isEmpty = (val) => val === "" || val === null;
        if (input === undefined || input === null) {
            return;
        }
        const isFirstInput = isEmpty(this.state.buffer);
        if (input === "," || input === ".") {
            if (this.state.toStartOver) {
                this.state.buffer = "";
            }
            if (isFirstInput) {
                this.state.buffer = "0" + this.decimalPoint;
            } else if (!this.state.buffer.length || this.state.buffer === "-") {
                this.state.buffer += "0" + this.decimalPoint;
            } else if (this.state.buffer.indexOf(this.decimalPoint) < 0) {
                this.state.buffer = this.state.buffer + this.decimalPoint;
            }
        } else if (input === "Delete") {
            if (this.isReset()) {
                this.state.buffer = "";
                this.isReset.set(false);
                return;
            }
            this.state.buffer = isEmpty(this.state.buffer) ? null : "";
        } else if (input === "Backspace") {
            if (this.isReset()) {
                this.state.buffer = "";
                this.isReset.set(false);
                return;
            }
            if (this.state.toStartOver) {
                this.state.buffer = "";
            }
            const buffer = this.state.buffer;
            if (isEmpty(buffer)) {
                this.state.buffer = null;
            } else {
                const nCharToRemove = buffer[buffer.length - 1] === this.decimalPoint ? 2 : 1;
                this.state.buffer = buffer.substring(0, buffer.length - nCharToRemove);
            }
        } else if (input === "+") {
            if (this.state.buffer[0] === "-") {
                this.state.buffer = this.state.buffer.substring(1, this.state.buffer.length);
            }
        } else if (input === "-") {
            if (isFirstInput) {
                this.state.buffer = "-0";
            } else if (this.state.buffer[0] === "-") {
                this.state.buffer = this.state.buffer.substring(1, this.state.buffer.length);
            } else {
                this.state.buffer = "-" + this.state.buffer;
            }
        } else if (input[0] === "+" && !isNaN(parseFloat(input))) {
            // when input is like '+10', '+50', etc
            const inputValue = oParseFloat(input.slice(1));
            const currentBufferValue = this.state.buffer
                ? oParseFloat(this.state.buffer.replace(".", this.decimalPoint))
                : 0;
            this.state.buffer = (inputValue + currentBufferValue)
                .toString()
                .replace(".", this.decimalPoint);
        } else if (!isNaN(parseInt(input, 10))) {
            if (this.state.toStartOver) {
                // when we want to erase the current buffer for a new value
                this.state.buffer = "";
            }
            if (this.state.buffer === this.state.lastSet) {
                this.state.buffer = "";
                this.state.lastSet = false;
            }
            if (isFirstInput) {
                this.state.buffer = "" + input;
            } else if (this.state.buffer.length > 12) {
                this.soundEffects.play("bell");
            } else {
                this.state.buffer += input;
            }
        }
        if (this.state.buffer === "-") {
            this.state.buffer = "";
        }
        // once an input is accepted and updated the buffer,
        // the buffer should not be in reset state anymore.
        this.isReset.set(false);
        // it should not be in a start the buffer over state anymore.
        this.state.toStartOver = false;
        this.bus.trigger("buffer-update", this.state.buffer);
    }
}

services.add(PosNumberBufferPlugin);
