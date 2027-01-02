import { expect, test } from "@odoo/hoot";
import { animationFrame, scroll, waitForNone } from "@odoo/hoot-dom";
import { Component, proxy, xml } from "@odoo/owl";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { useInfiniteScroll } from "@point_of_sale/app/hooks/infinite_scroll_hook";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";

definePosModels();

const RECORDS = { a: [1, 2, 3, 4, 5, 6, 7], b: [8, 9] };

class List extends Component {
    static template = xml`
        <div class="list" style="height: 100px; overflow-y: auto;">
            <div t-foreach="this.state.items" t-as="item" t-key="item" class="item" style="height: 40px;" t-out="item"/>
            <div t-if="this.scroll.canLoadMore()" t-ref="this.scroll.listEndRef" class="list-end"/>
        </div>
    `;

    setup() {
        this.state = proxy({ key: "a", items: [] });
        this.scroll = useInfiniteScroll({
            batchSize: 3,
            getKey: () => this.state.key,
            fetch: async ({ key, offset, limit }) => {
                expect.step(`${key}:${offset}`);
                return { records: RECORDS[key].slice(offset, offset + limit) };
            },
            onBatch: (records) => this.state.items.push(...records),
        });
    }
}

test("useInfiniteScroll loads batches per key until a short one", async () => {
    await setupPosEnv();
    const list = await mountWithCleanup(List);
    await expect.waitForSteps(["a:0", "a:3"]);
    await animationFrame();
    expect(".item").toHaveCount(6);

    await scroll(".list", { y: 1000 });
    await expect.waitForSteps(["a:6"]);
    await waitForNone(".list-end");
    await animationFrame();
    expect(".item").toHaveCount(7);

    list.state.key = "b";
    await expect.waitForSteps(["b:0"]);
    await waitForNone(".list-end");

    list.state.key = "a";
    expect(await list.scroll.load()).toEqual([]);
    expect.verifySteps([]);
    expect(".item").toHaveCount(9);
});

test("useInfiniteScroll resolves a superseded load with null", async () => {
    await setupPosEnv();
    const list = await mountWithCleanup(List);
    await expect.waitForSteps(["a:0", "a:3"]);

    list.state.key = "b";
    const superseded = list.scroll.load();
    list.scroll.reset();
    const current = list.scroll.load();
    expect(await superseded).toBe(null);
    expect(await current).toEqual([8, 9]);
    expect.verifySteps(["b:0", "b:0"]);
});
