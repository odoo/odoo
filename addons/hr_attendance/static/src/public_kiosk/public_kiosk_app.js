import { BreakDurationDialog } from "@hr_attendance/components/break_duration_dialog/break_duration_dialog";
import { CardLayout } from "@hr_attendance/components/card_layout/card_layout";
import { KioskConfirmation } from "@hr_attendance/components/confirmation/confirmation";
import { KioskGreetings } from "@hr_attendance/components/greetings/greetings";
import { KioskBarcodeScanner } from "@hr_attendance/components/kiosk_barcode/kiosk_barcode";
import { KioskManualSelection } from "@hr_attendance/components/manual_selection/manual_selection";
import { NewEmployeeDialog } from "@hr_attendance/components/new_employee_dialog/new_employee_dialog";
import { KioskPinCode } from "@hr_attendance/components/pin_code/pin_code";
import { Component, proxy, t, useOnChange, usePlugin, useProps, whenReady } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { MainComponentsContainer } from "@web/core/main_components_container";
import { ConnectionLostError, rpc } from "@web/core/network/rpc";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { useBus, useService } from "@web/core/utils/hooks";
import { mountComponent } from "@web/env";
import { BarcodePlugin } from "@barcodes/barcode_plugin";
import { KioskOffline } from "@hr_attendance/public_kiosk/kiosk_offline";

class kioskAttendanceApp extends Component {
    static template = "hr_attendance.public_kiosk_app";

    props = useProps({
        token: t.string(),
        companyId: t.number(),
        companyName: t.string(),
        departments: t.array(),
        kioskMode: t.string(),
        barcodeSource: t.string(),
        fromTrialMode: t.boolean(),
        deviceTrackingEnabled: t.boolean(),
        captureCheckInImage: t.boolean(),
        lang: t.string(),
    });
    static components = {
        KioskBarcodeScanner,
        CardLayout,
        KioskManualSelection,
        KioskConfirmation,
        KioskGreetings,
        KioskPinCode,
        MainComponentsContainer,
    };

    setup() {
        this.dialogService = useService("dialog");
        this.barcode = usePlugin(BarcodePlugin);
        this.notification = useService("notification");
        this.ui = useService("ui");
        this.state = proxy({
            active_display: "settings",
            displayDemoMessage:
                browser.localStorage.getItem("hr_attendance.ShowDemoMessage") !== "false",
            streamAvailable: false,
            kioskMode: this.props.kioskMode,
        });
        this.lockScanner = false;
        this.cameraCapture = null;
        this.lastIdentification = null;
        this.offline = usePlugin(OfflinePlugin);
        this.kioskOffline = new KioskOffline(this.props.token);
        useOnChange(
            () => [this.offline.isOffline()],
            (isOffline) => {
                if (!isOffline) {
                    this.kioskOffline.sync();
                    this.kioskOffline.loadEmployees().catch(() => {});
                }
            }
        );
        if (this.state.kioskMode === "settings" || this.props.fromTrialMode) {
            this.manualKioskMode = false;
            useBus(this.barcode.bus, "barcode_scanned", (ev) =>
                this.onBarcodeScanned(ev.detail.barcode)
            );
        } else if (this.state.kioskMode !== "manual") {
            useBus(this.barcode.bus, "barcode_scanned", (ev) =>
                this.onBarcodeScanned(ev.detail.barcode)
            );
            this.state.active_display = "main";
            this.manualKioskMode = false;
        } else {
            this.manualKioskMode = true;
            this.state.active_display = "manual";
        }
        luxon.Settings.defaultLocale = this.props.lang;
    }

    switchDisplay(screen) {
        const displays = ["main", "greet", "manual", "confirmation", "pin", "settings"];
        if (displays.includes(screen)) {
            this.state.active_display = screen;
        } else {
            this.state.active_display = "main";
        }
    }

    newSetUp() {
        this.dialogService.add(NewEmployeeDialog, { token: this.props.token });
    }

    async setSetting(mode) {
        await rpc("/hr_attendance/set_settings", {
            token: this.props.token,
            mode: mode,
        });
        this.state.kioskMode = mode;
        if (mode !== "manual") {
            this.manualKioskMode = false;
            this.state.active_display = "main";
        } else {
            this.manualKioskMode = true;
            this.state.active_display = "manual";
        }
    }

