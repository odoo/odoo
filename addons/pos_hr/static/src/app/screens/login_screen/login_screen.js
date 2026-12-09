import { _t } from "@web/core/l10n/translation";
import { LoginScreen } from "@point_of_sale/app/screens/login_screen/login_screen";
import { BACKSPACE, Numpad, ZERO, getButtons } from "@point_of_sale/app/components/numpad/numpad";
import { patch } from "@web/core/utils/patch";
import { useAutofocus } from "@web/core/utils/hooks";
import { useBarcodeReader } from "@point_of_sale/app/hooks/barcode_reader_hook";
import { proxy, signal, useListener } from "@odoo/owl";

patch(LoginScreen, {
    components: { ...LoginScreen.components, Numpad },
});

patch(LoginScreen.prototype, {
    setup() {
        super.setup(...arguments);

        this.state = proxy({
            pin: "",
            invalid: false,
            pinRequested: false,
            selectedEmployee: null,
            // The PIN of the selected employee was asked by the Backend button
            forBackend: false,
        });

        if (this.pos.config.module_pos_hr) {
            this.autofocusRef = signal.ref();
            useAutofocus({ ref: this.autofocusRef });
            // The keyboard works like the pad: the pad buttons use the same key names
            useListener(window, "keydown", async (ev) => {
                if (
                    (ev.key === "Enter" && this.state.pin) ||
                    (ev.key === "Backspace" && !this.state.pin)
                ) {
                    await this.onPinPadClick(ev.key);
                }
            });

            useBarcodeReader(
                {
                    cashier: this.barcodeCashierAction.bind(this),
                },
                // exclusive
                this.pos.router.currentScreen() === "LoginScreen"
            );
        }
    },
    barcodeCashierAction(code) {
        return this.loginWithBadge(code.code);
    },
    async loginWithBadge(badge, needsPin = () => true) {
        if (!this.pos.config.module_pos_hr) {
            return;
        }
        const employee = this.pos.accessRight.getEmployeeByBarcode(badge);
        if (await this.pos.setCashierFromBadge(employee, { needsPin, allowSameCashier: true })) {
            this.cashierLogIn();
        }
        return employee;
    },
    async clickSelectCashier() {
        const employee = await this.pos.pickCashierFromList();
        if (employee) {
            this.logInOrRequestPin(employee);
        }
    },
    // Logs the employee in, unless they have a PIN that is not among the given matches.
    logInOrRequestPin(employee, pinMatches = []) {
        if (employee._pin && !pinMatches.includes(employee)) {
            this.requestPin(employee);
        } else {
            this.selectOneCashier(employee);
        }
    },
    requestPin(employee, forBackend = false) {
        this.state.selectedEmployee = employee;
        this.state.forBackend = forBackend;
        this.state.pinRequested = true;
        this.setPin("");
        this.autofocusRef()?.focus();
    },
    getPinPadButtons() {
        return getButtons([
            BACKSPACE,
            ZERO,
            {
                value: "Enter",
                text: "✓",
                class: "o_pos_hr_pin_confirm",
                disabled: !this.state.pin,
            },
        ]);
    },
    async onPinPadClick(value) {
        // Keep the focus on the input so that the physical keyboard keeps working.
        this.autofocusRef()?.focus();
        if (value === "Enter") {
            await this.submitPin();
        } else if (value === BACKSPACE.value) {
            if (!this.state.pin) {
                // Backspace on an empty pad clears the selected cashier
                this.state.selectedEmployee = null;
                this.state.forBackend = false;
            }
            this.setPin(this.state.pin.slice(0, -1));
        } else {
            this.setPin(this.state.pin + value);
        }
    },
    setPin(pin) {
        this.state.pin = pin;
        this.state.invalid = false;
    },
    invalidatePin() {
        this.state.pin = "";
        this.state.invalid = true;
        this.state.pinRequested = true;
    },
    // The employees matching the typed PIN (only the selected one, if any), `null` when none does.
    matchPin() {
        const accessRight = this.pos.accessRight;
        const selectedEmployee = this.state.selectedEmployee;
        const employees = accessRight.getEmployeeByPinCode(
            selectedEmployee ? [selectedEmployee] : accessRight.getPosEmployees(),
            this.state.pin
        );
        if (!employees.length) {
            this.invalidatePin();
            this.pos.notifyWrongPin();
            return null;
        }
        return employees;
    },
    async submitPin() {
        if (!this.state.pin) {
            return;
        }
        if (this.state.forBackend) {
            await this.clickBack();
            return;
        }
        const employees = this.matchPin();
        if (!employees) {
            return;
        }
        // Several employees share this PIN: the cashier picks themselves from the list
        const employee =
            employees.length === 1 ? employees[0] : await this.pos.pickCashierFromList();
        if (employee) {
            this.logInOrRequestPin(employee, employees);
        }
    },
    async clickBack() {
        if (!this.pos.config.module_pos_hr) {
            super.clickBack();
            return;
        }

        const employees = await this.getBackendEmployees();
        if (!employees) {
            return;
        }
        if (employees.some((employee) => this.pos.accessRight.isLinkedToUser(employee))) {
            super.clickBack();
            return;
        }
        this.state.pin = "";
        this.pos.notification.add(
            _t(
                "Only the cashier linked to the logged-in user (%s) can proceed to the Backend.",
                this.pos.user.name
            ),
            { type: "danger" }
        );
    },
    // The employees to check for the Backend, `null` when there is nothing to check yet.
    async getBackendEmployees() {
        if (this.state.pin) {
            return this.matchPin();
        }
        if (this.state.selectedEmployee) {
            this.invalidatePin();
            this.pos.notification.add(_t("Enter your PIN to access the Backend"), {
                type: "warning",
            });
            return null;
        }
        const employee = await this.pos.pickCashierFromList();
        // Only the linked employee is asked for a PIN, any other is refused right away
        if (employee?._pin && this.pos.accessRight.isLinkedToUser(employee)) {
            this.requestPin(employee, true);
            return null;
        }
        return employee ? [employee] : null;
    },
    maskedInput(ev) {
        ev.preventDefault();
        const input = ev.target;
        const pin = this.state.pin || "";
        const maskedLen = input.value.length;
        const typed = (ev.data || "").replace(/\D/g, "");
        this.setPin(maskedLen < pin.length ? pin.slice(0, maskedLen) : pin + typed);

        input.value = "•".repeat(this.state.pin.length);
    },
});
