import { animationFrame, click, expect, queryAllTexts, test } from "@odoo/hoot";
import { zoomOut } from "@web/../tests/core/datetime/datetime_test_helpers";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { DateTimePicker } from "@web/core/datetime/datetime_picker";

const { DateTime } = luxon;

const mountBsPicker = (date) =>
    mountWithCleanup(DateTimePicker, {
        props: { bikramSambat: true, type: "date", value: DateTime.fromISO(date) },
    });

test("days page", async () => {
    await mountBsPicker("2026-04-14"); // 1 Baisakh 2083 BS

    expect(".o_header_part").toHaveText("बैशाख २०८३");
    expect(".o_l10n_np_ad_title").toHaveText("Apr–May 2026");
    expect(queryAllTexts(".o_day_of_week_cell")).toEqual(["", "आ", "सो", "मं", "बु", "बि", "शु", "श"]);
    expect(queryAllTexts(".o_week_number_cell")).toEqual(["१", "२", "३", "४", "५", "६"]);
    expect(queryAllTexts(".o_date_item_cell > div").join(" ")).toBe(
        "२९ ३० १ २ ३ ४ ५ " +
            "६ ७ ८ ९ १० ११ १२ " +
            "१३ १४ १५ १६ १७ १८ १९ " +
            "२० २१ २२ २३ २४ २५ २६ " +
            "२७ २८ २९ ३० ३१ १ २ " +
            "३ ४ ५ ६ ७ ८ ९"
    );
    expect(queryAllTexts(".o_l10n_np_ad_label").join(" ")).toBe(
        "12 13 14 15 16 17 18 " +
            "19 20 21 22 23 24 25 " +
            "26 27 28 29 30 1 2 " +
            "3 4 5 6 7 8 9 " +
            "10 11 12 13 14 15 16 " +
            "17 18 19 20 21 22 23"
    );
    expect(".o_selected > div").toHaveText("१");
});

test("next month and previous month", async () => {
    await mountBsPicker("2026-04-14"); // 1 Baisakh 2083 BS

    await click(".o_previous");
    await animationFrame();
    expect(".o_header_part").toHaveText("चैत २०८२");
    expect(".o_l10n_np_ad_title").toHaveText("Mar–Apr 2026");

    await click(".o_next");
    await animationFrame();
    expect(".o_header_part").toHaveText("बैशाख २०८३");

    await click(".o_next");
    await animationFrame();
    expect(".o_header_part").toHaveText("जेठ २०८३");
    expect(".o_l10n_np_ad_title").toHaveText("May–Jun 2026");
});

test("months, years and decades pages", async () => {
    await mountBsPicker("2026-04-14"); // 1 Baisakh 2083 BS

    await zoomOut();
    expect(".o_header_part").toHaveText("२०८३");
    expect(".o_l10n_np_ad_title").toHaveText("2026–2027");
    expect(queryAllTexts(".o_l10n_np_ad_label")).toEqual([
        "Apr–May",
        "May–Jun",
        "Jun–Jul",
        "Jul–Aug",
        "Aug–Sep",
        "Sep–Oct",
        "Oct–Nov",
        "Nov–Dec",
        "Dec–Jan",
        "Jan–Feb",
        "Feb–Mar",
        "Mar–Apr",
    ]);

    await zoomOut();
    expect(".o_header_part").toHaveText("२०७९ - २०९०");
    expect(".o_l10n_np_ad_title").toHaveText("2022–2034");
    expect(".o_selected .o_l10n_np_ad_label").toHaveText("2026–2027");

    await zoomOut();
    expect(".o_header_part").toHaveText("१९९० - २१००");
    expect(".o_l10n_np_ad_title").toHaveText("1933–2044");
    expect(".o_selected .o_l10n_np_ad_label").toHaveText("2023–2033");
});

test("cannot go beyond the last supported date", async () => {
    await mountBsPicker("2034-04-13"); // 30 Chaitra 2090 BS

    expect(".o_header_part").toHaveText("चैत २०९०");
    expect(queryAllTexts(".o_date_item_cell[disabled] .o_l10n_np_ad_label")).toEqual([
        "14",
        "15",
        "16",
        "17",
        "18",
        "19",
        "20",
        "21",
        "22",
    ]);

    await click(".o_next");
    await animationFrame();
    expect(".o_header_part").toHaveText("चैत २०९०");
});
