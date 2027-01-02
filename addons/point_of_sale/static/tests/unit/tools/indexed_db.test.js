import { after, expect, test } from "@odoo/hoot";
import { freezeTime } from "@odoo/hoot-dom";

import IndexedDB from "@point_of_sale/app/models/utils/indexed_db";
import { uuidv4 } from "@point_of_sale/utils";

test("a reset during a batched write stops the write without error", async () => {
    freezeTime();
    let indexedDB;
    await new Promise((resolve) => {
        indexedDB = new IndexedDB(`pos-${uuidv4()}`, 1, [["id", "product.product"]], resolve);
    });
    after(() => indexedDB.reset());
    const records = Array.from({ length: 1500 }, (_, id) => ({ id }));

    const writing = indexedDB.create("product.product", records);
    await indexedDB.reset();
    await writing;

    expect(JSON.parse(localStorage.getItem("pos_idb_errors") || "[]")).toEqual([]);
});
