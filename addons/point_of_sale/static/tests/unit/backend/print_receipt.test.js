import { expect, test, describe } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { mockTimeZone } from "@odoo/hoot-mock";
import { contains, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { PrintReceipt } from "@point_of_sale/backend/print_receipt/print_receipt";
import { definePosModels } from "../data/generate_model_definitions";

definePosModels();

const PRINTER_URL = "https://0.0.0.0/cgi-bin/epos/service.cgi";

let printers = [];

function makePrinter(id, name) {
    return {
        id,
        name,
        printer_type: "epson_epos",
        printer_ip: "0.0.0.0",
        receipt: "<epos-print/>",
    };
}

onRpc("pos.order", "get_receipt_print_data", () => ({
    config_id: 1,
    printers,
    receipt_html: "<div class='pos-receipt'>Receipt</div>",
}));

onRpc("pos.order", "mark_receipt_as_printed", () => {
    expect.step("mark_receipt_as_printed");
    return true;
});

onRpc(PRINTER_URL, () => {
    expect.step("print");
    throw new Error("The printer is not reachable");
});

async function mountPrintReceiptButton(receiptPrinters) {
    odoo.pos_config_id = 1;
    odoo.pos_session_id = 1;
    odoo.info = { db: "pos" };
    printers = receiptPrinters;
    await mountWithCleanup(PrintReceipt, { props: { record: { resId: 1 } } });
}

describe("PrintReceipt", () => {
    test("the receipt is rendered in the browser timezone", async () => {
        mockTimeZone("America/New_York");
        onRpc("pos.order", "get_receipt_print_data", ({ kwargs }) => {
            expect.step(kwargs.context.browser_tz);
            return { config_id: 1, printers: [makePrinter(1, "Receipt Printer")] };
        });
        onRpc(PRINTER_URL, () => new Response("<response success='true'/>"));
        await mountPrintReceiptButton([]);

        await contains("button:contains('Print Receipt')").click();
        await waitFor(".o_notification:contains('Receipt sent to')");

        expect.verifySteps(["America/New_York", "mark_receipt_as_printed"]);
    });

    test("the browser is offered as a fallback when the printer is unreachable", async () => {
        await mountPrintReceiptButton([makePrinter(1, "Receipt Printer")]);

        await contains("button:contains('Print Receipt')").click();
        await waitFor(".o_notification:contains('The printer is not reachable')");

        expect(".modal").toHaveCount(0, {
            message: "a single printer is used without asking the device",
        });
        expect.verifySteps(["print", "mark_receipt_as_printed"]);
    });
});
