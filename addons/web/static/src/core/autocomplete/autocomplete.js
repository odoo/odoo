import { useAutofocus, useService } from "@web/core/utils/hooks";
import { isScrollableY, scrollTo } from "@web/core/utils/scrolling";
import { useDebounced } from "@web/core/utils/timing";
import { getActiveHotkey } from "@web/core/hotkeys/hotkey_utils";
import { usePosition } from "@web/core/position/position_hook";
import {
    Component,
    proxy,
    signal,
    t,
    useListener,
    useOnChange,
    useProps,
    useScope,
} from "@odoo/owl";
import { mergeClasses } from "@web/core/utils/classname";

export const autoCompleteProps = {
    value: t.string().optional(""),
    id: t.string().optional(),
    sources: t.array(
        t.object({
            placeholder: t.string().optional(),
            options: t.or([t.array(), t.function()]),
            optionSlot: t.string().optional(),
        })
    ),
    placeholder: t.string().optional(""),
    title: t.string().optional(""),
    autocomplete: t.string().optional("off"),
    autoSelect: t.boolean().optional(false),
    resetOnSelect: t.boolean().optional(),
    onInput: t.function().optional(() => () => {}),
    onCancel: t.function().optional(() => () => {}),
    onChange: t.function().optional(() => () => {}),
    onBlur: t.function().optional(() => () => {}),
    onFocus: t.function().optional(() => () => {}),
    searchOnInputClick: t.boolean().optional(true),
    inputDebounceDelay: t.number().optional(250),
    dropdown: t.boolean().optional(true),
    autofocus: t.boolean().optional(),
    class: t.string().optional(),
    menuPositionOptions: t.object().optional({}),
    menuCssClass: t.or([t.string(), t.array(), t.object()]).optional({}),
    selectOnBlur: t.boolean().optional(),
};

export class AutoComplete extends Component {
    static template = "web.AutoComplete";
    props = useProps(autoCompleteProps);

    scope = useScope();

    listRef = signal.ref();
    root = signal.ref();
    // Ref on the input element, either owned by the parent (`input` prop) or local.
    inputRef = useProps.static(
        "input",
        t.signal(t.ref()).optional(() => signal.ref())
    );

    get timeout() {
        return this.props.inputDebounceDelay;
    }

    setup() {
        this.nextSourceId = 0;
        this.nextOptionId = 0;
        this.sources = proxy([]);
        this.inEdition = false;
        this.mouseSelectionActive = false;
        this.isOptionSelected = false;
        this.forceValFromProp = signal(0);

        this.state = proxy({
            open: false,
            activeSourceOption: null,
            value: this.props.value,
        });

        if (this.props.autofocus) {
            useAutofocus({ ref: this.inputRef });
        }

        this.debouncedProcessInput = useDebounced(async () => {
            const currentPromise = this.pendingPromise;
            this.pendingPromise = null;
            this.props.onInput({
                inputValue: this.inputRef().value,
            });
            try {
                await this.open(true);
                currentPromise.resolve();
            } catch (e) {
                currentPromise.reject(e);
            } finally {
                if (currentPromise === this.loadingPromise) {
                    this.loadingPromise = null;
                }
            }
        }, this.timeout);

        useListener(window, "scroll", this.externalClose.bind(this), true);
        useListener(window, "pointerdown", this.externalClose.bind(this), true);
        useListener(window, "mousemove", () => (this.mouseSelectionActive = true), true);

        this.hotkey = useService("hotkey");
        this.hotkeysToRemove = [];

        useOnChange(
            () => [this.props.value, this.forceValFromProp()],
            (value) => {
                if (!this.inEdition) {
                    this.state.value = value;
                    this.inputRef().value = value;
                }
            },
            { initialRun: false }
        );

        // position and size
        if (this.props.dropdown) {
            usePosition(this.listRef, () => this.targetDropdown, this.dropdownOptions);
        } else {
            this.open(false);
        }
    }

    get targetDropdown() {
        return this.inputRef();
    }

    get activeSourceOptionId() {
        if (!this.isOpened || !this.state.activeSourceOption) {
            return undefined;
        }
        const [sourceIndex, optionIndex] = this.state.activeSourceOption;
        const source = this.sources[sourceIndex];
        return `${this.props.id || "autocomplete"}_${sourceIndex}_${
            source.isLoading ? "loading" : optionIndex
        }`;
    }

    get dropdownOptions() {
        return {
            position: "bottom-start",
            onPositioned: (popperEl, solution) => {
                if (["bottom", "top"].includes(solution.direction)) {
                    popperEl.style.minWidth = getComputedStyle(this.targetDropdown).width;
                }
            },
            ...this.props.menuPositionOptions,
        };
    }

