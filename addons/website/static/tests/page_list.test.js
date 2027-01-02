import { expect, test } from "@odoo/hoot";
import { queryAllTexts } from "@odoo/hoot-dom";
import { contains, defineModels, fields, mountView, onRpc } from "@web/../tests/web_test_helpers";
import { defineWebsiteModels } from "@website/../tests/builder/website_helpers";
import { WebsitePage as BaseWebsitePage } from "@website/../tests/mock_server/mock_models/website_page";

class WebsitePage extends BaseWebsitePage {
    url = fields.Char();
    is_homepage = fields.Boolean();

    _records = [
        { id: 1, name: "Edit URL Page", url: "/edit-url-page" },
        { id: 2, name: "Other URL Page", url: "/other-url-page" },
    ];
}

defineWebsiteModels();
defineModels([WebsitePage]);

async function mountPageList() {
    onRpc("website.page", "web_save", ({ args }) => {
        expect.step(`web_save ${JSON.stringify(args[1])}`);
    });
    await mountView({
        type: "list",
        resModel: "website.page",
        arch: `
            <list js_class="website_pages_list" multi_edit="1">
                <field name="name"/>
                <field name="url"/>
            </list>
        `,
    });
}

/**
 * Selects the pages at the given row indexes and changes the URL of the first
 * one, which opens the dialog of the page list.
 */
async function changeUrlOfSelectedPages(rowIndexes, newUrl) {
    for (const index of rowIndexes) {
        await contains(`.o_data_row:eq(${index}) .o_list_record_selector input`).click();
    }
    await contains(`.o_data_row:eq(${rowIndexes[0]}) .o_data_cell[name=url]`).click();
    await contains(`.o_selected_row .o_data_cell[name=url] input`).edit(newUrl);
    await contains(`.o_list_view`).click();
}

test("the URL of several pages cannot be changed at once", async () => {
    await mountPageList();
    await changeUrlOfSelectedPages([0, 1], "/edit-url-multi");
    expect(`.modal-body`).toHaveText("The URL can only be changed for one page at a time.");

    await contains(`.modal-footer .btn-primary`).click();
    expect(`.modal`).toHaveCount(0);
    expect(queryAllTexts(`.o_data_cell[name=url]`)).toEqual(["/edit-url-page", "/other-url-page"]);
    expect.verifySteps([]);
});

test("cancel the change of the URL of a page", async () => {
    await mountPageList();
    await changeUrlOfSelectedPages([0], "/edit-url-cancelled");
    expect(`.modal-body`).toHaveText(
        "Some links pointing to the old URL may return a 404 error. Do you want to update it?"
    );

    await contains(`.modal-footer button:contains(Cancel)`).click();
    expect(`.modal`).toHaveCount(0);
    expect(queryAllTexts(`.o_data_cell[name=url]`)).toEqual(["/edit-url-page", "/other-url-page"]);
    expect.verifySteps([]);
});

test("confirm the change of the URL of a page", async () => {
    await mountPageList();
    await changeUrlOfSelectedPages([0], "/edit-url-updated");

    await contains(`.modal-footer button:contains(Update)`).click();
    expect(`.modal`).toHaveCount(0);
    expect(queryAllTexts(`.o_data_cell[name=url]`)).toEqual([
        "/edit-url-updated",
        "/other-url-page",
    ]);
    expect.verifySteps(['web_save {"url":"/edit-url-updated"}']);
});