    async fetchEmployeeData(employeeId) {
        const employee = await rpc("/hr_attendance/attendance_employee_data", {
            token: this.props.token,
            employee_id: employeeId,
        });
        if (employee && employee.employee_name) {
            this.employeeData = employee;
            return employee;
        }
        return null;
    }

    async kioskEmployeeSelected(employeeId) {
        if (this.offline.isOffline()) {
            return this.kioskEmployeeSelectedOffline(employeeId);
        }
        let employee;
        try {
            employee = await this.fetchEmployeeData(employeeId);
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                return this.kioskEmployeeSelectedOffline(employeeId);
            }
            throw error;
        }
        if (employee) {
            if (employee.use_pin) {
                this.switchDisplay("pin");
            } else {
                this.switchDisplay("confirmation");
            }
        }
    }

    /**
     * Identifies an employee selected in the list while offline, from the employees kept by the
     * kiosk: their PIN is asked if the company uses PINs, it is checked once the connection is
     * back.
     */
    async kioskEmployeeSelectedOffline(employeeId) {
        const { use_pin: usePin, employees } = await this.kioskOffline.getEmployees();
        const employee = employees.find((employee) => employee.id === employeeId);
        if (!employee) {
            return;
        }
        if (usePin) {
            this.employeeData = { id: employee.id, employee_name: employee.display_name, offline: true };
            this.switchDisplay("pin");
        } else {
            this.identifyOffline({ employee_id: employee.id }, employee.display_name);
        }
    }

    /**
     * Records the check-in/out of an employee identified while offline: it is sent once the
     * connection is back, see `KioskOffline`.
     *
     * @param {Object} params the badge (`barcode`), or `employee_id` and `pin_code`
     * @param {string} [employeeName] unknown for a badge: badges are not kept in the browser
     */
    async identifyOffline(params, employeeName = null) {
        await this.kioskOffline.scheduleCheckInOut(params);
        this.notification.add(
            employeeName
                ? _t(
                      "%(name)s, your attendance is recorded offline: it will be sent once the connection is back.",
                      { name: employeeName }
                  )
                : _t("Attendance recorded offline: it will be sent once the connection is back."),
            { type: "warning" }
        );
        this.kioskReturn();
    }

    kioskReturn() {
        if (this.state.active_display === "settings") {
            history.back();
        } else if (["confirmation", "pin", "greet"].includes(this.state.active_display)) {
            this.switchDisplay(
                ["barcode_manual", "barcode"].includes(this.state.kioskMode) ? "main" : "manual"
            );
        } else if (
            (["manual", "barcode"].includes(this.state.kioskMode) ||
                (this.state.kioskMode === "barcode_manual" &&
                    this.state.active_display === "main")) &&
            this.props.fromTrialMode
        ) {
            this.switchDisplay("settings");
        } else if (this.state.kioskMode === "manual") {
            this.switchDisplay("manual");
        } else {
            this.switchDisplay("main");
        }
    }

    displayNotification(text) {
        this.notification.add(text, { type: "danger" });
    }

    displayServerNotification(notification) {
        if (!notification?.message) {
            return;
        }
        this.notification.add(notification.message, {
            type: notification.type,
        });
    }

    async makeRpcWithGeolocation(route, params) {
        if (!this.props.deviceTrackingEnabled || !navigator.geolocation) {
            return rpc(route, { ...params });
        }
        this.ui.block();
        try {
            const coords = await new Promise((resolve) => {
                navigator.geolocation.getCurrentPosition(
                    ({ coords: { latitude, longitude } }) => resolve({ latitude, longitude }),
                    () => resolve({}),
                    { enableHighAccuracy: true }
                );
            });
            return await rpc(route, { ...params, ...coords });
        } finally {
            this.ui.unblock();
        }
    }

    async onManualSelection(employeeId, enteredPin) {
        const identifyOffline = () =>
            this.identifyOffline(
                { employee_id: employeeId, pin_code: enteredPin },
                this.employeeData?.id === employeeId ? this.employeeData.employee_name : null
            );
        if (this.offline.isOffline()) {
            return identifyOffline();
        }
        const checkInImage = await this.cameraCapture?.();
        let result;
        try {
            result = await this.makeRpcWithGeolocation("/hr_attendance/manual_selection", {
                token: this.props.token,
                employee_id: employeeId,
                pin_code: enteredPin,
                check_in_image: checkInImage,
            });
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                return identifyOffline();
            }
            throw error;
        }
        if (result && result.attendance) {
            this.lastIdentification = {
                employeeId,
                params: { employee_id: employeeId, pin_code: enteredPin },
            };
            this.employeeData = result;
            this.displayServerNotification(result.notification);
            this.switchDisplay("greet");
        } else {
            if (enteredPin) {
                this.displayNotification(_t("Wrong Pin"));
            }
        }
    }

    async onBarcodeScanned(barcode) {
        if (this.lockScanner || this.state.active_display !== "main") {
            return;
        }
        if (this.offline.isOffline()) {
            this.identifyOffline({ barcode });
            return;
        }
        const checkInImage = await this.cameraCapture?.();
        this.lockScanner = true;
        this.ui.block();

        let result;
        try {
            result = await this.makeRpcWithGeolocation('/hr_attendance/attendance_barcode_scanned',{
                barcode: barcode,
                token: this.props.token,
                check_in_image: checkInImage,
            });

            if (result && result.employee_name) {
                this.lastIdentification = {
                    employeeId: result.id,
                    params: { barcode },
                };
                this.employeeData = result;
                this.displayServerNotification(result.notification);
                this.switchDisplay("greet");
            } else {
                this.displayNotification(
                    _t("No employee corresponding to Badge ID '%(barcode)s.'", { barcode })
                );
            }
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                this.identifyOffline({ barcode });
            } else {
                this.displayNotification(error.data.message);
            }
        } finally {
            this.lockScanner = false;
            this.ui.unblock();
        }
    }

    continueAsBreakTime() {
        const employee = this.employeeData;
        if (!employee?.id) {
            this.kioskReturn();
            return;
        }

        this.dialogService.add(
            BreakDurationDialog,
            {
                employeeName: employee.employee_name,
                maxMinutes: this.attendanceDurationInMinutes(employee.attendance),
                onConfirm: (minutes) => this.saveBreakDuration(employee, minutes),
            },
            {
                onClose: () => this.kioskReturn(),
            }
        );
    }

    attendanceDurationInMinutes(attendance) {
        if (!attendance?.check_in || !attendance?.check_out) {
            return undefined;
        }
        const checkIn = deserializeDateTime(attendance.check_in);
        const checkOut = deserializeDateTime(attendance.check_out);
        return Math.floor(checkOut.diff(checkIn).as("minutes"));
    }

    async saveBreakDuration(employee, minutes) {
        this.ui.block();
        try {
            const identificationParams =
                this.lastIdentification?.employeeId === employee.id
                    ? this.lastIdentification.params
                    : { employee_id: employee.id };
            const result = await rpc("/hr_attendance/update_break_duration", {
                token: this.props.token,
                ...identificationParams,
                attendance_id: employee.attendance.id,
                break_duration: minutes / 60,
            });

            if (!result?.attendance) {
                // No duration would go through: let the dialog close so that the
                // employee can identify again.
                this.displayNotification(
                    _t("Could not save break duration. Please identify again.")
                );
                return true;
            }
            this.employeeData = result;
            this.displayServerNotification(result.notification);
            return true;
        } catch (error) {
            this.displayNotification(error?.data?.message || error?.message);
            return false;
        } finally {
            this.ui.unblock();
        }
    }

    removeDemoMessage() {
        this.state.displayDemoMessage = false;
        browser.localStorage.setItem("hr_attendance.ShowDemoMessage", "false");
        return;
    }

    setCameraCapture(capturePicture) {
        this.cameraCapture = capturePicture;
    }

    setStreamAvailable(isAvailable) {
        this.state.streamAvailable = isAvailable;
    }
}

export async function createPublicKioskAttendance(document, kiosk_backend_info) {
    await whenReady();
    await mountComponent(kioskAttendanceApp, document.body, {
        name: "Kiosk Attendance",
        props: {
            token: kiosk_backend_info.token,
            companyId: kiosk_backend_info.company_id,
            companyName: kiosk_backend_info.company_name,
            departments: kiosk_backend_info.departments,
            kioskMode: kiosk_backend_info.kiosk_mode,
            barcodeSource: kiosk_backend_info.barcode_source,
            fromTrialMode: kiosk_backend_info.from_trial_mode,
            deviceTrackingEnabled: kiosk_backend_info.device_tracking_enabled,
            captureCheckInImage: kiosk_backend_info.capture_check_in_image,
            lang: kiosk_backend_info.lang,
        },
    });
}
export default { kioskAttendanceApp, createPublicKioskAttendance };
