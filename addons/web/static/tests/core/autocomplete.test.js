import { expect, test } from "@odoo/hoot";
import {
    animationFrame,
    hover,
    isInViewPort,
    isScrollable,
    manuallyDispatchProgrammaticEvent,
    pointerDown,
    pointerUp,
    press,
    queryAll,
    queryAllAttributes,
    queryAllTexts,
    queryFirst,
    queryOne,
    queryRect,
    runAllTimers,
} from "@odoo/hoot-dom";
import { Component, xml, proxy, signal } from "@odoo/owl";

import { contains, destroyApp, getService, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { AutoComplete } from "@web/core/autocomplete/autocomplete";
import { Dialog } from "@web/core/dialog/dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { MainComponentsContainer } from "@web/core/main_components_container";

/**
 * Helper needed until `isInViewPort` also checks intermediate parent elements.
 * This is to make sure an element is actually visible, not just "within
 * viewport boundaries" but below or above a parent's scroll point.
 *
 * @param {import("@odoo/hoot-dom").Target} target
 * @returns {boolean}
 */
function isInViewWithinScrollableY(target) {
    const element = queryFirst(target);
    let container = element.parentElement;
    while (
        container &&
        (container.scrollHeight <= container.clientHeight ||
            !["auto", "scroll"].includes(getComputedStyle(container).overflowY))
    ) {
        container = container.parentElement;
    }
    if (!container) {
        return isInViewPort(element);
    }
    const { x, y } = queryRect(element);
    const { height: containerHeight, width: containerWidth } = queryRect(container);
    return y > 0 && y < containerHeight && x > 0 && x < containerWidth;
}

function buildSources(generate, options = {}) {
    return [
        {
            options: generate,
            optionSlot: options.optionSlot,
        },
    ];
}

function item(label, onSelect, data = {}) {
    return {
        data,
        label,
        onSelect() {
            return onSelect?.(this);
        },
    };
}

test("can be rendered", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="'Hello'" sources="this.sources"/>`;

        sources = buildSources(() => [item("World"), item("Hello")]);
    }

    await mountWithCleanup(Parent);
    expect(".o-autocomplete").toHaveCount(1);
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect(".o-autocomplete--input").not.toHaveAttribute("aria-controls");

    await contains(".o-autocomplete input").click();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);
    expect(queryAllTexts(".o-autocomplete--dropdown-item")).toEqual(["World", "Hello"]);
    expect(".o-autocomplete--input").toHaveAttribute(
        "aria-controls",
        queryFirst("[role=listbox]").id,
        { message: "the input controls the listbox, not the menu around it" }
    );

    const dropdownItemIds = queryAllAttributes(".dropdown-item", "id");
    expect(dropdownItemIds).toEqual(["autocomplete_0_0", "autocomplete_0_1"]);
    expect(queryAllAttributes(".dropdown-item", "role")).toEqual(["option", "option"]);
    expect(queryAllAttributes(".dropdown-item", "aria-selected")).toEqual(["true", "false"]);
    expect(".o-autocomplete--input").toHaveAttribute("aria-activedescendant", dropdownItemIds[0]);

    await contains(".o-autocomplete input").press("Escape");
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect(".o-autocomplete--input").not.toHaveAttribute("aria-controls");
});

// TODO: Hoot dispatches "change"/"blur" in the wrong order vs browser.
test.todo("select option with onChange", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="this.state.value" sources="this.sources" onChange.bind="this.onChange" />`;

        state = proxy({ value: "" });
        sources = buildSources(() => [
            item("/contactus", this.onSelect.bind(this)),
            item("/contactus-thank-you", this.onSelect.bind(this)),
        ]);

        onChange({ inputValue, isOptionSelected }) {
            expect.step(`isOptionSelected:${isOptionSelected}`);
            if (isOptionSelected) {
                return;
            }
            this.state.value = inputValue;
        }

        onSelect(option) {
            this.state.value = option.label;
            expect.step(option.label);
        }
    }

    await mountWithCleanup(Parent);

    await contains(".o-autocomplete input").edit("/", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);

    await contains(queryFirst(".o-autocomplete--dropdown-item")).click();
    await runAllTimers();
    expect.verifySteps(["isOptionSelected:true", "/contactus"]);

    await contains(".o-autocomplete input").edit("hello", { confirm: "false" });
    expect.verifySteps(["isOptionSelected:false"]);
    await contains(document.body).click();
    expect(".o-autocomplete input").toHaveValue("hello");
});

