import {
    contains,
    mockService,
    mountWithCleanup,
    onRpc,
} from "@web/../tests/web_test_helpers";
import {describe, expect, test} from "@odoo/hoot";
import {LocationTrayMatrixField} from "@stock_vlm_mgmt/js/location_tray_matrix/stock_location_tray.esm";
import {defineMailModels} from "@mail/../tests/mail_test_helpers";
import {reactive} from "@odoo/owl";

describe.current.tags("desktop", "stock_vlm_mgmt_compatibility");
defineMailModels();

function makeRecord(matrix) {
    return reactive({
        resModel: "stock.location.vlm.tray",
        resId: 7,
        context: {},
        data: {tray_matrix: matrix},
        async update(values) {
            Object.assign(this.data, values);
        },
    });
}

test("tray without a type renders an empty layout", async () => {
    await mountWithCleanup(LocationTrayMatrixField, {
        props: {name: "tray_matrix", record: makeRecord({})},
    });
    expect("table").toHaveCount(1);
    expect("td").toHaveCount(0);
});

test("selecting a cell updates its coordinates and highlight", async () => {
    const record = makeRecord({cells: [[0, 1]], selected: [0, 0]});
    await mountWithCleanup(LocationTrayMatrixField, {
        props: {name: "tray_matrix", record, readonly: false},
    });
    await contains('td[data-coordinates="1,0"]').click();
    expect(record.data.tray_matrix.selected).toEqual([1, 0]);
    expect('td[data-coordinates="1,0"]').toHaveClass("border-warning");
});

test("read-only layout does not change coordinates", async () => {
    const record = makeRecord({cells: [[0, 1]], selected: [0, 0]});
    await mountWithCleanup(LocationTrayMatrixField, {
        props: {name: "tray_matrix", record, readonly: true},
    });
    await contains('td[data-coordinates="1,0"]').click();
    expect(record.data.tray_matrix.selected).toEqual([0, 0]);
});

test("read-only tray opens the clicked cell with record IDs and coordinates", async () => {
    onRpc("action_tray_content", ({args, kwargs}) => {
        expect(args).toEqual([[7]]);
        expect(kwargs.pos_x).toBe(1);
        expect(kwargs.pos_y).toBe(0);
        expect.step("content");
        return {type: "ir.actions.act_window_close"};
    });
    mockService("action", {
        doAction(action) {
            expect(action.type).toBe("ir.actions.act_window_close");
            expect.step("action");
        },
    });
    await mountWithCleanup(LocationTrayMatrixField, {
        props: {
            name: "tray_matrix",
            record: makeRecord({cells: [[0, 1]], selected: []}),
            readonly: true,
            click_action: "action_tray_content",
        },
    });
    await contains('td[data-coordinates="1,0"]').click();
    expect.verifySteps(["content", "action"]);
});
