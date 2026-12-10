import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { Tab, Tabs } from "@mail/core/common/tabs";

import { describe, expect, queryFirst, test, waitFor } from "@odoo/hoot";
import { Component, signal, xml } from "@odoo/owl";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("initial tab beyond the visible ones is centered once", async () => {
    class Parent extends Component {
        static components = { Tab, Tabs };
        static template = xml`
            <div t-foreach="['h', 'v']" t-as="direction" t-key="direction" t-attf-class="o-{{direction}}" style="height: 200px; width: 300px">
                <Tabs direction="direction" initialTabId="12">
                    <Tab t-foreach="this.ids" t-as="id" t-key="id" id="id">
                        <t t-set-slot="header"><div style="width: 50px" t-out="id"/></t>
                    </Tab>
                </Tabs>
            </div>`;

        ids = Array.from({ length: 25 }, (_, i) => i + 1);
    }
    // until the icon font is loaded, the scroll arrows are wide and squeeze the tabs
    await document.fonts.load("1em 'Material Symbols Outlined'");
    await mountWithCleanup(Parent);
    for (const [direction, start, end, scroll] of [
        ["h", "left", "right", "scrollLeft"],
        ["v", "top", "bottom", "scrollTop"],
    ]) {
        await waitFor(`.o-${direction} button[aria-label='Previous tabs']:enabled`);
        const navEl = queryFirst(`.o-${direction} .o-mail-Tabs-scrollContainer`);
        const nav = navEl.getBoundingClientRect();
        const header = queryFirst(
            `.o-${direction} .o-mail-TabHeader.o-active`
        ).getBoundingClientRect();
        expect((header[start] + header[end]) / 2).toBeCloseTo((nav[start] + nav[end]) / 2);
        navEl[scroll] = 0;
        await waitFor(`.o-${direction} button[aria-label='Previous tabs']:not(:enabled)`);
        expect(navEl[scroll]).toBe(0);
    }
});

test("scrolling the headers is not undone when the scroll buttons appear late", async () => {
    class Parent extends Component {
        static components = { Tab, Tabs };
        static template = xml`
            <div style="height: 200px">
                <Tabs initialTabId="1">
                    <Tab t-foreach="this.ids()" t-as="id" t-key="id" id="id">
                        <t t-set-slot="header"><div style="width: 50px" t-out="id"/></t>
                    </Tab>
                </Tabs>
            </div>`;

        ids = signal([1, 2]);
    }
    const parent = await mountWithCleanup(Parent);
    parent.ids.set(Array.from({ length: 20 }, (_, i) => i + 1));
    await waitFor(".o-mail-TabHeader:text('20')");
    // the added tabs do not resize the list: the buttons only appear on the first scroll
    expect("button[aria-label='Next tabs']").toHaveCount(0);
    const navEl = queryFirst(".o-mail-Tabs-scrollContainer");
    navEl.scrollTop = 100;
    await waitFor("button[aria-label='Previous tabs']:enabled");
    expect(navEl.scrollTop).toBe(100);
});