test("select option", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="this.state.value" sources="this.sources"/>`;

        state = proxy({ value: "Hello" });
        sources = buildSources(() => [
            item("World", this.onSelect.bind(this)),
            item("Hello", this.onSelect.bind(this)),
        ]);

        onSelect(option) {
            this.state.value = option.label;
            expect.step(option.label);
        }
    }

    await mountWithCleanup(Parent);
    expect(".o-autocomplete input").toHaveValue("Hello");

    await contains(".o-autocomplete input").click();
    await contains(queryFirst(".o-autocomplete--dropdown-item")).click();
    expect(".o-autocomplete input").toHaveValue("World");
    expect.verifySteps(["World"]);

    await contains(".o-autocomplete input").click();
    await contains(".o-autocomplete--dropdown-item:last").click();
    expect(".o-autocomplete input").toHaveValue("Hello");
    expect.verifySteps(["Hello"]);
});

test("select option while a search is pending", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="this.value()" sources="this.sources"/>`;

        value = signal("");
        sources = buildSources((search) => {
            expect.step(`search: ${search}`);
            return [
                item("World", this.onSelect.bind(this)),
                item("Hello", this.onSelect.bind(this)),
            ];
        });

        onSelect(option) {
            this.value.set(option.label);
        }
    }

    await mountWithCleanup(Parent);
    await contains(".o-autocomplete input").click();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);
    expect.verifySteps(["search: "]);

    await contains(".o-autocomplete input").fill("W", { confirm: false });
    await contains(queryFirst(".o-autocomplete--dropdown-item")).click();
    expect(".o-autocomplete input").toHaveValue("World");
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);

    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect.verifySteps([]);
});

test("autocomplete with resetOnSelect='true'", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`
            <div>
                <div class="test_value" t-out="this.state.value"/>
                <AutoComplete value="''" sources="this.sources" resetOnSelect="true"/>
            </div>
        `;

        state = proxy({ value: "Hello" });
        sources = buildSources(() => [
            item("World", this.onSelect.bind(this)),
            item("Hello", this.onSelect.bind(this)),
        ]);

        onSelect(option) {
            this.state.value = option.label;
            expect.step(option.label);
        }
    }

    await mountWithCleanup(Parent);
    expect(".test_value").toHaveText("Hello");
    expect(".o-autocomplete input").toHaveValue("");

    await contains(".o-autocomplete input").edit("Blip", { confirm: false });
    await runAllTimers();
    await contains(".o-autocomplete--dropdown-item:last").click();
    expect(".test_value").toHaveText("Hello");
    expect(".o-autocomplete input").toHaveValue("");
    expect.verifySteps(["Hello"]);
});

test("open dropdown on input", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="'Hello'" sources="this.sources"/>`;

        sources = buildSources(() => [item("World"), item("Hello")]);
    }

    await mountWithCleanup(Parent);

    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    await contains(".o-autocomplete input").fill("a", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);
});

test("cancel result on escape keydown", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="'Hello'" sources="this.sources" autoSelect="true"/>`;

        sources = buildSources(() => [item("World"), item("Hello")]);
    }

    await mountWithCleanup(Parent);
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect(".o-autocomplete input").toHaveValue("Hello");

    await contains(".o-autocomplete input").click();
    await contains(".o-autocomplete input").edit("H", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);

    await contains(".o-autocomplete input").press("Escape");
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect(".o-autocomplete input").toHaveValue("Hello");
});

test("select input text on first focus", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="'Bar'" sources="this.sources"/>`;

        sources = buildSources(() => [item("Bar")]);
    }

    await mountWithCleanup(Parent);
    await contains(".o-autocomplete input").click();
    await runAllTimers();
    expect(getSelection().toString()).toBe("Bar");
});

test("scrolling the menu or the page keeps the search going", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`
            <div class="autocomplete_container overflow-auto" style="max-height: 100px;">
                <div style="height: 1000px;">
                    <AutoComplete value="'Hello'" sources="this.sources" autoSelect="true"/>
                </div>
            </div>
        `;

        sources = buildSources(() => [item("World"), item("Hello")]);
    }

    await mountWithCleanup(Parent);
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect(".o-autocomplete input").toHaveValue("Hello");

    await contains(".o-autocomplete input").click();
    await contains(".o-autocomplete input").edit("H", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);

    await contains(".o-autocomplete--dropdown-menu").scroll({ top: 10 });
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);

    await contains(".autocomplete_container").scroll({ top: 10 });
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);
    expect(".o-autocomplete input").toHaveValue("H");
});

test("losing focus should cancel result", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="'Hello'" sources="this.sources" autoSelect="true"/>`;

        sources = buildSources(() => [item("World"), item("Hello")]);
    }

    await mountWithCleanup(Parent);
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect(".o-autocomplete input").toHaveValue("Hello");

    await contains(".o-autocomplete input").click();
    await contains(".o-autocomplete input").edit("H", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);

    await contains(document.body).click();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect(".o-autocomplete input").toHaveValue("Hello");
});

