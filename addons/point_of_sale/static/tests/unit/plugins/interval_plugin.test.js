import { expect, freezeTime, getFixture, mockDate, test, describe } from "@odoo/hoot";
import { advanceTime, animationFrame } from "@odoo/hoot-mock";
import { Component, usePlugin, xml } from "@odoo/owl";
import { getService, getTestApp } from "@web/../tests/web_test_helpers";
import { IntervalPlugin } from "@point_of_sale/app/plugins/interval_plugin";
import { definePosModels } from "../data/generate_model_definitions";
import { setupPosEnv } from "../utils";

describe.current.tags("desktop");

definePosModels();

async function mountWatcher(compute) {
    let renders = 0;
    class Watcher extends Component {
        static template = xml`<span t-out="this.render()"/>`;
        setup() {
            this.interval = usePlugin(IntervalPlugin);
            this.value = this.interval.watch(compute, 1000);
        }
        render() {
            renders++;
            return String(this.value());
        }
    }
    const root = getTestApp().createRoot(Watcher);
    await root.mount(getFixture());
    return { root, renders: () => renders };
}

test("watch updates on each tick and re-renders only when the value changes", async () => {
    await setupPosEnv();
    mockDate("2026-01-01 12:00:00");
    freezeTime();
    const { renders } = await mountWatcher((now) => now.second >= 2);
    expect("span").toHaveText("false");

    await advanceTime(1000);
    await animationFrame();
    expect(renders()).toBe(1);

    await advanceTime(1000);
    await animationFrame();
    expect("span").toHaveText("true");
    expect(renders()).toBe(2);
});

test("watchers share one timer, which stops when all of them are destroyed", async () => {
    await setupPosEnv();
    const first = await mountWatcher(() => 1);
    const second = await mountWatcher(() => 2);
    const plugin = getService(IntervalPlugin);
    expect(plugin.clocks.size).toBe(1);
    expect(plugin.clocks.get(1000).users).toBe(2);

    first.root.destroy();
    expect(plugin.clocks.get(1000).users).toBe(1);
    second.root.destroy();
    expect(plugin.clocks.size).toBe(0);
});
