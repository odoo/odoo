import { destroy, expect, test } from "@odoo/hoot";
import { resize } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { App, Component, useRef, xml } from "@odoo/owl";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";

import { usePicker } from "@web/core/emoji_picker/emoji_picker";

test("small screen picker is destroyed with its component", async () => {
    class Picker extends Component {
        static props = ["*"];
        static template = xml`<div class="o-test-picker"/>`;
    }
    class Owner extends Component {
        static props = ["*"];
        static template = xml`<div t-ref="anchor"/>`;
        setup() {
            this.anchor = useRef("anchor");
            this.picker = usePicker(Picker, undefined, {});
        }
    }
    await resize({ width: 375 });
    const owner = await mountWithCleanup(Owner);
    owner.picker.open(owner.anchor);
    await animationFrame();
    expect(".o-test-picker").toHaveCount(1);
    const pickerApps = () => [...App.apps].filter((app) => app.name === "Popout");
    expect(pickerApps()).toHaveLength(1);

    destroy(owner);
    expect(pickerApps()).toHaveLength(0);
});