test("click out after clearing input", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="'Hello'" sources="this.sources"/>`;

        sources = buildSources(() => [item("World"), item("Hello")]);
    }

    await mountWithCleanup(Parent);
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect(".o-autocomplete input").toHaveValue("Hello");

    await contains(".o-autocomplete input").click();
    await contains(".o-autocomplete input").clear({ confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);

    await contains(document.body).click();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect(".o-autocomplete input").toHaveValue("");
});

test("open twice should not display previous results", async () => {
    const ITEMS = [item("AB"), item("AC"), item("BC")];

    let def = Promise.withResolvers();
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="''" sources="this.sources"/>`;

        sources = buildSources(async (request) => {
            await def.promise;
            return ITEMS.filter((option) => option.label.includes(request));
        });
    }

    await mountWithCleanup(Parent);
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);

    await contains(".o-autocomplete input").click();
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);
    expect(".o-autocomplete--dropdown-item").toHaveCount(1);
    expect(".o-autocomplete--dropdown-item .oi-spin").toHaveCount(1); // loading

    def.resolve();
    await animationFrame();
    expect(".o-autocomplete--dropdown-item").toHaveCount(3);
    expect(".oi-spin").toHaveCount(0);

    def = Promise.withResolvers();
    await contains(".o-autocomplete input").fill("A", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-item").toHaveCount(1);
    expect(".o-autocomplete--dropdown-item .oi-spin").toHaveCount(1); // loading
    def.resolve();
    await runAllTimers();
    expect(".o-autocomplete--dropdown-item").toHaveCount(2);
    expect(".oi-spin").toHaveCount(0);

    await contains(queryFirst(".o-autocomplete--dropdown-item")).click();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);

    // re-open the dropdown -> should not display the previous results
    def = Promise.withResolvers();
    await contains(".o-autocomplete input").click();
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);
    expect(".o-autocomplete--dropdown-item").toHaveCount(1);
    expect(".o-autocomplete--dropdown-item .oi-spin").toHaveCount(1); // loading
});

test("press enter on autocomplete with empty source", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="''" sources="this.sources"/>`;

        sources = buildSources(() => []);
    }

    await mountWithCleanup(Parent);
    expect(".o-autocomplete input").toHaveCount(1);
    expect(".o-autocomplete input").toHaveValue("");
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);

    // click inside the input and press "enter", because why not
    await contains(".o-autocomplete input").click();
    await runAllTimers();
    await contains(".o-autocomplete input").press("Enter");

    expect(".o-autocomplete input").toHaveCount(1);
    expect(".o-autocomplete input").toHaveValue("");
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
});

test("press enter on autocomplete with empty source (2)", async () => {
    // in this test, the source isn't empty at some point, but becomes empty as the user
    // updates the input's value.

    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="''" sources="this.sources"/>`;

        sources = buildSources((request) =>
            request.length > 2 ? [item("test A"), item("test B"), item("test C")] : []
        );
    }

    await mountWithCleanup(Parent);
    expect(".o-autocomplete input").toHaveCount(1);
    expect(".o-autocomplete input").toHaveValue("");

    await contains(".o-autocomplete input").edit("test", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);
    expect(".o-autocomplete--dropdown-menu .o-autocomplete--dropdown-item").toHaveCount(3);

    await contains(".o-autocomplete input").edit("t", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);

    await contains(".o-autocomplete input").press("Enter");
    expect(".o-autocomplete input").toHaveCount(1);
    expect(".o-autocomplete input").toHaveValue("t");
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
});

