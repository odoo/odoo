import {
    addBuilderAction,
    addBuilderOption,
    setupHTMLBuilder,
    editBuilderRangeValue,
} from "@html_builder/../tests/helpers";
import { BuilderAction } from "@html_builder/core/builder_action";
import { describe, expect, test } from "@odoo/hoot";
import {
    advanceTime,
    animationFrame,
    clear,
    click,
    fill,
    freezeTime,
    hover,
    press,
    queryFirst,
} from "@odoo/hoot-dom";
import { xml } from "@odoo/owl";
import { contains, defineModels, models } from "@web/../tests/web_test_helpers";
import { setElementContent } from "@web/core/utils/html";

describe.current.tags("desktop");

test("should get the initial value of the input", async () => {
    addBuilderAction({
        customAction: class extends BuilderAction {
            static id = "customAction";
            getValue({ editingElement }) {
                return editingElement.innerHTML;
            }
            apply({ params }) {
                expect.step(`customAction ${params}`);
            }
        },
    });
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<BuilderNumberInput action="'customAction'"/>`,
    });
    await setupHTMLBuilder(`
                <div class="test-options-target">10</div>
            `);
    await contains(":iframe .test-options-target").click();
    expect(".o_hb_options_container").toBeDisplayed();
    const input = queryFirst(".o_hb_options_container input");
    expect(input).toHaveValue(10);
});
test("hide/display base on applyTo", async () => {
    addBuilderOption({
        selector: ".parent-target",
        template: xml`<BuilderButton applyTo="'.child-target'" classAction="'my-custom-class'"/>`,
    });
    addBuilderOption({
        selector: ".parent-target",
        template: xml`<BuilderNumberInput applyTo="'.my-custom-class'" action="'customAction'"/>`,
    });
    addBuilderAction({
        customAction: class extends BuilderAction {
            static id = "customAction";
            getValue() {
                return "10";
            }
        },
    });

    const { getEditableContent } = await setupHTMLBuilder(
        `<div class="parent-target"><div class="child-target">b</div></div>`
    );
    const editableContent = getEditableContent();
    await contains(":iframe .parent-target").click();
    expect(editableContent).toHaveInnerHTML(
        `<div class="parent-target"><div class="child-target">b</div></div>`
    );
    expect("[data-class-action='my-custom-class']").not.toHaveClass("active");
    expect("[data-action-id='customAction']").toHaveCount(0);

    await contains("[data-class-action='my-custom-class']").click();
    expect(editableContent).toHaveInnerHTML(
        `<div class="parent-target"><div class="child-target my-custom-class">b</div></div>`
    );
    expect("[data-class-action='my-custom-class']").toHaveClass("active");
    expect("[data-action-id='customAction']").toHaveCount(1);
    expect("[data-action-id='customAction'] input").toHaveValue(10);
});
test("input with classAction and styleAction", async () => {
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<BuilderNumberInput classAction="'testAction'" styleAction="'--custom-property'"/>`,
    });
    await setupHTMLBuilder(`
                <div class="test-options-target">10</div>
            `);
    await contains(":iframe .test-options-target").click();
    await contains(".o_hb_options_container input").edit("2");
    expect(":iframe .test-options-target").toHaveStyle({
        "--custom-property": "2",
    });
});

