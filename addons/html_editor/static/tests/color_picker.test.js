import { test, expect, mockUserAgent } from "@odoo/hoot";
import {
    press,
    click,
    animationFrame,
    queryOne,
    hover,
    manuallyDispatchProgrammaticEvent,
    queryAll,
} from "@odoo/hoot-dom";
import { Component, proxy, t, useProps, xml } from "@odoo/owl";
import { defineStyle, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { ColorPicker, DEFAULT_COLORS } from "@html_editor/components/color_picker/color_picker";
import { CustomColorPicker } from "@html_editor/components/color_picker/custom_color_picker/custom_color_picker";
import { registry } from "@web/core/registry";
import { getIframeInput } from "./_helpers/iframe_input";

test("basic rendering", async () => {
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "",
                defaultTab: "",
            },
            applyColor() {},
        },
    });
    expect(".o_font_color_selector").toHaveCount(1);
    expect(".o_font_color_selector .btn-tab").toHaveCount(2);
    expect(".o_font_color_selector .btn[data-icon='delete'].oi-filled").toHaveCount(1);
    expect(".o_font_color_selector .o_colorpicker_section").toHaveCount(1);
    expect(".o_font_color_selector .o_colorpicker_section .o_color_button").toHaveCount(5);
    expect(".o_font_color_selector .o_color_section .o_color_button[data-color]").toHaveCount(
        DEFAULT_COLORS.flat().length
    );
});

test("basic rendering with selected color", async () => {
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "#B5D6A5",
                defaultTab: "",
            },
            applyColor() {},
        },
    });
    expect(".o_font_color_selector").toHaveCount(1);
    expect(".o_font_color_selector .o_color_section .o_color_button[data-color]").toHaveCount(
        DEFAULT_COLORS.flat().length
    );
    expect(
        ".o_font_color_selector .o_color_section .o_color_button[data-color='#B5D6A5'].selected"
    ).toHaveCount(1);
});

test("keyboard navigation", async () => {
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "",
                defaultTab: "",
            },
            applyColor() {},
        },
    });
    // select the first color
    await click(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:first-of-type"
    );
    await animationFrame();
    expect(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:first-of-type"
    ).toBeFocused();

    // move to the second color
    await press("arrowright");
    expect(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:nth-of-type(2)"
    ).toBeFocused();

    // select the second color using Enter key
    await press("enter");
    await animationFrame();
    expect(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:nth-of-type(2)"
    ).toHaveClass("selected");

    // move back to the first color
    await press("arrowleft");
    expect(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:first-of-type"
    ).toBeFocused();

    // cannot move if no previous color
    await press("arrowleft");
    expect(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:first-of-type"
    ).toBeFocused();

    // move the color below
    await press("arrowdown");
    expect(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:nth-of-type(9)"
    ).toBeFocused();

    // move back to the first color
    await press("arrowup");
    expect(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:first-of-type"
    ).toBeFocused();

    // select the last color of the first row
    await click(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:nth-of-type(8)"
    );
    await animationFrame();

    // move to the first color of the second row
    await press("arrowright");
    expect(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:nth-of-type(9)"
    ).toBeFocused();

    // move back to the last color of the first row
    await press("arrowleft");
    expect(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:nth-of-type(8)"
    ).toBeFocused();

    // select the last color
    await click(".o_font_color_selector .o_color_section .o_color_button[data-color]:last-of-type");
    await animationFrame();
    expect(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:last-of-type"
    ).toBeFocused();

    // cannot move if no next color
    await press("arrowright");
    expect(
        ".o_font_color_selector .o_color_section .o_color_button[data-color]:last-of-type"
    ).toBeFocused();
});

class AdditionalTab extends Component {
    static template = xml`
        <div class="container" t-on-mouseover="this.props.onColorPointerOver" t-on-mouseout="this.props.onColorPointerOut">
            <button class="o_color_picker_button btn p-1 m-1" data-color="#FFFF00" style="background-color: #ffff00; width: auto">
                <div>Hover me</div>
            </button>
        </div>
    `;
    props = useProps({
        onColorPointerOver: t.function(),
        onColorPointerOut: t.function(),
    });
}

test.tags("desktop");
test("should trigger color preview callbacks only once when hovering button having nested elements", async () => {
    registry.category("color_picker_tabs").add("html_editor.test", {
        id: "test",
        name: "Test",
        component: AdditionalTab,
    });
    let pointerHoverCounter = 0;
    let pointerOutCounter = 0;
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "#B5D6A5",
                defaultTab: "test",
            },
            applyColor() {},
            applyColorPreview() {
                pointerHoverCounter++;
            },
            applyColorResetPreview() {
                pointerOutCounter++;
            },
            enabledTabs: ["solid", "custom", "test"],
        },
    });
    expect(".o_font_color_selector").toHaveCount(1);
    expect("button.test-tab").toHaveClass("active");

    // Hover in
    await hover("div.container");
    await hover("button[data-color='#FFFF00']");
    await hover("button[data-color='#FFFF00'] div");

    // Hover out
    await hover("button[data-color='#FFFF00']");
    await hover("div.container");

    expect(pointerHoverCounter).toBe(1);
    expect(pointerOutCounter).toBe(1);
});

