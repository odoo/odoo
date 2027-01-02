import {
    animationFrame,
    describe,
    expect,
    queryOne,
    queryRect,
    resize,
    scroll,
    test,
} from "@odoo/hoot";
import { Component, xml } from "@odoo/owl";
import { contains, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { range } from "@web/core/utils/numbers";

describe.current.tags("mobile");

async function openBottomSheet(itemCount) {
    class Parent extends Component {
        static components = { Dropdown, DropdownItem };
        static props = [];
        static template = xml`
            <Dropdown>
                <button class="o_open">Open</button>
                <t t-set-slot="content">
                    <DropdownItem t-foreach="items" t-as="item" t-key="item">Item</DropdownItem>
                </t>
            </Dropdown>
        `;
        items = range(0, itemCount);
    }
    await mountWithCleanup(Parent);
    await contains(".o_open").click();
}

test("a long content scrolls to its last item without moving the sheet", async () => {
    await openBottomSheet(50);
    expect(".o_bottom_sheet_body").toHaveStyle({ overscrollBehaviorY: "contain" });
    await scroll(".o_bottom_sheet_body", { y: 10000 });
    const lastItem = queryRect(".o_bottom_sheet .o-dropdown-item:last");
    expect(lastItem.bottom).toBeLessThan(queryRect(".o_bottom_sheet").bottom + 1);
});

test("a short content can be swiped to dismiss the sheet, unless a resize makes it scrollable", async () => {
    await openBottomSheet(2);
    const body = queryOne(".o_bottom_sheet_body");
    expect(body).toHaveStyle({ overscrollBehaviorY: "auto" });
    body.style.maxHeight = "20px";
    await resize();
    await animationFrame();
    expect(body).toHaveStyle({ overscrollBehaviorY: "contain" });
    expect(".o_bottom_sheet").toHaveClass("o_bottom_sheet_snapping");
    body.style.maxHeight = "";
    await resize();
    expect(body).toHaveStyle({ overscrollBehaviorY: "auto" });
});