test("input kept on async action", async () => {
    const def = Promise.withResolvers();
    addBuilderAction({
        customAction: class extends BuilderAction {
            static id = "customAction";
            getValue({ editingElement }) {
                return editingElement.dataset.test;
            }
            async apply({ editingElement, value }) {
                await def.promise;
                editingElement.dataset.test = value;
            }
        },
    });
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<BuilderNumberInput action="'customAction'"/>`,
    });
    await setupHTMLBuilder(`<div class="test-options-target" data-test="1">Hello</div>`);
    await contains(":iframe .test-options-target").click();
    await contains(".o_hb_options_container input").edit("2");
    await contains(".o_hb_options_container input").fill(3, { confirm: false });
    def.resolve();
    await animationFrame();
    expect(".o_hb_options_container input").toHaveValue(23);
});

test("input should remove invalid char", async () => {
    addBuilderAction({
        customAction: class extends BuilderAction {
            static id = "customAction";

            preview = false;

            getValue({ editingElement }) {
                return editingElement.dataset.test;
            }
            async apply({ editingElement, value }) {
                editingElement.dataset.test = value;
            }
        },
    });
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<BuilderNumberInput action="'customAction'"/>`,
    });
    addBuilderOption({
        selector: ".test-options-target-composable",
        template: xml`<BuilderNumberInput action="'customAction'" composable="true"/>`,
    });
    await setupHTMLBuilder(
        `<div class="test-options-target" data-test="1">Hello</div><div class="test-options-target-composable" data-test="2">World</div>`
    );

    // Single
    await contains(":iframe .test-options-target").click();

    await contains(".o_hb_options_container:first input").edit("-1-2-", { instantly: true });
    await animationFrame();
    expect(".o_hb_options_container:first input").toHaveValue(0);

    await contains(".o_hb_options_container:first input").edit("3-4-5", { instantly: true });
    await animationFrame();
    expect(".o_hb_options_container:first input").toHaveValue(0);

    await contains(".o_hb_options_container:first input").edit(" .$a?,6.b$?,7.$?,", { instantly: true });
    await animationFrame();
    expect(".o_hb_options_container:first input").toHaveValue(0);

    // Composable
    await contains(":iframe .test-options-target-composable").click();

    await contains(".o_hb_options_container:last input").edit("-12 12 -12 12", { instantly: true });
    await animationFrame();
    expect(".o_hb_options_container:last input").toHaveValue("-12 12 -12 12");

    await contains(".o_hb_options_container:last input").edit("3?/4.5 34,/?5", { instantly: true });
    await animationFrame();
    expect(".o_hb_options_container:last input").toHaveValue("34.5 34.5");

    await contains(".o_hb_options_container:last input").edit("  6bc7 6//7 6$a7  ", { instantly: true });
    await animationFrame();
    expect(".o_hb_options_container:last input").toHaveValue("67 67 67");
});

test("should select input value on focus only if selectTextOnFocus prop is set", async () => {
    addBuilderAction({
        customAction: class extends BuilderAction {
            static id = "customAction";
            getValue({ editingElement }) {
                return editingElement.innerHTML;
            }
        },
    });
    addBuilderOption({
        selector: ".test-options-target-1",
        template: xml`<BuilderNumberInput action="'customAction'" selectTextOnFocus="true"/>`,
    });
    addBuilderOption({
        selector: ".test-options-target-2",
        template: xml`<BuilderNumberInput action="'customAction'"/>`,
    });
    await setupHTMLBuilder(`
                <div class="test-options-target-1">10</div>
                <div class="test-options-target-2">10</div>
            `);
    await contains(":iframe .test-options-target-1").click();
    await contains(".o_hb_options_container input").click();
    expect(window.getSelection().toString()).toBe("10");

    await contains(":iframe .test-options-target-2").click();
    await contains(".o_hb_options_container input").click();
    expect(window.getSelection().toString()).toBe("");
});