test.tags("desktop");
test("autofocus=true option work as expected", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="'Hello'" sources="this.sources" autofocus="true"/>`;

        sources = buildSources(() => [item("World"), item("Hello")]);
    }

    await mountWithCleanup(Parent);
    expect(".o-autocomplete input").toBeFocused();
});

test.tags("desktop");
test("autocomplete in edition keep edited value before select option", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`
            <button class="myButton" t-on-mouseover="this.onHover">My button</button>
            <AutoComplete value="this.state.value" sources="this.sources"/>
        `;

        sources = buildSources(() => [item("My Selection", this.onSelect.bind(this))]);
        state = proxy({ value: "Hello" });

        onHover() {
            this.state.value = "My Click";
        }
        onSelect() {
            this.state.value = "My Selection";
        }
    }

    await mountWithCleanup(Parent);
    await contains(".o-autocomplete input").edit("Yolo", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete input").toHaveValue("Yolo");

    // We want to simulate an external value edition (like a delayed onChange)
    await contains(".myButton").hover();
    expect(".o-autocomplete input").toHaveValue("Yolo");

    // Leave inEdition mode when selecting an option
    await contains(queryFirst(".o-autocomplete--dropdown-item")).click();
    expect(".o-autocomplete input").toHaveValue("My Selection");

    // Will also trigger the hover event
    await contains(".myButton").click();
    expect(".o-autocomplete input").toHaveValue("My Click");
});

test.tags("desktop");
test("autocomplete in edition keep edited value before blur", async () => {
    let count = 0;
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`
            <button class="myButton" t-on-mouseover="this.onHover">My button</button>
            <AutoComplete value="this.state.value" sources="[]"/>
        `;

        state = proxy({ value: "Hello" });

        onHover() {
            this.state.value = `My Click ${count++}`;
        }
    }

    await mountWithCleanup(Parent);
    await contains(".o-autocomplete input").edit("", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete input").toHaveValue("");

    // We want to simulate an external value edition (like a delayed onChange)
    await contains(".myButton").hover();
    expect(".o-autocomplete input").toHaveValue("");

    // Leave inEdition mode when blur the input
    await contains(document.body).click();
    expect(".o-autocomplete input").toHaveValue("");

    // Will also trigger the hover event
    await contains(".myButton").click();
    expect(".o-autocomplete input").toHaveValue("My Click 1");
});

test("correct sequence of blur, focus and select", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`
            <AutoComplete
                value="this.state.value"
                sources="this.sources"
                onBlur.bind="this.onBlur"
                onChange.bind="this.onChange"
                autoSelect="true"
            />
        `;

        state = proxy({ value: "" });
        sources = buildSources(() => [
            item("World", this.onSelect.bind(this)),
            item("Hello", this.onSelect.bind(this)),
        ]);

        onBlur() {
            expect.step("blur");
        }
        onChange() {
            expect.step("change");
        }
        onSelect(option) {
            this.state.value = option.label;
            expect.step(`select ${option.label}`);
        }
    }
    await mountWithCleanup(Parent);
    expect(".o-autocomplete input").toHaveCount(1);
    await contains(".o-autocomplete input").click();

    // Navigate suggestions using arrow keys
    let dropdownItemIds = queryAllAttributes(".dropdown-item", "id");
    expect(dropdownItemIds).toEqual(["autocomplete_0_0", "autocomplete_0_1"]);
    expect(queryAllAttributes(".dropdown-item", "role")).toEqual(["option", "option"]);
    expect(queryAllAttributes(".dropdown-item", "aria-selected")).toEqual(["true", "false"]);
    expect(".o-autocomplete--input").toHaveAttribute("aria-activedescendant", dropdownItemIds[0]);

    await contains(".o-autocomplete--input").press("ArrowDown");

    dropdownItemIds = queryAllAttributes(".dropdown-item", "id");
    expect(dropdownItemIds).toEqual(["autocomplete_0_0", "autocomplete_0_1"]);
    expect(queryAllAttributes(".dropdown-item", "role")).toEqual(["option", "option"]);
    expect(queryAllAttributes(".dropdown-item", "aria-selected")).toEqual(["false", "true"]);
    expect(".o-autocomplete--input").toHaveAttribute("aria-activedescendant", dropdownItemIds[1]);

    // Start typing hello and click on the result
    await contains(".o-autocomplete input").edit("h", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);
    await contains(".o-autocomplete--dropdown-item:last").click();
    expect.verifySteps(["change", "select Hello"]);
    expect(".o-autocomplete input").toBeFocused();

    // Clear input and focus out
    await contains(".o-autocomplete input").edit("", { confirm: false });
    await runAllTimers();
    await contains(document.body).click();
    expect.verifySteps(["change", "blur"]);
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
});

test.tags("desktop");
test("pick an option with the keyboard", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="''" sources="this.sources"/>`;

        sources = buildSources((request) =>
            ["World", "Hello"]
                .filter((label) => label.toLowerCase().includes(request))
                .map((label) => item(label, (option) => expect.step(option.label)))
        );
    }

    await mountWithCleanup(Parent);
    await contains(".o-autocomplete input").click();

    const dropdownItemIds = queryAllAttributes(".dropdown-item", "id");
    expect(dropdownItemIds).toEqual(["autocomplete_0_0", "autocomplete_0_1"]);
    expect(".o-autocomplete--input").toHaveAttribute("aria-activedescendant", dropdownItemIds[0]);

    await press("ArrowUp");
    await animationFrame();
    expect(".o-autocomplete--input").toHaveAttribute("aria-activedescendant", dropdownItemIds[1]);

    await press("ArrowDown");
    await animationFrame();
    expect(".o-autocomplete--input").toHaveAttribute("aria-activedescendant", dropdownItemIds[0]);

    await press("ArrowDown");
    await animationFrame();
    manuallyDispatchProgrammaticEvent(queryOne(".o-autocomplete input"), "focus");
    await animationFrame();
    expect(".o-autocomplete--dropdown-item:eq(1) .dropdown-item").toHaveClass("focus", {
        message: "the active option is kept when the input gets the focus back",
    });
    expect(".o-autocomplete--input").toHaveAttribute("aria-activedescendant", dropdownItemIds[1]);

    await press("Enter");
    await animationFrame();
    expect.verifySteps(["Hello"]);
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect(".o-autocomplete--input").not.toHaveAttribute("aria-activedescendant");

    await contains(".o-autocomplete input").click();
    await press("ArrowDown");
    await animationFrame();
    await contains(".o-autocomplete input").edit("w", { confirm: false });
    await press("Enter");
    await runAllTimers();
    expect.verifySteps(["World"], {
        message: "enter pressed right after typing selects the first option of the new search",
    });
});

test("autocomplete always closes on click away", async () => {
    class Parent extends Component {
        static template = xml`<AutoComplete value="this.state.value" sources="this.sources" autoSelect="true"/>`;
        static components = { AutoComplete };

        state = proxy({ value: "" });
        sources = buildSources(() => [
            item("World", this.onSelect.bind(this)),
            item("Hello", this.onSelect.bind(this)),
        ]);

        onSelect(option) {
            this.state.value = option.label;
        }
    }
    await mountWithCleanup(Parent);
    expect(".o-autocomplete input").toHaveCount(1);
    await contains(".o-autocomplete input").click();
    expect(".o-autocomplete--dropdown-item").toHaveCount(2);
    await pointerDown(".o-autocomplete--dropdown-item:last");
    await pointerUp(document.body);
    expect(".o-autocomplete--dropdown-item").toHaveCount(2);
    await contains(document.body).click();
    expect(".o-autocomplete--dropdown-item").toHaveCount(0);
});

