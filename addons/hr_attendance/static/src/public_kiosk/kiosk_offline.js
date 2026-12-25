import { serializeDateTime } from "@web/core/l10n/dates";
import { rpc } from "@web/core/network/rpc";
import { IndexedDB } from "@web/core/utils/indexed_db";

const { DateTime } = luxon;

const CHECK_IN_OUT_TABLE = "check_in_out";
const EMPLOYEES_TABLE = "employees";

/**
 * What the kiosk keeps in the browser to work while the server is unreachable: the employees,
 * to select them manually, and the check-ins/outs made offline, sent once the connection is
 * back (see `/hr_attendance/kiosk_check_in_out_offline`).
 *
 * The kiosk is a public page: the calls cannot be replayed as a user (see
 * `OfflinePlugin.scheduleORM`), but with the token of the kiosk. No badge nor PIN is kept but
 * those scanned or typed offline, which the server checks when they are sent.
 */
export class KioskOffline {
    constructor(token) {
        this.token = token;
        this._idb = new IndexedDB("hr_attendance_kiosk", "1");
    }

    /**
     * Keeps the employees of the kiosk, to select them while offline.
     */
    async loadEmployees() {
        const data = await rpc(
            "/hr_attendance/kiosk_employees_offline",
            { token: this.token },
            { silent: true }
        );
        if (data?.employees) {
            await this._idb.write(EMPLOYEES_TABLE, this.token, data);
        }
    }

    /**
     * @returns {Promise<{use_pin: boolean, employees: Object[]}>} the employees kept by
     *  `loadEmployees`, none if the kiosk was never loaded online in this browser
     */
    async getEmployees() {
        return (await this._idb.read(EMPLOYEES_TABLE, this.token)) || {
            use_pin: false,
            employees: [],
        };
    }

    /**
     * Keeps a check-in/out made offline, with the time it is made, until `sync`. Whether it is
     * a check-in or a check-out is deduced by the server, from the status of the employee.
     *
     * @param {Object} params the employee: `barcode`, or `employee_id` and `pin_code`
     */
    async scheduleCheckInOut(params) {
        const timeStamp = Date.now();
        const key = `${timeStamp}-${Math.random().toString(36).slice(2)}`;
        await this._idb.write(CHECK_IN_OUT_TABLE, key, {
            ...params,
            action_date: serializeDateTime(DateTime.fromMillis(timeStamp)),
        });
    }

    /**
     * Sends the check-ins/outs made offline, all at once: the server deduces whether each one is
     * a check-in or a check-out from the previous ones of the employee. Once sent, they are
     * forgotten, recorded or not. They are kept when the connection is lost again, or when the
     * server fails, to be sent again later.
     */
    async sync() {
        await navigator.locks.request("hr_attendance_kiosk_sync", async () => {
            const entries = (await this._idb.getAllEntries(CHECK_IN_OUT_TABLE)) || [];
            if (!entries.length) {
                return;
            }
            try {
                await rpc(
                    "/hr_attendance/kiosk_check_in_out_offline",
                    { token: this.token, check_ins_outs: entries.map(({ value }) => value) },
                    { silent: true }
                );
            } catch {
                return;
            }
            for (const { key } of entries) {
                await this._idb.delete(CHECK_IN_OUT_TABLE, key);
            }
        });
    }
}
