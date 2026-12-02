import { expect, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-mock";
import { contains, mockOffline, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";

import kioskApp from "@hr_attendance/public_kiosk/public_kiosk_app";

defineMailModels();

const TOKEN = "kiosk-token";

function mockKioskRoutes({ usePin = false } = {}) {
    onRpc("/hr_attendance/kiosk_employees_offline", () => ({
        use_pin: usePin,
        employees: [
            { id: 7, display_name: "John Kiosk", job_id: "Baker", department_id: 3 },
            { id: 8, display_name: "Jane Other", job_id: false, department_id: false },
        ],
    }));
    onRpc("/hr_attendance/employees_infos", () => ({
        records: [{ id: 7, display_name: "John Kiosk", job_id: "Baker", avatar: false, status: "checked_out" }],
        length: 1,
    }));
    onRpc("/hr_attendance/kiosk_check_in_out_offline", async (request) => {
        const { params } = await request.json();
        for (const checkInOut of params.check_ins_outs) {
            delete checkInOut.action_date; // the time it was made
        }
        expect.step(params);
        return { recorded: params.check_ins_outs.map(() => true) };
    });
}

function mountKiosk(kioskMode) {
    return mountWithCleanup(kioskApp.kioskAttendanceApp, {
        props: {
            token: TOKEN,
            companyId: 1,
            companyName: "Company",
            departments: [{ id: 3, name: "Bakery", count: 1 }],
            kioskMode,
            barcodeSource: "scanner",
            fromTrialMode: false,
            deviceTrackingEnabled: false,
            captureCheckInImage: false,
            lang: "en-US",
        },
    });
}

test("offline, badge scans are recorded once the connection is back", async () => {
    mockKioskRoutes();
    const setOffline = mockOffline((route) => expect.step(`offline ${route}`));
    const kiosk = await mountKiosk("barcode");
    await animationFrame();

    await setOffline(true);
    expect(".o_attendance_scan_zone").not.toHaveAttribute("disabled", undefined, {
        message: "the camera can scan badges offline too",
    });
    await kiosk.onBarcodeScanned("BADGE-7");
    await animationFrame();
    expect(".o_notification").toHaveText(
        "Attendance recorded offline: it will be sent once the connection is back.",
        { message: "the badges are not kept in the browser: nobody to greet" }
    );
    await kiosk.onBarcodeScanned("BADGE-7");
    expect.verifySteps([]);

    await setOffline(false);
    await expect.waitForSteps([
        {
            token: TOKEN,
            check_ins_outs: [{ barcode: "BADGE-7" }, { barcode: "BADGE-7" }],
        },
    ]);
});

test("offline, an employee is selected in the kept list and enters their PIN", async () => {
    mockKioskRoutes({ usePin: true });
    const setOffline = mockOffline();
    await mountKiosk("manual");
    await animationFrame();

    await setOffline(true);
    await contains("input[placeholder='Search...']").edit("jane");
    expect(".o_hr_kiosk_manual_selection .card").toHaveCount(1);
    expect(".o_hr_kiosk_manual_selection .card").toHaveText("Jane Other");

    await contains("input[placeholder='Search...']").edit("john");
    await contains(".o_hr_kiosk_manual_selection .card:contains(John Kiosk)").click();
    expect(".o_hr_attendance_PINbox").toHaveCount(1);
    expect(".o_attendance_card_body p.text-muted").toHaveText("Please enter your PIN");

    for (const digit of ["1", "2", "3", "4", "OK"]) {
        await contains(`.o_hr_attendance_PINbox_button:contains(${digit})`).click();
    }
    expect(".o_notification").toHaveText(
        "John Kiosk, your attendance is recorded offline: it will be sent once the connection is back."
    );
    expect(".o_hr_kiosk_manual_selection").toHaveCount(1, { message: "back to the list" });

    await setOffline(false);
    await expect.waitForSteps([
        { token: TOKEN, check_ins_outs: [{ employee_id: 7, pin_code: "1234" }] },
    ]);
});

test("offline, nothing is sent when nothing was recorded", async () => {
    mockKioskRoutes();
    const setOffline = mockOffline();
    await mountKiosk("barcode");
    await animationFrame();

    await setOffline(true);
    await setOffline(false);
    await animationFrame();
    expect.verifySteps([]);
});