test("autocomplete dropdown remains open when props.value changes", async () => {
    let state;
    class Parent extends Component {
        static template = xml`<AutoComplete value="this.state.value" sources="this.sources" autoSelect="true"/>`;
        static components = { AutoComplete };

        setup() {
            this.sources = buildSources(() => [item("World"), item("Hello")]);
            this.state = proxy({ value: "" });
            state = this.state;
        }
    }
    await mountWithCleanup(Parent);
    expect(".o-autocomplete input").toHaveValue("");
    await contains(".o-autocomplete input").click();
    expect(".o-autocomplete--dropdown-item").toHaveCount(2);

    state.value = "World";
    await animationFrame();
    expect(".o-autocomplete input").toHaveValue("World");
    expect(".o-autocomplete--dropdown-item").toHaveCount(2);
});

test("autocomplete trim spaces for search", async () => {
    const ITEMS = [item("World"), item("Hello")];

    class Parent extends Component {
        static template = xml`<AutoComplete value="this.state.value" sources="this.sources"/>`;
        static components = { AutoComplete };

        state = proxy({ value: " World" });
        sources = buildSources((request) => ITEMS.filter(({ label }) => label.startsWith(request)));
    }
    await mountWithCleanup(Parent);
    await contains(`.o-autocomplete input`).click();
    expect(queryAllTexts(`.o-autocomplete--dropdown-item`)).toEqual(["World", "Hello"]);
});

test("tab and shift+tab close the dropdown", async () => {
    class Parent extends Component {
        static template = xml`<AutoComplete value="this.state.value" sources="this.sources"/>`;
        static components = { AutoComplete };

        state = proxy({ value: "" });
        sources = buildSources(() => [item("World"), item("Hello")]);
    }
    await mountWithCleanup(Parent);
    const input = ".o-autocomplete input";
    const dropdown = ".o-autocomplete--dropdown-menu";
    expect(input).toHaveCount(1);
    // Tab
    await contains(input).click();
    expect(dropdown).toBeVisible();
    await press("Tab");
    await animationFrame();
    expect(dropdown).not.toHaveCount();
    expect(input).toBeFocused();
    // Shift + Tab
    await contains(input).click();
    expect(dropdown).toBeVisible();
    await press("Tab", { shiftKey: true });
    await animationFrame();
    expect(dropdown).not.toHaveCount();
    expect(input).toBeFocused();
});

test("leaving the input picks the first suggestion when selectOnBlur is true", async () => {
    class Parent extends Component {
        static template = xml`
            <AutoComplete
                value="this.state.value"
                sources="this.sources"
                selectOnBlur="true"
                onBlur="this.onBlur"
            />
        `;
        static components = { AutoComplete };

        state = proxy({ value: "" });
        sources = buildSources((request) => [
            ...(request ? [] : [{ label: "Start typing..." }]),
            item("World", this.onSelect.bind(this)),
            item("Hello", this.onSelect.bind(this)),
        ]);

        onSelect(option) {
            this.state.value = option.label;
            expect.step(option.label);
        }

        onBlur() {
            expect.step("blur");
        }
    }

    await mountWithCleanup(Parent);
    const input = ".o-autocomplete input";
    await contains(input).click();
    expect(".o-autocomplete--dropdown-menu").toBeVisible();
    queryFirst(input).blur();
    await animationFrame();
    expect(input).toHaveValue("", { message: "an unselectable first option is not picked" });
    expect.verifySteps(["blur"]);

    await contains(input).edit("o", { confirm: false });
    await runAllTimers();
    queryFirst(input).blur();
    await animationFrame();
    expect(input).toHaveValue("World");
    expect.verifySteps(["World", "blur"]);
});

test("Clicking away without typing keeps the value when selectOnBlur is true", async () => {
    class Parent extends Component {
        static template = xml`<AutoComplete value="this.state.value" sources="this.sources" selectOnBlur="true"/>`;
        static components = { AutoComplete };

        state = proxy({ value: "Hello" });
        sources = buildSources(() => [
            item("World", this.onSelect.bind(this)),
            item("Hello", this.onSelect.bind(this)),
        ]);

        onSelect(option) {
            this.state.value = option.label;
            expect.step(option.label);
        }
    }

    await mountWithCleanup(Parent);
    const input = ".o-autocomplete input";
    await contains(input).click();
    expect(".o-autocomplete--dropdown-menu").toBeVisible();
    queryFirst(input).blur();
    await animationFrame();
    expect(input).toHaveValue("Hello");
    expect.verifySteps([]);
});

