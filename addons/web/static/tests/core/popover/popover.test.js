import {
    animationFrame,
    expect,
    getFixture,
    queryOne,
    queryRect,
    resize,
    runAllTimers,
    scroll,
    test,
    waitFor,
} from "@odoo/hoot";
import { assertType, Component, htmlEscape, useProps, signal, t, xml } from "@odoo/owl";
import {
    contains,
    defineStyle,
    mountWithCleanup,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";

import { Popover, popoverProps } from "@web/core/popover/popover";
import { usePopover } from "@web/core/popover/popover_hook";

class Content extends Component {
    static template = xml`<div id="popover">Popover Content</div>`;
}

function mountPopover(options, PopoverClass = Popover) {
    return mountWithCleanup(PopoverClass, {
        ...options,
        props: {
            animation: false,
            arrow: false,
            ...options.props,
        },
    });
}

function isValidPopoverTarget(target) {
    try {
        assertType(target, popoverProps.target);
        return true;
    } catch {
        return false;
    }
}

test("popover can have custom class", async () => {
    await mountPopover({
        props: {
            close: () => {},
            target: getFixture(),
            class: "custom-popover",
            component: Content,
        },
    });

    expect(".o_popover.custom-popover").toHaveCount(1);
});

test("popover can have more than one custom class", async () => {
    await mountPopover({
        props: {
            close: () => {},
            target: getFixture(),
            class: "custom-popover popover-custom",
            component: Content,
        },
    });

    expect(".o_popover.custom-popover.popover-custom").toHaveCount(1);
});

test("popover is rendered nearby target (default)", async () => {
    expect.assertions(2);
    await mountWithCleanup(
        `<div id="target" style="background-color: royalblue; width: 50px; height: 50px; position: absolute; top: 50%; left: 50%;"/>`
    );
    await mountPopover({
        props: {
            close: () => {},
            target: queryOne("#target"),
            component: Content,
            onPositioned: (_, { direction, variant }) => {
                expect(direction).toBe("bottom");
                expect(variant).toBe("middle");
            },
        },
        noMainContainer: true,
    });
});

test("popover is rendered nearby target (bottom)", async () => {
    expect.assertions(2);
    await mountWithCleanup(
        `<div id="target" style="background-color: royalblue; width: 50px; height: 50px; position: absolute; top: 50%; left: 50%;"/>`
    );

    await mountPopover({
        props: {
            close: () => {},
            target: queryOne("#target"),
            position: "bottom",
            component: Content,
            onPositioned: (_, { direction, variant }) => {
                expect(direction).toBe("bottom");
                expect(variant).toBe("middle");
            },
        },
        noMainContainer: true,
    });
});

test("popover is rendered nearby target (top)", async () => {
    expect.assertions(2);
    await mountWithCleanup(
        `<div id="target" style="background-color: royalblue; width: 50px; height: 50px; position: absolute; top: 50%; left: 50%;"/>`
    );

    await mountPopover({
        props: {
            close: () => {},
            target: queryOne("#target"),
            position: "top",
            component: Content,
            onPositioned: (_, { direction, variant }) => {
                expect(direction).toBe("top");
                expect(variant).toBe("middle");
            },
        },
        noMainContainer: true,
    });
});

test("popover is rendered nearby target (left)", async () => {
    expect.assertions(2);
    await mountWithCleanup(
        `<div id="target" style="background-color: royalblue; width: 50px; height: 50px; position: absolute; top: 50%; left: 50%;"/>`
    );

    await mountPopover({
        props: {
            close: () => {},
            target: queryOne("#target"),
            position: "left",
            component: Content,
            onPositioned: (_, { direction, variant }) => {
                expect(direction).toBe("left");
                expect(variant).toBe("middle");
            },
        },
        noMainContainer: true,
    });
});

test("popover is rendered nearby target (right)", async () => {
    expect.assertions(2);
    await mountWithCleanup(
        `<div id="target" style="background-color: royalblue; width: 50px; height: 50px; position: absolute; top: 50%; left: 50%;"/>`
    );

    await mountPopover({
        props: {
            close: () => {},
            target: queryOne("#target"),
            position: "right",
            component: Content,
            onPositioned: (_, { direction, variant }) => {
                expect(direction).toBe("right");
                expect(variant).toBe("middle");
            },
        },
        noMainContainer: true,
    });
});

test("popover is rendered nearby target (bottom-start)", async () => {
    expect.assertions(2);
    await mountWithCleanup(
        `<div id="target" style="background-color: royalblue; width: 50px; height: 50px; position: absolute; top: 50%; left: 50%;"/>`
    );

    await mountPopover({
        props: {
            close: () => {},
            target: queryOne("#target"),
            position: "bottom-start",
            component: Content,
            onPositioned: (_, { direction, variant }) => {
                expect(direction).toBe("bottom");
                expect(variant).toBe("start");
            },
        },
        noMainContainer: true,
    });
});

test("popover is rendered nearby target (bottom-middle)", async () => {
    expect.assertions(2);
    await mountWithCleanup(
        `<div id="target" style="background-color: royalblue; width: 50px; height: 50px; position: absolute; top: 50%; left: 50%;"/>`
    );

    await mountPopover({
        props: {
            close: () => {},
            target: queryOne("#target"),
            position: "bottom-middle",
            component: Content,
            onPositioned: (_, { direction, variant }) => {
                expect(direction).toBe("bottom");
                expect(variant).toBe("middle");
            },
        },
        noMainContainer: true,
    });
});

test("popover is rendered nearby target (bottom-end)", async () => {
    expect.assertions(2);
    await mountWithCleanup(
        `<div id="target" style="background-color: royalblue; width: 50px; height: 50px; position: absolute; top: 50%; left: 50%;"/>`
    );

    await mountPopover({
        props: {
            close: () => {},
            target: queryOne("#target"),
            position: "bottom-end",
            component: Content,
            onPositioned: (_, { direction, variant }) => {
                expect(direction).toBe("bottom");
                expect(variant).toBe("end");
            },
        },
        noMainContainer: true,
    });
});

test("popover is rendered nearby target (bottom-fit)", async () => {
    expect.assertions(2);
    await mountWithCleanup(
        `<div id="target" style="background-color: royalblue; width: 50px; height: 50px; position: absolute; top: 50%; left: 50%;"/>`
    );

    await mountPopover({
        props: {
            close: () => {},
            target: queryOne("#target"),
            position: "bottom-fit",
            component: Content,
            onPositioned: (_, { direction, variant }) => {
                expect(direction).toBe("bottom");
                expect(variant).toBe("fit");
            },
        },
        noMainContainer: true,
    });
});

test("within iframe", async () => {
    await mountWithCleanup(/* xml */ `
        <iframe
            class="container"
            style="height: 200px; display: flex"
            srcdoc="${htmlEscape(`<div id="target" style="height:400px;">Within iframe</div>`)}"
        />
    `);

    const popoverTarget = await waitFor(":iframe #target");
    const comp = await mountPopover({
        props: {
            close: () => {},
            target: popoverTarget,
            component: Content,
            arrow: true,
            onPositioned: (_, { direction }) => {
                expect.step(direction);
            },
        },
    });

    expect.verifySteps(["bottom"]);
    expect(".o_popover").toHaveCount(1);
    expect(":iframe .o_popover").toHaveCount(0);

    // The popover should be rendered in the correct position
    const marginTop = queryRect(".popover-arrow").height;
    const { top: targetTop, left: targetLeft } = popoverTarget.getBoundingClientRect();
    const { top: iframeTop, left: iframeLeft } = queryOne("iframe").getBoundingClientRect();
    let popoverBox = comp.ref().getBoundingClientRect();
    let expectedTop = iframeTop + targetTop + popoverTarget.offsetHeight + marginTop;
    const expectedLeft =
        iframeLeft + targetLeft + (popoverTarget.offsetWidth - popoverBox.width) / 2;
    expect(Math.floor(popoverBox.top)).toBe(Math.floor(expectedTop));
    expect(Math.floor(popoverBox.left)).toBe(Math.floor(expectedLeft));

    await scroll(popoverTarget.ownerDocument.documentElement, { y: 100 }, { scrollable: false });
    await animationFrame();
    expect.verifySteps(["bottom", "bottom"]);
    popoverBox = comp.ref().getBoundingClientRect();
    expectedTop -= 100;
    expect(Math.floor(popoverBox.top)).toBe(Math.floor(expectedTop));
    expect(Math.floor(popoverBox.left)).toBe(Math.floor(expectedLeft));
});

test("within iframe -- wrong element class", async () => {
    class TestPopover extends Popover {
        setup() {
            super.setup();

            expect.step(["validate target props", isValidPopoverTarget(this.props.target)]);
        }
    }

    await mountWithCleanup(/* xml */ `
        <iframe
            class="container"
            style="height: 200px; display: flex;"
            srcdoc="${htmlEscape(`<div class="wrong-element" />`)}"
        />
    `);

    const wrongElement = await waitFor(":iframe .wrong-element");
    await mountWithCleanup(TestPopover, {
        props: {
            close: () => {},
            target: wrongElement,
            component: Content,
        },
    });

    expect(".o_popover").toHaveCount(1);
    expect.verifySteps([["validate target props", true]]);
});

test("popover fixed position", async () => {
    await resize({ width: 450, height: 450 });
    await mountWithCleanup(/* xml */ `
        <div class="container w-100 h-100" style="display: flex">
            <div class="popover-target" style="width: 50px; height: 50px;" />
        </div>
    `);

    const container = queryOne(".container");

    await mountPopover({
        props: {
            close: () => {},
            target: container,
            position: "bottom-fit",
            fixedPosition: true,
            component: Content,
            onPositioned() {
                expect.step("onPositioned");
            },
        },
    });

    expect(".o_popover").toHaveCount(1);
    expect.verifySteps(["onPositioned"]);

    // force the DOM update
    container.style.alignItems = "flex-end";
    await resize({ height: 125 });
    await animationFrame();

    expect.verifySteps([]);
});

test("popover with arrow and onPositioned", async () => {
    class TestPopover extends Popover {
        onPositioned() {
            expect.step("onPositioned (from override)");
            super.onPositioned(...arguments);
        }
    }

    await mountPopover(
        {
            props: {
                close: () => {},
                target: getFixture(),
                component: Content,
                arrow: true,
                onPositioned() {
                    expect.step("onPositioned (from props)");
                },
            },
        },
        TestPopover
    );

    expect.verifySteps([
        "onPositioned (from override)",
        "onPositioned (from props)", // On mounted
        "onPositioned (from override)",
        "onPositioned (from props)", // arrow repositionning -> triggers resize observer
    ]);
    expect(".o_popover").toHaveClass("o_popover popover mw-100 bs-popover-auto");
    expect(".o_popover").toHaveAttribute("data-popper-placement", "center");
    expect(".o_popover > .popover-arrow").toHaveClass("position-absolute z-n1");
});

test("popover closes when navigating", async () => {
    history.pushState({}, "", "/"); // Need non-null state
    history.pushState(null, "", "/aaa"); // Head to other page

    await mountPopover({
        props: {
            close: () => expect.step("close"),
            closeOnClickAway: (target) => {
                expect.step(target.tagName);
                return true;
            },
            target: getFixture(),
            component: Content,
        },
    });

    expect(".o_popover").toHaveCount(1);

    history.back(); // Head back
    await animationFrame();

    expect.verifySteps(["HTML", "close"]);
});

test("popover repositions when content changes", async () => {
    class DynamicContent extends Component {
        static template = xml`
            <div id="popover">
                <button t-on-click="() => this.expanded.set(true)">Expand</button>
                <div t-if="this.expanded()" style="height: 200px; width: 200px;">
                    Large content that changes the popover dimensions
                </div>
            </div>
        `;

        expanded = signal(false);
    }

    await mountPopover({
        props: {
            close: () => {},
            target: getFixture(),
            component: DynamicContent,
            onPositioned() {
                expect.step("onPositioned");
            },
            fixedPosition: false,
        },
    });

    expect(".o_popover").toHaveCount(1);
    await expect.waitForSteps([
        "onPositioned", // Initial positioning
        "onPositioned", // Resize on render
    ]);

    // Click to expand content
    await contains("#popover button").click();
    expect("#popover div").toHaveCount(1);

    // Popover should reposition due to content size change
    await expect.waitForSteps(["onPositioned"]);
});

test("fixed position popover stays within viewport when content grows", async () => {
    const { clientWidth, clientHeight } = document.documentElement;
    defineStyle("#popover { width: 100px; height: 50px; }");
    await mountWithCleanup(/* xml */ `
        <div class="popover-target" style="position: fixed; left: ${clientWidth - 200}px; top: ${clientHeight - 100}px; width: 20px; height: 20px;" />
    `);

    await mountPopover({
        props: {
            close: () => {},
            target: queryOne(".popover-target"),
            position: "right",
            fixedPosition: true,
            component: Content,
            onPositioned() {
                expect.step("onPositioned");
            },
        },
    });
    expect.verifySteps(["onPositioned"]);

    const initialRect = queryRect(".o_popover");
    const contentEl = queryOne("#popover");

    // Growing while still inside the viewport does not move the popover.
    Object.assign(contentEl.style, { width: "120px", height: "60px" });
    await animationFrame();
    const fitRect = queryRect(".o_popover");
    expect(fitRect.top).toBe(initialRect.top);
    expect(fitRect.left).toBe(initialRect.left);

    // Growing past the viewport edges shifts just enough to stay inside.
    Object.assign(contentEl.style, { width: "250px", height: "250px" });
    await animationFrame();
    const overflowRect = queryRect(".o_popover");
    expect(overflowRect.top).toBeLessThan(initialRect.top);
    expect(overflowRect.left).toBeLessThan(initialRect.left);
    expect(Math.round(overflowRect.bottom)).toBe(clientHeight);
    expect(Math.round(overflowRect.right)).toBe(clientWidth);

    // Growing taller than the viewport clamps top to 0 (never negative).
    contentEl.style.height = `${clientHeight + 100}px`;
    await animationFrame();
    expect(Math.round(queryRect(".o_popover").top)).toBe(0);
    expect.verifySteps([]);
});

test("fixed position popover clamps after opening animation", async () => {
    let resolveAnimation;
    patchWithCleanup(Popover.prototype, {
        animate() {
            return { finished: new Promise((resolve) => (resolveAnimation = resolve)) };
        },
    });

    const { clientWidth, clientHeight } = document.documentElement;
    defineStyle("#popover { width: 100px; height: 50px; }");
    await mountWithCleanup(/* xml */ `
        <div class="popover-target" style="position: fixed; left: ${clientWidth - 200}px; top: ${clientHeight - 100}px; width: 20px; height: 20px;" />
    `);

    await mountPopover({
        props: {
            close: () => {},
            target: queryOne(".popover-target"),
            position: "right",
            fixedPosition: true,
            animation: true,
            component: Content,
        },
    });

    // Grow while the opening animation is still running, then finish it.
    Object.assign(queryOne("#popover").style, { width: "250px", height: "250px" });
    await animationFrame();
    expect(queryRect(".o_popover").bottom).toBeGreaterThan(clientHeight);
    expect(queryRect(".o_popover").right).toBeGreaterThan(clientWidth);

    resolveAnimation();
    await animationFrame();
    const rect = queryRect(".o_popover");
    expect(Math.round(rect.bottom)).toBe(clientHeight);
    expect(Math.round(rect.right)).toBe(clientWidth);
});

test("arrow follows target and can get sucked", async () => {
    const containerRef = signal.ref();
    const targetRef = signal.ref();

    patchWithCleanup(Popover.prototype, {
        get positioningOptions() {
            return {
                ...super.positioningOptions,
                container: () => containerRef(),
            };
        },
    });

    defineStyle(/* css */ `
        .my-popover {
            height: 100px;
            width: 100px;
        }
        .popover-container {
            background-color: beige;
            display: flex;
            width: 200px;
            height: 200px;
            justify-content: center;
            align-items: flex-start;
        }
        .popover-target {
            background-color: bisque;
            width: 50px;
            height: 50px;
        }
    `);
    class Parent extends Component {
        static template = xml`
            <div class="popover-container" t-ref="this.containerRef">
                <div class="popover-target" t-ref="this.targetRef" t-on-click="this.openPopover"/>
            </div>
        `;

        containerRef = useProps.static("containerRef", t.signal(t.ref()));
        targetRef = useProps.static("targetRef", t.signal(t.ref()));

        setup() {
            this.popover = usePopover(Content, {
                animation: false,
                arrow: true,
                popoverClass: "my-popover",
            });
        }
    }
    const parent = await mountWithCleanup(Parent, {
        props: {
            containerRef,
            targetRef,
        },
    });
    async function openPopover() {
        parent.popover.open(targetRef());
        return animationFrame();
    }
    await openPopover();

    // Initial position of arrow should be at the middle of the target
    let arrowRect = queryRect(".popover-arrow");
    let targetRect = queryRect(".popover-target");
    const initial = {
        top: targetRect.bottom,
        left: targetRect.left + targetRect.width / 2 - arrowRect.width / 2,
    };
    expect(".popover-arrow").toHaveRect(initial);
    expect(".popover-arrow").not.toHaveClass("sucked");

    // Move the target to the left of the container, arrow should still be at the middle
    containerRef().style.justifyContent = "flex-start";
    await openPopover();
    arrowRect = queryRect(".popover-arrow");
    targetRect = queryRect(".popover-target");
    const newPosition = {
        top: targetRect.bottom,
        left: targetRect.left + targetRect.width / 2 - arrowRect.width / 2,
    };
    expect(newPosition).not.toBe(initial);
    expect(".popover-arrow").toHaveRect(newPosition);
    expect(".popover-arrow").not.toHaveClass("sucked");

    // Move the target further to the left, arrow should get sucked
    targetRef().style.marginLeft = "-100px";
    await openPopover();
    arrowRect = queryRect(".popover-arrow");
    const popoverRect = queryRect(".my-popover");
    expect(arrowRect.top).toBeWithin(popoverRect.top, popoverRect.bottom - arrowRect.height);
    expect(arrowRect.left).toBeWithin(popoverRect.left, popoverRect.right - arrowRect.width);
    expect(".popover-arrow").toHaveClass("sucked");
    expect(".popover-arrow").not.toBeVisible();
});

test("popover can animate", async () => {
    patchWithCleanup(window.Element.prototype, {
        animate() {
            expect(this).toHaveClass("o_popover");
            expect.step("animated");
            return super.animate(...arguments);
        },
    });

    await mountPopover({
        props: {
            close: () => {},
            target: getFixture(),
            animation: true,
            component: Content,
        },
    });

    expect(".o_popover").toHaveCount(1);

    await animationFrame();
    await runAllTimers();

    expect.verifySteps(["animated"]);
});
