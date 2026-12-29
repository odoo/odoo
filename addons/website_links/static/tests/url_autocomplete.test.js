import { expect, test } from "@odoo/hoot";
import { animationFrame, click, queryAllTexts, runAllTimers } from "@odoo/hoot-dom";
import { mailModels } from "@mail/../tests/mail_test_helpers";
import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { browser } from "@web/core/browser/browser";

class Partner extends models.Model {
    url = fields.Char();
}

defineModels({ ...mailModels, Partner });

function mockGetSuggestedLinks(callback) {
    onRpc("/website/get_suggested_links", () => {
        callback?.();
        return {
            links: [
                { value: "/page1", label: "/page1 (Page 1)" },
                { value: "/page2", label: "/page2 (Page 2)" },
                { value: "/app1", label: "/app1 (App 1)" },
            ],
        };
    });
}

test("UrlAutoCompleteField in form view", async () => {
    mockGetSuggestedLinks(() => {
        expect.step("get_suggested_links");
    });
    await mountView({
        type: "form",
        resModel: "partner",
        // resId: 1,
        arch: `<form>
                   <field name="url" widget="url_autocomplete"/>
               </form>`,
    });

    expect(".o_field_url_autocomplete").toHaveCount(1);
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);

    // Check dropdown exist
    await contains(".o_field_url_autocomplete input").click();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);
    expect(queryAllTexts(".o-autocomplete--dropdown-item")).toEqual([
        "/page1 (Page 1)",
        "/page2 (Page 2)",
        "/app1 (App 1)",
    ]);

    // Select dropdown item
    await contains(".o-autocomplete--dropdown-item:last").click();
    const expectedUrl = browser.location.origin + "/app1";
    expect(".o-autocomplete input").toHaveValue(expectedUrl);

    // Verify steps finally to be sure that rpc is called
    expect.verifySteps(["get_suggested_links"]);
});

test("UrlAutoCompleteField rejects malformed urls", async () => {
    onRpc("/website/get_suggested_links", () => ({ links: [] }));
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `<form>
                   <field name="url" widget="url_autocomplete"/>
               </form>`,
    });

    for (const invalidUrl of ["htps://odoo.com", "javascript:alert(1)", "odoo", "http://"]) {
        await contains(".o_field_url_autocomplete input").edit(invalidUrl, { confirm: "blur" });
        expect(".o_field_url_autocomplete").toHaveClass("o_field_invalid", {
            message: `"${invalidUrl}" should be invalid`,
        });
    }

    for (const validUrl of ["https://www.odoo.com/contactus", "odoo.com", "localhost:8069/shop"]) {
        await contains(".o_field_url_autocomplete input").edit(validUrl, { confirm: "blur" });
        expect(".o_field_url_autocomplete").not.toHaveClass("o_field_invalid", {
            message: `"${validUrl}" should be valid`,
        });
    }

    await contains(".o_field_url_autocomplete input").edit("/contactus", { confirm: "blur" });
    expect(".o_field_url_autocomplete input").toHaveValue(browser.location.origin + "/contactus");
});

test("UrlAutoCompleteField selects the first suggestion when clicking away", async () => {
    mockGetSuggestedLinks();
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `<form>
                   <field name="url" widget="url_autocomplete"/>
               </form>`,
    });

    await contains(".o_field_url_autocomplete input").edit("page", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(1);

    await click(".o_form_view");
    await animationFrame();
    expect(".o_field_url_autocomplete input").toHaveValue(browser.location.origin + "/page1");
    expect(".o_field_url_autocomplete").not.toHaveClass("o_field_invalid");
});

test("UrlAutoCompleteField saves the selected suggestion", async () => {
    Partner._records = [{ id: 1, url: false }];
    mockGetSuggestedLinks();
    onRpc("partner", "web_save", ({ args }) => {
        expect.step(args[1].url);
    });
    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        arch: `<form>
                   <field name="url" widget="url_autocomplete"/>
               </form>`,
    });

    await contains(".o_field_url_autocomplete input").click();
    await contains(".o-autocomplete--dropdown-item:first").click();
    await contains(".o_form_button_save").click();
    expect.verifySteps([browser.location.origin + "/page1"]);
});

test("UrlAutoCompleteField searches links to the current website by their path", async () => {
    onRpc("/website/get_suggested_links", async (request) => {
        const { params } = await request.json();
        expect.step(params.needle);
        return { links: [] };
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `<form>
                   <field name="url" widget="url_autocomplete"/>
               </form>`,
    });

    const origin = browser.location.origin;
    await contains(".o_field_url_autocomplete input").edit(`${origin}/contactus?a=1#top`, {
        confirm: false,
    });
    await runAllTimers();
    await contains(".o_field_url_autocomplete input").edit("https://www.odoo.com/contactus", {
        confirm: false,
    });
    await runAllTimers();
    expect.verifySteps(["/contactus?a=1#top", "https://www.odoo.com/contactus"]);
});