test("Clicking away while the search is pending does not select an outdated option", async () => {
    class Parent extends Component {
        static template = xml`<AutoComplete value="this.state.value" sources="this.sources" selectOnBlur="true"/>`;
        static components = { AutoComplete };

        state = proxy({ value: "" });
        sources = buildSources((term) =>
            [
                item("World", this.onSelect.bind(this)),
                item("Hello", this.onSelect.bind(this)),
            ].filter((option) => option.label.toLowerCase().includes(term.toLowerCase()))
        );

        onSelect(option) {
            this.state.value = option.label;
            expect.step(option.label);
        }
    }

    await mountWithCleanup(Parent);
    const input = ".o-autocomplete input";
    await contains(input).click();
    expect(queryAllTexts(".o-autocomplete--dropdown-item")).toEqual(["World", "Hello"]);

    // Options are still the ones of the empty search when the input is blurred
    await contains(input).edit("foo", { confirm: false });
    queryFirst(input).blur();
    await animationFrame();
    expect(input).toHaveValue("foo");
    expect.verifySteps([]);

    await runAllTimers();
    expect(input).toHaveValue("foo");
    expect.verifySteps([]);
});

test("Clicking away does not select anything when the first option is unselectable", async () => {
    class Parent extends Component {
        static template = xml`<AutoComplete value="this.state.value" sources="this.sources" selectOnBlur="true"/>`;
        static components = { AutoComplete };

        state = proxy({ value: "" });
        sources = buildSources(() => [
            { label: "Group title" },
            item("World", this.onSelect.bind(this)),
        ]);

        onSelect(option) {
            this.state.value = option.label;
            expect.step(option.label);
        }
    }

    await mountWithCleanup(Parent);
    const input = ".o-autocomplete input";
    await contains(input).edit("W", { confirm: false });
    await runAllTimers();
    expect(queryAllTexts(".o-autocomplete--dropdown-item")).toEqual(["Group title", "World"]);

    await pointerDown(document.body);
    await animationFrame();
    expect(input).toHaveValue("W");
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect.verifySteps([]);
});

test("selectOnBlur doesn't interfere with selecting by mouse clicking", async () => {
    class Parent extends Component {
        static template = xml`<AutoComplete value="this.state.value" sources="this.sources" selectOnBlur="true"/>`;
        static components = { AutoComplete };

        state = proxy({ value: "" });
        sources = buildSources(() => [
            item("World", this.onSelect.bind(this)),
            item("Hello", this.onSelect.bind(this)),
        ]);

        onSelect(option) {
            this.state.value = option.label;
            expect.step(option.label);
        }
    }

    await mountWithCleanup(Parent);
    const input = ".o-autocomplete input";
    await contains(input).click();
    await contains(".o-autocomplete--dropdown-item:last").click();
    expect(input).toHaveValue("Hello");
    expect.verifySteps(["Hello"]);
});

test("autocomplete scrolls when moving with arrows", async () => {
    class Parent extends Component {
        static template = xml`
            <style>
                .o-autocomplete--dropdown-menu {
                    max-height: 100px;
                }
            </style>
            <AutoComplete value="this.state.value" sources="this.sources" autoSelect="true"/>
        `;
        static components = { AutoComplete };

        state = proxy({ value: "" });
        sources = buildSources(() => [
            item("Never"),
            item("Gonna"),
            item("Give"),
            item("You"),
            item("Up"),
        ]);
    }
    const dropdownSelector = ".o-autocomplete--dropdown-menu";
    const activeItemSelector = ".o-autocomplete--dropdown-item .focus";
    const msgInView = "active item should be in view within dropdown";
    const msgNotInView = "item should not be in view within dropdown";
    await mountWithCleanup(Parent);
    expect(".o-autocomplete input").toHaveCount(1);
    // Open with arrow key.
    await contains(".o-autocomplete input").focus();
    await press("ArrowDown");
    await animationFrame();
    expect(".o-autocomplete--dropdown-item").toHaveCount(5);
    expect(isScrollable(dropdownSelector)).toBe(true, { message: "dropdown should be scrollable" });
    // First element focused and visible (dropdown is not scrolled yet).
    expect(".o-autocomplete--dropdown-item:first-child a").toHaveClass("focus");
    expect(isInViewWithinScrollableY(activeItemSelector)).toBe(true, { message: msgInView });
    // Navigate with the arrow keys. Go to the last item.
    expect(isInViewWithinScrollableY(".o-autocomplete--dropdown-item:contains('Up')")).toBe(false, {
        message: "'Up' " + msgNotInView,
    });
    await press("ArrowUp");
    await animationFrame();
    expect(activeItemSelector).toHaveText("Up");
    expect(isInViewWithinScrollableY(activeItemSelector)).toBe(true, { message: msgInView });
    // Navigate to an item that is not currently visible.
    expect(isInViewWithinScrollableY(".o-autocomplete--dropdown-item:contains('Never')")).toBe(
        false,
        { message: "'Never' " + msgNotInView }
    );
    for (let i = 0; i < 4; i++) {
        await press("ArrowUp");
    }
    await animationFrame();
    expect(activeItemSelector).toHaveText("Never");
    expect(isInViewWithinScrollableY(activeItemSelector)).toBe(true, { message: msgInView });
    expect(isInViewWithinScrollableY(".o-autocomplete--dropdown-item:last")).toBe(false, {
        message: "last " + msgNotInView,
    });
});

