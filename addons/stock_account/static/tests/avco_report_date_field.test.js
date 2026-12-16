import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { queryAllTexts } from "@odoo/hoot-dom";
import { defineModels, fields, models, mountView, onRpc } from "@web/../tests/web_test_helpers";

class StockAvcoReport extends models.Model {
    _name = "stock.avco.report";

    date = fields.Date();
}
defineModels([StockAvcoReport]);
defineMailModels();

test("avco_report_date displays the initial cost without a date", async () => {
    onRpc("web_search_read", () => ({
        length: 3,
        records: [
            { id: 1, date: "2025-03-14" },
            { id: -1, date: "1-01-01" },
            { id: -2, date: "0001-01-01" },
        ],
    }));
    await mountView({
        type: "list",
        resModel: "stock.avco.report",
        arch: `<list><field name="date" widget="avco_report_date"/></list>`,
    });
    expect(queryAllTexts(".o_data_row td[name=date]")).toEqual(["Mar 14, 2025", "", ""]);
});