    get isOpened() {
        return this.state.open;
    }

    get hasOptions() {
        for (const source of this.sources) {
            if (source.isLoading || source.options.length) {
                return true;
            }
        }
        return false;
    }

    get activeOption() {
        if (!this.state.activeSourceOption) {
            return null;
        }
        const [sourceIndex, optionIndex] = this.state.activeSourceOption;
        return this.sources[sourceIndex].options[optionIndex];
    }

    open(useInput = false) {
        this.state.open = true;
        return this.loadSources(useInput);
    }

    close() {
        this.state.open = false;
        this.state.activeSourceOption = null;
        this.mouseSelectionActive = false;
    }

    discardPendingInput() {
        this.debouncedProcessInput.cancel();
        this.pendingPromise?.resolve();
        if (this.loadingPromise === this.pendingPromise) {
            this.loadingPromise = null;
        }
        this.pendingPromise = null;
    }

    cancel() {
        if (this.inputRef().value.length) {
            if (this.props.autoSelect) {
                this.inputRef().value = this.props.value;
                this.props.onCancel();
            }
        }
        this.close();
    }

    async loadSources(useInput) {
        this.sources.splice(0);
        this.state.activeSourceOption = null;
        const proms = [];
        for (const pSource of this.props.sources) {
            const source = this.makeSource(pSource);
            this.sources.push(source);

            const options = this.loadOptions(
                pSource.options,
                useInput ? this.inputRef().value.trim() : ""
            );
            if (options instanceof Promise) {
                source.isLoading = true;
                const prom = options.then((options) => {
                    source.options = options.map((option) => this.makeOption(option));
                    source.isLoading = false;
                });
                proms.push(prom);
            } else {
                source.options = options.map((option) => this.makeOption(option));
            }
        }

        await Promise.all(proms);
        this.navigate(0);
        this.scroll();
    }
    get displayOptions() {
        return !this.props.dropdown || (this.isOpened && this.hasOptions);
    }
    loadOptions(options, request) {
        if (typeof options === "function") {
            return options(request);
        } else {
            return options;
        }
    }
    makeOption(option) {
        return {
            cssClass: "",
            data: {},
            ...option,
            id: ++this.nextOptionId,
            unselectable: !option.onSelect,
        };
    }
    makeSource(source) {
        return proxy({
            id: ++this.nextSourceId,
            options: [],
            isLoading: false,
            placeholder: source.placeholder,
            optionSlot: source.optionSlot,
        });
    }

    isActiveSourceOption([sourceIndex, optionIndex]) {
        return (
            this.state.activeSourceOption &&
            this.state.activeSourceOption[0] === sourceIndex &&
            this.state.activeSourceOption[1] === optionIndex
        );
    }

    selectOption(option) {
        this.inEdition = false;
        this.discardPendingInput();
        if (option.unselectable) {
            return;
        }

        if (this.props.resetOnSelect) {
            this.inputRef().value = "";
        }
        this.isOptionSelected = true;
        this.forceValFromProp.set(this.forceValFromProp() + 1);
        option.onSelect();
        this.close();
    }

    navigate(direction) {
        const step = Math.sign(direction);

        const navigableOptions = [];
        for (let sourceIndex = 0; sourceIndex < this.sources.length; sourceIndex++) {
            const source = this.sources[sourceIndex];
            if (source.isLoading) {
                continue;
            }

            for (let optionIndex = 0; optionIndex < source.options.length; optionIndex++) {
                if (!source.options[optionIndex].unselectable) {
                    navigableOptions.push([sourceIndex, optionIndex]);
                }
            }
        }

        if (!navigableOptions.length) {
            this.state.activeSourceOption = null;
            return;
        }

        const defaultSourceOption =
            step < 0 ? navigableOptions[navigableOptions.length - 1] : navigableOptions[0];

        if (!step || !this.state.activeSourceOption) {
            this.state.activeSourceOption = defaultSourceOption;
            return;
        }

        const [currentSourceIndex, currentOptionIndex] = this.state.activeSourceOption;
        const currentIndex = navigableOptions.findIndex(
            ([sI, oI]) => sI === currentSourceIndex && oI === currentOptionIndex
        );

        if (currentIndex === -1) {
            this.state.activeSourceOption = defaultSourceOption;
            return;
        }

        let nextIndex = currentIndex + step;

        if (nextIndex < 0) {
            nextIndex = navigableOptions.length - 1;
        } else if (nextIndex >= navigableOptions.length) {
            nextIndex = 0;
        }

        this.state.activeSourceOption = navigableOptions[nextIndex];
    }