test("source with option slot", async () => {
    class Parent extends Component {
        static template = xml`
            <AutoComplete value="''" sources="this.sources">
                <t t-set-slot="use_this_slot" t-slot-scope="scope">
                    <div class="slot_item">
                        <t t-out="scope.data.id"/>: <t t-out="scope.label"/>
                    </div>
                </t>
            </AutoComplete>
        `;
        static components = { AutoComplete };

        sources = buildSources(
            () => [item("Hello", () => {}, { id: 1 }), item("World", () => {}, { id: 2 })],
            { optionSlot: "use_this_slot" }
        );
    }

    await mountWithCleanup(Parent);
    await contains(`.o-autocomplete input`).click();
    expect(queryAllTexts(`.o-autocomplete--dropdown-item .slot_item`)).toEqual([
        "1: Hello",
        "2: World",
    ]);
});

test("pick an option among unselectable ones", async () => {
    class Parent extends Component {
        static template = xml`
            <AutoComplete value="''" sources="this.sources"/>
        `;
        static components = { AutoComplete };

        sources = buildSources(() => [
            { label: "unselectable" },
            item("selectable", this.onSelect.bind(this)),
            { label: "selectable" },
            { label: "unselectable" },
        ]);

        onSelect(option) {
            expect.step(`selected: ${option.label}`);
        }
    }

    await mountWithCleanup(Parent);
    await contains(`.o-autocomplete input`).click();
    expect(`.o-autocomplete--input`).toHaveAttribute("aria-activedescendant", "autocomplete_0_1");
    expect(`.dropdown-item#autocomplete_0_1`).toHaveText("selectable");
    expect(`.dropdown-item#autocomplete_0_1`).toHaveAttribute("aria-selected", "true");

    await press("arrowup");
    await animationFrame();
    expect(`.o-autocomplete--input`).toHaveAttribute("aria-activedescendant", "autocomplete_0_1");

    await press("arrowdown");
    await animationFrame();
    expect(`.o-autocomplete--input`).toHaveAttribute("aria-activedescendant", "autocomplete_0_1");

    expect(`.o-autocomplete--input`).toBeFocused();
    await contains(`.dropdown-item:eq(0)`).click();
    expect(`.o-autocomplete--input`).toBeFocused();
    expect(".o-autocomplete--dropdown-menu").toBeVisible();
    expect.verifySteps([]);

    await contains(`.dropdown-item:eq(2)`).click();
    expect(`.o-autocomplete--input`).toBeFocused();
    expect(".o-autocomplete--dropdown-menu").toBeVisible();
    expect.verifySteps([]);

    await contains(`.dropdown-item:eq(1)`).click();
    expect(`.o-autocomplete--input`).toBeFocused();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect.verifySteps(["selected: selectable"]);
});

test.tags("desktop");
test("clicking in the menu doesn't blur the input", async () => {
    class Parent extends Component {
        static template = xml`
            <AutoComplete value="''" sources="this.sources" onBlur="this.onBlur"/>
        `;
        static components = { AutoComplete };

        sources = buildSources(() => [
            { label: "unselectable" },
            item("selectable", this.onSelect),
        ]);

        onSelect(option) {
            expect.step(`selected: ${option.label}`);
        }

        onBlur() {
            expect.step("blur");
        }
    }

    await mountWithCleanup(Parent);
    await contains(".o-autocomplete input").click();
    await contains(".dropdown-item:eq(0)").click();
    expect.verifySteps([]);

    await contains(".dropdown-item:eq(1)").click();
    expect.verifySteps(["selected: selectable"]);
});

test("pick an option from an autocomplete inside a dropdown", async () => {
    class Parent extends Component {
        static template = xml`
            <Dropdown>
                <button class="parent-toggle">Open</button>
                <t t-set-slot="content">
                    <div class="parent-content">
                        <AutoComplete value="this.state.value" sources="this.sources"/>
                    </div>
                </t>
            </Dropdown>
        `;
        static components = { AutoComplete, Dropdown };

        state = proxy({ value: "" });
        sources = buildSources(() => [
            item("World", this.onSelect.bind(this)),
            item("Hello", this.onSelect.bind(this)),
        ]);

        onSelect(option) {
            this.state.value = option.label;
            expect.step(option.label);
        }
    }

    await mountWithCleanup(Parent);
    await contains(".parent-toggle").click();
    await contains(".o-autocomplete input").click();
    expect(".o-autocomplete--dropdown-menu").toBeVisible();
    expect(".parent-content").toBeVisible();

    await contains(".o-autocomplete--dropdown-item:last").click();
    expect.verifySteps(["Hello"]);
    expect(".o-autocomplete input").toHaveValue("Hello");
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect(".parent-content").toBeVisible({ message: "the parent dropdown stays open" });
});

