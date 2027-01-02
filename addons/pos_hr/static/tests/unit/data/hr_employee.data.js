/* global Sha1 */

import { registerPosModel } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { models, patchWithCleanup } from "@web/../tests/web_test_helpers";

export class HrEmployee extends models.ServerModel {
    _name = "hr.employee";

    _load_pos_data_fields() {
        return ["name", "user_id", "work_contact_id"];
    }

    _records = [
        {
            id: 2,
            name: "Administrator",
            user_id: 2,
            work_contact_id: 3,
            write_date: "2025-01-01 10:00:00",
        },
        {
            id: 3,
            name: "Employee1",
            user_id: 3,
            work_contact_id: 3,
            write_date: "2025-01-01 10:00:00",
        },
        {
            id: 4,
            name: "A Little Guy",
        },
        {
            id: 5,
            name: "Supervised Employee",
        },
        {
            id: 6,
            name: "Employee2",
            work_contact_id: 3,
        },
    ];

    _load_pos_data_read(records) {
        const employeeRoles = {
            2: "manager",
            3: "cashier",
            4: "restrictive",
            5: "supervised",
            6: "cashier",
        };
        const employeePins = {
            2: "1234",
            6: "5678",
        };
        const employeeBarcodes = {
            4: "041333",
            6: "041222",
        };
        records.forEach((emp) => {
            emp._role = employeeRoles[emp.id] || "manager";
            if (emp.id === 2) {
                emp._user_role = "admin";
            }
            if (employeePins[emp.id]) {
                emp._pin = Sha1.hash(employeePins[emp.id]);
            }
            if (employeeBarcodes[emp.id]) {
                emp._barcode = Sha1.hash(employeeBarcodes[emp.id]);
            }
        });
        return records;
    }
}
registerPosModel(HrEmployee);

// Gives the employee `toId` the PIN of the employee `fromId`
export function shareEmployeePin(fromId, toId) {
    patchWithCleanup(HrEmployee.prototype, {
        _load_pos_data_read(records) {
            const employees = super._load_pos_data_read(records);
            const from = employees.find((employee) => employee.id === fromId);
            employees.find((employee) => employee.id === toId)._pin = from._pin;
            return employees;
        },
    });
}