describe("default value", () => {
    test("should use the default value when there is no value onChange", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ value }) {
                    expect.step(`customAction ${value}`);
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" default="20"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target">10</div>
        `);
        await contains(":iframe .test-options-target").click();
        await editBuilderRangeValue(".o_hb_options_container input", "20");
        expect.verifySteps(["customAction 20", "customAction 20"]);
        expect(".o_hb_options_container input").toHaveValue(20);
    });
    test("clear BuilderNumberInput without default value", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" />`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">10</div>
                `);
        await contains(":iframe .test-options-target").click();
        await click("[data-action-id='customAction'] input");
        expect("[data-action-id='customAction'] input").toHaveValue(10);

        await clear();
        expect("[data-action-id='customAction'] input").toHaveValue(NaN);
        expect(":iframe .test-options-target").toHaveInnerHTML("0"); //Check that default value is used during preview
        await click(".o_hb_options_container");
        expect("[data-action-id='customAction'] input").toHaveValue(0);
        expect(":iframe .test-options-target").toHaveInnerHTML("0");
    });
    test("clear BuilderNumberInput with default value", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" default="1"/>`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">10</div>
                `);
        await contains(":iframe .test-options-target").click();
        await click("[data-action-id='customAction'] input");
        expect("[data-action-id='customAction'] input").toHaveValue(10);

        await clear();
        await click(".o_hb_options_container");
        expect("[data-action-id='customAction'] input").toHaveValue(1);
        expect(":iframe .test-options-target").toHaveInnerHTML("1");
    });
    test("clear BuilderNumberInput with null default value", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerText;
                }
                apply({ editingElement, value }) {
                    editingElement.innerText = value;
                    if (value === null) {
                        editingElement.innerText = "10";
                    }
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" default="null"/>`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">10</div>
                `);
        await contains(":iframe .test-options-target").click();
        await click("[data-action-id='customAction'] input");
        expect("[data-action-id='customAction'] input").toHaveValue(10);

        await contains("[data-action-id='customAction'] input").edit("5");
        expect(":iframe .test-options-target").toHaveInnerHTML("5");

        await clear();
        await click(".o_hb_options_container");
        await animationFrame();
        expect(":iframe .test-options-target").toHaveInnerHTML("10");
        expect("[data-action-id='customAction'] input").toHaveValue(10);
    });
});
describe("operations", () => {
    test("should preview changes", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    expect.step(`customAction ${value}`);
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'"/>`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">10</div>
                `);
        await contains(":iframe .test-options-target").click();
        expect(".o_hb_options_container").toBeDisplayed();
        await click(".o_hb_options_container input");
        await fill("2");
        expect.verifySteps(["customAction 102"]);
        expect(":iframe .test-options-target").toHaveInnerHTML("102");
        expect(".o_hb_snippets_top_actions [data-icon='undo']").not.toBeEnabled();
        expect(".o_hb_snippets_top_actions [data-icon='redo']").not.toBeEnabled();
    });
    test("should commit changes", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    expect.step(`customAction ${value}`);
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'"/>`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">10</div>
                `);
        await contains(":iframe .test-options-target").click();
        expect(".o_hb_options_container").toBeDisplayed();
        await click(".o_hb_options_container input");
        await fill("2");
        expect.verifySteps(["customAction 102"]);
        expect(":iframe .test-options-target").toHaveInnerHTML("102");
        await click(document.body);
        await animationFrame();
        expect.verifySteps(["customAction 102"]);
        expect(".o_hb_snippets_top_actions [data-icon='undo']").toBeEnabled();
        expect(".o_hb_snippets_top_actions [data-icon='redo']").not.toBeEnabled();
    });
    test("should commit changes after an undo", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    expect.step(`customAction ${value}`);
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'"/>`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">10</div>
                `);
        await contains(":iframe .test-options-target").click();
        await click(".o_hb_options_container input");
        await fill(2);
        expect(":iframe .test-options-target").toHaveInnerHTML("102");
        await click(document.body);
        expect.verifySteps(["customAction 102", "customAction 102"]);
        await animationFrame();
        click(".o_hb_snippets_top_actions [data-icon='undo']");
        await animationFrame();
        expect(":iframe .test-options-target").toHaveInnerHTML("10");
        await click(".o_hb_options_container input");
        await fill("2");
        expect(":iframe .test-options-target").toHaveInnerHTML("102");
        await click(document.body);
        expect.verifySteps(["customAction 102", "customAction 102"]);
    });
    test("should not commit on input if no preview", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    expect.step(`customAction ${value}`);
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" preview="false"/>`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">10</div>
                `);
        await contains(":iframe .test-options-target").click();
        await click(".o_hb_options_container input");
        await fill(2);
        expect(":iframe .test-options-target").toHaveInnerHTML("10");
        await click(document.body);
        expect.verifySteps(["customAction 102"]);
        expect(":iframe .test-options-target").toHaveInnerHTML("102");
    });
    test("should keep the input changes when previewing another option", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    setElementContent(editingElement, value);
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`
                <BuilderNumberInput action="'customAction'"/>
                <BuilderButton classAction="'my-class'">Button</BuilderButton>`,
        });
        await setupHTMLBuilder(`<div class="test-options-target">10</div>`);
        await contains(":iframe .test-options-target").click();
        await click(".o_hb_options_container input");
        await fill("2");
        expect(":iframe .test-options-target").toHaveInnerHTML("102");
        await hover("[data-class-action='my-class']");
        await animationFrame();
        expect(":iframe .test-options-target").toHaveInnerHTML("102");
        expect(":iframe .test-options-target").toHaveClass("my-class");
        await hover(".o_hb_options_container input");
        await animationFrame();
        expect(":iframe .test-options-target").toHaveInnerHTML("102");
        expect(":iframe .test-options-target").not.toHaveClass("my-class");
    });
});
describe("keyboard triggers", () => {
    test("input should step up or down from by the step prop", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    expect.step(`customAction ${value}`);
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" step="2"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target">10</div>
        `);
        await contains(":iframe .test-options-target").click();

        // simulate arrow up
        await contains(".o_hb_options_container input").keyDown("ArrowUp");
        await advanceTime();
        expect(":iframe .test-options-target").toHaveInnerHTML("12");

        // simulate arrow down
        await contains(".o_hb_options_container input").keyDown("ArrowDown");
        await advanceTime();
        expect(":iframe .test-options-target").toHaveInnerHTML("10");

        expect.verifySteps(["customAction 12", "customAction 10"]);
    });
    test("multi values: apply change on each value with up or down", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    expect.step(`customAction ${value}`);
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" composable="true"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target">10 4 0</div>
        `);
        await contains(":iframe .test-options-target").click();

        // simulate arrow up
        await contains(".o_hb_options_container input").focus();
        await contains(".o_hb_options_container input").keyDown("ArrowUp");
        await advanceTime();
        expect(":iframe .test-options-target").toHaveInnerHTML("11 5 1");

        // simulate arrow down
        await contains(".o_hb_options_container input").keyDown("ArrowDown");
        await advanceTime();
        expect(":iframe .test-options-target").toHaveInnerHTML("10 4 0");

        expect.verifySteps(["customAction 11 5 1", "customAction 10 4 0"]);
    });
    test("up on empty BuilderNumberInput gives 1", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.dataset.number;
                }
                apply({ editingElement, value }) {
                    editingElement.dataset.number = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" />`,
        });
        await setupHTMLBuilder(`<div class="test-options-target">Non empty div.</div>`);
        await contains(":iframe .test-options-target").click();
        await click("[data-action-id='customAction'] input");
        await clear();
        expect("[data-action-id='customAction'] input").toHaveValue(NaN);

        await contains("[data-action-id='customAction'] input").keyDown("ArrowUp");
        expect("[data-action-id='customAction'] input").toHaveValue(1);
        expect(":iframe .test-options-target").toHaveAttribute("data-number", "1");
    });
    test("down on empty BuilderNumberInput gives -1", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.dataset.number;
                }
                apply({ editingElement, value }) {
                    editingElement.dataset.number = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" />`,
        });
        await setupHTMLBuilder(`<div class="test-options-target">Non empty div.</div>`);
        await contains(":iframe .test-options-target").click();
        await click("[data-action-id='customAction'] input");
        await clear();
        expect("[data-action-id='customAction'] input").toHaveValue(NaN);

        await contains("[data-action-id='customAction'] input").keyDown("ArrowDown");
        await animationFrame();
        expect("[data-action-id='customAction'] input").toHaveValue(-1);
        expect(":iframe .test-options-target").toHaveAttribute("data-number", "-1");
    });
    test("apply preview on keydown and debounce commit operation", async () => {
        freezeTime();
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    expect.step(`customAction ${value}`);
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target">10</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").focus();
        // Simulate a single keydown hold down for a while.
        await contains(".o_hb_options_container input").keyDown("ArrowUp");
        await advanceTime(500); // Default browser delay between 1st & 2nd keydown.
        await contains(".o_hb_options_container input").keyDown("ArrowUp");
        await advanceTime(50);
        await contains(".o_hb_options_container input").keyDown("ArrowUp");
        await advanceTime(50);
        expect(":iframe .test-options-target").toHaveInnerHTML("13");
        // 3 previews
        expect.verifySteps(["customAction 11", "customAction 12", "customAction 13"]);
        await advanceTime(560); // Debounce = 550
        // 1 commit
        expect.verifySteps(["customAction 13"]);
    });
});
describe("unit & saveUnit", () => {
    test("should handle unit", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    expect.step(`customAction ${value}`);
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" unit="'px'"/>`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">5px</div>
                `);
        await contains(":iframe .test-options-target").click();
        expect(".o_hb_options_container").toBeDisplayed();
        await click(".o_hb_options_container input");
        const input = queryFirst(".o_hb_options_container input");
        expect(input).toHaveValue(5);
        await fill(1);
        expect.verifySteps(["customAction 51px"]);
        expect(":iframe .test-options-target").toHaveInnerHTML("51px");
    });
    test("should handle saveUnit", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    expect.step(`customAction ${value}`);
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" unit="'s'" saveUnit="'ms'"/>`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">5000ms</div>
                `);
        await contains(":iframe .test-options-target").click();
        expect(".o_hb_options_container").toBeDisplayed();
        await click(".o_hb_options_container input");
        const input = queryFirst(".o_hb_options_container input");
        expect(input).toHaveValue(5);
        await fill("7");
        expect.verifySteps(["customAction 57000ms"]);
        expect(":iframe .test-options-target").toHaveInnerHTML("57000ms");
    });
    test("should handle saveUnit even without explicit unit", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" unit="'s'" saveUnit="'ms'"/>`,
        });
        // note that 5000 has no unit of measure
        await setupHTMLBuilder(`
                    <div class="test-options-target">5000</div>
                `);
        await contains(":iframe .test-options-target").click();
        expect(".o_hb_options_container").toBeDisplayed();
        await click(".o_hb_options_container input");
        const input = queryFirst(".o_hb_options_container input");
        expect(input).toHaveValue(5);
    });
    test("should handle empty saveUnit", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    expect.step(`customAction ${value}`);
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" unit="'px'" saveUnit="''"/>`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">5</div>
                `);
        await contains(":iframe .test-options-target").click();
        expect(".o_hb_options_container").toBeDisplayed();
        await click(".o_hb_options_container input");
        const input = queryFirst(".o_hb_options_container input");
        expect(input).toHaveValue(5);
        await fill(1);
        expect.verifySteps(["customAction 51"]);
        expect(":iframe .test-options-target").toHaveInnerHTML("51");
    });
    test("should handle savedUnit", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerText;
                }
                apply({ editingElement, value }) {
                    expect.step(`customAction ${value}`);
                    editingElement.innerText = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" unit="'s'" saveUnit="'ms'"/>`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">5s</div>
                `);
        await contains(":iframe .test-options-target").click();
        expect(".o_hb_options_container").toBeDisplayed();
        await click(".o_hb_options_container input");
        const input = queryFirst(".o_hb_options_container input");
        expect(input).toHaveValue(5);
        await fill("7");
        expect.verifySteps(["customAction 57000ms"]);
        expect(":iframe .test-options-target").toHaveInnerHTML("57000ms");
    });
    test("should hide unit when has placeholder and value is empty or not a number", async () => {
        addBuilderAction({
            customActionText: class extends BuilderAction {
                static id = "customActionText";
                getValue({ editingElement }) {
                    return editingElement.textContent == "empty" ? "" : editingElement.textContent;
                }
                apply({ editingElement, value, isPreviewing }) {
                    if (!value || value === "") {
                        value = "empty";
                    }
                    if (!isPreviewing) {
                        expect.step(`customAction ${value}`);
                    }
                    editingElement.textContent = value;
                }
            },
            customActionButton: class extends BuilderAction {
                static id = "customActionButton";
                getValue({ editingElement }) {
                    return editingElement.textContent == "empty";
                }
                apply({ editingElement }) {
                    editingElement.textContent = "empty";
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customActionText'" unit="'px'" placeholder="'placeholder'" default="null"/>`,
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderButton action="'customActionButton'">Empty</BuilderButton>`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">5px</div>
                `);
        await contains(":iframe .test-options-target").click();
        expect(".o_hb_options_container").toBeDisplayed();
        expect(
            ".o_hb_options_container .o_hb_input_field_number .o_hb_input_field_unit"
        ).toBeDisplayed();

        // Clear the input. Placeholder is appearing, units are hidden (already during preview)
        await click(".o_hb_options_container input");
        await clear();
        await animationFrame();
        expect(".o_hb_options_container .o_hb_input_field_number .o_hb_input_field_unit").toHaveCount(0);

        // Press enter. Action apply is called, units remain hidden
        await press("Enter");
        await animationFrame();
        expect.verifySteps(["customAction empty"]);
        expect(".o_hb_options_container .o_hb_input_field_number .o_hb_input_field_unit").toHaveCount(0);

        // Enter "0". Since it is a number, units are displayed (already during preview)
        await press("0");
        await animationFrame();
        expect(
            ".o_hb_options_container .o_hb_input_field_number .o_hb_input_field_unit"
        ).toBeDisplayed();

        // Append "x". Since "0x" is not a number, units are hidden (already during preview)
        await press("x");
        await animationFrame();
        expect(".o_hb_options_container .o_hb_input_field_number .o_hb_input_field_unit").toHaveCount(0);

        // Enter again a valid number, units are displayed (already during preview)
        await clear();
        await fill("3");
        await animationFrame();
        expect(
            ".o_hb_options_container .o_hb_input_field_number .o_hb_input_field_unit"
        ).toBeDisplayed();

        // Press enter. Action apply is called, units remain visible
        await press("Enter");
        await animationFrame();
        expect.verifySteps(["customAction 3px"]);
        expect(
            ".o_hb_options_container .o_hb_input_field_number .o_hb_input_field_unit"
        ).toBeDisplayed();

        // Click the button, which replaces the value with empty string. Units are hidden
        await click(".o_hb_options_container button[data-action-id='customActionButton']");
        await animationFrame();
        expect(".o_hb_options_container .o_hb_input_field_number .o_hb_input_field_unit").toHaveCount(0);
    });
    test("should never hide unit when has no placeholder", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.textContent;
                }
                apply({ editingElement, value, isPreviewing }) {
                    if (!isPreviewing) {
                        expect.step(`customAction ${value}`);
                    }
                    editingElement.textContent = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" unit="'px'"/>`,
        });
        await setupHTMLBuilder(`
                    <div class="test-options-target">5px</div>
                `);
        await contains(":iframe .test-options-target").click();
        expect(".o_hb_options_container").toBeDisplayed();
        expect(
            ".o_hb_options_container .o_hb_input_field_number .o_hb_input_field_unit"
        ).toBeDisplayed();

        await click(".o_hb_options_container input");
        await clear();
        await press("Enter");
        await animationFrame();
        expect.verifySteps(["customAction 0px"]);
        expect(
            ".o_hb_options_container .o_hb_input_field_number .o_hb_input_field_unit"
        ).toBeDisplayed();

        await click(".o_hb_options_container input");
        await fill("3");
        await press("Enter");
        await animationFrame();
        expect.verifySteps(["customAction 3px"]);
        expect(
            ".o_hb_options_container .o_hb_input_field_number .o_hb_input_field_unit"
        ).toBeDisplayed();
    });
});
describe("sanitized values", () => {
    test("don't allow multi values by default", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ editingElement, value }) {
                    editingElement.innerHTML = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target">10</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit("33 4 0", { instantly: true });
        expect(".o_hb_options_container input").toHaveValue(0);
        expect(":iframe .test-options-target").toHaveInnerHTML("0");
    });
    test("use min when the given value is smaller", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ value }) {
                    expect.step(`customAction ${value}`);
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" min="0"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target">10</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit("-1", { instantly: true });
        expect.verifySteps(["customAction 0", "customAction 0"]); // input, change
        expect(".o_hb_options_container input").toHaveValue(0);
    });
    test("clamp to min value when pressing down arrow with min > 0", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.textContent;
                }
                apply({ editingElement, value }) {
                    expect.step(`customAction ${value}`);
                    editingElement.textContent = value;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" min="1"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target">2</div>
        `);
        await contains(":iframe .test-options-target").click();
        // Simulate pressing arrow down
        await contains(".o_hb_options_container input").keyDown("ArrowDown");
        expect.verifySteps(["customAction 1"]);
        expect(".o_hb_options_container input").toHaveValue(1);
        expect(":iframe .test-options-target").toHaveText("1");
        // Pressing down again should stay at min value
        await contains(".o_hb_options_container input").keyDown("ArrowDown");
        expect.verifySteps(["customAction 1"]);
        expect(".o_hb_options_container input").toHaveValue(1);
        expect(":iframe .test-options-target").toHaveText("1");
    });
    test("use max when the given value is bigger", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ value }) {
                    expect.step(`customAction ${value}`);
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" max="10"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target">3</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit("11", { instantly: true });
        await animationFrame();
        expect.verifySteps(["customAction 0", "customAction 10"]); // input, change
        expect(".o_hb_options_container input").toHaveValue(10);
    });
    test("multi values: trailing space in BuilderNumberInput is ignored", async () => {
        addBuilderAction({
            customAction: class extends BuilderAction {
                static id = "customAction";
                getValue({ editingElement }) {
                    return editingElement.innerHTML;
                }
                apply({ value }) {
                    expect.step(`customAction ${value}`);
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput action="'customAction'" composable="true"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target">10</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").fill("3 4 5 ", { instantly: true });
        expect.verifySteps(["customAction 3 4 5", "customAction 3 4 5"]); // input, change
        expect(".o_hb_options_container input").toHaveValue("3 4 5");
    });
    test("after input, displayed value is cleaned to match only numbers", async () => {
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput dataAttributeAction="'number'"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target" data-number="10">Test</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit(" a&$*+>");
        expect(".o_hb_options_container input").toHaveValue(0);
        expect(":iframe .test-options-target").toHaveAttribute("data-number", "0");
    });
    test("after input, displayed value is cleaned to match only numbers (default=null)", async () => {
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput dataAttributeAction="'number'" default="null"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target" data-number="10">Test</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit(" a&$*+>");
        expect(".o_hb_options_container input").toHaveValue(NaN);
        expect(":iframe .test-options-target").not.toHaveAttribute("data-number");
    });
    test("after copy / pasting, displayed value is cleaned to match only numbers (non-composable)", async () => {
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput dataAttributeAction="'number'"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target" data-number="10">Test</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit(" a&$*-3+>", { instantly: true });
        expect(".o_hb_options_container input").toHaveValue(0);
        expect(":iframe .test-options-target").toHaveAttribute("data-number", 0);
    });
    test("after copy / pasting, displayed value is cleaned to match only numbers (composable)", async () => {
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput dataAttributeAction="'number'" composable="true"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target" data-number="10">Test</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit(" a&$*-3+>", { instantly: true });
        expect(".o_hb_options_container input").toHaveValue(-3);
        expect(":iframe .test-options-target").toHaveAttribute("data-number", -3);
    });
    test("accept decimal numbers by default", async () => {
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput dataAttributeAction="'number'"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target" data-number="10">Test</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit("3.3", { instantly: true });
        expect(".o_hb_options_container input").toHaveValue(3.3);
        expect(":iframe .test-options-target").toHaveAttribute("data-number", "3.3");
    });
    for (const [name, initialValue, valueReturnedByInput] of [
        ["minus (-)", "-3", ""],
        ["decimal point (.)", "3.3", "3"],
    ]) {
        test(`do not rewrite a transient ${name} while editing`, async () => {
            addBuilderOption({
                selector: ".test-options-target",
                template: xml`<BuilderNumberInput dataAttributeAction="'number'"/>`,
            });
            await setupHTMLBuilder(`
                <div class="test-options-target" data-number="${initialValue}">Test</div>
            `);
            await contains(":iframe .test-options-target").click();
            const input = queryFirst(".o_hb_options_container input");
            expect(input).toHaveValue(Number(initialValue));
            let valueWrites = 0;
            // A number input can display a transient value such as "-" or "3."
            // while exposing "" or "3" through its value property. There is no
            // DOM API to read that editing buffer, and assigning the transient
            // value in a test sanitizes it immediately. Override the property
            // to reproduce the exposed value and detect any write that would
            // erase the browser's transient display.
            Object.defineProperty(input, "value", {
                configurable: true,
                get: () => valueReturnedByInput,
                set: () => {
                    valueWrites++;
                },
            });
            input.dispatchEvent(
                new InputEvent("input", { bubbles: true, inputType: "deleteContentBackward" })
            );
            await animationFrame();

            // Rewriting the exposed value would erase the browser's transient
            // editing buffer.
            expect(valueWrites).toBe(0);
        });
    }
    test("does not accept decimal numbers when allowDecimals is false", async () => {
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput dataAttributeAction="'number'" allowDecimals="false" composable="true"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target" data-number="10">Test</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit(".5 4.4", { instantly: true });
        expect(".o_hb_options_container input").toHaveValue("0 4");
        expect(":iframe .test-options-target").toHaveAttribute("data-number", "0 4");
    });
    test("use step 'any' to avoid tooltip when no step is defined", async () => {
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput dataAttributeAction="'number'"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target" data-number="10">Test</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit("3.3", { instantly: true });
        // Avoid the browser's implicit step=1, which considers decimal values
        // invalid. A valid input with no validation message does not show the
        // native tooltip.
        const input = queryFirst(".o_hb_options_container input");
        expect(input).toHaveAttribute("step", "any");
        expect(input.checkValidity()).toBe(true);
        expect(input.validationMessage).toBe("");
    });
    test("BuilderNumberInput transforms , into . (composable)", async () => {
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput dataAttributeAction="'number'" composable="true"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target" data-number="10">Test</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit("3,3", { instantly: true });
        expect(".o_hb_options_container input").toHaveValue(3.3);
        expect(":iframe .test-options-target").toHaveAttribute("data-number", "3.3");
    });
    test("displays the correct value (no floating point precision error)", async () => {
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput dataAttributeAction="'number'" step="0.1"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target" data-number="10">Test</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit("0.2", { instantly: true });
        expect(".o_hb_options_container input").toHaveValue(0.2);
        // simulate arrow keys
        await contains(".o_hb_options_container input").keyDown("ArrowUp");
        await advanceTime();
        expect(".o_hb_options_container input").toHaveValue(0.3);
        await contains(".o_hb_options_container input").keyDown("ArrowDown");
        await advanceTime();
        expect(".o_hb_options_container input").toHaveValue(0.2);
    });
    test("rounds the number to 3 decimals", async () => {
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput dataAttributeAction="'number'"/>`,
        });
        await setupHTMLBuilder(`
            <div class="test-options-target" data-number="10">Test</div>
        `);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit("3.33333333333", { instantly: true });
        expect(".o_hb_options_container input").toHaveValue(3.333);
        expect(":iframe .test-options-target").toHaveAttribute("data-number", "3.333");

        await contains(".o_hb_options_container input").edit("1.284778323", { instantly: true });
        expect(".o_hb_options_container input").toHaveValue(1.285);
        expect(":iframe .test-options-target").toHaveAttribute("data-number", "1.285");
    });
    test("should save font with full precision in rem and display to correct value in px", async () => {
        class WebEditorAssets extends models.Model {
            _name = "web_editor.assets";
            make_scss_customization() {}
        }
        defineModels([WebEditorAssets]);
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderNumberInput dataAttributeAction="'number'" unit="'px'" saveUnit="'rem'"/>`,
        });
        await setupHTMLBuilder(`<div class="test-options-target">Test</div>`);
        await contains(":iframe .test-options-target").click();
        await contains(".o_hb_options_container input").edit("19");
        expect(".o_hb_options_container input").toHaveValue(19);
    });
});
