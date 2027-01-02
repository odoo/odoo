/* global Sha1 */

import { PosAccessRightPlugin } from "@point_of_sale/app/plugins/access_right_plugin";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";

patch(PosAccessRightPlugin.prototype, {
    async checkPin(employee, pin = false) {
        let inputPin = pin;
        if (!pin) {
            inputPin = await makeAwaitable(this.dialog, NumberPopup, {
                formatDisplayedValue: (x) => x.replace(/./g, "•"),
                title: _t("Password?"),
            });
        } else {
            if (employee._pin !== Sha1.hash(inputPin)) {
                inputPin = await makeAwaitable(this.dialog, NumberPopup, {
                    formatDisplayedValue: (x) => x.replace(/./g, "•"),
                    title: _t("Password?"),
                });
            }
        }
        if (!inputPin || employee._pin !== Sha1.hash(inputPin)) {
            this.notification.add(_t("PIN not found"), {
                type: "warning",
                title: _t(`Wrong PIN`),
            });
            return false;
        }
        return true;
    },
    /**
     * Employees allowed on this PoS (see `pos.config._employee_domain`). Other employees can be
     * loaded as the cashier of an order (e.g. of a trusted config), but can't log in here.
     */
    getPosEmployees() {
        const config = this.config;
        const posEmployees = new Set([
            ...config.supervised_employee_ids,
            ...config.restrictive_employee_ids,
            ...config.cashier_employee_ids,
            ...config.manager_employee_ids,
        ]);
        const sessionUser = config.current_user_id;
        return this.data.models["hr.employee"].filter(
            (employee) =>
                posEmployees.has(employee) || (sessionUser && employee.user_id === sessionUser)
        );
    },
    getEmployeeByPinCode(employees = [], code = "") {
        if (!employees.length) {
            employees = this.getPosEmployees();
        }

        return employees.filter((employee) => !code || Sha1.hash(code) === employee._pin);
    },
    getEmployeeByBarcode(code) {
        return this.getPosEmployees().find((emp) => emp._barcode === Sha1.hash(code));
    },
    get employeeIsAdmin() {
        const cashier = this.loggedCashier;
        return cashier._role === "manager";
    },
    get hasProductCreationAccess() {
        return this.config.module_pos_hr
            ? this.employeeIsAdmin && super.hasProductCreationAccess
            : super.hasProductCreationAccess;
    },
    get loggedCashier() {
        if (this.config.module_pos_hr) {
            return this.cashier;
        }
        return super.loggedCashier;
    },
    get cashierUserId() {
        if (this.config.module_pos_hr) {
            return this.cashier.user_id ? this.cashier.user_id : null;
        }
        return super.cashierUserId;
    },
    _getConnectedCashier() {
        if (!this.config.module_pos_hr) {
            return super._getConnectedCashier(...arguments);
        }
        const cashier_id = Number(sessionStorage.getItem(`connected_cashier_${this.config.id}`));
        if (cashier_id && this.data.models["hr.employee"].get(cashier_id)) {
            return this.data.models["hr.employee"].get(cashier_id);
        }
        return false;
    },
    hasEmployeeRole(roles = []) {
        if (!this.config.module_pos_hr) {
            return true;
        }
        return roles.includes(this.cashier?._role);
    },
    get canOpenRegister() {
        return this.hasEmployeeRole(["cashier", "manager"]);
    },
    get canCloseSession() {
        return this.hasEmployeeRole(["cashier", "manager"]);
    },
    get canPrintReport() {
        return this.hasEmployeeRole(["manager"]);
    },
    get canSeeExpectedCash() {
        return this.hasEmployeeRole(["manager"]);
    },
    get canSelectPrinter() {
        return this.hasEmployeeRole(["cashier", "manager", "restrictive"]);
    },
    get canAccessCustomerDisplay() {
        return this.hasEmployeeRole(["cashier", "manager", "restrictive"]);
    },
    get canInstallApp() {
        return this.hasEmployeeRole(["cashier", "manager"]);
    },
    get canGoToBackend() {
        if (!this.config.module_pos_hr) {
            return super.canGoToBackend;
        }
        // Only the employee linked to the logged-in user, whatever their role
        return this.cashier?.user_id?.id === user.userId;
    },
    get disablePartner() {
        return super.disablePartner || !this.hasEmployeeRole(["cashier", "manager", "restrictive"]);
    },
    get canEditDetails() {
        return this.hasEmployeeRole(["cashier", "manager"]);
    },
    get disableClickPayment() {
        return (
            super.disableClickPayment ||
            !this.hasEmployeeRole(["cashier", "manager", "restrictive"])
        );
    },
    get canSplitOrder() {
        return this.hasEmployeeRole(["cashier", "manager"]);
    },
    get disableValidateOrder() {
        return (
            super.disableValidateOrder ||
            !this.hasEmployeeRole(["cashier", "manager", "restrictive"])
        );
    },
    get canAccessButton() {
        return this.hasEmployeeRole(["cashier", "manager", "restrictive"]);
    },
    get canAccessProductFinancials() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get disableToggleFavorite() {
        return super.disableToggleFavorite || !this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canAccessQuotation() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canAccessPricelist() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canAccessFiscalPosition() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canApplyDiscount() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canApplyPromoCode() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canApplyRewards() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canCashMove() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get allowProductEdition() {
        return this.hasEmployeeRole(["manager"]);
    },
    get canSortProducts() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get disableLinediscount() {
        return super.disableLinediscount || !this.hasEmployeeRole(["manager", "cashier"]);
    },
    get disablePriceButton() {
        return super.disablePriceButton || !this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canCancelOrder() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canDeleteOrder() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canShowPads() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canCreateBooking() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canEditBooking() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canDeleteBooking() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canAccessPaymentMethod() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canNegateQuantity() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canSnooze() {
        return this.hasEmployeeRole(["manager", "cashier", "restrictive"]);
    },
    get disableToggleOrder() {
        return (
            super.disableToggleOrder || !this.hasEmployeeRole(["manager", "cashier", "restrictive"])
        );
    },
    get canClickOrderLine() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get disableBackSpaceButton() {
        return (
            super.disableBackSpaceButton ||
            !this.hasEmployeeRole(["manager", "cashier", "restrictive"])
        );
    },
    get canSwitchSign() {
        return super.canSwitchSign && this.hasEmployeeRole(["manager", "cashier"]);
    },
    get showEditPlanButton() {
        return super.showEditPlanButton && this.hasEmployeeRole(["manager"]);
    },
    get canAccessDebugMode() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canAccessTotalDue() {
        return this.hasEmployeeRole(["manager", "cashier", "restrictive"]);
    },
    get canSwitchSelfAvailability() {
        return this.hasEmployeeRole(["manager", "cashier"]);
    },
    get canEditPayment() {
        return super.canEditPayment && this.hasEmployeeRole(["manager"]);
    },
});
