import { expect, test } from "@odoo/hoot";
import { animationFrame, queryAll, queryOne, waitFor } from "@odoo/hoot-dom";
import { contains } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
    setupWebsiteBuilderWithSnippet,
    toggleMobilePreview,
} from "@website/../tests/builder/website_helpers";
import {
    getDragMoveHelper,
    unfoldAllOptionsGroups,
    waitForEndOfOperation,
} from "@html_builder/../tests/helpers";

defineWebsiteModels();

test("switch grid layout to column layout", async () => {
    await setupWebsiteBuilderWithSnippet("s_banner");
    await contains(":iframe .s_banner").click();
    await waitFor("[data-action-id='setGridLayout']");
    expect("[data-action-id='setGridLayout']").toHaveClass("active");
    expect("[data-action-id='setColumnLayout']").not.toHaveClass("active");
    expect("[data-label='Layout'] .dropdown-toggle").not.toHaveCount();

    await contains("[data-action-id='setColumnLayout']").click();
    expect("[data-action-id='setGridLayout']").not.toHaveClass("active");
    expect("[data-action-id='setColumnLayout']").toHaveClass("active");
    expect("[data-label='Layout'] .dropdown-toggle").toBeVisible();
    expect("[data-label='Layout'] .dropdown-toggle").toHaveText("Custom");

    await contains("[data-label='Layout'] .dropdown-toggle").click();
    await contains("[data-action-value='5']").click();
    expect("[data-label='Layout'] .dropdown-toggle").toHaveText("5");
});

test("switch to mobile mode should update number of columns", async () => {
    await setupWebsiteBuilderWithSnippet("s_three_columns");
    await contains(":iframe .s_three_columns").click();
    await waitFor("[data-action-id='setGridLayout']");
    expect("[data-action-id='setGridLayout']").not.toHaveClass("active");
    expect("[data-action-id='setColumnLayout']").toHaveClass("active");
    expect("[data-label='Layout'] .dropdown-toggle").toBeVisible();
    expect("[data-label='Layout'] .dropdown-toggle").toHaveText("3");

    await toggleMobilePreview();
    expect("[data-label='Layout'] .dropdown-toggle").toHaveText("1");
});

test("Changing the number of columns to 'None' (0)", async () => {
    await setupWebsiteBuilderWithSnippet(["s_text_image", "s_text_block"]);
    await contains(":iframe .s_text_image").click();
    await contains("[data-label='Layout'] .dropdown").click();
    expect("[data-action-id='changeColumnCount'][data-action-value='0']").toHaveCount(0);

    await contains(":iframe .s_text_block").click();
    expect(":iframe .s_text_block .row").toHaveCount(0);
    await animationFrame();
    expect("[data-label='Layout'] .dropdown:contains(None)").toHaveCount(1);

    await contains("[data-label='Layout'] .dropdown").click();
    await contains("[data-action-id='changeColumnCount'][data-action-value='1']").click();
    await unfoldAllOptionsGroups();
    expect(":iframe .s_text_block .container > .row:only-child > .col-lg-12").toHaveCount(1);

    await contains("[data-label='Layout'] .dropdown").click();
    await contains("[data-action-id='changeColumnCount'][data-action-value='0']").click();
    expect(":iframe .s_text_block .row").toHaveCount(0);
});

test("Adding columns does not introduce extra offset (offset class removed on clone)", async () => {
    await setupWebsiteBuilderWithSnippet(["s_text_block"]);
    await contains(":iframe .s_text_block").click();
    await contains("[data-label='Layout'] .dropdown").click();
    await contains("[data-action-id='changeColumnCount'][data-action-value='5']").click();
    expect(":iframe .s_text_block .container > .row > .offset-lg-1").toHaveCount(1);
});

test("Changing the number of columns (base case)", async () => {
    await setupWebsiteBuilderWithSnippet("s_kickoff");
    expect(":iframe .s_kickoff > .container").toHaveClass("s_allow_columns");
    expect(":iframe .s_kickoff .row > .col-lg-6").toHaveCount(0);
    await contains(":iframe .s_kickoff").click();
    await contains("[data-label='Layout'] .dropdown").click();
    await contains("[data-action-id='changeColumnCount'][data-action-value='2']").click();
    expect(":iframe .s_kickoff .row > .col-lg-6").toHaveCount(2);
    await unfoldAllOptionsGroups();
    await contains("[data-label='Layout'] .dropdown").click();
    await contains("[data-action-id='changeColumnCount'][data-action-value='3']").click();
    expect(":iframe .s_kickoff .row > .col-lg-4").toHaveCount(3);
});

