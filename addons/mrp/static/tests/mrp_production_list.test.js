import { expect, queryFirst, test } from "@odoo/hoot";
import { defineMrpModels } from "@mrp/../tests/mrp_test_helpers";
import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";

class MrpProduction extends models.Model {
    name = fields.Char();
    date_start = fields.Datetime();
    sequence = fields.Integer();

    _records = [
        { id: 1, name: "MO1", date_start: "2027-01-04 08:00:00", sequence: 1 },
        { id: 2, name: "MO2", date_start: "2027-01-05 08:00:00", sequence: 2 },
        { id: 3, name: "MO3", date_start: "2027-01-06 08:00:00", sequence: 3 },
    ];
}

defineMrpModels();
defineModels([MrpProduction]);

test.tags("desktop");
test("dragging an MO sends it to web_resequence", async () => {
    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step([args[0], kwargs.context.resequence_moved_ids]);
    });
    await mountView({
        resModel: "mrp.production",
        type: "list",
        arch: `
            <list js_class="mrp_production_list" default_order="date_start,sequence,id">
                <field name="sequence" widget="handle"/>
                <field name="name"/>
            </list>`,
    });

    // MO3 one row up: only MO3 and MO2 are sent, so the server can't tell which one moved
    await contains("tbody tr:eq(2) .o_handle_cell").dragAndDrop(queryFirst("tbody tr:eq(1)"));
    expect.verifySteps([[[3, 2], [3]]]);
});
