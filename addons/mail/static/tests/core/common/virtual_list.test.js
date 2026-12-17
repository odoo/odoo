import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { VirtualList } from "@mail/core/common/virtual_list";

import { describe, expect, getFixture, test } from "@odoo/hoot";
import { waitUntil } from "@odoo/hoot-dom";
import { Component, signal, xml } from "@odoo/owl";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("list in a shadow root renders the items scrolled to", async () => {
    class List extends Component {
        static components = { VirtualList };
        static template = xml`
            <div style="height: 200px; overflow: auto" t-ref="this.listRef">
                <VirtualList items="this.items" anchorId="this.anchorId" getItemEl="(id) => this.listRef().querySelector('[data-id=&quot;' + id + '&quot;]')" t-slot-scope="range">
                    <div t-foreach="range.items" t-as="item" t-key="item.id" t-att-data-id="item.id" style="height: 50px" t-out="item.id"/>
                </VirtualList>
            </div>
        `;

        setup() {
            this.items = Array.from({ length: 100 }, (_, id) => ({ id }));
            this.anchorId = signal(undefined);
            this.listRef = signal.ref();
        }
    }
    // as the live chat embed
    const host = document.createElement("div");
    getFixture().append(host);
    const target = document.createElement("div");
    host.attachShadow({ mode: "open" }).append(target);
    const list = await mountWithCleanup(List, { target, noMainContainer: true });
    const isRendered = (id) => Boolean(list.listRef().querySelector(`[data-id="${id}"]`));
    // the list is measured: only the items around the view stay
    await waitUntil(() => !isRendered(20));
    expect(isRendered(0)).toBe(true);
    list.listRef().scrollTop = 2500;
    await waitUntil(() => isRendered(52));
    expect(isRendered(0)).toBe(false);
});
