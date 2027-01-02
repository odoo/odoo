import { test, expect } from "@odoo/hoot";
import { animationFrame, click, queryAll } from "@odoo/hoot-dom";
import { ColorPicker } from "@html_editor/components/color_picker/color_picker";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";

test("custom gradient must be defined", async () => {
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "",
                defaultTab: "gradient",
            },
            applyColor() {},
            enabledTabs: ["gradient"],
        },
    });
    await click(".o_custom_gradient_button");
    await animationFrame();
    expect(".gradient-colors input[type='range']").toHaveCount(2);
});

test("gradients show their type, angle and colors as tooltip", async () => {
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "",
                defaultTab: "gradient",
            },
            applyColor() {},
            enabledTabs: ["gradient"],
            getUsedCustomColors: () => [
                "radial-gradient(circle farthest-corner at 25% 25%, rgb(255, 0, 0) 0%, rgb(0, 0, 255) 100%)",
                "conic-gradient(from 90deg at 50% 50%, rgb(255, 0, 0) 0%, rgb(0, 0, 255) 100%)",
            ],
        },
    });
    expect(
        "button[data-color='linear-gradient(135deg, rgb(255, 204, 51) 0%, rgb(226, 51, 255) 100%)']"
    ).toHaveAttribute("title", "Linear gradient 135°: #FFCC33, #E233FF");
    expect("button[data-color^='radial-gradient']").toHaveAttribute(
        "title",
        "Radial gradient: #FF0000, #0000FF"
    );
    expect("button[data-color^='conic-gradient']").toHaveAttribute(
        "title",
        "Conic gradient 90°: #FF0000, #0000FF"
    );
});

test("gradient color stops show their hexadecimal value as tooltip", async () => {
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor:
                    "linear-gradient(135deg, rgb(255, 204, 51) 0%, rgb(226, 51, 255) 100%)",
                defaultTab: "gradient",
            },
            applyColor() {},
            enabledTabs: ["gradient"],
        },
    });
    await click(".o_custom_gradient_button");
    await animationFrame();
    expect(".gradient-colors input[type='range']:eq(0)").toHaveAttribute("title", "#FFCC33");
    expect(".gradient-colors input[type='range']:eq(1)").toHaveAttribute("title", "#E233FF");
});

async function openCustomGradient(type) {
    await mountWithCleanup(ColorPicker, {
        props: {
            state: {
                selectedColor: "",
                defaultTab: "gradient",
            },
            applyColor() {},
            enabledTabs: ["gradient"],
        },
    });
    await click(".o_custom_gradient_button");
    await animationFrame();
    if (type) {
        await click(`.o_type_row button:contains('${type}')`);
        await animationFrame();
    }
}

test.tags("desktop");
test("gradient type and size buttons specify aria-pressed", async () => {
    await openCustomGradient("Radial");
    expect(".o_type_row button:contains('Radial')").toHaveAttribute("aria-pressed", "true");
    expect(".o_type_row button:contains('Linear')").toHaveAttribute("aria-pressed", "false");
    expect(".o_type_row button:contains('Conic')").toHaveAttribute("aria-pressed", "false");
    expect(".o_radial_size_row button[aria-pressed='true']").toHaveCount(1);
    await click("button[title='Extend to the farthest corner']");
    await animationFrame();
    expect("button[title='Extend to the farthest corner']").toHaveAttribute("aria-pressed", "true");
    expect(".o_radial_size_row button[aria-pressed='true']").toHaveCount(1);
});

test.tags("desktop");
test("radial size buttons specify aria-label", async () => {
    await openCustomGradient("Radial");
    for (const button of queryAll(".o_radial_size_row button")) {
        expect(button).toHaveAttribute("aria-label", button.title);
    }
    expect(".o_radial_size_row button").toHaveCount(4);
});

test.tags("desktop");
test("radial size buttons have decorative images", async () => {
    await openCustomGradient("Radial");
    expect(".o_radial_size_row button img").toHaveCount(4);
    expect(".o_radial_size_row button img:not([alt=''])").toHaveCount(0);
});
