import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { useVirtualList, VirtualList } from "@mail/core/common/virtual_list";

import { describe, expect, getFixture, test } from "@odoo/hoot";
import { animationFrame, waitUntil } from "@odoo/hoot-dom";
import { Component, signal, xml } from "@odoo/owl";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

class List extends Component {
    static components = { VirtualList };
    static template = xml`
        <div style="height: 200px; overflow: auto" t-ref="this.listRef">
            <VirtualList handle="this.list" items="this.items" startAtEnd="this.startAtEnd" t-slot-scope="row">
                <div t-if="row.item.id !== this.hiddenId" t-att-data-id="row.item.id" t-attf-style="height: {{ this.getItemHeight(row.item) }}px" t-out="row.item.id"/>
            </VirtualList>
        </div>
    `;

    setup() {
        this.items = Array.from({ length: 100 }, (_, id) => ({ id }));
        this.listRef = signal.ref();
        this.list = useVirtualList();
    }

    getItemHeight() {
        return 50;
    }

    getItemEl(id) {
        return this.listRef().querySelector(`[data-id="${id}"]`);
    }
}

test("scroll down in a shadow root renders each item once", async () => {
    const host = document.createElement("div");
    getFixture().append(host);
    const target = document.createElement("div");
    host.attachShadow({ mode: "open" }).append(target);
    const renderedIds = [];
    class ListWithRenders extends List {
        getItemHeight(item) {
            renderedIds.push(item.id);
            return super.getItemHeight(item);
        }
    }
    const list = await mountWithCleanup(ListWithRenders, { target, noMainContainer: true });
    await waitUntil(() => list.getItemEl(0));
    expect(Boolean(list.getItemEl(99))).toBe(false);
    for (let top = 100; top <= 3000; top += 100) {
        list.listRef().scrollTop = top;
        const anchor = (top + 100) / 50;
        await waitUntil(() => list.list.anchor() === anchor);
        // the list keeps a margin of 4 items after its anchor
        await waitUntil(() => list.getItemEl(anchor + 4));
    }
    expect(renderedIds.length).toBeGreaterThan(60);
    expect(new Set(renderedIds).size).toBe(renderedIds.length);
});

test("an item rendered without element does not stop the list from following the scroll", async () => {
    class ListWithHiddenItem extends List {
        hiddenId = 70;
    }
    const list = await mountWithCleanup(ListWithHiddenItem);
    await waitUntil(() => !list.getItemEl(20));
    list.list.requestRender(70);
    await waitUntil(() => list.getItemEl(69));
    expect(Boolean(list.getItemEl(0))).toBe(false);
    list.listRef().scrollTop = 100;
    await waitUntil(() => list.getItemEl(0));
});

test("measuring the items does not change the scroll height", async () => {
    class ListOfVariousHeights extends List {
        getItemHeight(item) {
            return item.id < 30 ? 200 : 50;
        }
    }
    const list = await mountWithCleanup(ListOfVariousHeights);
    await waitUntil(() => !list.getItemEl(20));
    const el = list.listRef();
    const scrollHeight = el.scrollHeight;
    for (let top = 200; top <= 8000; top += 200) {
        const anchor = list.list.anchor();
        el.scrollTop = top;
        await waitUntil(() => list.list.anchor() !== anchor);
        await animationFrame();
        expect(el.scrollHeight).toBe(scrollHeight);
    }
    // 30 items of 200px, then 50px each: item 72 is at the center of the view
    await waitUntil(() => list.getItemEl(72));
    expect(el.scrollHeight).toBe(scrollHeight);
});

test("no blank above the first item when the items before the view are smaller than estimated", async () => {
    class ListOfVariousHeights extends List {
        startAtEnd = true;

        getItemHeight(item) {
            return item.id < 30 ? 50 : 200;
        }
    }
    const list = await mountWithCleanup(ListOfVariousHeights);
    const el = list.listRef();
    el.scrollTop = el.scrollHeight;
    await waitUntil(() => list.list.anchor() === 99);
    el.scrollTop = 400;
    // rendered once the first items, estimated at 200px, are measured
    await waitUntil(() => list.getItemEl(5));
    el.scrollTop = 0;
    await waitUntil(() => list.getItemEl(0));
    expect(list.getItemEl(0).getBoundingClientRect().top).toBe(el.getBoundingClientRect().top);
});
