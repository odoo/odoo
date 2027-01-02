import { asyncComputed, Plugin, usePlugin, signal } from "@odoo/owl";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { PosRouterPlugin } from "@point_of_sale/app/plugins/pos_router_plugin";
import { PosDataPlugin } from "@point_of_sale/app/plugins/pos_data_plugin";
import { user } from "@web/core/user";

export class PosAccessRightPlugin extends Plugin {
    notification = usePlugin(NotificationPlugin);
    dialog = usePlugin(DialogPlugin);
    router = usePlugin(PosRouterPlugin);
    data = usePlugin(PosDataPlugin);
    hasLoggedIn = signal(false);
    #cashier = signal(null);
    #canReorderProducts = asyncComputed(() => user.checkAccessRight("product.template", "write"), {
        initial: false,
    });
    #canReorderCategories = asyncComputed(() => user.checkAccessRight("pos.category", "write"), {
        initial: false,
    });
    #canUserCreateProduct = asyncComputed(
        () => user.checkAccessRight("product.product", "create"),
        { initial: false }
    );

    get cashier() {
        return this.#cashier();
    }

    set cashier(cashier) {
        this.#cashier.set(cashier);
    }

    get canReorderProducts() {
        return this.#canReorderProducts();
    }

    get canReorderCategories() {
        return this.#canReorderCategories();
    }

    get canUserCreateProduct() {
        return this.#canUserCreateProduct();
    }

    resetCashier() {
        this.cashier = false;
        sessionStorage.removeItem(`connected_cashier_${this.config.id}`);
    }

    _getConnectedCashier() {
        const cashier_id = Number(sessionStorage.getItem(`connected_cashier_${this.config.id}`));
        if (cashier_id && this.data.models["res.users"].get(cashier_id)) {
            return this.data.models["res.users"].get(cashier_id);
        }
        return false;
    }

    get hasProductCreationAccess() {
        return this.canUserCreateProduct;
    }

    get config() {
        return this.data.models["pos.config"].get(odoo.pos_config_id);
    }

    get session() {
        return this.data.models["pos.session"].get(odoo.pos_session_id);
    }

    /**
     * Return the current cashier (in this case, the user)
     * @returns {name: string, id: int, role: string}
     */
    get loggedCashier() {
        return this.data.models["res.users"].getFirst();
    }
    get cashierUserId() {
        const user = this.data.models["res.users"].getFirst();
        return user.id;
    }
    // Overridden in `pos_planning` module to enrich employees with planning info (subtitles, sorting, etc.)
    getCashierSelectionList(employees) {
        return employees;
    }
    get canOpenRegister() {
        return true;
    }

    get canCloseSession() {
        return true;
    }

    get canPrintReport() {
        return true;
    }

    get canSelectPrinter() {
        return true;
    }

    get canAccessCustomerDisplay() {
        return true;
    }

    get canInstallApp() {
        return true;
    }

    get canGoToBackend() {
        return true;
    }

    get disablePartner() {
        return false;
    }

    get canEditDetails() {
        return true;
    }

    get disableClickPayment() {
        return false;
    }

    get canAccessDebugMode() {
        return true;
    }

    get canSplitOrder() {
        return true;
    }

    get disableValidateOrder() {
        return false;
    }

    get canAccessButton() {
        return true;
    }

    get canAccessProductFinancials() {
        return true;
    }

    get disableToggleFavorite() {
        return false;
    }

    get canAccessQuotation() {
        return true;
    }

    get canAccessPricelist() {
        return true;
    }

    get canAccessFiscalPosition() {
        return true;
    }

    get canApplyDiscount() {
        return true;
    }

    get canApplyPromoCode() {
        return true;
    }

    get canApplyRewards() {
        return true;
    }

    get canCashMove() {
        return true;
    }

    get canSeeExpectedCash() {
        return true;
    }

    get allowProductEdition() {
        return true;
    }

    get canSortProducts() {
        return true;
    }

    get disableLinediscount() {
        return !this.config.manual_discount;
    }

    get disablePriceButton() {
        return this.config.restrict_price_control && this.loggedCashier?._role !== "manager";
    }

    get canCancelOrder() {
        return true;
    }

    get canDeleteOrder() {
        return true;
    }

    get canShowPads() {
        return true;
    }

    get canEditBooking() {
        return true;
    }

    get canDeleteBooking() {
        return true;
    }

    get canAccessPaymentMethod() {
        return true;
    }

    get canNegateQuantity() {
        return true;
    }

    get canSnooze() {
        return true;
    }

    get disableToggleOrder() {
        return false;
    }

    get canClickOrderLine() {
        return true;
    }

    get disableBackSpaceButton() {
        return false;
    }

    get canSwitchSign() {
        return true;
    }

    get showEditPlanButton() {
        return this.loggedCashier?._role === "manager";
    }

    get canAccessTotalDue() {
        return true;
    }

    get canSwitchSelfAvailability() {
        return true;
    }

    get canCreateBooking() {
        return true;
    }
}
