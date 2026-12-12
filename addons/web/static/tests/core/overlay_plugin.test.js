import { expect, getFixture, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-mock";
import {
    Component,
    Plugin,
    effect,
    providePlugins,
    useConfig,
    usePlugin,
    useProps,
    useScope,
    xml,
} from "@odoo/owl";
import {
    assignTestEnv,
    getService,
    makeTestApp,
    mountWithCleanup,
} from "@web/../tests/web_test_helpers";

import { MainComponentsContainer } from "@web/core/main_components_container";
import { useService } from "@web/core/utils/hooks";
import { OverlayPlugin } from "@web/core/overlay/overlay_plugin";

test("simple case", async () => {
    await mountWithCleanup(MainComponentsContainer);
    expect(".o-overlay-container").toHaveCount(1);

    class MyComp extends Component {
        static template = xml`
            <div class="overlayed"></div>
        `;
    }

    const remove = getService(OverlayPlugin).add(MyComp, {});
    await animationFrame();
    expect(".o-overlay-container .overlayed").toHaveCount(1);

    remove();
    await animationFrame();
    expect(".o-overlay-container .overlayed").toHaveCount(0);
});

test("shadow DOM overlays are visible when registered before main component is mounted", async () => {
    class MyComp extends Component {
        static template = xml`
            <div class="overlayed"></div>
        `;
    }

    const root = document.createElement("div");
    root.setAttribute("id", "my-root-id");
    root.attachShadow({ mode: "open" });
    getFixture().appendChild(root);

    assignTestEnv({ rootId: "my-root-id" });
    await makeTestApp();
    getService(OverlayPlugin).add(MyComp, {}, { rootId: "my-root-id" });
    await mountWithCleanup(MainComponentsContainer, {
        target: root.shadowRoot,
    });
    await animationFrame();

    expect("#my-root-id:shadow .o-overlay-container .overlayed").toHaveCount(1);
});

test("onRemove callback", async () => {
    await mountWithCleanup(MainComponentsContainer);
    class MyComp extends Component {
        static template = xml``;
    }

    const onRemove = () => expect.step("onRemove");
    const remove = getService(OverlayPlugin).add(MyComp, {}, { onRemove });

    expect.verifySteps([]);
    remove();
    expect.verifySteps(["onRemove"]);
});

test("multiple overlays", async () => {
    await mountWithCleanup(MainComponentsContainer);
    class MyComp extends Component {
        static template = xml`
            <div class="overlayed" t-att-class="this.props.className"></div>
        `;
        props = useProps();
    }

    const remove1 = getService(OverlayPlugin).add(MyComp, { className: "o1" });
    const remove2 = getService(OverlayPlugin).add(MyComp, { className: "o2" });
    const remove3 = getService(OverlayPlugin).add(MyComp, { className: "o3" });
    await animationFrame();
    expect(".overlayed").toHaveCount(3);
    expect(".o-overlay-container :nth-child(1) .overlayed").toHaveClass("o1");
    expect(".o-overlay-container :nth-child(2) .overlayed").toHaveClass("o2");
    expect(".o-overlay-container :nth-child(3) .overlayed").toHaveClass("o3");

    remove1();
    await animationFrame();
    expect(".overlayed").toHaveCount(2);
    expect(".o-overlay-container :nth-child(1) .overlayed").toHaveClass("o2");
    expect(".o-overlay-container :nth-child(2) .overlayed").toHaveClass("o3");

    remove2();
    await animationFrame();
    expect(".overlayed").toHaveCount(1);
    expect(".o-overlay-container :nth-child(1) .overlayed").toHaveClass("o3");

    remove3();
    await animationFrame();
    expect(".overlayed").toHaveCount(0);
});

test("sequence", async () => {
    await mountWithCleanup(MainComponentsContainer);
    class MyComp extends Component {
        static template = xml`
            <div class="overlayed" t-att-class="this.props.className"></div>
        `;
        props = useProps();
    }

    const remove1 = getService(OverlayPlugin).add(MyComp, { className: "o1" }, { sequence: 50 });
    const remove2 = getService(OverlayPlugin).add(MyComp, { className: "o2" }, { sequence: 60 });
    const remove3 = getService(OverlayPlugin).add(MyComp, { className: "o3" }, { sequence: 40 });
    await animationFrame();
    expect(".overlayed").toHaveCount(3);
    expect(".o-overlay-container :nth-child(1) .overlayed").toHaveClass("o3");
    expect(".o-overlay-container :nth-child(2) .overlayed").toHaveClass("o1");
    expect(".o-overlay-container :nth-child(3) .overlayed").toHaveClass("o2");

    remove1();
    await animationFrame();
    expect(".overlayed").toHaveCount(2);
    expect(".o-overlay-container :nth-child(1) .overlayed").toHaveClass("o3");
    expect(".o-overlay-container :nth-child(2) .overlayed").toHaveClass("o2");

    remove2();
    await animationFrame();
    expect(".overlayed").toHaveCount(1);
    expect(".o-overlay-container :nth-child(1) .overlayed").toHaveClass("o3");

    remove3();
    await animationFrame();
    expect(".overlayed").toHaveCount(0);
});

test("allow scope as option", async () => {
    class MyPlugin extends Plugin {
        A = useConfig("a");
        B = useConfig("b");
    }

    class Overlay extends Component {
        static template = xml`
            <ul class="outer">
                <li>A=<t t-out="this.p.A"/></li>
                <li>B=<t t-out="this.p.B"/></li>
            </ul>
        `;
        p = usePlugin(MyPlugin);
    }

    class Parent extends Component {
        static template = xml``;
        setup() {
            providePlugins([MyPlugin], { a: "foo", b: "bar" });
            const scope = useScope();
            useService("overlay").add(Overlay, {}, { scope });
        }
    }

    await mountWithCleanup(Parent);
    expect(".o-overlay-container li:nth-child(1)").toHaveText("A=foo");
    expect(".o-overlay-container li:nth-child(2)").toHaveText("B=bar");
});

test("add() does not leak as a reactive dependency into an unrelated caller's effect", async () => {
    await mountWithCleanup(MainComponentsContainer);
    class MyComp extends Component {
        static template = xml`
            <div class="overlayed"></div>
        `;
    }
    class OtherComp extends Component {
        static template = xml``;
    }

    const plugin = getService(OverlayPlugin);

    let runCount = 0;
    const cleanup = effect(() => {
        runCount++;
        plugin.add(MyComp, {});
    });
    await animationFrame();
    expect(runCount).toBe(1);
    expect(".o-overlay-container .overlayed").toHaveCount(1);

    const removeOther = plugin.add(OtherComp, {});
    await animationFrame();
    expect(runCount).toBe(1);
    expect(".o-overlay-container .overlayed").toHaveCount(1);

    removeOther();
    await animationFrame();
    expect(runCount).toBe(1);

    cleanup();
});

test("layer stays below the overlays until raised", async () => {
    await mountWithCleanup(MainComponentsContainer);
    class MyComp extends Component {
        static template = xml`<div class="overlayed" t-att-class="this.props.className"/>`;
        props = useProps();
    }
    const plugin = getService(OverlayPlugin);
    const remove1 = plugin.add(MyComp, { className: "o1" });
    const layer = plugin.addLayer();
    await animationFrame();
    expect(layer.zIndex()).toBe(undefined);
    expect(".o-overlay-item:has(.o1)").not.toHaveAttribute("style");

    layer.raise();
    await animationFrame();
    expect(layer.zIndex()).toBe("calc(var(--o-bs-zindex-modal) + 1)");
    expect(".o-overlay-item:has(.o1)").not.toHaveAttribute("style");

    const remove2 = plugin.add(MyComp, { className: "o2" });
    await animationFrame();
    expect(".o-overlay-item:has(.o2)").toHaveAttribute(
        "style",
        "z-index: calc(var(--o-bs-zindex-modal) + 2);"
    );

    remove1();
    await animationFrame();
    expect(layer.zIndex()).toBe(undefined);
    expect(".o-overlay-item:has(.o2)").not.toHaveAttribute("style");
    remove2();
    layer.remove();
});

test("raised layer returns below the overlays once all those below it are closed", async () => {
    await mountWithCleanup(MainComponentsContainer);
    class MyComp extends Component {
        static template = xml`<div/>`;
    }
    const plugin = getService(OverlayPlugin);
    const remove1 = plugin.add(MyComp, {});
    const remove2 = plugin.add(MyComp, {});
    const layer = plugin.addLayer();
    layer.raise();
    expect(layer.zIndex()).toBe("calc(var(--o-bs-zindex-modal) + 1)");

    remove2();
    await animationFrame();
    expect(layer.zIndex()).toBe("calc(var(--o-bs-zindex-modal) + 1)");

    remove1();
    await animationFrame();
    expect(layer.zIndex()).toBe(undefined);

    plugin.add(MyComp, {});
    await animationFrame();
    expect(layer.zIndex()).toBe(undefined);
    layer.remove();
});

test("raising a layer without open overlays leaves it below the next ones", async () => {
    await mountWithCleanup(MainComponentsContainer);
    class MyComp extends Component {
        static template = xml`<div class="overlayed"/>`;
    }
    const plugin = getService(OverlayPlugin);
    const layer = plugin.addLayer();
    layer.raise();
    plugin.add(MyComp, {});
    await animationFrame();
    expect(layer.zIndex()).toBe(undefined);
    expect(".o-overlay-item").not.toHaveAttribute("style");
    layer.remove();
});

test("overlays with a higher sequence stay above a raised layer", async () => {
    await mountWithCleanup(MainComponentsContainer);
    class MyComp extends Component {
        static template = xml`<div class="overlayed" t-att-class="this.props.className"/>`;
        props = useProps();
    }
    const plugin = getService(OverlayPlugin);
    plugin.add(MyComp, { className: "o1" });
    plugin.add(MyComp, { className: "o2" }, { sequence: 60 });
    const layer = plugin.addLayer();
    layer.raise();
    await animationFrame();
    expect(layer.zIndex()).toBe("calc(var(--o-bs-zindex-modal) + 1)");
    expect(".o-overlay-item:has(.o1)").not.toHaveAttribute("style");
    expect(".o-overlay-item:has(.o2)").toHaveAttribute(
        "style",
        "z-index: calc(var(--o-bs-zindex-modal) + 2);"
    );
    layer.remove();
});

test("raised layers interleave with the overlays in the order they were raised", async () => {
    await mountWithCleanup(MainComponentsContainer);
    class MyComp extends Component {
        static template = xml`<div class="overlayed" t-att-class="this.props.className"/>`;
        props = useProps();
    }
    const plugin = getService(OverlayPlugin);
    const layerA = plugin.addLayer();
    const layerB = plugin.addLayer();
    plugin.add(MyComp, { className: "o1" });
    layerA.raise();
    plugin.add(MyComp, { className: "o2" });
    layerB.raise();
    plugin.add(MyComp, { className: "o3" });
    await animationFrame();
    expect(".o-overlay-item:has(.o1)").not.toHaveAttribute("style");
    expect(layerA.zIndex()).toBe("calc(var(--o-bs-zindex-modal) + 1)");
    expect(".o-overlay-item:has(.o2)").toHaveAttribute(
        "style",
        "z-index: calc(var(--o-bs-zindex-modal) + 2);"
    );
    expect(layerB.zIndex()).toBe("calc(var(--o-bs-zindex-modal) + 3)");
    expect(".o-overlay-item:has(.o3)").toHaveAttribute(
        "style",
        "z-index: calc(var(--o-bs-zindex-modal) + 4);"
    );

    layerA.raise();
    await animationFrame();
    expect(layerB.zIndex()).toBe("calc(var(--o-bs-zindex-modal) + 1)");
    expect(".o-overlay-item:has(.o3)").toHaveAttribute(
        "style",
        "z-index: calc(var(--o-bs-zindex-modal) + 2);"
    );
    expect(layerA.zIndex()).toBe("calc(var(--o-bs-zindex-modal) + 3)");

    layerB.remove();
    await animationFrame();
    expect(".o-overlay-item:has(.o3)").not.toHaveAttribute("style");
    expect(layerA.zIndex()).toBe("calc(var(--o-bs-zindex-modal) + 1)");
    layerA.remove();
});
