import { expect, resize, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-mock";
import { Component, onWillDestroy, proxy, xml } from "@odoo/owl";
import { contains, mountWithCleanup } from "@web/../tests/web_test_helpers";

import { usePicker } from "@web/core/emoji_picker/emoji_picker";
import { useRef } from "@web/owl2/utils";

test("small screen picker is destroyed with its component", async () => {
    class Picker extends Component {
        static props = ["*"];
        static template = xml`<div class="o-test-picker"/>`;
        setup() {
            onWillDestroy(() => expect.step("picker destroyed"));
        }
    }
    class Owner extends Component {
        static props = ["*"];
        static template = xml`
            <button class="o-test-open" t-on-click="() => this.picker.open(this.anchor)"/>
            <div t-custom-ref="anchor"/>
        `;
        setup() {
            this.anchor = useRef("anchor");
            this.picker = usePicker(Picker, undefined, {});
        }
    }
    class Parent extends Component {
        static components = { Owner };
        static props = ["*"];
        static template = xml`<Owner t-if="this.state.hasOwner"/>`;
        setup() {
            this.state = proxy({ hasOwner: true });
        }
    }
    await resize({ width: 375 });
    const parent = await mountWithCleanup(Parent);
    await contains(".o-test-open").click();
    expect(".o-test-picker").toHaveCount(1);
    expect.verifySteps([]);

    parent.state.hasOwner = false;
    await animationFrame();
    expect(".o-test-picker").toHaveCount(0);
    expect.verifySteps(["picker destroyed"]);
});