test("colorpicker inside the builder are linked to the builder theme colors", async () => {
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "",
                defaultTab: "",
            },
            applyColor() {},
            cssVarColorPrefix: "xyz-",
        },
    });
    const getButtonColor = (sel) => getComputedStyle(queryOne(sel)).backgroundColor;

    defineStyle(`
        :root {
            --o-color-1: rgb(113, 75, 103);
            --o-color-2: rgb(45, 49, 66);
            --xyz-o-color-1: rgb(113, 75, 103);
            --xyz-o-color-2: rgb(45, 49, 66);
        }
    `);
    expect(getButtonColor("button[data-color='o-color-1']")).toBe("rgb(113, 75, 103)");
    expect(getButtonColor("button[data-color='o-color-2']")).toBe("rgb(45, 49, 66)");

    defineStyle(`
        :root {
            --xyz-o-color-1: rgb(0, 0, 255);
            --xyz-o-color-2: rgb(0, 255, 0);
        }
    `);
    expect(getButtonColor("button[data-color='o-color-1']")).toBe("rgb(0, 0, 255)");
    expect(getButtonColor("button[data-color='o-color-2']")).toBe("rgb(0, 255, 0)");
});

test("colorpicker outside the builder are not linked to the builder theme colors", async () => {
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "",
                defaultTab: "",
            },
            applyColor() {},
        },
    });
    const getButtonColor = (sel) => getComputedStyle(queryOne(sel)).backgroundColor;

    defineStyle(`
        :root {
            --o-color-1: rgb(113, 75, 103);
            --o-color-2: rgb(45, 49, 66);
            --xyz-o-color-1: rgb(113, 75, 103);
            --xyz-o-color-2: rgb(45, 49, 66);
        }
    `);
    expect(getButtonColor("button[data-color='o-color-1']")).toBe("rgb(113, 75, 103)");
    expect(getButtonColor("button[data-color='o-color-2']")).toBe("rgb(45, 49, 66)");

    defineStyle(`
        :root {
            --xyz-o-color-1: rgb(0, 0, 255);
            --xyz-o-color-2: rgb(0, 255, 0);
        }
    `);
    expect(getButtonColor("button[data-color='o-color-1']")).toBe("rgb(113, 75, 103)");
    expect(getButtonColor("button[data-color='o-color-2']")).toBe("rgb(45, 49, 66)");
});

test("solid tab colors show their name and hexadecimal value as tooltip", async () => {
    defineStyle(`:root { --o-color-1: rgb(51, 122, 183); }`);
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "",
                defaultTab: "solid",
            },
            applyColor() {},
        },
    });
    expect("button[data-color='o-color-1']").toHaveAttribute("title", "#337AB7");
    expect("button[data-color='#9C9C94']").toHaveAttribute("title", "Silver\n#9C9C94");
    expect("button[data-color='#E79C9C']").toHaveAttribute("title", "Light coral\n#E79C9C");
});

test("custom tab colors show their hexadecimal value with transparency as tooltip", async () => {
    defineStyle(`:root { --xyz-900: rgb(33, 37, 41); }`);
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "",
                defaultTab: "custom",
            },
            applyColor() {},
            getUsedCustomColors: () => ["rgba(255, 0, 0, 0.5)", "#f5f5dc"],
            cssVarColorPrefix: "xyz-",
        },
    });
    expect("button[data-color='rgba(255, 0, 0, 0.5)']").toHaveAttribute("title", "#FF000080");
    expect("button[data-color='#f5f5dc']").toHaveAttribute("title", "#F5F5DC");
    expect("button[data-color='900']").toHaveAttribute("title", "#212529");
});

test("custom color picker sets default color as selected", async () => {
    await mountWithCleanup(CustomColorPicker, {
        props: {
            defaultColor: "#FF0000",
        },
    });
    const hexInputEl = await getIframeInput(
        ".o_color_picker_inputs iframe.o_hex_iframe",
        "input[name='hex_input']"
    );
    expect(hexInputEl).toHaveValue("#FF0000");
});

