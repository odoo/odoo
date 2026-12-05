import { describe, expect, test } from "@odoo/hoot";
import { unmockedOrm } from "@web/../tests/_framework/module_set.hoot";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { loadQwebTemplates } from "@point_of_sale/../tests/unit/qweb_templates.hoot";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { IrUiView } from "@point_of_sale/../tests/unit/data/ir_ui_view.data";

describe.current.tags("headless");

definePosModels();

test("receipt templates are fetched from the server once per run", async () => {
    // Loads the receipt templates through `_load_pos_data_read`
    await setupPosEnv();

    const calls = [];
    const countingOrm = (model, method, ...args) => {
        calls.push(`${model}/${method}`);
        return unmockedOrm(model, method, ...args);
    };
    const xmlIds = IrUiView.prototype._get_xml_ids_to_load();
    const first = await loadQwebTemplates(xmlIds, countingOrm);
    const second = await loadQwebTemplates(xmlIds, countingOrm);

    expect(calls).toEqual([]);
    expect(first.map(({ key }) => key)).toEqual(xmlIds);
    // Each caller gets its own records, so test files cannot leak into each other
    expect(first[0]).not.toBe(second[0]);
    expect(first[0]._template).toBe(second[0]._template);
});