    onInputBlur() {
        if (this.ignoreBlur) {
            this.ignoreBlur = false;
            return;
        }
        // If selectOnBlur is true, we select the first element
        // of the autocomplete suggestions list, if this element exists and
        // can be selected (not a separator or a group title, for instance).
        // While the search for the typed value is pending, the options still
        // belong to the previous search: selecting one would replace what the
        // user typed by an unrelated suggestion.
        if (
            this.inEdition &&
            !this.loadingPromise &&
            this.props.selectOnBlur &&
            !this.isOptionSelected &&
            this.sources[0]
        ) {
            const firstOption = this.sources[0].options[0];
            if (firstOption && !firstOption.unselectable) {
                this.state.activeSourceOption = [0, 0];
                this.selectOption(this.activeOption);
            }
        }
        this.props.onBlur({
            inputValue: this.inputRef().value,
        });
        this.inEdition = false;
        this.isOptionSelected = false;
    }
    onInputClick() {
        if (!this.isOpened && this.props.searchOnInputClick) {
            this.open(this.inputRef().value.trim() !== this.props.value.trim());
        } else {
            this.close();
        }
    }
    onInputChange(ev) {
        if (this.ignoreBlur) {
            ev.stopImmediatePropagation();
        }
        this.props.onChange({
            inputValue: this.inputRef().value,
            isOptionSelected: this.ignoreBlur,
        });
    }
    async onInput() {
        this.inEdition = true;
        this.pendingPromise = this.pendingPromise || Promise.withResolvers();
        this.loadingPromise = this.pendingPromise;
        this.debouncedProcessInput();
    }

    onInputFocus(ev) {
        this.inputRef().setSelectionRange(0, this.inputRef().value.length);
        this.props.onFocus(ev);
    }

    get autoCompleteRootClass() {
        let classList = "";
        if (this.props.class) {
            classList += this.props.class;
        }
        if (this.props.dropdown) {
            classList += " dropdown";
        }
        return classList;
    }

    get ulDropdownClass() {
        return mergeClasses(this.props.menuCssClass, {
            "dropdown-menu ui-autocomplete": this.props.dropdown,
            "list-group": !this.props.dropdown,
        });
    }

    async onInputKeydown(ev) {
        const hotkey = getActiveHotkey(ev);
        const isSelectKey = hotkey === "enter" || hotkey === "tab";

        if (this.loadingPromise && isSelectKey) {
            if (hotkey === "enter") {
                ev.stopPropagation();
                ev.preventDefault();
            }

            await this.loadingPromise.promise;
            if (this.scope.isDestroyed()) {
                return;
            }
        }

        switch (hotkey) {
            case "enter":
            case "tab":
            case "shift+tab":
                if (!this.isOpened || !this.state.activeSourceOption) {
                    return;
                }
                this.selectOption(this.activeOption);
                break;
            case "escape":
                if (!this.isOpened) {
                    return;
                }
                this.cancel();
                break;
            case "arrowup":
                this.navigate(-1);
                if (!this.isOpened) {
                    this.open(true);
                }
                this.scroll();
                break;
            case "arrowdown":
                this.navigate(+1);
                if (!this.isOpened) {
                    this.open(true);
                }
                this.scroll();
                break;
            case "arrowleft":
            case "arrowright":
                if (!this.isOpened || this.inputRef().value.length) {
                    return;
                }
                this.cancel();
                // Let ArrowLeft/ArrowRight propagate to ensure focus transition
                // from the options dropdown to the neighbor element
                return;
            default:
                return;
        }

        ev.stopPropagation();
        ev.preventDefault();
    }

    onOptionMouseEnter(indices) {
        if (!this.mouseSelectionActive) {
            return;
        }

        const [sourceIndex, optionIndex] = indices;
        if (this.sources[sourceIndex].options[optionIndex]?.unselectable) {
            this.state.activeSourceOption = null;
        } else {
            this.state.activeSourceOption = indices;
        }
    }
    onOptionMouseLeave() {
        this.state.activeSourceOption = null;
    }
    onOptionClick(option) {
        this.selectOption(option);
        this.inputRef().focus();
    }
    onOptionPointerDown(option, ev) {
        this.ignoreBlur = true;
        if (option.unselectable) {
            ev.preventDefault();
        }
    }

    externalClose(ev) {
        if (this.isOpened && this.root() && !this.root().contains(ev.target)) {
            this.cancel();
        }
    }

    scroll() {
        if (!this.activeSourceOptionId) {
            return;
        }
        if (isScrollableY(this.listRef())) {
            const element = this.listRef().querySelector(`#${this.activeSourceOptionId}`);
            if (element) {
                scrollTo(element);
            }
        }
    }
}