test("Column count selector is hidden when the row has s_nb_column_fixed", async () => {
    await setupWebsiteBuilder(`
        <section class="fixed_columns">
            <div class="container">
                <div class="row s_nb_column_fixed">
                    <div class="col-lg-6"> First </div>
                    <div class="col-lg-6"> Second </div>
                </div>
            </div>
        </section>
        <section class="flexible_columns">
            <div class="container">
                <div class="row">
                    <div class="col-lg-6"> First </div>
                    <div class="col-lg-6"> Second </div>
                </div>
            </div>
        </section>
    `);
    // With s_nb_column_fixed, the column count selector is hidden.
    await contains(":iframe .fixed_columns").click();
    await waitFor("[data-action-id='setColumnLayout']");
    expect("[data-action-id='setColumnLayout']").toHaveClass("active");
    expect("[data-action-id='changeColumnCount']").toHaveCount(0);

    // Without it, the column count selector is shown.
    await contains(":iframe .flexible_columns").click();
    await waitFor("[data-action-id='changeColumnCount']");
    expect("[data-action-id='setColumnLayout']").toHaveClass("active");
    expect("[data-action-id='changeColumnCount']").not.toHaveCount(0);
});

const columnRow = ":iframe .s_three_columns .row";
async function setColumnCount(count) {
    await contains("[data-label='Layout'] .dropdown-toggle").click();
    await contains(`[data-action-id='changeColumnCount'][data-action-value='${count}']`).click();
}

test("5 columns on desktop: offset on the first item, mobile classes untouched", async () => {
    await setupWebsiteBuilderWithSnippet("s_three_columns");
    await contains(":iframe .s_three_columns").click();
    await setColumnCount(5);
    expect(`${columnRow} > *`).toHaveCount(5);
    expect(`${columnRow} > .col-lg-2`).toHaveCount(5);
    expect(`${columnRow} > .col-2`).toHaveCount(0);
    expect(`${columnRow} > :first-child`).toHaveClass("offset-lg-1");
    expect(`${columnRow} > .offset-lg-1`).toHaveCount(1);
    expect(`${columnRow} > .offset-1`).toHaveCount(0);
});

test("fewer columns on desktop keeps the items", async () => {
    await setupWebsiteBuilderWithSnippet("s_three_columns");
    await contains(":iframe .s_three_columns").click();
    await setColumnCount(5);
    await setColumnCount(2);
    expect(`${columnRow} > *`).toHaveCount(5);
    expect(`${columnRow} > .col-lg-6`).toHaveCount(5);
    expect(`${columnRow} > .offset-lg-1`).toHaveCount(0);
});

test("column count on mobile only changes the mobile classes", async () => {
    await setupWebsiteBuilderWithSnippet("s_three_columns");
    await contains(":iframe .s_three_columns").click();
    await toggleMobilePreview();
    expect("[data-label='Layout'] .dropdown-toggle").toHaveText("1");
    await setColumnCount(3);
    expect(`${columnRow} > .col-4`).toHaveCount(3);
    expect(`${columnRow} > .col-lg-4`).toHaveCount(3);
    expect("[data-label='Layout'] .dropdown-toggle").toHaveText("3");
    await toggleMobilePreview();
    expect("[data-label='Layout'] .dropdown-toggle").toHaveText("3");
});

test("resizing a column on mobile makes the column count 'Custom'", async () => {
    await setupWebsiteBuilderWithSnippet("s_three_columns", { loadIframeBundles: true });
    await contains(":iframe .s_three_columns").click();
    await toggleMobilePreview();
    await setColumnCount(3);
    await contains(`${columnRow} > :nth-child(2)`).click();
    const handle = ".oe_overlay.oe_active .o_handle.e:not(.o_grid_handle)";
    const { moveTo, drop } = await contains(handle).drag();
    await moveTo(handle, { position: { x: 100, y: 0 }, relative: true });
    await drop();
    expect(`${columnRow} > :nth-child(2)`).not.toHaveClass("col-4");
    expect(`${columnRow} > :nth-child(2)`).toHaveClass("col-lg-4");
    await contains(":iframe .s_three_columns").click();
    await waitFor("[data-label='Layout'] .dropdown-toggle");
    expect("[data-label='Layout'] .dropdown-toggle").toHaveText("Custom");
});