test("should preserve color slider when picking max lightness color", async () => {
    class TestColorPicker extends Component {
        static template = xml`
            <div style="width: 222px">
                <CustomColorPicker selectedColor="this.state.color" onColorPreview.bind="this.onColorChange" onColorSelect.bind="this.onColorChange"/>
            </div>`;
        static components = { CustomColorPicker };
        setup() {
            this.state = proxy({
                color: "#FFFF00",
            });
        }
        onColorChange({ cssColor }) {
            this.state.color = cssColor;
        }
    }
    await mountWithCleanup(TestColorPicker);
    const colorPickerArea = queryOne(".o_color_pick_area");
    const colorPickerRect = colorPickerArea.getBoundingClientRect();

    const clientX = colorPickerRect.left + colorPickerRect.width / 2;
    const clientY = colorPickerRect.top; // Lightness 100%
    manuallyDispatchProgrammaticEvent(colorPickerArea, "pointerdown", {
        clientX,
        clientY,
    });
    manuallyDispatchProgrammaticEvent(colorPickerArea, "pointerup", {
        clientX,
        clientY,
    });

    await animationFrame();
    expect(colorPickerArea).toHaveStyle({ backgroundColor: "rgb(255, 255, 0)" });
});

test("custom color picker change color on click in hue slider", async () => {
    await mountWithCleanup(CustomColorPicker, { props: { selectedColor: "#FF0000" } });
    const hexInputEl = await getIframeInput(
        ".o_color_picker_inputs iframe.o_hex_iframe",
        "input[name='hex_input']"
    );
    expect(hexInputEl).toHaveValue("#FF0000");
    await click(".o_color_slider");
    await animationFrame();
    expect(hexInputEl).not.toHaveValue("#FF0000");
});

class ExtraTab extends Component {
    static template = xml`<p>Color picker extra tab</p>`;
}

test("can register an extra tab", async () => {
    registry.category("color_picker_tabs").add("html_editor.extra", {
        id: "extra",
        name: "Extra",
        component: ExtraTab,
    });
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "#FF0000",
                defaultTab: "",
            },
            applyColor() {},
            enabledTabs: ["solid", "custom", "extra"],
        },
    });
    expect(".o_font_color_selector .btn-tab").toHaveCount(3);
    await click("button.extra-tab");
    await animationFrame();
    expect("button.extra-tab").toHaveClass("active");
    expect(".o_font_color_selector>p:last-child").toHaveText("Color picker extra tab");
    registry.category("color_picker_tabs").remove("html_editor.extra");
});

test("should mark default color as selected when it is selected", async () => {
    defineStyle(`
        :root {
            --900: #212527;
        }
    `);
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "#212527",
                defaultTab: "custom",
            },
            applyColor() {},
        },
    });
    expect(".o_color_button[data-color='900']").toHaveClass("selected");
});

test("icon-only buttons specify aria-label and hide their icon", async () => {
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "",
                defaultTab: "custom",
            },
            applyColor() {},
        },
    });
    expect(".o_color_picker_reset").toHaveAttribute("aria-label", "Reset");
    if (window.EyeDropper) {
        const eyeDropperButton = "button[title='Pick a color from the screen']";
        expect(eyeDropperButton).toHaveAttribute("aria-label", "Pick a color from the screen");
        expect(`${eyeDropperButton} .oi`).toHaveAttribute("aria-hidden", "true");
    }
});

test("mobile tab selector hides its icon", async () => {
    mockUserAgent("android");
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "",
                defaultTab: "",
            },
            applyColor() {},
        },
    });
    expect(".o_font_color_selector .oi[data-icon='arrow_drop_down']").toHaveAttribute(
        "aria-hidden",
        "true"
    );
});

test.tags("desktop");
test("every button of the color picker has the button type", async () => {
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "#FF0000",
                defaultTab: "solid",
            },
            applyColor() {},
            enabledTabs: ["solid", "custom", "gradient"],
        },
    });
    const expectButtonType = () => {
        for (const el of queryAll(".o_font_color_selector button")) {
            expect(el).toHaveAttribute("type", "button", {
                message: `"${el.className}" should have the button type`,
            });
        }
    };
    expectButtonType();
    await click("button.custom-tab");
    await animationFrame();
    expectButtonType();
    await click("button.gradient-tab");
    await animationFrame();
    await click(".o_custom_gradient_button");
    await animationFrame();
    await click(".o_type_row button:contains('Radial')");
    await animationFrame();
    expect(".o_radial_size_row button").toHaveCount(4);
    expectButtonType();
});

test("mobile tab selector has the button type", async () => {
    mockUserAgent("android");
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "",
                defaultTab: "",
            },
            applyColor() {},
        },
    });
    expect(".o_font_color_selector button:has(.oi[data-icon='arrow_drop_down'])").toHaveAttribute(
        "type",
        "button"
    );
});
