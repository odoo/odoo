import { describe, expect, test } from "@odoo/hoot";
import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
    patchWithCleanup,
    toggleActionMenu,
} from "@web/../tests/web_test_helpers";
import { user } from "@web/core/user";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";

class Website extends models.Model {
    _name = "website";

    name = fields.Char();

    _records = [{ id: 1, name: "Website 1" }];
    _views = {
        form: `<form js_class="website_duplicate_form"><field name="name"/></form>`,
    };
}

defineModels([Website]);
defineMailModels();

describe.current.tags("desktop");

test("duplicate the website after reminding what is not copied", async () => {
    onRpc("website", "copy", ({ args }) => {
        expect.step(["copy", args[0]]);
    });
    onRpc("website", "web_read", ({ args }) => {
        expect.step(["web_read", args[0]]);
    });
    await mountView({ type: "form", resModel: "website", resId: 1, actionMenus: {} });
    expect.verifySteps([["web_read", [1]]]);

    await toggleActionMenu();
    await contains(".o_menu_item:contains(Duplicate)").click();
    expect(".modal-body").toHaveText(
        "The domain, API keys, analytics settings, CDN and custom code are not copied. Please configure them separately on the new website."
    );
    await contains(".modal button:contains(Discard)").click();
    expect(".modal").toHaveCount(0);
    expect.verifySteps([]);

    await toggleActionMenu();
    await contains(".o_menu_item:contains(Duplicate)").click();
    await contains(".modal button:contains(Duplicate)").click();
    expect(".modal").toHaveCount(0);
    expect.verifySteps([
        ["copy", [1]],
        ["web_read", [2]],
    ]);
});

test("duplicate is not available to non-administrators", async () => {
    patchWithCleanup(user, { isSystem: false });
    await mountView({ type: "form", resModel: "website", resId: 1, actionMenus: {} });

    await toggleActionMenu();
    expect(".o_menu_item:contains(Delete)").toHaveCount(1);
    expect(".o_menu_item:contains(Duplicate)").toHaveCount(0);
});