const nextArrow =
    ".o_overlay_options button:is([data-icon='keyboard_arrow_right'], [data-icon='keyboard_arrow_down'])";
const previousArrow =
    ".o_overlay_options button:is([data-icon='keyboard_arrow_left'], [data-icon='keyboard_arrow_up'])";
const mobileOrders = (row = columnRow) => queryAll(`${row} > *`).map((el) => el.style.order);

test("arrows on mobile set and swap the mobile orders", async () => {
    await setupWebsiteBuilderWithSnippet("s_three_columns");
    await toggleMobilePreview();
    const columnEls = queryAll(`${columnRow} > *`);
    await contains(`${columnRow} > :nth-child(2)`).click();
    await contains(nextArrow).click();
    expect(mobileOrders()).toEqual(["0", "2", "1"]);
    expect(`${columnRow} > .order-lg-0`).toHaveCount(3);
    // Only the mobile order changes, not the desktop one.
    expect(queryAll(`${columnRow} > *`)).toEqual(columnEls);
});

test("on desktop, new items continue the mobile order and an arrow removes it", async () => {
    await setupWebsiteBuilderWithSnippet("s_three_columns");
    await toggleMobilePreview();
    await contains(`${columnRow} > :nth-child(2)`).click();
    await contains(nextArrow).click();
    await toggleMobilePreview();

    await contains(":iframe .s_three_columns").click();
    await setColumnCount(6);
    expect(mobileOrders()).toEqual(["0", "2", "1", "3", "4", "5"]);
    expect(`${columnRow} > .order-lg-0`).toHaveCount(6);

    await contains(`${columnRow} > :nth-child(6)`).click();
    await contains(previousArrow).click();
    expect(mobileOrders()).toEqual(["", "", "", "", "", ""]);
    expect(`${columnRow} > .order-lg-0`).toHaveCount(0);
});

test("mobile arrows on stacked columns are vertical", async () => {
    await setupWebsiteBuilderWithSnippet("s_three_columns", { loadIframeBundles: true });
    await toggleMobilePreview();
    queryOne(`${columnRow} > :nth-child(1)`).scrollIntoView();
    await contains(`${columnRow} > :nth-child(1)`).click();
    await contains(".o_overlay_options button[title='Move down']").click();
    expect(mobileOrders()).toEqual(["1", "0", "2"]);
    expect(`${columnRow} > .order-lg-0`).toHaveCount(3);
});

const textImageRow = ":iframe .s_text_image .row";
async function addMobileOrders(row) {
    await contains(`${row} > :nth-child(1)`).click();
    await contains(nextArrow).click();
}
async function dragColumn(column, dropZone) {
    await contains(column).click();
    const { moveTo, drop } = await contains(".o_overlay_options .o_move_handle").drag();
    await moveTo(dropZone);
    await drop(getDragMoveHelper());
    await waitForEndOfOperation();
}

test("dragging a column within its row removes the mobile orders", async () => {
    await setupWebsiteBuilderWithSnippet("s_text_image", { loadIframeBundles: true });
    await toggleMobilePreview();
    await addMobileOrders(textImageRow);
    expect(mobileOrders(textImageRow)).toEqual(["1", "0"]);
    await toggleMobilePreview();

    await dragColumn(`${textImageRow} > :nth-child(1)`, `${textImageRow} > .oe_grid_zone`);
    expect(mobileOrders(textImageRow)).toEqual(["", ""]);
    expect(`${textImageRow} > .order-lg-0`).toHaveCount(0);
});

test("dragging a column into another row removes the orders there and fills the gap", async () => {
    await setupWebsiteBuilderWithSnippet(["s_three_columns", "s_text_image"]);
    await toggleMobilePreview();
    await addMobileOrders(columnRow);
    await addMobileOrders(textImageRow);
    expect(mobileOrders()).toEqual(["1", "0", "2"]);
    expect(mobileOrders(textImageRow)).toEqual(["1", "0"]);
    await toggleMobilePreview();

    // The 2nd column has the mobile order 0.
    await dragColumn(`${columnRow} > :nth-child(2)`, `${textImageRow} > .oe_drop_zone`);
    expect(`${textImageRow} > *`).toHaveCount(3);
    expect(mobileOrders(textImageRow)).toEqual(["", "", ""]);
    expect(`${textImageRow} > .order-lg-0`).toHaveCount(0);
    expect(mobileOrders()).toEqual(["0", "1"]);
    expect(`${columnRow} > .order-lg-0`).toHaveCount(2);
});
