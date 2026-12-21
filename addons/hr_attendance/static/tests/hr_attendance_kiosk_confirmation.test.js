import { after, expect, test } from "@odoo/hoot";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { contains, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";

import kioskApp from "@hr_attendance/public_kiosk/public_kiosk_app";

defineMailModels();

test.tags("desktop");
test("kiosk confirmation screen can go back to the employee list", async () => {
    const defaultLocale = luxon.Settings.defaultLocale;
    after(() => (luxon.Settings.defaultLocale = defaultLocale));
    onRpc("/hr_attendance/employees_infos", () => ({
        records: [{ id: 1, display_name: "John Doe", avatar: "", job_id: false }],
        length: 1,
    }));
    onRpc("/attendance_employee_data", () => ({
        id: 1,
        employee_name: "John Doe",
        employee_avatar: "",
        hours_today: 0,
        attendance: { check_in: "2026-08-16 10:00:00", check_out: false },
        attendance_state: "checked_out",
        use_pin: false,
    }));
    onRpc("/hr_attendance/manual_selection", () => {
        throw new Error("Going back should not check the employee in");
    });

    await mountWithCleanup(kioskApp.kioskAttendanceApp, {
        props: {
            token: "token",
            companyId: 1,
            companyName: "My Company",
            departments: [],
            kioskMode: "manual",
            barcodeSource: "scanner",
            fromTrialMode: false,
            deviceTrackingEnabled: false,
            captureCheckInImage: false,
            lang: "en-US",
        },
    });
    expect(".o_hr_attendance_back_button").toHaveCount(0);

    await contains(".o_hr_kiosk_manual_selection .card").click();
    expect(".o_hr_attendance_kiosk_card").toHaveCount(1);

    await contains(".o_hr_attendance_back_button").click();
    expect(".o_hr_attendance_kiosk_card").toHaveCount(0);
    expect(".o_hr_kiosk_manual_selection .card").toHaveCount(1);
});
