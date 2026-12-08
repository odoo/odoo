import { animationFrame, describe, expect, press, test } from "@odoo/hoot";
import { Component, signal, xml } from "@odoo/owl";
import { contains, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { useGridNavigation } from "@web/core/navigation/grid_navigation";
import { Interaction } from "@web/public/interaction";
import { startInteraction } from "../public/helpers";

const template = /*xml*/ `
        <div class="container" t-ref="this.containerRef">
            <div style="display: grid; grid-template-columns: 1fr 1fr;">
                <div class="cell"><span>Target one</span></div>
                <div class="cell active"><span>Target two</span></div>
                <div class="cell"><span>Target three</span></div>
                <div class="cell"><span>Target four</span></div>
            </div>
        </div>
        <button id="outsideBtn">Outside</button>
    `;
class GridNavComponent extends Component {
    static template = xml`${template}`;
    containerRef = signal.ref();
    navOptions = {};

    setup() {
        this.navigator = useGridNavigation(
            Object.assign({ target: this.containerRef, cells: ".cell" }, this.navOptions)
        );
    }
}
class GridNavInteraction extends Interaction {
    static selector = ".container";
    navOptions = {};
    dynamicContent = {
        _root: {
            "t-on-keydown": (ev) => this.navigator.onKeydown(ev),
            "t-on-focusout": (ev) => this.navigator.onFocusout(ev),
        },
    };

    setup() {
        this.navigator = useGridNavigation({ cells: ".cell", ...this.navOptions });
    }
    start() {
        this.navigator.updateDom(this.el);
    }
}

async function navigate(key) {
    await press(key);
    await animationFrame();
}

function checkTabindex(active, withFocus = true) {
    for (const n of [1, 2, 3, 4]) {
        const cellN = `.cell:nth-of-type(${n})`;
        const tabindex = n === active ? "0" : "-1";
        expect(cellN).toHaveAttribute("tabindex", tabindex);
        if (withFocus && n === active) {
            expect(cellN).toBeFocused();
        }
    }
}

function checkFocused(selector) {
    expect(selector).toHaveAttribute("tabindex", "0");
    expect(selector).toBeFocused();
}

describe.current.tags("desktop");
for (const receiver of ["component", "interaction"]) {
    describe(receiver, () => {
        test("default navigation", async () => {
            if (receiver === "component") {
                await mountWithCleanup(GridNavComponent);
            } else {
                await startInteraction(GridNavInteraction, template);
            }
            await contains(".container").focus();
            await press("tab");
            checkTabindex(1);

            await navigate("down");
            checkTabindex(3);
            await navigate("right");
            checkTabindex(4);
            await navigate("up");
            checkTabindex(2);
            await navigate("up");
            checkTabindex(2);

            await navigate("Home");
            checkTabindex(1);
            await navigate("End");
            checkTabindex(2);
            await navigate("PageDown");
            checkTabindex(4);
            await navigate("PageUp");
            checkTabindex(2);

            await navigate("tab");
            checkTabindex(2, false);
            expect("#outsideBtn").toBeFocused();

            await navigate(["shift", "tab"]);
            checkTabindex(2);
        });

        test("focus a child of the cell", async () => {
            const Cls = receiver === "component" ? GridNavComponent : GridNavInteraction;
            class Parent extends Cls {
                navOptions = { focusTarget: "span" };
            }
            if (receiver === "component") {
                await mountWithCleanup(Parent);
            } else {
                await startInteraction(Parent, template);
            }
            await contains(".container").focus();
            await press("tab");
            await animationFrame();
            checkFocused(".cell:first span");
            await press("right");
            await animationFrame();
            checkFocused(".cell:nth-of-type(2) span");
        });

        test("set a default active cell and reset the focus state after focusout", async () => {
            const Cls = receiver === "component" ? GridNavComponent : GridNavInteraction;
            class Parent extends Cls {
                navOptions = {
                    getActiveCell: (els) => [...els].find((el) => el.classList.contains("active")),
                    resetFocus: true,
                };
            }
            if (receiver === "component") {
                await mountWithCleanup(Parent);
            } else {
                await startInteraction(Parent, template);
            }
            await contains(".container").focus();
            await press("tab");
            await animationFrame();
            checkFocused(".cell:nth-of-type(2)");
            await press("down");
            await animationFrame();
            checkFocused(".cell:nth-of-type(4)");
            await press("tab");
            await animationFrame();
            expect("#outsideBtn").toBeFocused();
            await press(["shift", "tab"]);
            await animationFrame();
            checkFocused(".cell:nth-of-type(2)");
        });
    });
}
