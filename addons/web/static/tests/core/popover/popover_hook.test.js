import { animationFrame, expect, getFixture, queryOne, test } from "@odoo/hoot";
import {
    Component,
    onMounted,
    Plugin,
    providePlugins,
    signal,
    types as t,
    useConfig,
    usePlugin,
    useProps,
    xml,
} from "@odoo/owl";
import { contains, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { usePopover } from "@web/core/popover/popover_hook";

test("close popover when component is unmounted", async () => {
    class Comp extends Component {
        static template = xml`<div t-att-id="this.id">in popover</div>`;
        id = useProps.static("id", t.string());
    }

    class CompWithPopover extends Component {
        static template = xml`<div />`;

        props = useProps({ id: t.string() });

        setup() {
            const popover = usePopover(Comp);
            onMounted(() => {
                popover.open(getFixture(), { id: this.props.id });
            });
        }
    }

    class Parent extends Component {
        static components = { CompWithPopover };
        static template = xml`
            <CompWithPopover id="'comp1'" t-if="this.showFirst()" />
            <CompWithPopover id="'comp2'" t-if="this.showSecond()" />
        `;

        showFirst = showFirst;
        showSecond = showSecond;
    }

    const showFirst = signal(true);
    const showSecond = signal(true);

    await mountWithCleanup(Parent);

    expect(".o_popover").toHaveCount(2);
    expect(".o_popover #comp1").toHaveCount(1);
    expect(".o_popover #comp2").toHaveCount(1);

    showFirst.set(false);
    await animationFrame();
    await animationFrame();

    expect(".o_popover").toHaveCount(1);
    expect(".o_popover #comp1").toHaveCount(0);
    expect(".o_popover #comp2").toHaveCount(1);

    showSecond.set(false);
    await animationFrame();
    await animationFrame();

    expect(".o_popover").toHaveCount(0);
    expect(".o_popover #comp1").toHaveCount(0);
    expect(".o_popover #comp2").toHaveCount(0);
});

test("popover opened from another", async () => {
    class Comp extends Component {
        static id = 0;
        static template = xml`
            <div class="p-4">
                <button class="pop-open" t-on-click="(ev) => this.popover.open(ev.target, {})">open popover</button>
            </div>
        `;
        setup() {
            this.popover = usePopover(Comp, {
                popoverClass: `popover-${++Comp.id}`,
            });
        }
    }

    await mountWithCleanup(Comp);

    await contains(".pop-open").click();
    expect(".popover-1").toHaveCount(1);

    await contains(".popover-1 .pop-open").click();
    expect(".o_popover").toHaveCount(2);
    expect(".popover-1").toHaveCount(1);
    expect(".popover-2").toHaveCount(1);

    await contains(".popover-2 .pop-open").click();
    expect(".o_popover").toHaveCount(3);
    expect(".popover-1").toHaveCount(1);
    expect(".popover-2").toHaveCount(1);
    expect(".popover-3").toHaveCount(1);

    await contains(".popover-3").click();
    expect(".o_popover").toHaveCount(3);
    expect(".popover-1").toHaveCount(1);
    expect(".popover-2").toHaveCount(1);
    expect(".popover-3").toHaveCount(1);

    await contains(".popover-2").click();
    expect(".o_popover").toHaveCount(2);
    expect(".popover-1").toHaveCount(1);
    expect(".popover-2").toHaveCount(1);

    await contains(document.body).click();
    expect(".o_popover").toHaveCount(0);
});

test("propagate scope to popover", async () => {
    class MyPlugin extends Plugin {
        text = useConfig("text");
    }

    class Popover extends Component {
        static template = xml`<t t-out="this.p.text"/>`;
        setup() {
            this.p = usePlugin(MyPlugin);
        }
    }

    class Parent extends Component {
        static template = xml`<div t-ref="this.ref"/>`;

        ref = signal.ref();

        setup() {
            providePlugins([MyPlugin], { text: "abc" });
            const popover = usePopover(Popover, { withScope: true });
            onMounted(() => {
                popover.open(this.ref(), {});
            });
        }
    }

    await mountWithCleanup(Parent);
    await animationFrame();
    expect(".o_popover").toHaveText("abc");
});

test("popover reopened while the previous one closes itself", async () => {
    class Comp extends Component {
        static template = xml`<div t-out="this.text"/>`;
        text = useProps.static("text", t.string());
    }

    class Parent extends Component {
        static template = xml`<div><span class="first"/><span class="second"/></div>`;

        setup() {
            this.popover = usePopover(Comp);
        }
    }

    const parent = await mountWithCleanup(Parent);
    parent.popover.open(queryOne(".first"), { text: "first" });
    await animationFrame();
    expect(".o_popover").toHaveText("first");

    queryOne(".first").remove();
    parent.popover.open(queryOne(".second"), { text: "second" });
    await animationFrame();
    expect(".o_popover").toHaveText("second");
    expect(parent.popover.isOpen()).toBe(true);

    parent.popover.close();
    await animationFrame();
    expect(".o_popover").toHaveCount(0);
});

test("isOpen is reactive", async () => {
    class Comp extends Component {
        static template = xml`<div class="in-popover">in popover</div>`;
    }

    class Parent extends Component {
        static template = xml`<span class="state" t-out="this.popover.isOpen() ? 'open' : 'closed'"/>`;

        setup() {
            this.popover = usePopover(Comp);
        }
    }

    const parent = await mountWithCleanup(Parent);
    expect(".state").toHaveText("closed");

    parent.popover.open(queryOne(".state"), {});
    await animationFrame();
    expect(".o_popover .in-popover").toHaveCount(1);
    expect(".state").toHaveText("open");

    await contains(document.body).click();
    await animationFrame();
    expect(".o_popover").toHaveCount(0);
    expect(".state").toHaveText("closed");
});