test("pick an option from an autocomplete inside a dialog", async () => {
    class AutoCompleteDialog extends Component {
        static template = xml`
            <Dialog title="'Dialog'">
                <AutoComplete value="''" sources="this.sources"/>
            </Dialog>
        `;
        static components = { AutoComplete, Dialog };

        sources = buildSources(() => [item("World", () => expect.step("World"))]);
    }

    await mountWithCleanup(MainComponentsContainer);
    getService("dialog").add(AutoCompleteDialog);
    await animationFrame();
    await contains(".modal .o-autocomplete input").click();
    const { x, y, width, height } = queryRect(".o-autocomplete--dropdown-item");
    const topElement = document.elementFromPoint(x + width / 2, y + height / 2);
    expect(topElement.closest(".o-autocomplete--dropdown-item")).not.toBe(null, {
        message: "the menu is displayed above the dialog",
    });

    await contains(".o-autocomplete--dropdown-item").click();
    expect.verifySteps(["World"]);
    expect(".modal").toHaveCount(1);
});

test.tags("desktop");
test("the active option follows the mouse only when it moves", async () => {
    class Parent extends Component {
        static template = xml`<AutoComplete value="''" sources="this.sources"/>`;
        static components = { AutoComplete };

        sources = buildSources(() => [item("one"), item("two"), item("three")]);
    }

    await mountWithCleanup(Parent);
    queryOne(`.o-autocomplete input`).focus();
    queryOne(`.o-autocomplete input`).click();
    await animationFrame();
    const items = queryAll(".o-autocomplete--dropdown-item .dropdown-item");
    expect(items[0]).toHaveClass("focus");

    // e.g. the menu opens below a still cursor
    manuallyDispatchProgrammaticEvent(items[1], "mouseenter");
    await animationFrame();
    expect(items[1]).not.toHaveClass("focus");

    await press("arrowdown");
    await animationFrame();
    expect(items[1]).toHaveClass("focus");

    await hover(items[2]);
    await animationFrame();
    expect(items[1]).not.toHaveClass("focus");
    expect(items[2]).toHaveClass("focus");
});

test("do not attempt to scroll if element is null", async () => {
    const def = Promise.withResolvers();
    class Parent extends Component {
        static template = xml`<AutoComplete value="''" sources="this.sources" />`;
        static components = { AutoComplete };

        sources = [
            buildSources(async () => {
                await def.promise;
                return [item("delayed one"), item("delayed two"), item("delayed three")];
            }),
            buildSources(Array.from(Array(20)).map((_, index) => item(`item ${index}`))),
        ].flat();
    }

    await mountWithCleanup(Parent);
    queryOne(`.o-autocomplete input`).focus();
    queryOne(`.o-autocomplete input`).click();
    await animationFrame();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);
    expect(".o-autocomplete--dropdown-menu .dropdown-item").toHaveCount(21);
    expect(".o-autocomplete--dropdown-menu .dropdown-item:eq(0)").toHaveClass("o_loading");

    def.resolve();
    await animationFrame();
    expect(".o-autocomplete--dropdown-menu .dropdown-item").toHaveCount(23); // + 3 items - loading
});

test("input disables browser autocomplete by default", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="'Hello'" sources="this.sources"/>`;
        sources = buildSources(() => [item("World"), item("Hello")]);
    }

    await mountWithCleanup(Parent);
    expect(".o-autocomplete--input").toHaveAttribute("autocomplete", "off");
});

test("browser autocomplete attribute can be overridden via prop", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="'Hello'" sources="this.sources" autocomplete="'name'"/>`;
        sources = buildSources(() => [item("World"), item("Hello")]);
    }

    await mountWithCleanup(Parent);
    expect(".o-autocomplete--input").toHaveAttribute("autocomplete", "name");
});

test("menu is at least as wide as the input, unless displayed beside it", async () => {
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`
            <div style="margin-top: 300px; width: 200px;">
                <AutoComplete value="''" sources="this.sources" menuPosition="this.menuPosition()"/>
            </div>
        `;
        menuPosition = signal();
        sources = buildSources(() => [item("World"), item("Hello")]);
    }

    const parent = await mountWithCleanup(Parent);
    const input = ".o-autocomplete--input";
    const menu = ".o-autocomplete--dropdown-menu";
    await contains(input).click();
    expect(menu).toHaveStyle({ "min-width": queryRect(input).width });

    await contains(input).click();
    parent.menuPosition.set("top");
    await animationFrame();
    await contains(input).click();
    expect(queryRect(menu).bottom).toBeLessThan(queryRect(input).top + 1);
    expect(menu).toHaveStyle({ "min-width": queryRect(input).width });

    await contains(input).click();
    parent.menuPosition.set("right");
    await animationFrame();
    await contains(input).click();
    expect(queryRect(menu).left).toBeGreaterThan(queryRect(input).right - 1);
    expect(queryOne(menu).style.minWidth).toBe("");
});

test("skip handling input when destroyed while loading", async () => {
    const optionsDoLoad = Promise.withResolvers();
    class Parent extends Component {
        static components = { AutoComplete };
        static template = xml`<AutoComplete value="''" sources="this.sources"/>`;

        sources = buildSources(async () => {
            await optionsDoLoad.promise;
            return [item("World", this.onSelect.bind(this))];
        });

        onSelect(option) {
            expect.step(option.label);
        }
    }

    await mountWithCleanup(Parent);
    await contains(".o-autocomplete input").fill("W", { confirm: false });
    await runAllTimers();
    await press("Enter");

    destroyApp();
    optionsDoLoad.resolve();
    await animationFrame();
    expect.verifySteps([]);
});
