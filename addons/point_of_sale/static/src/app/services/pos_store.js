import { SoundEffectsPlugin } from "@mail/core/common/sound_effects_plugin";
import { markup, proxy, usePlugin } from "@odoo/owl";
import { Mutex } from "@web/core/utils/concurrency";
import { registry } from "@web/core/registry";
import { AlertDialog, ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import {
    random5Chars,
    uuidv4,
    Counter,
    getTimeUtil,
    generateQRCodeDataUrl,
    getColorScheme,
    compareProductsByFavoriteAndSequence,
} from "@point_of_sale/utils";
import { ConnectionLostError, RPCError } from "@web/core/network/rpc";
import { location } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { OpeningControlPopup } from "@point_of_sale/app/components/popups/opening_control_popup/opening_control_popup";
import { OrderDetailsDialog } from "@point_of_sale/app/screens/ticket_screen/order_details_dialog/order_details_dialog";
import { ProductConfiguratorPopup } from "@point_of_sale/app/components/popups/product_configurator_popup/product_configurator_popup";
import { ComboConfiguratorPopup } from "@point_of_sale/app/components/popups/combo_configurator_popup/combo_configurator_popup";
import {
    makeAwaitable,
    ask,
    makeActionAwaitable,
} from "@point_of_sale/app/utils/make_awaitable_dialog";
import { PartnerList } from "../screens/partner_list/partner_list";
import { QRPopup } from "@point_of_sale/app/components/popups/qr_code_popup/qr_code_popup";
import { CashMovePopup } from "@point_of_sale/app/components/popups/cash_move_popup/cash_move_popup";
import { ClosePosPopup } from "@point_of_sale/app/components/popups/closing_popup/closing_popup";
import { SelectionPopup } from "../components/popups/selection_popup/selection_popup";
import { user } from "@web/core/user";
import { normalize } from "@web/core/l10n/utils";
import { WithLazyGetterTrap } from "@point_of_sale/lazy_getter";
import { debounce } from "@web/core/utils/timing";
import DevicesSynchronisation from "../utils/devices_synchronisation";
import { formatDate, serializeDateTime } from "@web/core/l10n/dates";
import { downloadFile } from "@web/core/network/download";
import { ProductInfoPopup } from "@point_of_sale/app/components/popups/product_info_popup/product_info_popup";
import { PresetSlotsPopup } from "@point_of_sale/app/components/popups/preset_slots_popup/preset_slots_popup";
import { DebugWidget } from "../utils/debug/debug_widget";
import OrderPaymentValidation from "../utils/order_payment_validation";
import { logPosMessage } from "../utils/pretty_console_log";
import { initLNA } from "../utils/init_lna";
import { ScaleScreen } from "@point_of_sale/app/screens/scale_screen/scale_screen";
import { Domain } from "@web/core/domain";
import { PosOrderAccounting } from "@point_of_sale/app/models/accounting/pos_order_accounting";
import { PosOrderlineAccounting } from "@point_of_sale/app/models/accounting/pos_order_line_accounting";
import { GeneratePrinterData } from "../utils/printer/generate_printer_data";
import { ComboSuggestion } from "../models/utils/combo_suggestion";
import { compareCategories } from "../models/pos_category";
import { BarcodeReaderPlugin } from "@point_of_sale/app/plugins/barcode_reader_plugin";
import { PosRouterPlugin } from "@point_of_sale/app/plugins/pos_router_plugin";
import { CustomerDisplayTerminalPlugin } from "@point_of_sale/app/plugins/customer_display_terminal_plugin";
import { PosAccessRightPlugin } from "@point_of_sale/app/plugins/access_right_plugin";
import { formatCurrency } from "@web/core/currency";
import { parseFloat } from "@web/views/fields/parsers";
import { localization } from "@web/core/l10n/localization";
import { escapeRegExp } from "@web/core/utils/strings";
import { formatFloat } from "@web/core/utils/numbers";
import { PosDataPlugin } from "../plugins/pos_data_plugin";
import { PosUiPlugin } from "@point_of_sale/app/plugins/pos_ui_plugin";
import { PosTicketPrinterPlugin } from "../plugins/pos_ticket_printer_plugin";
import { PosPaymentMethodPlugin } from "../plugins/pos_payment_method_plugin";
import { PosAlertPlugin } from "../plugins/pos_alert_plugin";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { PosNumberBufferPlugin } from "@point_of_sale/app/plugins/pos_number_buffer_plugin";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";
import { clearLocalStorage } from "../utils/devices_identifier_sequence";
import { IntervalPlugin } from "@point_of_sale/app/plugins/interval_plugin";

const { DateTime } = luxon;
export const CONSOLE_COLOR = "#F5B427";

export class PosStore extends WithLazyGetterTrap {
    feedbackScreenAutoSkipDelay = 1500;
    _customerDisplayQrData = null;
    router = usePlugin(PosRouterPlugin);
    customerDisplay = usePlugin(CustomerDisplayTerminalPlugin);
    accessRight = usePlugin(PosAccessRightPlugin);
    ui = usePlugin(PosUiPlugin);
    dialog = usePlugin(DialogPlugin);
    interval = usePlugin(IntervalPlugin);

    static excludedLazyGetters = [
        "defaultPage",
        "firstPage",
        "idleTimeout",
        "session",
        "company",
        "showCashMoveButton",
        "linesToRefund",
        "printOptions",
        "showSaveOrderButton",
    ];

    static serviceDependencies = ["bus_service", "notification", "action"];

    constructor() {
        super({});
        return proxy(this);
    }
    /**
     * use setup instead of constructor because setup can be patched.
     * @param {import("@web/env").OdooEnv} env
     * @param {import("services").ServiceFactories} services
     */
    async setup(env, { notification, bus_service, action }) {
        this.data = usePlugin(PosDataPlugin);
        this.alert = usePlugin(PosAlertPlugin);
        this.ticketPrinter = usePlugin(PosTicketPrinterPlugin);
        this.ticketPrinter.init(env);
        this.paymentMethods = usePlugin(PosPaymentMethodPlugin);
        const debugMode = usePlugin(DebugModePlugin);

        this.env = env;
        this.numberBuffer = usePlugin(PosNumberBufferPlugin);
        this.barcodeReader = usePlugin(BarcodeReaderPlugin);
        this.bus = bus_service;
        this.action = action;
        this.soundEffects = usePlugin(SoundEffectsPlugin);
        this.notification = notification;
        this.pushOrderMutex = new Mutex();
        this.router.popStateCallback = this.handleUrlParams.bind(this);
        this.searchProductDBState = null;

        // Object mapping the order's name (which contains the uuid) to it's server_id after
        // validation (order paid then sent to the backend).
        this.validated_orders_name_server_id_map = {};
        this.numpadMode = "quantity";

        this.loadingOrderState = false; // used to prevent orders fetched to be put in the update set during the reactive change
        this.screenState = {
            ticketScreen: {
                offsetByDomain: {},
                totalCount: 0,
            },
            partnerList: {
                offsetBySearch: {},
            },
        };
        // Handle offline mode
        // All of Set of ids
        this.pendingOrder = {
            write: new Set(),
            delete: new Set(),
            create: new Set(),
        };

        this.selectedOrderUuid = null;
        this.terminalPaymentNotifications = new Map();
        this.selectedPartner = null;
        this.selectedCategory = null;
        this.searchProductWord = "";

        this.orderCounter = new Counter(0);
        this.lnaState = {
            type: "pending",
            message: _t("Checking Local Network Access permission..."),
        };
        this.debounceUpdateCustomerDisplay = debounce(() => this.sendOrderToCustomerDisplay(), 100);

        this.syncingOrders = new Set();
        this.deletingOrders = new Set();
        await this.initServerData();

        this.closeOtherTabs();
        this.syncAllOrdersDebounced = debounce(this.syncAllOrders, 100);
        this._searchTriggered = false;

        if (debugMode.isActive()) {
            registry.category("main_components").add("DebugWidget", {
                Component: DebugWidget,
            });
        }

        window.addEventListener("pos-network-online", () => {
            // Sync should be done before websocket connection when going online
            this.syncAllOrdersDebounced();
        });

        this.handleQRPaymentLines();

        this.debouncedRecomputeServiceFees = debounce((order = this.getOrder()) => {
            order.recomputeServiceFees();
        });
        this.models["pos.order.line"].addEventListener("create", ({ ids }) => {
            const line = this.models["pos.order.line"].get(ids[0]);
            if (line && !line?.isServiceFeeLine() && !line?.isDiscountLine) {
                const order = line?.order_id;
                this.debouncedRecomputeServiceFees(order);
            }
        });

        this.models["pos.order.line"].addEventListener("update", ({ id, fields }) => {
            const fieldTargetted = fields?.some((field) =>
                PosOrderlineAccounting.accountingFields.has(field)
            );
            const line = this.models["pos.order.line"].get(id);
            if (!line) {
                return;
            }
            // A fixed fee is the cashier's to scale and price. A price only counts as
            // an edit while the line is "manual", never the recompute's write-back.
            const feeEdited =
                line.isServiceFeeLine() &&
                line.order_id?.preset_id?.service_fee_type === "fixed" &&
                (fields?.includes("qty") ||
                    (fields?.includes("price_unit") && line.price_type === "manual"));
            if ((fieldTargetted && !line.isServiceFeeLine()) || feeEdited) {
                const order = line?.order_id;
                if (order) {
                    this.debouncedRecomputeServiceFees(order);
                }
            }
        });

        this.models["pos.order"].addEventListener("create", ({ ids }) => {
            ids.forEach((id) => {
                const order = this.models["pos.order"].get(id);
                if (order.lines.filter((line) => line.isServiceFeeApplicable()).length > 0) {
                    this.debouncedRecomputeServiceFees(order);
                }
            });
        });

        this.models["pos.order"].addEventListener("update", ({ id, fields }) => {
            const areAccountingFields = fields?.some(
                (field) => PosOrderAccounting.accountingFields.has(field) || field === "preset_id"
            );
            if (areAccountingFields) {
                const order = this.models["pos.order"].get(id);
                if (order) {
                    this.debouncedRecomputeServiceFees(order);
                }
            }
        });
        await this.initCustomerDisplay();
    }
    formatCurrency(amount, currencyId = this.config.currency_id.id, opts = {}) {
        /**
         * This method is made to be available in the templates. Imports
         * are not available in templates, so we need to wrap the function
         * to be able to use it in templates.
         */
        return formatCurrency(amount, currencyId, opts);
    }
    parseCurrency(value, currency = this.currency) {
        return parseFloat(value, { digits: [69, currency.decimal_places] });
    }
    isValidFloat(inputValue) {
        let floatRegex;
        const decimalPoint = localization.decimalPoint;
        const thousandsSep = localization.thousandsSep;
        const escapedDecimalPoint = escapeRegExp(decimalPoint);

        if (thousandsSep) {
            const escapedThousandsSep = escapeRegExp(thousandsSep);
            floatRegex = new RegExp(
                `^-?(?:\\d+(${escapedThousandsSep}\\d+)*)?(?:${escapedDecimalPoint}\\d*)?$`
            );
        } else {
            floatRegex = new RegExp(`^-?(?:\\d+)?(?:${escapedDecimalPoint}\\d*)?$`);
        }

        return ![decimalPoint, "-"].includes(inputValue) && floatRegex.test(inputValue);
    }
    parseValidFloat(inputValue) {
        return this.isValidFloat(inputValue) ? parseFloat(inputValue) : 0;
    }
    formatProductQty(qty, trailingZeros = true) {
        const productUnit = this.data.models["decimal.precision"].find(
            (dp) => dp.name === "Product Unit"
        );
        return formatFloat(qty, {
            digits: [true, productUnit.digits],
            trailingZeros: trailingZeros,
        });
    }
    handleQRPaymentLines() {
        // Ensure that all Bank QR payments in the 'waiting' status are automatically set to 'retry'
        // when the POS session is started or restarted.
        const order = this.getOrder();
        if (!order) {
            return;
        }
        order.payment_ids?.forEach((payment) => {
            if (
                payment.payment_method_id.useBankQrCode &&
                payment.getPaymentStatus() === "waiting"
            ) {
                payment.setPaymentStatus("retry");
            }
        });
    }

    async searchProductsFromDB() {
        const { searchProductWord } = this;
        if (!searchProductWord?.length) {
            return;
        }
        if (searchProductWord !== this.searchProductDBState?.query) {
            this.searchProductDBState = { query: searchProductWord };
        }
        const currentSearchState = this.searchProductDBState;
        const { query, previousQuery = "", offset = 0 } = currentSearchState;
        this.setSelectedCategory(0);
        const domain = this.searchProductsFromDBDomain(query);
        const { limit_categories, iface_available_categ_ids } = this.config;
        if (limit_categories && iface_available_categ_ids.length > 0) {
            const categIds = iface_available_categ_ids.map((categ) => categ.id);
            domain.push(["pos_categ_ids", "in", categIds]);
        }
        const loadResult = await this.loadNewProducts(domain, offset, 30);
        if (this.searchProductDBState !== currentSearchState) {
            return;
        }
        const result = loadResult["product.product"];
        currentSearchState.offset =
            previousQuery === query ? offset + result.length : result.length;
        currentSearchState.previousQuery = query;
        if (!result.length) {
            this.notification.add(_t('No other products found for "%s".', query), 3000);
        }
    }

    searchProductsFromDBDomain(searchProductWord) {
        return [
            "|",
            "|",
            "|",
            ["name", "ilike", searchProductWord],
            ["product_variant_ids.name", "ilike", searchProductWord],
            "|",
            ["default_code", "ilike", searchProductWord],
            ["product_variant_ids.default_code", "ilike", searchProductWord],
            "|",
            ["barcode", "ilike", searchProductWord],
            ["product_variant_ids.barcode", "ilike", searchProductWord],
            ["available_in_pos", "=", true],
            ["sale_ok", "=", true],
        ];
    }

    navigate(routeName, routeParams = {}) {
        const pageParams = registry.category("pos_pages").get(routeName);
        const component = pageParams.component;

        if (routeParams.orderUuid && routeParams.autoSelectOrder !== false) {
            this.selectedOrderUuid = routeParams.orderUuid;
        }
        if (routeParams.orderUuid) {
            this.terminalPaymentNotifications.get(routeParams.orderUuid)?.();
        }
        delete routeParams.autoSelectOrder;

        if (component.storeOnOrder ?? true) {
            this.getOrder()?.setScreenData({ name: routeName, props: routeParams });
        }

        this.router.navigate(routeName, routeParams);
        this.debounceUpdateCustomerDisplay();
        return true;
    }

    navigateToFirstPage() {
        const page = this.firstPage;
        this.navigate(page.page, page.params);
    }

    async openExistingOrder(order) {
        if (this.isOrderSyncing(order)) {
            return false;
        }
        if (this.config.isShareable) {
            await this.syncAllOrders();
        }
        this.setOrder(order);
        this.navigateToOrderScreen(order);
        return true;
    }

    navigateToOrderScreen(order) {
        const orderPage = order.getScreenData();
        const page = orderPage?.name || "ProductScreen";
        const params = orderPage?.props || {
            orderUuid: order.uuid,
        };
        this.ui.setTicketScreenMobileDisplayMode("order");
        this.navigate(page, params);
    }

    get configFastPaymentMethod() {
        const resolve = (pm) => this.paymentMethods.getDefault(pm.payment_provider) || pm;
        const fast = this.config.paymentMethods.filter((pm) => pm.type !== "pay_later");
        return (fast.length ? fast : this.config.paymentMethods).map(resolve);
    }

    get defaultPage() {
        return {
            page: "ProductScreen",
            params: {
                orderUuid: this.openOrder.uuid,
            },
        };
    }

    get firstPage() {
        if (odoo.from_backend) {
            // Remove from_backend params in the URL but keep the rest
            const url = new URL(window.location.href);
            url.searchParams.delete("from_backend");
            window.history.replaceState({}, "", url);

            if (!this.config.module_pos_hr) {
                this.setCashier(this.user);
            }
        } else {
            this.accessRight.resetCashier();
        }

        return !this.accessRight.cashier ? { page: "LoginScreen", params: {} } : this.defaultPage;
    }

    get idleTimeout() {
        return [
            {
                timeout: 180000, // 3 minutes
                action: () => {
                    if (this.router.currentScreen() === "PaymentScreen") {
                        return false;
                    }
                    if (!this.saveIfOrder()) {
                        return false;
                    }
                    this.accessRight.resetCashier();
                    return this.navigate("SaverScreen");
                },
            },
            {
                timeout: 120000, // 2 minutes
                action: () =>
                    this.router.currentScreen() === "LoginScreen" && this.navigate("SaverScreen"),
            },
        ];
    }

    saveIfOrder() {
        return true;
    }

    get customerDisplayUrl() {
        return `${this.config._base_url}/pos_customer_display/${this.config.id}/${
            this.device.identifier
        }?access_token=${this.config.access_token}&theme=${getColorScheme()}`;
    }

    async exportLocalData() {
        const data = await this.data.synchronizeLocalDataInIndexedDB();
        const date = serializeDateTime(DateTime.now()).replace(/:|\s/gi, "-");
        downloadFile(JSON.stringify(data), `pos_data${date}.json`, "application/json");
    }

    async reloadData(showWarning = false) {
        try {
            await this.syncAllOrders();
        } catch (error) {
            logPosMessage("Store", "reloadData", "Failed to sync orders", CONSOLE_COLOR, [error]);
        }
        // Reloading wipes the local orders, a paid order must never be lost that way
        if (
            this.models["pos.order"].some(
                (o) => o.isUnsyncedPaid && o.state !== "cancel" && this.shouldCreatePendingOrder(o)
            )
        ) {
            const exportData = await ask(this.dialog, {
                title: _t("Reload Data"),
                body: _t(
                    "Some paid orders have not been synced to the server yet. Closing or reloading now may cause data loss."
                ),
                confirmLabel: _t("Export data"),
            });
            if (!exportData) {
                return;
            }
            await this.exportLocalData();
        }
        const reloadData = async () => {
            const orders = this.models["pos.order"].getAll();
            this.device.saveUnusedNumber(orders);
            await this.data.resetIndexedDB();
            sessionStorage.clear();
            clearLocalStorage();
            window.location.reload();
        };
        if (showWarning) {
            // Implement warning logic here
            this.dialog.add(ConfirmationDialog, {
                title: _t("Reload Data?"),
                body: _t(
                    "All data will be downloaded again from the server. On databases with " +
                        "many records (products, pricelists, pricelist rules, …), this can take several minutes."
                ),
                confirmLabel: _t("Reload"),
                confirm: async () => {
                    await reloadData();
                },
                cancelLabel: _t("Cancel"),
                cancel: () => {},
            });
            return;
        }
        await reloadData();
    }

    async showLoginScreen() {
        this.accessRight.resetCashier();
        this.navigate("LoginScreen");
        this.dialog.closeAll();
    }

    async initServerData() {
        await this.processServerData();
        await this.handleUrlParams();
        this.data.connectWebSocket("CLOSING_SESSION", this.closingSessionNotification.bind(this));
        const process = await this.afterProcessServerData();

        if (this.router.currentScreen() !== "LoginScreen" && !this.config.module_pos_hr) {
            this.setCashier(this.user);
        }

        const page =
            this.router.currentScreen() === "LoginScreen"
                ? this.firstPage
                : {
                      page: this.router.currentScreen(),
                      params: this.router.currentScreenParams(),
                  };
        this.navigate(page.page, page.params);
        return process;
    }

    async closingSessionNotification(data) {
        if (
            data.device_identifier === this.device.identifier ||
            this.session.id !== parseInt(data.session_id)
        ) {
            return;
        }

        let dialogProps = {
            title: _t("Closing Session"),
            body: _t("The session is being closed by another user. Reload this page to continue."),
        };
        try {
            const paidOrderNotSynced = this.models["pos.order"].filter(
                (order) => order.state === "paid" && order.isUnsyncedPaid
            );
            this.addPendingOrder(paidOrderNotSynced.map((o) => o.id));
            await this.syncAllOrders({ throw: true });
        } catch {
            dialogProps = {
                title: _t("Oh snap !"),
                body: _t(
                    "An error occurred while closing the session. But don't worry, unsynced orders will be available in the next session.\nReload this page to continue."
                ),
            };
        } finally {
            // All orders saved on the server should be cancelled by the device that closes
            // the session. If some orders are not cancelled, we need to cancel them here.
            const orders = this.models["pos.order"].filter((o) => o.isSynced);
            for (const order of orders) {
                if (!order.finalized) {
                    order.state = "cancel";
                }
            }
            this.session.state = "closed";
            // Reloading every device at once makes them race to open the next session,
            // so the reload is left to the user and happens however the dialog is closed.
            this.dialog.add(
                AlertDialog,
                { ...dialogProps, confirmLabel: _t("Reload") },
                { onClose: () => location.reload() }
            );
        }
    }

    checkPreviousLoggedCashier() {
        const savedCashier = this.accessRight._getConnectedCashier();
        if (savedCashier) {
            this.setCashier(savedCashier);
        }
    }

    setCashier(user) {
        if (!user) {
            return;
        }

        this.accessRight.cashier = user;
        sessionStorage.setItem(`connected_cashier_${this.config.id}`, user.id);
    }

    get session() {
        return this.data.models["pos.session"].get(odoo.pos_session_id);
    }

    get config() {
        return this.data.models["pos.config"].get(odoo.pos_config_id);
    }

    get company() {
        return this.config.company_id;
    }

    async processServerData() {
        // Used to identify the device when several devices are connected to the same POS
        this.device = this.data.device;

        // These fields should be unique for the pos_config
        // and should not change during the session, so we can
        // safely take the first element.this.models
        this.user = this.data.models["res.users"].getFirst();
        this.currency = this.config.currency_id;
        this.models = this.data.models;
        this.screenState.partnerList.offsetBySearch = {
            "": this.config._limited_partner_count,
        };

        const models = Object.keys(this.models);
        const dynamicModels = this.data.opts.dynamicModels;
        const staticModels = models.filter((model) => !dynamicModels.includes(model));
        const deviceSync = new DevicesSynchronisation(dynamicModels, staticModels, this);

        this.deviceSync = deviceSync;
        this.data.deviceSync = deviceSync;

        await this.deviceSync.readDataFromServer();

        // Check cashier
        this.checkPreviousLoggedCashier();

        // Add Payment Interface to Payment Method
        this.paymentMethods.init(this);

        // Add Scale
        for (const ScaleInterface of registry.category("electronic_scales").getAll()) {
            const scaleInstance = new ScaleInterface(this);
            if (await scaleInstance.connectToScale()) {
                this.scale = scaleInstance;
                break;
            }
        }

        if (this.ticketPrinter.useLna) {
            initLNA(this.notification, (type, message) => {
                this.lnaState = { type, message };
            });
        } else {
            this.lnaState = {
                type: "info",
                message: _t("Local Network Access is not configured for this POS."),
            };
        }

        this.models["product.pricelist.item"].addEventListener("create", () => {
            const order = this.getOrder();
            if (!order) {
                return;
            }
            const currentPricelistId = order.pricelist_id?.id;
            order.setPricelist(this.models["product.pricelist"].get(currentPricelistId));
        });

        await this.processProductAttributes();
        this.comboSuggestion = new ComboSuggestion(
            this.models,
            this.currency,
            this.company,
            this.config
        );
        if (this.data.dataLoadedFromCache()) {
            await this.removeSnoozesDeletedOnServer();
        }
    }

    async cashMove() {
        await this.openCashbox(_t("Cash in / out"));
        return makeAwaitable(this.dialog, CashMovePopup);
    }
    get canOpenCashdrawer() {
        const defaultPrinter = this.ticketPrinter?.defaultPrinter;
        if (defaultPrinter) {
            return defaultPrinter.use_cashdrawer;
        }
        return this.config.receipt_printer_ids.some((printer) => printer.use_cashdrawer);
    }
    async openCashbox(action = undefined) {
        if (this.canOpenCashdrawer) {
            await this.ticketPrinter.openCashbox();

            if (action) {
                await this.logEmployeeMessage(action, "CASH_DRAWER_ACTION");
            }
        }
    }
    async closeSession() {
        const info = await this.getClosePosInfo();

        if (info) {
            this.dialog.add(ClosePosPopup, info);
        }
    }
    async processProductAttributes() {
        const productIds = new Set();
        const productTmplIds = new Set();
        const productModel = this.models["product.product"].toRaw();

        productModel.forEach((product) => {
            if (product.product_template_variant_value_ids.length > 0) {
                const product_tmpl_id = product.raw.product_tmpl_id;
                productTmplIds.add(product_tmpl_id);
                productIds.add(product.id);
            }
        });

        if (productIds.size > 0) {
            try {
                await this.data.searchRead("product.product", [
                    "&",
                    ["id", "not in", [...productIds]],
                    ["product_tmpl_id", "in", [...productTmplIds]],
                ]);
            } catch (error) {
                logPosMessage(
                    "Store",
                    "processProductAttributes",
                    "Error while fetching product variants",
                    CONSOLE_COLOR,
                    [error]
                );
            }
        }
        this.productAttributesExclusion = this.computeProductAttributesExclusion();
    }

    computeProductAttributesExclusion(ptav_ids = false) {
        const exclusions = this.productAttributesExclusion || new Map();

        const addExclusion = (key, value) => {
            if (!exclusions.has(key)) {
                exclusions.set(key, new Set());
            }
            exclusions.get(key).add(value);
        };

        for (const ptav of ptav_ids || this.models["product.template.attribute.value"].getAll()) {
            const excluded_value_ids = ptav.excluded_value_ids;
            const ptavId = ptav.id;
            for (const { id: valueId } of excluded_value_ids) {
                addExclusion(ptavId, valueId);
                addExclusion(valueId, ptavId);
            }
        }
        return exclusions;
    }

    doHaveConflictWith(value, selectedValues) {
        const exclusions = this.productAttributesExclusion.get(value.id);
        if (!exclusions) {
            return false;
        }
        const selectedValueIds = new Set(selectedValues.map((v) => v.id));
        for (const exclusionId of exclusions) {
            if (selectedValueIds.has(exclusionId)) {
                return true;
            }
        }
        return false;
    }

    async beforeDeleteOrder(order, { title, body } = {}) {
        if (order.getOrderlines().length > 0) {
            return await ask(this.dialog, {
                title: title || _t("Existing orderlines"),
                body:
                    body ||
                    _t(
                        "%s has a total amount of %s, are you sure you want to delete this order?",
                        order.pos_reference,
                        this.formatCurrency(order.priceIncl)
                    ),
            });
        }
        return true;
    }
    async onDeleteOrder(order) {
        if (this.isOrderDeleting(order)) {
            return false;
        }
        const canDelete = await this.beforeDeleteOrder(order);
        if (!canDelete || this.isOrderDeleting(order)) {
            return false;
        }
        if (this.isOrderSyncing(order, false)) {
            this.notification.add(
                _t("This order is currently syncing, please wait a moment before cancelling it.")
            );
            return false;
        }
        this.deletingOrders.add(order.uuid);
        try {
            this.onDeleteOrderConfirmed(order);
            const refundedOrderLines = order.lines
                .filter((line) => line.refunded_orderline_id?.order_id)
                .map((line) => ({
                    order: line.refunded_orderline_id.order_id,
                    uuid: line.refunded_orderline_id.uuid,
                }));

            const orderIsDeleted = await this.deleteOrders([order]);
            if (!orderIsDeleted) {
                return false;
            }
            // Delete refunded lines linked to the current order
            for (const refundedLine of refundedOrderLines) {
                delete refundedLine.order?.uiState?.lineToRefund[refundedLine.uuid];
            }
        } finally {
            this.deletingOrders.delete(order.uuid);
        }

        await this.afterOrderDeletion();
        return true;
    }

    // Overrided inside "pos_restaurant"
    onDeleteOrderConfirmed(_) {
        return;
    }

    async afterOrderDeletion() {
        if (!this.config.module_pos_restaurant) {
            const newOrder = this.getOpenOrders().at(-1) || this.addNewOrder();
            this.setOrder(newOrder);
            if (this.router.currentScreen() === "ProductScreen") {
                this.navigate("ProductScreen", { orderUuid: newOrder.uuid });
            }
        }
    }

    async deleteOrders(orders, serverIds = [], ignoreChange = false) {
        const ordersToDelete = [];
        const actionPosOrderCancelCall = async (orderIds) => {
            await this.data.call("pos.order", "cancel_order_from_pos", [orderIds], {
                context: {
                    device_identifier: this.device.identifier,
                },
            });
        };
        try {
            for (const order of orders) {
                if (order && (await this._onBeforeDeleteOrder(order))) {
                    if (
                        !ignoreChange &&
                        order.isSynced &&
                        (order.prep_order_ids || []).length > 0
                    ) {
                        const orderPresetDate = DateTime.fromISO(order.preset_time);
                        const isSame = DateTime.now().hasSame(orderPresetDate, "day");
                        if (!order.preset_time || isSame) {
                            await this.sendOrderInPreparation(order, {
                                cancelled: true,
                                orderDone: true,
                            });
                        }
                    }

                    if (order.isSynced) {
                        await actionPosOrderCancelCall([order.id]);
                    }
                    ordersToDelete.push(order);
                } else {
                    return false;
                }
            }

            if (serverIds.length > 0) {
                await actionPosOrderCancelCall([
                    ...new Set(serverIds.filter((id) => typeof id === "number")),
                ]);
                for (const id of serverIds) {
                    this.pendingOrder.delete.delete(id);
                }
            }
        } finally {
            // Remove orders locally at the end to avoid reactivity during the async process
            for (const order of ordersToDelete) {
                this.removeOrder(order, false);
                this.removePendingOrder(order);
            }
        }

        return true;
    }
    /**
     * Override to do something before deleting the order.
     * Make sure to return true to proceed on deleting the order.
     * @param {*} order
     * @returns {boolean}
     */
    async _onBeforeDeleteOrder(order) {
        return true;
    }

    /**
     * This method is used to load new products from the server.
     * It also load pricelists, attributes and packagings
     * @param {Array} domain
     * @param {number} offset
     * @param {number} limit
     * @returns {Promise<Object>}
     */
    async loadNewProducts(domain, offset = 0, limit = 0) {
        const modelDomain = {
            "product.template": domain,
        };
        const modelOffset = {
            "product.template": offset,
        };
        const modelLimit = {
            "product.template": limit,
        };
        const result = await this.data.loadRecordsFromPos(
            this.data.getModelsLoadedWith("product.template"),
            modelDomain,
            modelOffset,
            modelLimit
        );
        this.productAttributesExclusion = this.computeProductAttributesExclusion(
            result["product.template.attribute.value"]
        );
        return result;
    }

    async handleUrlParams() {
        const orderPathUuid = this.router.currentScreenParams().orderUuid;
        const order = this.models["pos.order"].find((order) => order.uuid === orderPathUuid);
        if (orderPathUuid && !order) {
            try {
                await this.data.loadServerOrders([["uuid", "=", orderPathUuid]]);
            } catch (error) {
                if (!(error instanceof ConnectionLostError)) {
                    throw error;
                }
            }
            const order = this.models["pos.order"].find((order) => order.uuid === orderPathUuid);
            if (order) {
                this.setOrder(order);
            } else {
                const next = this.defaultPage;
                this.router.navigate(next.page, next.params);
            }
        } else {
            this.setOrder(order);
        }
    }

    async afterProcessServerData() {
        // Adding the not synced paid orders to the pending orders
        const paidUnsyncedOrders = this.models["pos.order"].filter((order) => order.isUnsyncedPaid);
        // Orders known by the server aren't dirty after a reload, they would be skipped by the sync
        paidUnsyncedOrders.forEach((order) => order.markDirty());
        const paidUnsyncedOrderIds = paidUnsyncedOrders.map((order) => order.id);

        if (paidUnsyncedOrderIds.length > 0) {
            this.addPendingOrder(paidUnsyncedOrderIds);
        }

        const openOrders = this.data.models["pos.order"].filter((order) => !order.finalized);
        await this.syncAllOrders();

        if (!this.config.module_pos_restaurant) {
            if (this.router.currentScreenParams().orderUuid) {
                this.selectedOrderUuid = this.router.currentScreenParams().orderUuid;
            } else {
                this.selectedOrderUuid = openOrders.length
                    ? openOrders[openOrders.length - 1].uuid
                    : null;
            }
        }

        await this.deviceSync.readDataFromServer();
    }

    get productViewMode() {
        const viewMode = this.productListView && this.ui.isSmall() ? this.productListView : "grid";
        if (viewMode === "grid") {
            return "flex-column";
        } else {
            return "flex-row-reverse justify-content-between m-1";
        }
    }
    async onProductInfoClick(productTemplate, productProduct = false) {
        if (this.productInfoOpened) {
            return;
        }
        this.productInfoOpened = true;
        try {
            const info = await this.getProductInfo(productTemplate, 1, 0, productProduct);
            this.dialog.add(
                ProductInfoPopup,
                { info: info, productTemplate: productTemplate },
                { onClose: () => (this.productInfoOpened = false) }
            );
        } catch (error) {
            this.productInfoOpened = false;
            throw error;
        }
    }
    async openConfigurator(pTemplate, opts = {}) {
        const attrById = this.models["product.attribute"].getAllBy("id");
        const attributeLines = pTemplate.attribute_line_ids.filter(
            (attr) => attr.active !== false && attr.attribute_id?.id in attrById
        );
        let attributeLinesValues = attributeLines.map((attr) => attr.product_template_value_ids);
        let variantProduct = null;
        if (opts.code || opts.presetVariant) {
            let product;
            if (opts.code) {
                product = this.models["product.product"].getBy("barcode", opts.code.base_code);
                if (!product) {
                    const productPackaging = this.models["product.uom"].getBy(
                        "barcode",
                        opts.code.base_code
                    );
                    product = productPackaging && productPackaging.product_id;
                }
                if (!product && opts.product) {
                    product = opts.product;
                }
            } else {
                product = opts.presetVariant;
            }
            variantProduct = product;

            const attrValueIds = new Set(
                product?.product_template_attribute_value_ids?.map((v) => v.id) || []
            );

            attributeLinesValues = attributeLinesValues.map((values) =>
                values[0].attribute_id.create_variant === "no_variant"
                    ? values
                    : values.filter((value) => attrValueIds.has(value.id))
            );
        }
        if (
            attributeLinesValues.some(
                (values) =>
                    values.length > 1 ||
                    values[0].is_custom ||
                    values[0].attribute_id.display_type === "multi"
            )
        ) {
            const forceVariantValue =
                opts.forceVariantValue ||
                (variantProduct ? variantProduct.product_template_attribute_value_ids : undefined);
            return await makeAwaitable(this.dialog, ProductConfiguratorPopup, {
                productTemplate: pTemplate,
                hideAlwaysVariants: opts.hideAlwaysVariants,
                forceVariantValue,
                line: opts.line,
                comboItem: opts.comboItem,
            });
        }
        return {
            attribute_value_ids: attributeLinesValues.map((values) => values[0].id),
            attribute_custom_values: [],
            // Only no_variant extras have to be carried by the line: the extras of
            // variant-creating attributes are already part of the variant lst_price.
            price_extra: attributeLinesValues
                .filter((attr) => attr[0].attribute_id.create_variant === "no_variant")
                .reduce((acc, values) => acc + values[0].price_extra, 0),
            quantity: 1,
        };
    }
    getDefaultSearchDetails() {
        let field = "RECEIPT_NUMBER";
        let term = "";
        if (this.getOrder()?.getPartner()) {
            field = "PARTNER";
            term = this.getOrder().getPartner().name;
        }
        return {
            fieldName: field,
            searchTerm: term,
        };
    }

    async setDiscountFromUI(line, val) {
        for (const comboLine of line.combo_line_ids) {
            comboLine.setDiscount(val);
        }
        line.setDiscount(val);
    }

    async setTip(tip, type = "fixed", value = false) {
        return this.setTipOnOrder(this.getOrder(), tip, type, value);
    }

    async setTipOnOrder(order, tip, type = "fixed", value = false) {
        const tipProduct = this.config.tip_product_id;
        let line = order.lines.find((line) => line.product_id.id === tipProduct.id);

        // Delete tip
        if (line && !tip) {
            line.delete();
            order.setTip(false);
        }

        // Update tip
        else if (line) {
            line.setUnitPrice(tip);
            order.setTip(tip, type, value);
        }

        // Add tip
        else if (tip) {
            const vals = {
                product_id: tipProduct,
                price_unit: tip,
                product_tmpl_id: tipProduct.product_tmpl_id,
            };
            line = await this.addLineToOrderOrCurrent(vals, order);
            order.setTip(tip, type, value);
        }
        return line;
    }

    // Keeps the addLineToCurrentOrder overrides for the order on screen
    async addLineToOrderOrCurrent(vals, order, opts = {}) {
        if (order === this.getOrder()) {
            return await this.addLineToCurrentOrder(vals, opts);
        }
        return await this.addLineToOrder(vals, order, opts, false);
    }

    getTip() {
        const currentOrder = this.getOrder();
        return {
            amount: currentOrder.tip_amount || 0,
            type: currentOrder.uiState.tip.type || "fixed",
            value: currentOrder.uiState.tip.value || 0,
        };
    }

    selectOrderLine(order, line) {
        order.selectOrderline(line);
        if (line?.isServiceFeeLine()) {
            if (order.preset_id?.service_fee_type === "fixed") {
                this.numpadMode = "quantity";
            } else {
                this.numpadMode = false;
            }
        } else {
            this.numpadMode = "quantity";
        }
    }

    autoCourseAllocation(product) {
        return null;
    }

    cleanAutoCourseAllocation(result, allocation) {}

    // This method should be called every time a product is added to an order.
    // The configure parameter is available if the orderline already contains all
    // the information without having to be calculated. For example, importing a SO.
    async addLineToCurrentOrder(vals, opts = {}, configure = true) {
        let order = this.getOrder();
        if (!order) {
            order = this.addNewOrder();
        }
        order.assertEditable();
        return await this.addLineToOrder(vals, order, opts, configure);
    }

    async addLineToOrder(vals, order, opts = {}, configure = true) {
        let merge = true;
        order.assertEditable();

        const options = {
            ...opts,
        };

        if ("price_unit" in vals) {
            merge = false;
        }

        if (typeof vals.product_tmpl_id == "number") {
            vals.product_tmpl_id = this.data.models["product.template"].get(vals.product_tmpl_id);
        }

        const productTemplate = vals.product_tmpl_id;
        const values = {
            price_type: "price_unit" in vals ? "manual" : "original",
            price_extra: 0,
            price_unit: 0,
            order_id: order,
            qty: order.preset_id?.is_return ? -1 : 1,
            tax_ids: productTemplate.taxes_id.map((tax) => ["link", tax]),
            product_id: productTemplate.product_variant_ids[0],
            ...vals,
        };

        // Handle refund constraints
        if (order.isSaleDisallowed(values, options) && !opts.force) {
            this.dialog.add(AlertDialog, {
                title: _t("Oops.."),
                body: _t("Ensure you validate the refund before taking another order."),
            });
            return;
        }

        let keepGoing = await this.handleConfigurableProduct(
            values,
            productTemplate,
            opts,
            configure
        );
        if (keepGoing === false) {
            return;
        }

        keepGoing = await this.handleComboProduct(values, order, configure, opts);
        if (keepGoing === false) {
            return;
        }

        keepGoing = await this.handleWeighableProduct(values, order, configure);
        if (keepGoing === false) {
            return;
        }

        const linesWithExtraConfigs = await this.handleOrderLineConfiguration(
            order,
            values,
            opts.code,
            vals,
            options,
            configure
        );
        if (!linesWithExtraConfigs) {
            // handleOrderLineConfiguration can return false in its overrides.
            return;
        }
        // Handle price unit
        this.handlePriceUnit(values, order, vals.price_unit);

        const line = this.data.models["pos.order.line"].create({ ...values, order_id: order });
        line.setOptions(options);
        this.selectOrderLine(order, line);
        if (configure) {
            this.numberBuffer.reset();
        }
        let selectedOrderline = order.getSelectedOrderline();
        // Merge orderline if needed
        this.tryMergeOrderline(order, line, merge, selectedOrderline);
        selectedOrderline = order.getSelectedOrderline();
        this.processOrderlineConfiguration(order, values, linesWithExtraConfigs);
        if (configure) {
            this.numberBuffer.reset();
        }
        return order.getSelectedOrderline();
    }

    processOrderlineConfiguration(order, values, extraConfig) {
        // To be overridden
        return;
    }
    async handleOrderLineConfiguration(order, values, code, vals, options, configure) {
        // To be overridden
        return {};
    }

    weighProduct() {
        return makeAwaitable(this.dialog, ScaleScreen);
    }

    async handleWeighableProduct(values, order, configure) {
        if (values.product_tmpl_id.to_weight && this.scale && configure) {
            if (values.product_tmpl_id.isScaleAvailable) {
                const decimalAccuracy = this.models["decimal.precision"].find(
                    (dp) => dp.name === "Product Unit"
                ).digits;
                const overridedValues = {};
                if (order.pricelist_id) {
                    overridedValues.pricelist = order.pricelist_id;
                }
                if (order.fiscal_position_id) {
                    overridedValues.fiscalPosition = order.fiscal_position_id;
                }
                this.scale.setProduct(
                    values.product_id,
                    decimalAccuracy,
                    values.product_id.getTaxDetails({ overridedValues }).total_included
                );
                const weight = await this.weighProduct();
                if (weight) {
                    values.qty = weight;
                } else if (weight !== null) {
                    return false;
                }
            } else {
                await values.product_tmpl_id._onScaleNotAvailable();
            }
        }

        return true;
    }

    /**
     * Try to merge the orderline with another one in the order.
     * If no orderline can be merged, select the last orderline.
     * If merge is false, do not merge the orderline.
     */
    tryMergeOrderline(order, line, merge, selectedOrderline) {
        selectedOrderline = selectedOrderline || order.getSelectedOrderline();
        let to_merge_orderline;
        for (const curLine of order.lines) {
            if (curLine.id !== line.id) {
                if (curLine.canBeMergedWith(line) && merge !== false) {
                    to_merge_orderline = curLine;
                }
            }
        }

        if (to_merge_orderline) {
            to_merge_orderline.merge(line);
            line.delete();
            this.selectOrderLine(order, to_merge_orderline);
        } else if (!selectedOrderline) {
            this.selectOrderLine(order, order.getLastOrderline());
        }
    }

    /**
     * Handle price unit for the order line.
     */
    handlePriceUnit(values, order, price_unit) {
        if (!values.product_tmpl_id.isCombo() && price_unit === undefined) {
            values.price_unit = values.product_id.getPrice(
                order.pricelist_id,
                values.qty,
                values.price_extra,
                false,
                values.product_id
            );
        }
    }

    // In case of clicking a combo product a popup will be shown to the user
    // It will return the combo prices and the selected products
    // ---
    // This actions cannot be handled inside pos_order.js or pos_order_line.js
    async handleComboProduct(values, order, configure = true, opts = {}) {
        const compleValue = (comboPrices) => {
            values.combo_line_ids = comboPrices.map((comboItem) => [
                "create",
                {
                    product_id: comboItem.combo_item_id.product_id,
                    tax_ids: comboItem.combo_item_id.product_id.taxes_id.map((tax) => [
                        "link",
                        tax,
                    ]),
                    combo_item_id: comboItem.combo_item_id,
                    price_unit: comboItem.price_unit,
                    price_type: "original",
                    order_id: order,
                    qty: comboItem.qty * values.qty,
                    attribute_value_ids: comboItem.attribute_value_ids?.map((attr) => [
                        "link",
                        attr,
                    ]),
                    custom_attribute_value_ids: Object.entries(
                        comboItem.attribute_custom_values
                    ).map(([id, cus]) => [
                        "create",
                        {
                            custom_product_template_attribute_value_id:
                                this.data.models["product.template.attribute.value"].get(id),
                            custom_value: cus,
                        },
                    ]),
                },
            ]);
        };
        if (values.product_tmpl_id.isCombo() && configure) {
            const payload =
                values?.payload && Object.keys(values?.payload).length
                    ? values.payload
                    : await makeAwaitable(this.dialog, ComboConfiguratorPopup, {
                          productTemplate: values.product_tmpl_id,
                          line: opts.line,
                      });

            if (!payload) {
                return false;
            }

            // Product template of combo should not have more than 1 variant.
            const [childLineConf, comboExtraLines] = payload;
            const comboPrices = values.product_tmpl_id.product_variant_ids[0].getComboPrice(
                childLineConf,
                comboExtraLines,
                order.pricelist_id
            );

            compleValue(comboPrices);
        } else if (!configure && opts.comboOpts) {
            compleValue(opts.comboOpts);
        }

        return true;
    }

    // In case of configurable product a popup will be shown to the user
    // We assign the payload to the current values object.
    // ---
    // This actions cannot be handled inside pos_order.js or pos_order_line.js
    handleConfigurableProduct = async (values, productTemplate, opts = {}, configure = true) => {
        if (productTemplate.isConfigurable() && configure) {
            const payload =
                values?.payload && Object.keys(values?.payload).length
                    ? values.payload
                    : await this.openConfigurator(productTemplate, {
                          ...opts,
                          product: values?.product_id,
                      });
            if (payload) {
                // Find candidate based on instantly created variants.
                const attributeValues = this.models["product.template.attribute.value"]
                    .readMany(payload.attribute_value_ids)
                    .filter((value) => value.attribute_id.create_variant !== "no_variant");

                let candidate = productTemplate.getVariantForCombination(attributeValues);

                if (!candidate && productTemplate.hasDynamicAttributes()) {
                    // Need to create the new product.
                    const result = await this.data.callRelated(
                        "product.template",
                        "create_product_variant_from_pos",
                        [productTemplate.id, payload.attribute_value_ids, this.config.id]
                    );
                    candidate = result["product.product"][0];
                }

                if (!candidate && attributeValues.length) {
                    this.dialog.add(AlertDialog, {
                        title: _t("Variant does not exist"),
                        body: _t("This option or combination of options is not available"),
                    });
                    return false;
                }

                Object.assign(values, {
                    attribute_value_ids: payload.attribute_value_ids.map((id) => [
                        "link",
                        this.models["product.template.attribute.value"].get(id),
                    ]),
                    custom_attribute_value_ids: Object.entries(payload.attribute_custom_values).map(
                        ([id, cus]) => [
                            "create",
                            {
                                custom_product_template_attribute_value_id:
                                    this.models["product.template.attribute.value"].get(id),
                                custom_value: cus,
                            },
                        ]
                    ),
                    price_extra: values.price_extra + payload.price_extra,
                    qty: payload.qty || values.qty,
                    product_id: candidate || productTemplate.product_variant_ids[0],
                });
            } else {
                return false;
            }
        } else {
            // When isConfigurable() is false, a dynamic attribute with a single value still needs
            // its variant created on the server before the order line can reference it.
            const hasSingleValueDynamic = productTemplate.attribute_line_ids.some(
                (l) =>
                    l.attribute_id.create_variant === "dynamic" &&
                    l.product_template_value_ids.length === 1
            );

            const dynamicValueIds = productTemplate.attribute_line_ids
                .filter((l) => l.attribute_id.create_variant === "dynamic")
                .flatMap((l) => l.product_template_value_ids.map((v) => v.id));
            const currentValueIds = values.product_id.product_template_attribute_value_ids.map(
                (v) => v.id
            );
            const variantAlreadyCreated = dynamicValueIds.every((id) =>
                currentValueIds.includes(id)
            );

            if (hasSingleValueDynamic && !variantAlreadyCreated) {
                const allAttributeValueIds = productTemplate.attribute_line_ids.flatMap((l) =>
                    l.product_template_value_ids.map((v) => v.id)
                );

                let candidate = productTemplate.product_variant_ids.find((variant) => {
                    const attributeIds = variant.product_template_attribute_value_ids.map(
                        (v) => v.id
                    );
                    return dynamicValueIds.every((id) => attributeIds.includes(id));
                });

                if (!candidate) {
                    const result = await this.data.callRelated(
                        "product.template",
                        "create_product_variant_from_pos",
                        [productTemplate.id, allAttributeValueIds, this.config.id]
                    );
                    candidate = result["product.product"][0];
                }

                if (candidate) {
                    values.product_id = candidate;
                }
            }

            if (values.product_id.product_template_variant_value_ids.length > 0) {
                // Verify price extra of variant products
                const priceExtra = values.product_id.product_template_variant_value_ids
                    .filter((attr) => attr.attribute_id.create_variant === "no_variant")
                    .reduce((acc, attr) => acc + attr.price_extra, 0);

                values.price_extra += priceExtra;
                if (!values.attribute_value_ids) {
                    values.attribute_value_ids = [];
                }
                values.attribute_value_ids = values.attribute_value_ids.concat(
                    values.product_id.product_template_attribute_value_ids.map((attr) => [
                        "link",
                        attr,
                    ])
                );
            }

            const singleValuesAttributes = productTemplate.attribute_line_ids.filter(
                (l) =>
                    l.product_template_value_ids.length == 1 &&
                    l.attribute_id.display_type != "multi" &&
                    !l.product_template_value_ids.some((v) => v.is_custom)
            );
            if (singleValuesAttributes.length > 0) {
                values.attribute_value_ids = (values.attribute_value_ids || []).concat(
                    singleValuesAttributes.flatMap((l) =>
                        l.product_template_value_ids.map((v) => ["link", v])
                    )
                );
            }
        }
    };

    setSelectedCategory(categoryId) {
        if (categoryId === this.selectedCategory?.id) {
            const isParentAvailable = this.rootCategories.some(
                (c) => c.id === this.selectedCategory.id
            );
            if (this.selectedCategory.parent_id && !isParentAvailable) {
                this.selectedCategory = this.selectedCategory.parent_id;
            } else {
                this.selectedCategory = this.models["pos.category"].get(0);
            }
        } else {
            this.selectedCategory = this.models["pos.category"].get(categoryId);
        }
    }

    /**
     * Remove the order passed in params from the list of orders
     * @param order
     */
    removeOrder(order, removeFromServer = true) {
        if (this.config.isShareable || removeFromServer) {
            if (order.isSynced && !order.finalized) {
                this.addPendingOrder([order.id], true);
                this.syncAllOrdersDebounced();
            }
        }

        if (!order.isSynced && order.finalized) {
            this.addPendingOrder([order.id]);
            return;
        }

        this.closeTerminalPaymentNotification(order);
        this.device.saveUnusedNumber([order]);
        return this.data.localDeleteCascade(order);
    }
    get showCashMoveButton() {
        return Boolean(this.config.cash_control && this.config._has_cash_move_perm);
    }
    createNewOrder(data = {}) {
        const fiscalPosition = this.models["account.fiscal.position"].find(
            (fp) => fp.id === this.config.default_fiscal_position_id?.id
        );

        const order = this.models["pos.order"].create({
            session_id: this.session,
            company_id: this.company,
            config_id: this.config,
            user_id: this.user,
            access_token: uuidv4(),
            ticket_code: random5Chars(),
            fiscal_position_id: fiscalPosition,
            tracking_number: "",
            sequence_number: 0,
            pos_reference: "",
            ...data,
        });

        this.setNextOrderRefs(order);
        order.setPricelist(this.config.pricelist_id);

        if (!order.partner_id) {
            order.partner_id = this.getDefaultPartnerId();
        }

        if (this.config.use_presets && !data["preset_id"] && !order.isRefund) {
            this.selectPreset(this.config.default_preset_id, order, this.shouldSelectPreset(order));
        }
        this.customerDisplay.rediscoverDisplays();

        return order;
    }
    // Meant to be overridden by pos_restaurant.
    shouldSelectPreset(order) {
        return false;
    }
    addNewOrder(data = {}) {
        if (this.getOrder()) {
            this.getOrder().updateSavedQuantity();
        }
        const order = this.createOrderIfNeeded(data);
        this.selectedOrderUuid = order.uuid;
        this.searchProductWord = "";
        this.ui.setProductScreenMobileDisplayMode("product");
        return order;
    }
    createOrderIfNeeded(data = {}) {
        return this.createNewOrder(data);
    }
    setNextOrderRefs(order) {
        const deviceIdentifier = this.device.identifier;
        this.device.removeUsedNumbers(this.models["pos.order"].getAll());
        const number = `${this.device.useNext()}`.padStart(6, "0");
        const configId = this.config.id;
        const year2Digits = DateTime.now().year.toString().slice(-2);
        const posReference = `${year2Digits}${deviceIdentifier}-${configId}-${number}`;

        order.pos_reference = posReference;
        order.tracking_number = deviceIdentifier + `${parseInt(number) % 1000}`.padStart(3, "0");
    }

    get openOrder() {
        return this.models["pos.order"].find((o) => o.state === "draft") || this.addNewOrder();
    }
    getDefaultPartnerId() {
        return null;
    }
    getEmptyOrder(data = {}) {
        const defaultPartnerId = this.getDefaultPartnerId();
        const emptyOrders = this.models["pos.order"].filter(
            (order) =>
                order.isEmptyOrder() &&
                !order.finalized &&
                !order.isSynced &&
                (!order.partner_id || order.partner_id.id === defaultPartnerId) &&
                order.pricelist_id?.id === this.config.pricelist_id?.id &&
                order.fiscal_position_id?.id === this.config.default_fiscal_position_id?.id
        );
        if (emptyOrders.length > 0) {
            Object.assign(emptyOrders[0], data);
            return emptyOrders[0];
        }
        return this.addNewOrder(data);
    }

    addPendingOrder(orderIds, remove = false) {
        if (remove) {
            for (const id of orderIds) {
                this.pendingOrder["create"].delete(id);
                this.pendingOrder["write"].delete(id);
            }

            this.pendingOrder["delete"].add(...orderIds);
            return true;
        }

        for (const id of orderIds) {
            if (typeof id === "number") {
                this.pendingOrder["write"].add(id);
            } else {
                this.pendingOrder["create"].add(id);
            }
        }

        return true;
    }

    getPendingOrder() {
        const orderToCreate = this.models["pos.order"]
            .filter(
                (order) =>
                    this.pendingOrder.create.has(order.id) && this.shouldCreatePendingOrder(order)
            )
            .filter(Boolean);
        const orderToUpdate = this.models["pos.order"]
            .readMany(Array.from(this.pendingOrder.write))
            .filter(Boolean);
        const orderToDelete = this.models["pos.order"]
            .readMany(Array.from(this.pendingOrder.delete))
            .filter(Boolean);

        return {
            orderToDelete,
            orderToCreate,
            orderToUpdate,
        };
    }

    shouldCreatePendingOrder(order) {
        return (
            order.lines.length > 0 ||
            order.payment_ids.some((p) => p.payment_method_id.type === "pay_later")
        );
    }

    getOrderIdsToDelete() {
        return [...this.pendingOrder.delete];
    }

    removePendingOrder(order) {
        this.pendingOrder["create"].delete(order.uuid);
        this.pendingOrder["write"].delete(order.id);
        this.pendingOrder["delete"].delete(order.id);
        return true;
    }

    clearPendingOrder() {
        this.pendingOrder = {
            create: new Set(),
            write: new Set(),
            delete: new Set(),
        };
    }

    getSyncAllOrdersContext(orders, options = {}) {
        return {
            config_id: this.config.id,
            device_identifier: this.device.identifier,
            current_order_uuid: this.getOrder()?.uuid,
            ...(options.context || {}),
        };
    }

    async preSyncAllOrders(orders) {
        // Prices are computed on the fly on the pos.order and pos.order.line model
        // we need to set them before sending the orders to the backend
        for (const order of orders) {
            order.setOrderPrices();
        }
    }

    async postSyncAllOrders(orders) {}
    async syncAllOrders(options = {}) {
        if (this.data.network.offline) {
            if (options.throw) {
                throw new ConnectionLostError();
            }

            return new ConnectionLostError();
        }

        const { orderToCreate, orderToUpdate } = this.getPendingOrder();
        const orderIdsToDelete = this.getOrderIdsToDelete();

        let orders = options.orders || [...orderToCreate, ...orderToUpdate];
        // Skip an order being deleted, unless the caller asked to sync it explicitely (`options.orders`)
        const isBackgroundSync = !options.orders;
        orders = orders.filter(
            (order) =>
                !this.syncingOrders.has(order.uuid) &&
                !(isBackgroundSync && this.deletingOrders.has(order.uuid)) &&
                (order.isDirty() || options.force)
        );

        // Delete orders first
        if (orderIdsToDelete.length > 0) {
            try {
                await this.deleteOrders([], orderIdsToDelete);
            } catch (error) {
                if (options.throw || !(error instanceof ConnectionLostError)) {
                    throw error;
                }
            }
        }

        // Allow us to force the sync of the orders In the case of
        // pos_restaurant is usefull to get unsynced orders
        // for a specific table
        if (orders.length === 0) {
            return;
        }

        // We are now syncing orders one by one to avoid cancelling all sync
        // when one order fails, this also avoid timeout issues with a lot of orders
        let errorOccurred = false;
        const syncedOrders = [];

        for (const order of orders) {
            const context = this.getSyncAllOrdersContext([order], options);
            await this.preSyncAllOrders([order]);
            this.syncingOrders.add(order.uuid);

            try {
                const serialized = order.serializeForORM({ keepCommands: true });
                const data = await this.data.call("pos.order", "sync_from_ui", [[serialized]], {
                    context,
                });
                order.serializeForORM();
                const missingRecords = await this.data.missingRecursive(data);
                const newData = this.models.loadConnectedData(missingRecords);

                logPosMessage(
                    "Store",
                    "syncAllOrders",
                    `Successfully synced orders (${orders.length})`,
                    CONSOLE_COLOR,
                    [newData]
                );

                for (const line of newData["pos.order.line"]) {
                    const refundedOrderLine = line.refunded_orderline_id;

                    if (refundedOrderLine && ["paid", "done"].includes(line.order_id.state)) {
                        const order = refundedOrderLine.order_id;
                        if (order) {
                            delete order.uiState?.lineToRefund[refundedOrderLine.uuid];
                        }
                    }
                }

                this.device.removeUsedNumbers(newData["pos.order"]);
                await this.postSyncAllOrders(newData["pos.order"]);
                this.removePendingOrder(order);
                syncedOrders.push(...newData["pos.order"]);
            } catch (error) {
                if (options.throw) {
                    throw error;
                }

                if (error instanceof ConnectionLostError) {
                    this.addPendingOrder([order.id]);
                    logPosMessage(
                        "Store",
                        "syncAllOrders",
                        "Offline mode active, order will be synced later",
                        CONSOLE_COLOR
                    );
                } else {
                    errorOccurred = true;
                }
            } finally {
                orders.forEach((order) => this.syncingOrders.delete(order.uuid));
            }
        }

        if (errorOccurred) {
            // In that case we assume the order data isn't valid anymore, so we
            // try to read data from server, to be sure to have the latest state
            // the order can be deleted from the server side during the sync_from_ui call
            this.deviceSync.readDataFromServer();
        }
        return syncedOrders;
    }

    pushSingleOrder(order) {
        return this.pushOrderMutex.exec(() => this.syncAllOrders(order));
    }

    async pay() {
        const currentOrder = this.getOrder();

        if (!currentOrder.canPay()) {
            return;
        }
        this.ui.setProductScreenMobileDisplayMode("product");
        this.navigate("PaymentScreen", {
            orderUuid: this.selectedOrderUuid,
        });
    }
    async getServerOrders() {
        await this.syncAllOrders();
        return await this.data.loadServerOrders(this.getServerOrdersDomain().toList());
    }
    getServerOrdersDomain() {
        return new Domain([
            ["config_id", "in", [...this.config.raw.trusted_config_ids, this.config.id]],
            ["state", "=", "draft"],
        ]);
    }
    getScannedOrderUuid(code) {
        if (!/^https?:\/\//.test(code || "")) {
            return null;
        }
        const params = new URL(code).searchParams;
        return params.get("oscan_order") === "true" ? params.get("order_uuid") : null;
    }
    async loadScannedOrder(uuid) {
        try {
            // Always try to fetch the order from the server first in case of
            // modification on another device.
            const [order] = await this.data.loadServerOrders([
                ["uuid", "=", uuid],
                ["config_id", "in", [...this.config.raw.trusted_config_ids, this.config.id]],
            ]);
            return order;
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                // If the connection is lost, try to get the order from the local cache.
                const order = this.models["pos.order"].getBy("uuid", uuid);
                if (order) {
                    return order;
                }
            }

            throw error;
        }
    }
    async getProductInfo(productTemplate, quantity, priceExtra = 0, productProduct = false) {
        const order = this.getOrder();
        // check back-end method `get_product_info_pos` to see what it returns
        // We do this so it's easier to override the value returned and use it in the component template later
        const productInfo = await this.data.call(
            "product.template",
            "get_product_info_pos",
            [
                [productTemplate?.id],
                productTemplate.getPrice(order.pricelist_id, quantity, priceExtra, false),
                quantity,
                this.config.id,
                productProduct?.id,
            ],
            { context: { fiscal_position_id: order.fiscal_position_id?.id ?? false } }
        );

        let productTaxDetails = null;
        if (productTemplate.type === "combo") {
            productTaxDetails = productTemplate.getComboTaxDetails({
                overridedValues: {
                    pricelist: order.pricelist_id,
                    fiscalPosition: order.fiscal_position_id,
                },
            });
        } else {
            productTaxDetails = productTemplate.getTaxDetails({
                overridedValues: {
                    pricelist: order.pricelist_id,
                    fiscalPosition: order.fiscal_position_id,
                },
            });
        }

        const priceWithoutTax = productTaxDetails.total_excluded;
        const margin = priceWithoutTax - productTemplate.standard_price;
        const orderPriceWithoutTax = order.priceExcl;
        const orderCost = order.getTotalCost();
        const orderMargin = orderPriceWithoutTax - orderCost;
        const orderTaxTotalCurrency = this.formatCurrency(
            order.prices.taxDetails.order_sign * order.prices.taxDetails.tax_amount_currency
        );
        const orderPriceWithTaxCurrency = this.formatCurrency(
            order.prices.taxDetails.order_sign * order.prices.taxDetails.total_amount_currency
        );
        const taxAmount = this.formatCurrency(
            productTaxDetails.taxes_data.reduce((sum, d) => sum + d.tax_amount_currency, 0)
        );
        const taxes = order.fiscal_position_id
            ? order.fiscal_position_id.getTaxesAfterFiscalPosition(productTemplate.taxes_id)
            : productTemplate.taxes_id;
        const taxName = taxes.map((t) => t.name)?.join(", ");

        const costCurrency = this.formatCurrency(productTemplate.standard_price);
        const marginCurrency = this.formatCurrency(margin);
        const marginPercent = priceWithoutTax
            ? Math.round((margin / priceWithoutTax) * 10000) / 100
            : 0;
        const orderPriceWithoutTaxCurrency = this.formatCurrency(orderPriceWithoutTax);
        const orderCostCurrency = this.formatCurrency(orderCost);
        const orderMarginCurrency = this.formatCurrency(orderMargin);
        const orderMarginPercent = orderPriceWithoutTax
            ? Math.round((orderMargin / orderPriceWithoutTax) * 10000) / 100
            : 0;
        return {
            costCurrency,
            marginCurrency,
            marginPercent,
            taxAmount,
            taxName,
            orderPriceWithoutTaxCurrency,
            orderCostCurrency,
            orderMarginCurrency,
            orderMarginPercent,
            orderTaxTotalCurrency,
            orderPriceWithTaxCurrency,
            productInfo,
            productTaxDetails,
        };
    }
    async getClosePosInfo() {
        return await this.data.call("pos.session", "get_closing_control_data", [[this.session.id]]);
    }
    // return the current order
    getOrder() {
        if (!this.selectedOrderUuid) {
            return undefined;
        }

        return this.models["pos.order"].getBy("uuid", this.selectedOrderUuid);
    }

    // change the current order
    setOrder(order) {
        if (this.getOrder()) {
            this.getOrder().updateSavedQuantity();
        }
        this.selectedOrderUuid = order?.uuid;
    }

    // return the list of unpaid orders
    getOpenOrders() {
        return this.models["pos.order"].filter((o) => !o.finalized);
    }

    get disableForSelfOrder() {
        return this.getOrder()?.isSelfOrder;
    }

    // To be used in the context of closing the POS
    // Saves the order locally and try to send it to the backend.
    // If there is an error show a popup
    async pushOrdersWithClosingPopup(opts = {}) {
        try {
            await this.syncAllOrders(opts);
            return true;
        } catch (error) {
            logPosMessage(
                "Store",
                "pushOrdersWithClosingPopup",
                "Some orders could not be submitted to the server",
                CONSOLE_COLOR,
                [error]
            );
            const reason = this.failed
                ? _t(
                      "Some orders could not be submitted to " +
                          "the server due to configuration errors. " +
                          "You can exit the Point of Sale, but do " +
                          "not close the session before the issue " +
                          "has been resolved."
                  )
                : _t(
                      "Some orders could not be submitted to " +
                          "the server due to internet connection issues. " +
                          "You can exit the Point of Sale, but do " +
                          "not close the session before the issue " +
                          "has been resolved."
                  );
            await ask(this.dialog, {
                title: _t("Offline Orders"),
                body: reason,
            });
            return false;
        }
    }

    getPendingPaymentLine(provider) {
        for (const order of this.models["pos.order"].getAll()) {
            const paymentLine = order.payment_ids.find(
                (paymentLine) =>
                    paymentLine.payment_provider === provider &&
                    !paymentLine.isDone() &&
                    paymentLine.getPaymentStatus() !== "retry"
            );
            if (paymentLine) {
                return paymentLine;
            }
        }
    }

    get linesToRefund() {
        return this.models["pos.order"].reduce((acc, order) => {
            acc.push(...Object.values(order.uiState.lineToRefund));
            return acc;
        }, []);
    }

    isProductQtyZero(qty) {
        const ProductUnit = this.models["decimal.precision"].find(
            (dp) => dp.name === "Product Unit"
        );
        return ProductUnit.isZero(qty);
    }

    disallowLineQuantityChange() {
        return false;
    }

    restrictLineDiscountChange() {
        return false;
    }

    restrictLinePriceChange() {
        return false;
    }

    async logEmployeeMessage(action, message) {
        await this.data.call(
            "pos.session",
            "log_partner_message",
            [this.session.id, this.user.partner_id.id, action, message],
            {},
            true
        );
    }
    get printOptions() {
        return { webPrintFallback: true };
    }

    get canSendReceipt() {
        return true;
    }

    // Now the printer should work in PoS without restaurant
    async sendOrderInPreparation(order, opts = {}) {
        let isPrinted = false;
        try {
            this.syncingOrders.add(order.uuid);
            if (this.config.printerCategories.size && !opts.byPassPrint) {
                try {
                    isPrinted = await this.ticketPrinter.printOrderChanges({ order, opts });
                } catch (e) {
                    logPosMessage(
                        "Store",
                        "sendOrderInPreparation",
                        "Failed in printing the changes in the order",
                        CONSOLE_COLOR,
                        [e]
                    );
                }
            }
            order.updateLastOrderChange(opts);
        } finally {
            this.syncingOrders.delete(order.uuid);
        }
        // Ensure that other devices are aware of the changes
        // Otherwise several devices can print the same changes
        // We need to check if a preparation display is configured to avoid unnecessary sync
        if (isPrinted && !this.models["pos.prep.display"]?.length) {
            await this.syncAllOrders({ orders: [order] });
        }
    }
    async checkPreparationStateAndSentOrderInPreparation(order, opts = {}) {
        if (!order.isSynced) {
            return this.sendOrderInPreparation(order, opts);
        }

        try {
            this.syncingOrders.add(order.uuid);
            const [{ write_date }] = await this.data.read("pos.order", [order.id], ["write_date"]);
            const lastServerDate = DateTime.fromSQL(write_date).toUTC();
            const lastLocalDate = DateTime.fromSQL(order.raw.write_date).toUTC();

            if (lastServerDate.isValid && lastServerDate.ts != lastLocalDate.ts) {
                await this.syncAllOrders({ orders: [order] });
            }
        } finally {
            this.syncingOrders.delete(order.uuid);
        }
        // Will not sent duplicated changes due to above check, and will
        // ensure the order is in preparation if not already
        return this.sendOrderInPreparation(order, opts);
    }

    async sendOrderInPreparationUpdateLastChange(o, opts) {
        if (this.data.network.offline) {
            this.data.network.warningTriggered = false;
            throw new ConnectionLostError();
        }
        await this.checkPreparationStateAndSentOrderInPreparation(o, opts);
    }

    isOrderDeleting(order, notify = true) {
        const isDeleting = !!order && this.deletingOrders.has(order.uuid);
        if (isDeleting && notify) {
            this.notification.add(_t("This order is being cancelled, please wait a moment."));
        }
        return isDeleting;
    }

    isOrderSyncing(order, notify = true) {
        // An order being deleted is considered as syncing
        if (this.isOrderDeleting(order, notify)) {
            return true;
        }
        const isSyncing = !!order && this.syncingOrders.has(order?.uuid);
        if (isSyncing && notify) {
            this.notification.add(
                _t("This order is currently syncing, please wait a moment before loading it.")
            );
        }
        return isSyncing;
    }

    editPartnerContext(partner) {
        const context = {};
        if (this.partnerSearchContext) {
            const isPhoneNumber = /^\+?[()\d\s-.]{8,18}$/.test(
                this.partnerSearchContext.replace(/[+\s().-]/g, "")
            );
            if (isPhoneNumber) {
                context.default_phone = this.partnerSearchContext;
                context.default_focus = "phone";
            } else {
                context.default_name = this.partnerSearchContext;
                context.default_focus = "name";
            }
        }
        return context;
    }
    /**
     * @param {import("@point_of_sale/app/models/res_partner").ResPartner?} partner leave undefined to create a new partner
     */
    async editPartner(partner) {
        const record = await makeActionAwaitable(
            this.action,
            await this.data.call("res.partner", "action_open_partner_view", [partner?.id]),
            {
                props: { resId: partner?.id },
                additionalContext: this.editPartnerContext(),
            }
        );
        const newPartner = await this.data.read("res.partner", record.config.resIds);
        return newPartner[0];
    }
    /**
     * @param {import("@point_of_sale/app/models/product_product").ProductProduct?} product leave undefined to create a new product
     */
    async editProduct(product) {
        const orderContainsProduct = product && this.orderContainsProduct(product);
        const defaultCategoryId =
            !product &&
            (this.selectedCategory?.id || this.config.iface_available_categ_ids?.[0]?.id);
        this.action.doAction(
            product
                ? "point_of_sale.product_template_action_edit_pos"
                : "point_of_sale.product_template_action_add_pos",
            {
                props: {
                    resId: product?.id,
                    buttonDialogTemplate: "point_of_sale.ProductQuickCreateDialogButtons",
                    onSave: async (record, params) => {
                        await this.loadNewProducts([["id", "=", record.evalContext.id]]);
                        if (this.selectedCategory?.id && !this.productsToDisplay.length) {
                            this.setSelectedCategory(0);
                        }
                        this.action.doAction({
                            type: "ir.actions.act_window_close",
                        });
                        if (params?.saveAndNew) {
                            this.editProduct();
                        }
                    },
                },
                additionalContext: {
                    taxes_readonly: orderContainsProduct,
                    pos_session_id: this.session.id,
                    is_pos_product_action: true,
                    is_pos_product_quick_create: !product,
                    ...(defaultCategoryId ? { default_pos_categ_ids: [defaultCategoryId] } : {}),
                },
            }
        );
    }
    orderContainsProduct(product) {
        const lines = this.getOpenOrders().flatMap((o) => o.lines);
        return lines.some((l) => l.product_id.product_tmpl_id.id === product.id);
    }
    async loadSampleData() {
        const [isPosManager, isAdmin] = await Promise.all([
            user.hasGroup("point_of_sale.group_pos_manager"),
            user.hasGroup("base.group_system"),
        ]);

        if (!(isPosManager && isAdmin)) {
            this.dialog.add(AlertDialog, {
                title: _t("Access Denied"),
                body: _t("It seems like you don't have enough rights to load data."),
            });
            return;
        }
        await this.data.call("pos.config", "load_demo_data", [[this.config.id]]);
        await this.reloadData();
    }

    editPayment(order) {
        this.setOrder(order);
        this.navigate("PaymentScreen", {
            orderUuid: order.uuid,
        });
    }
    showOrderDetails(order, props = {}) {
        this.dialog.add(OrderDetailsDialog, {
            order: order,
            editPayment: () => {
                this.dialog.closeAll();
                this.editPayment(order);
            },
            ...props,
        });
    }
    canEditPayment(order) {
        return !this.config.autoPrint && order.nb_print === 0 && order.state === "paid";
    }
    openFinalizedOrders() {
        const order = this.getOrder();
        const partner = order.getPartner();
        const searchDetails = partner ? { fieldName: "PARTNER", searchTerm: partner.name } : {};
        return this.navigate("TicketScreen", {
            stateOverride: {
                filter: "SYNCED",
                search: searchDetails,
                destinationOrder: order,
            },
        });
    }
    async closePos() {
        this.accessRight.resetCashier();
        // If pos is not properly loaded, we just go back to /web without
        // doing anything in the order data.
        if (!this) {
            this.redirectToBackend();
        }

        if (this.session.state === "opening_control") {
            try {
                await this.data.call("pos.session", "delete_opening_control_session", [
                    this.session.id,
                ]);
            } catch (error) {
                if (error instanceof RPCError) {
                    // If the error is an RPC error, it should be "You can only cancel a session that is in opening control state and has no orders."
                    // In this case, we still go to the backend without deleting the session.
                    logPosMessage(
                        "Store",
                        "closePos",
                        "Failed to delete opening control session, redirecting to backend",
                        CONSOLE_COLOR,
                        [error]
                    );
                } else {
                    throw error;
                }
            } finally {
                this.redirectToBackend();
            }
        }

        // If there are orders in the db left unsynced, we try to sync.
        const syncSuccess = await this.pushOrdersWithClosingPopup();
        if (syncSuccess) {
            this.redirectToBackend();
        }
    }
    async selectPricelist(pricelist) {
        await this.getOrder().setPricelist(pricelist);
    }
    async openPresetTiming(order = this.getOrder()) {
        const data = await makeAwaitable(this.dialog, PresetSlotsPopup);
        if (data) {
            if (order.preset_id.id != data.presetId) {
                await this.selectPreset(this.models["pos.preset"].get(data.presetId));
            }

            order.preset_time = data.slot.datetime;
            if (data.slot.datetime > DateTime.now()) {
                this.addPendingOrder([order.id]);
                await this.syncAllOrders({ orders: [order] });
            }
        }
    }
    async handleSelectNamePreset(order) {
        if (!order.partner_id) {
            const partner = await this.selectPartner();
            if (!partner) {
                return;
            }
        }
    }
    async selectPreset(preset = false, order = this.getOrder(), presetSelection = false) {
        if (!preset || presetSelection) {
            const selectionList = this.config.available_preset_ids.map((preset) => ({
                id: preset.id,
                label: preset.name,
                isSelected: order.preset_id && preset.id === order.preset_id.id,
                item: preset,
                color: preset.color,
            }));

            if (selectionList.length <= 1) {
                return;
            }

            preset =
                selectionList.length === 2 && !presetSelection
                    ? selectionList.find((preset) => !preset.isSelected).item
                    : await makeAwaitable(this.dialog, SelectionPopup, {
                          title: _t("Select preset"),
                          list: selectionList,
                          size: "md",
                          bodyClass: "pb-4",
                      });
            // Keep the existing preset if the user cancels the selection popup.
            if (!preset && order.preset_id) {
                return;
            }
        }
        preset ??= this.config.default_preset_id;
        order.setPreset(preset);

        if (preset.needsPartner) {
            const partner = order.partner_id || (await this.selectPartner(order));
            if (!partner) {
                return;
            }
            if (!(partner.street || partner.street2)) {
                this.notification.add(_t("Customer address is required"), { type: "warning" });
                await this.editPartner(partner);
                if (!(partner.street || partner.street2)) {
                    return;
                }
            }
        }

        if (preset.identification === "name") {
            await this.handleSelectNamePreset(order);
            // re-set the order in case an order was selected from the current orders list in the EditOrderNamePopup
            order = this.getOrder();
        }

        if (preset.use_timing && !order.preset_time) {
            await this.openPresetTiming(order);
            if (!order.preset_time) {
                await this.syncPresetSlotAvaibility(preset);
                order.preset_time = preset.nextSlot?.datetime || false;
            }
        } else if (!preset.use_timing) {
            order.preset_time = false;
        }
    }
    async syncPresetSlotAvaibility(preset) {
        try {
            const result = await this.data.call("pos.preset", "get_available_slots", [preset.id]);
            preset.computeAvailabilities(result.usage_utc);
        } catch {
            // Compute locally if the server is not reachable
            preset.computeAvailabilities();
        }
    }
    // There for override to do something before adding partner to current order from partner list
    setPartnerToCurrentOrder(partner) {
        this.getOrder().setPartner(partner);
    }
    async selectPartner(currentOrder = this.getOrder()) {
        // FIXME, find order to refund when we are in the ticketscreen.
        if (!currentOrder) {
            return false;
        }
        const currentPartner = currentOrder.getPartner();
        if (currentPartner && currentOrder.getHasRefundLines()) {
            this.dialog.add(AlertDialog, {
                title: _t("Can't change customer"),
                body: _t(
                    "This order already has refund lines for %s. We can't change the customer associated to it. Create a new order for the new customer.",
                    currentPartner.name
                ),
            });
            return currentPartner;
        }
        const payload = await makeAwaitable(this.dialog, PartnerList, {
            partner: currentPartner,
        });

        if (payload === undefined) {
            return currentPartner;
        }

        this.setPartnerToCurrentOrder(payload || false);

        return payload;
    }

    openOpeningControl() {
        if (this.shouldShowOpeningControl()) {
            this.dialog.add(
                OpeningControlPopup,
                {},
                {
                    onClose: () => {
                        if (
                            this.session.state !== "opened" &&
                            this.router.currentScreen() === "ProductScreen"
                        ) {
                            this.closePos();
                        }
                    },
                }
            );
        }
    }
    shouldShowOpeningControl() {
        return this.session.state == "opening_control";
    }

    /**
     * Close other tabs that contain the same pos session.
     */
    closeOtherTabs() {
        localStorage["message"] = "";
        localStorage["message"] = JSON.stringify({
            message: "close_tabs",
            session: this.session.id,
        });

        window.addEventListener(
            "storage",
            (event) => {
                if (event.key === "message" && event.newValue) {
                    const msg = JSON.parse(event.newValue);
                    if (msg.message === "close_tabs" && msg.session == this.session.id) {
                        logPosMessage(
                            "Store",
                            "editLots",
                            "POS / Session opened in another window. EXITING POS",
                            CONSOLE_COLOR
                        );
                        this.closePos();
                    }
                }
            },
            false
        );
    }

    showBackButton() {
        return (
            this.ui.isSmall() &&
            this.numpadMode !== "table" &&
            (this.router.currentScreen() !== "ProductScreen" || this.ui.isProductScreenOnCart)
        );
    }
    async onClickBackButton() {
        if (this.router.currentScreen() === "TicketScreen") {
            if (this.ui.isTicketScreenOnOrder) {
                const next = this.defaultPage;
                this.navigate(next.page, next.params);
            } else {
                this.ui.setTicketScreenMobileDisplayMode("order");
            }
        } else if (
            this.ui.isProductScreenOnCart ||
            ["PaymentScreen", "ActionScreen"].includes(this.router.currentScreen())
        ) {
            if (this.router.currentScreen() === "ProductScreen") {
                this.getOrder().deselectOrderline();
            }

            const newState = this.router.currentScreen() === "PaymentScreen" ? "cart" : "product";
            this.ui.setProductScreenMobileDisplayMode(newState);
            this.navigate("ProductScreen", {
                orderUuid: this.getOrder().uuid,
            });
        }
    }

    showSearchButton() {
        if (this.router.currentScreen() === "ProductScreen") {
            return this.ui.isSmall() ? this.ui.isProductScreenOnProduct : true;
        }
        return false;
    }

    getQRCodeValueContext(_payment) {
        return {};
    }

    async showQR(payment) {
        if (this.currency.isZero(payment.amount)) {
            this.notification.add(_t("Can't create a QR for a zero amount"), { type: "warning" });
            return false;
        }
        payment.setPaymentStatus("waiting");
        let qrCodeValue;
        try {
            qrCodeValue = await this.data.call(
                "pos.payment.method",
                "get_qr_code_value",
                [
                    [payment.payment_method_id.id],
                    payment.amount,
                    payment.pos_order_id.name + " " + payment.pos_order_id.tracking_number,
                    "",
                    this.currency.id,
                    payment.pos_order_id.partner_id?.id,
                ],
                { context: this.getQRCodeValueContext(payment) }
            );
        } catch (error) {
            qrCodeValue = payment.payment_method_id.default_qr;
            if (!qrCodeValue) {
                let message;
                if (error instanceof ConnectionLostError) {
                    message = _t(
                        "Connection to the server has been lost. Please check your internet connection."
                    );
                } else {
                    message = error.data.message;
                }
                this.dialog.add(AlertDialog, {
                    title: _t("Failure to generate Payment QR Code"),
                    body: message,
                });
                return false;
            }
        }
        payment.qr_code = generateQRCodeDataUrl(qrCodeValue, { useThemeQr: true });
        return await ask(this.dialog, payment.getQrPopupProps(), {}, QRPopup).then((result) => {
            payment.qr_code = false;
            return result;
        });
    }

    displayQrCode(paymentline) {
        if (!paymentline.qr_code) {
            return;
        }
        this.closeQrCode();
        const closer = this.dialog.add(QRPopup, {
            ...paymentline.getQrPopupProps(),
            close: () => {},
            cancelLabel: _t("Close"),
        });

        this.qrCode = { paymentline, closer };
    }

    closeQrCode() {
        if (this.qrCode?.closer) {
            this.qrCode.closer();
            this.qrCode = null;
        }
    }

    redirectToBackend() {
        window.location = "/odoo/action-point_of_sale.action_client_pos_menu";
    }

    getExcludedProductIds() {
        return [
            this.config.tip_product_id?.product_tmpl_id?.id,
            ...this.models["product.product"]
                .filter((p) => p._is_pos_special_product)
                .map((p) => p.product_tmpl_id?.id),
        ].filter(Boolean);
    }

    areAllProductsSpecial(products) {
        const specialDisplayProductIds = this.config._pos_special_display_products_ids || [];
        return (
            specialDisplayProductIds.length >= products.length &&
            products.every((product) => specialDisplayProductIds.includes(product.id))
        );
    }

    orderProductBySequenceAndFav(products) {
        const searchWord = this.searchProductWord.trim();
        const isSearchByWord = searchWord !== "";
        return isSearchByWord
            ? products.sort((a, b) => b.is_favorite - a.is_favorite)
            : products.sort(compareProductsByFavoriteAndSequence);
    }

    get productsToDisplay() {
        const searchWord = this.searchProductWord.trim();
        let recordIterator;
        const isSearchByWord = searchWord !== "";

        const productTemplateModel = this.models["product.template"].toRaw();
        if (isSearchByWord) {
            if (!this._searchTriggered) {
                this.setSelectedCategory(0);
                this._searchTriggered = true;
            }
            recordIterator = this.getProductsBySearchWord(
                searchWord,
                this.selectedCategory?.id
                    ? this.selectedCategory.associatedProducts.values()
                    : productTemplateModel.getIterator()
            );
        } else {
            this._searchTriggered = false;
            if (this.selectedCategory?.id) {
                recordIterator = this.selectedCategory.associatedProducts;
            } else {
                recordIterator = productTemplateModel.getIterator();
            }
        }

        const filteredList = this.filterExcludedProducts(recordIterator);

        if (
            !isSearchByWord &&
            !this.selectedCategory?.id &&
            this.areAllProductsSpecial(filteredList)
        ) {
            return [];
        }

        return this.orderProductBySequenceAndFav(filteredList);
    }

    filterExcludedProducts(products) {
        const filteredList = [];
        const excludedProductIds = new Set(this.getExcludedProductIds());
        const availableCateg = new Set(
            (this.config.iface_available_categ_ids || []).map((c) => c.id)
        );
        for (const p of products) {
            if (filteredList.length >= 100) {
                break;
            }

            if (excludedProductIds.has(p.id) || !p.canBeDisplayed) {
                continue;
            }

            if (this.isProductExcludedByCategory(p, availableCateg)) {
                continue;
            }

            filteredList.push(p);
        }
        return filteredList;
    }

    isProductExcludedByCategory(product, availableCateg) {
        return (
            availableCateg.size &&
            !this.config._pos_special_display_products_ids?.includes(product.id) &&
            !product.pos_categ_ids.some((c) => availableCateg.has(c.id))
        );
    }

    get productToDisplayByCateg() {
        const sortedProducts = this.productsToDisplay;
        if (!this.config.iface_group_by_categ) {
            return sortedProducts.length ? [["0", sortedProducts]] : [];
        }

        const results = [];
        const searchWord = this.searchProductWord.trim();
        const byCateg = this.models["product.template"].toRaw().getAllBy("pos_categ_ids");
        const topCategories = this.selectedCategory
            ? [this.selectedCategory]
            : this.models["pos.category"].filter((c) => !c.parent_id).sort(compareCategories);
        const selectedCategoryIds = topCategories.flatMap((c) =>
            c.getAllChildren().map((child) => child.id)
        );

        if (!this.selectedCategory) {
            // In case of no category selected, we want to display products without category in
            // a "Without category" category at the end of the list.
            // We use the default sortedProducts order to keep the same order as in the non
            // group by category mode.
            const productWithoutCategory = sortedProducts.filter((p) => !p.pos_categ_ids.length);
            byCateg["0"] = productWithoutCategory;
            selectedCategoryIds.push("0");
        }

        for (const catId of selectedCategoryIds) {
            const products = byCateg[catId] || [];

            let filtered = searchWord
                ? this.getProductsBySearchWord(searchWord, products)
                : products;

            // Its advised to not use group by categ with too much products in differents
            // categories, but in case of we end up with too much products, we slice them in
            // group of 100 to avoid freezing the browser tab.
            // We cannot just slice the products to display and keep the same category, because
            // we want to avoid having categories with only few products displayed and others
            // with a lot of products not displayed.
            filtered = this.orderProductBySequenceAndFav(filtered);
            filtered = this.filterExcludedProducts(filtered);

            if (filtered.length) {
                results.push([catId, filtered]);
            }
        }

        return results;
    }

    getProductsBySearchWord(searchWord, products) {
        const query = normalize(searchWord);
        const matches = [];

        for (const product of products) {
            const searchStr = product.searchString;

            if (searchStr.includes(query)) {
                const normName = product.normalizedName;
                matches.push({
                    product: product,
                    index: normName.indexOf(query),
                    name: normName,
                });
            }
        }

        matches.sort(
            (a, b) =>
                (a.index === -1) - (b.index === -1) ||
                a.index - b.index ||
                (a.name == b.name ? 0 : a.name > b.name ? 1 : -1)
        );

        return matches.map((m) => m.product);
    }
    getPaymentMethodFmtAmount(pm, order) {
        const amount = order.getDefaultAmountDueToPayIn(pm);
        const fmtAmount = this.formatCurrency(amount);

        if (!this.currency.isPositive(amount) || !this.config.cash_rounding) {
            return;
        }
        if (!this.config.only_round_cash_method || pm.type === "cash") {
            return fmtAmount;
        }
    }
    getDate(date) {
        const todayTs = DateTime.now().startOf("day").ts;
        if (date.toLocal().startOf("day").ts === todayTs) {
            return _t("Today");
        } else {
            return formatDate(date);
        }
    }
    getTime(date) {
        return getTimeUtil(date);
    }

    async isSessionDeleted() {
        return (
            (await this.data.orm.searchCount("pos.session", [["id", "=", this.session.id]])) === 0
        );
    }

    async reloadIfSessionDeleted(error) {
        if (
            error instanceof RPCError &&
            error.data.name === "odoo.exceptions.MissingError" &&
            (await this.isSessionDeleted())
        ) {
            return location.reload();
        }
        throw error;
    }

    // -------- Order Validation -------- //
    getValidationOrderOptions(args = {}) {
        const { order = this.getOrder() } = args;
        const opts = { pos: this, orderUuid: order.uuid };

        // Fast payment should be applied in the following cases:
        // 1. When there are no existing payment lines, but a payment method is configured.
        // 2. When the customer's due has been settled (i.e., a negative payment entry exists).
        //    In this case, the negative payment line is present in `paymentLines` but not shown in the UI,
        //    so `fastPayment` should still be triggered by passing `opts`.
        const paymentLines = order.payment_ids;
        if (
            !paymentLines.length ||
            (!order.is_refund &&
                paymentLines.length === 1 &&
                paymentLines[0].payment_method_id.type === "pay_later" &&
                this.currency.isNegative(paymentLines[0].amount))
        ) {
            opts.fastPaymentMethod = this.configFastPaymentMethod[0];
        }
        return opts;
    }

    async validateOrder(args = {}) {
        const { order = this.getOrder(), isForceValidate = false } = args;
        const validationOptions = this.getValidationOrderOptions({ order });
        const validation = new OrderPaymentValidation(validationOptions);
        return await validation.validateOrder(isForceValidate);
    }

    async autoValidateOrder(args = {}) {
        const { order = this.getOrder() } = args;
        if (
            order.toBeValidate() &&
            this.config.auto_validate_electronic_payment &&
            !order.isRefundInProcess()
        ) {
            return await this.validateOrder({ ...args, order });
        }
        return false;
    }

    isOrderDisplayed(order) {
        return this.router.currentScreenParams()?.orderUuid === order.uuid;
    }

    async sendPaymentRequest(line) {
        const order = line.pos_order_id;
        const paymentMethod = line.payment_method_id;
        const { status: canSend, message } = paymentMethod.getPaymentInterfaceStates({
            order,
            paymentline: line,
        });

        if (!canSend) {
            this.dialog.add(AlertDialog, { title: _t("Oh snap !"), body: _t(message) });
            return;
        }

        this.numberBuffer.capture();
        this.closeTerminalPaymentNotification(order);
        order.uiState.terminalPaymentError = false;
        let isPaymentSuccessful = false;
        try {
            if (paymentMethod.useBankQrCode) {
                const resp = await this.showQR(line);
                isPaymentSuccessful = line.handlePaymentResponse(resp);
            } else {
                isPaymentSuccessful = await line.pay();
            }
        } catch (error) {
            if (this.isOrderDisplayed(order)) {
                throw error;
            }
            order.uiState.terminalPaymentError ||= error.data?.message || error.message;
        }
        // e.g. QR code payments, confirmed later by a webhook, or an order validated with
        // "Force done" in the meantime
        if (line.isProcessing() || order.finalized) {
            return;
        }
        await this.handleTerminalPaymentResult(order, isPaymentSuccessful);
    }

    async handleTerminalPaymentResult(order, isPaymentSuccessful) {
        if (this.isOrderDisplayed(order)) {
            if (isPaymentSuccessful) {
                await this.autoValidateOrder({ order });
            }
            return;
        }
        if (!isPaymentSuccessful) {
            const isUnknown = order.payment_ids.some(
                (line) => line.getPaymentStatus() === "force_done"
            );
            const outcome = isUnknown
                ? _t("Payment status unknown for order %s", order.getName())
                : _t("Payment failed for order %s", order.getName());
            const reason = order.uiState.terminalPaymentError;
            this.notifyTerminalPayment(order, {
                title: reason ? outcome : undefined,
                message: reason || outcome,
                type: isUnknown ? "warning" : "danger",
                sticky: true,
            });
            return;
        }
        if (!order.toBeValidate()) {
            this.notifyTerminalPayment(order, {
                message: _t("Order %s partially paid", order.getName()),
                type: "info",
            });
            return;
        }
        await this.validateOrderInBackground(order);
    }

    async validateOrderInBackground(order) {
        const validation = new OrderPaymentValidation({
            ...this.getValidationOrderOptions({ order }),
            background: true,
        });
        this.setBackgroundPaymentState(order, "validating");
        let isValidated = false;
        try {
            isValidated = await validation.validateInBackground();
        } finally {
            this.setBackgroundPaymentState(order, isValidated && "validated");
        }
        if (!isValidated) {
            this.notifyTerminalPayment(order, {
                message: _t("Order %s paid, to validate", order.getName()),
                type: "warning",
                sticky: true,
            });
            return;
        }

        const isPrinted = validation.printResult?.successful;
        const messages = validation.backgroundMessages;
        if (validation.printResult && !isPrinted) {
            messages.push(_t("Receipt not printed"));
        }
        if (messages.length) {
            this.notifyTerminalPayment(order, {
                title: _t("Order %s paid", order.getName()),
                message: messages.join(" "),
                type: "warning",
                sticky: true,
                withOpen: !isPrinted,
            });
        } else {
            this.notifyTerminalPayment(order, {
                message: _t("Order %s paid", order.getName()),
                type: "success",
                withOpen: !isPrinted,
            });
        }
        if (isPrinted) {
            setTimeout(() => {
                if (order.uiState.backgroundPaymentState !== "validated") {
                    return;
                }
                this.setBackgroundPaymentState(order, "fading");
                setTimeout(() => {
                    if (order.uiState.backgroundPaymentState === "fading") {
                        this.setBackgroundPaymentState(order, false);
                    }
                }, 5000);
            }, 3000);
        }
    }

    setBackgroundPaymentState(order, state) {
        order.uiState.backgroundPaymentState = state;
        // A change of uiState alone does not save the order in IndexedDB
        this.data.debouncedSynchronizeLocalDataInIndexedDB();
    }

    notifyTerminalPayment(order, { title, message, type, sticky = false, withOpen = true }) {
        this.closeTerminalPaymentNotification(order);
        const buttons = withOpen
            ? [{ name: _t("Open"), onClick: () => this.openOrderFromTerminalPayment(order) }]
            : [];
        const content = title
            ? markup`<div>${title}</div><div class="small text-muted">${message}</div>`
            : message;
        const close = this.notification.add(content, {
            type,
            className: "o_pos_terminal_notification",
            sticky,
            buttons,
            onClose: () => this.terminalPaymentNotifications.delete(order.uuid),
        });
        this.terminalPaymentNotifications.set(order.uuid, close);
    }

    closeTerminalPaymentNotification(order) {
        this.terminalPaymentNotifications.get(order.uuid)?.();
    }

    openOrderFromTerminalPayment(order) {
        // A locked PoS is unlocked by the cashier first
        if (
            order.uiState.backgroundPaymentState === "validating" ||
            ["SaverScreen", "LoginScreen"].includes(this.router.currentScreen())
        ) {
            return;
        }
        this.closeTerminalPaymentNotification(order);
        if (order.uiState.backgroundPaymentState) {
            this.setBackgroundPaymentState(order, false);
            this.navigate("FeedbackScreen", { orderUuid: order.uuid });
        } else if (!order.finalized) {
            this.navigate("PaymentScreen", { orderUuid: order.uuid });
        }
        this.dialog.closeAll();
    }

    async validateOrderFast(paymentMethod) {
        const order = this.getOrder();
        if (!order.canPay()) {
            return;
        }
        if (!this.currency.isZero(order.change)) {
            await this.pay();
            return;
        }
        const validation = new OrderPaymentValidation({
            pos: this,
            orderUuid: order.uuid,
            fastPaymentMethod: paymentMethod,
        });
        if (paymentMethod.payment_method_type === "bank_qr_code") {
            const qrPaymentLines = order.payment_ids.filter(
                (l) => l.payment_method_id.id === paymentMethod.id
            );
            if (!qrPaymentLines.length) {
                return;
            }
            const line = qrPaymentLines[qrPaymentLines.length - 1];
            const resp = await this.showQR(line);
            if (!line.handlePaymentResponse(resp)) {
                order.removePaymentline(line);
                return;
            }
        }
        await validation.validateOrder(false);
    }

    clickSaveOrder() {
        const order = this.getOrder();
        const promise = this.syncAllOrders({ orders: [order] });
        this.notification.add(_t("Order saved for later"), { type: "success" });
        const newOrder = this.getEmptyOrder();
        this.setOrder(newOrder);
        this.navigate("ProductScreen", { orderUuid: newOrder.uuid });
        this.ui.setProductScreenMobileDisplayMode("product");
        if (this.config.iface_printbill) {
            this.ticketPrinter.printOrderReceipt({ order, printBillActionTriggered: true });
        }
        return promise;
    }

    getAvailableCategories() {
        const { limit_categories, iface_available_categ_ids } = this.config;
        let availableCategories = this.models["pos.category"].getAll();
        if (limit_categories && iface_available_categ_ids.length > 0) {
            availableCategories = iface_available_categ_ids;
        }
        return availableCategories;
    }

    get rootCategories() {
        const available = this.getAvailableCategories();
        const availableIds = new Set(available.map((c) => c.id));
        return available
            .filter((c) => !c.parent_id || !availableIds.has(c.parent_id.id))
            .sort(compareCategories);
    }

    async ensureRefundedOrderLoaded(order) {
        if (!order?.isRefund || order.refunded_order_id || this.data.network.offline) {
            return order;
        }

        const refundedOrderId = order.raw.refunded_order_id;
        if (!refundedOrderId) {
            return order;
        }

        try {
            await this.data.loadServerOrders([["id", "=", refundedOrderId]]);
        } catch (error) {
            logPosMessage(
                "Store",
                "ensureRefundedOrderLoaded",
                `Could not load refunded order ${refundedOrderId}`,
                CONSOLE_COLOR,
                [error]
            );
        }
        return order;
    }

    get isSelectedLineCombo() {
        return Boolean(this.getOrder()?.getSelectedOrderline()?.isPartOfCombo());
    }

    async onPrepLinesSynced(prepLinePairs) {}

    async createComboFromLines(productTmpl, combinations) {
        const order = this.getOrder();
        const prepLinePairs = [];
        const handlePreparationHistory = (srcLine, destLine, qty) => {
            const prepLines = srcLine.prep_line_ids;
            let toTransfer = qty;

            for (const prepLine of prepLines) {
                const preparedQty = prepLine.quantity - prepLine.cancelled;
                const transferredQty = Math.min(preparedQty, toTransfer);

                if (transferredQty > 0) {
                    const newPrepLine = this.models["pos.prep.line"].create({
                        prep_order_id: prepLine.prep_order_id,
                        pos_order_line_id: destLine,
                        product_id: srcLine.getProduct().id,
                        quantity: transferredQty,
                        cancelled: 0,
                        attribute_value_ids: srcLine.attribute_value_ids,
                    });
                    prepLinePairs.push([prepLine.uuid, newPrepLine.uuid]);
                    prepLine.quantity -= transferredQty;
                    toTransfer -= transferredQty;
                }

                if (toTransfer === 0) {
                    break;
                }
            }
        };

        const concernedLinesQty = {};
        combinations.forEach((items) => {
            for (const combo of Object.values(items)) {
                for (const uuid of Object.keys(combo)) {
                    const line = order.lines.find((l) => l.uuid === uuid);
                    if (!line) {
                        continue;
                    }
                    concernedLinesQty[uuid] = line.qty;
                }
            }
        });
        let comboLine = null;
        for (const [index, items] of combinations.entries()) {
            const props = {
                productTemplate: productTmpl,
                values: items,
            };
            if (combinations.length > 1) {
                props.title = productTmpl.display_name + ` ${index + 1}/${combinations.length}`;
            }
            const payload = await makeAwaitable(this.dialog, ComboConfiguratorPopup, props);
            if (!payload) {
                break;
            }

            const comboPrices = productTmpl.getComboPrice(
                payload[0],
                payload[1],
                order.pricelist_id
            );

            comboLine = await this.addLineToCurrentOrder(
                { product_tmpl_id: productTmpl },
                { comboOpts: comboPrices },
                false
            );

            const linkOldNewLines = {};
            comboLine.combo_line_ids.forEach((cl) => {
                linkOldNewLines[cl.uuid] = 0;
            });

            const oldLines = order.lines.filter((l) =>
                Object.keys(concernedLinesQty).includes(l.uuid)
            );

            for (const oldLine of oldLines) {
                const possibleLinkedComboLines = this.findComboLinesByOldLine(oldLine, comboLine);
                for (const link of possibleLinkedComboLines) {
                    if (linkOldNewLines[link.uuid] >= link.qty) {
                        continue;
                    }
                    if (link.qty >= concernedLinesQty[oldLine.uuid]) {
                        handlePreparationHistory(oldLine, link, concernedLinesQty[oldLine.uuid]);
                        linkOldNewLines[link.uuid] += concernedLinesQty[oldLine.uuid];
                        concernedLinesQty[oldLine.uuid] = 0;
                        break;
                    } else {
                        handlePreparationHistory(oldLine, link, link.qty);
                        linkOldNewLines[link.uuid] += link.qty;
                        concernedLinesQty[oldLine.uuid] -= link.qty;
                    }
                }
            }

            if (comboLine.combo_line_ids.some((cl) => cl.prep_line_ids.length)) {
                const firstChildPrepLine = comboLine.combo_line_ids.flatMap(
                    (cl) => cl.prep_line_ids
                )[0];
                const newComboParentPrepLine = this.models["pos.prep.line"].create({
                    prep_order_id: firstChildPrepLine.prep_order_id,
                    pos_order_line_id: comboLine,
                    product_id: comboLine.product_id.id,
                    quantity: comboLine.qty,
                    cancelled: 0,
                });
                prepLinePairs.push([firstChildPrepLine.uuid, newComboParentPrepLine.uuid]);
            }
        }
        let needsSync = false;
        for (const [lineUuid, newQty] of Object.entries(concernedLinesQty)) {
            const line = this.models["pos.order.line"].getBy("uuid", lineUuid);
            if (Number.isInteger(line.id)) {
                needsSync = true;
            }
            if (newQty > 0) {
                line.setQuantity(newQty);
            } else {
                line.order_id.removeOrderline(line);
            }
        }
        if (needsSync) {
            await this.syncAllOrders({ orders: [order] });
            if (prepLinePairs.length) {
                await this.onPrepLinesSynced(prepLinePairs);
            }
        }
        if (comboLine) {
            order.selectOrderline(comboLine);
        }
        return;
    }
    findComboLinesByOldLine(oldLine, comboProduct) {
        // Link future new lines to old lines for preparation history tracking
        return comboProduct.combo_line_ids.filter((cl) => {
            if (cl.product_id.id !== oldLine.product_id.id) {
                return false;
            }
            if (cl.full_product_name !== oldLine.full_product_name) {
                return false;
            }
            return true;
        });
    }
    async breakCombo(orderline) {
        if (!this.isSelectedLineCombo) {
            return;
        }
        const order = this.getOrder();
        for (const line of orderline.combo_line_ids) {
            line.combo_parent_id = false;
            line.setUnitPrice(
                line.product_id.getPrice(order.pricelist_id, line.qty, 0, false, line.product_id)
            );
        }
        const needsSync = orderline.prep_line_ids.some((pl) => Number.isInteger(pl.id));
        this.models["pos.prep.line"].deleteMany(orderline.prep_line_ids);
        order.removeOrderline(orderline, false);
        if (needsSync) {
            await this.sendOrderInPreparation(order, { byPassPrint: true });
        }
    }

    async removeSnoozesDeletedOnServer() {
        try {
            const snoozes = await this.data.searchRead("pos.snooze", [
                ["pos_config_id", "=", this.config.id],
            ]);
            const snoozedIds = new Set(snoozes.map((s) => s.id));
            const snoozeModel = this.models["pos.snooze"];
            const snoozesToDelete = snoozeModel
                .getAll()
                .filter((snooze) => !snoozedIds.has(snooze.id));
            snoozeModel.deleteMany(snoozesToDelete);
        } catch (error) {
            logPosMessage(
                "Store",
                "removeSnoozesDeletedOnServer",
                `Error reading snoozes from server: ${error.message}`,
                CONSOLE_COLOR,
                [error]
            );
        }
    }

    async canAddProductToCurrentOrder(product) {
        if (!this.getOrder().isSnoozedForOrder(product)) {
            return true;
        }
        return ask(
            this.dialog,
            {
                title: _t("Warning"),
                body: _t("You are trying to add a snoozed product. Would you like to continue?"),
                confirmLabel: _t("Continue"),
            },
            {},
            AlertDialog
        );
    }

    async initCustomerDisplay() {
        this.customerDisplay.init({
            identifier: this.device.identifier,
            configId: this.config.id,
            accessToken: this.config.access_token,
            GeneratePrinterData,
            models: this.models,
            scale: this.scale,
            bus: this.bus,
            getQrData: () => this.customerDisplayQrData,
        });
        // model-event map that should trigger a customer display update.
        const customerDisplayEventListeners = {
            "pos.order": ["create", "update"],
            "pos.order.line": ["update"],
            "pos.payment": ["update"],
        };
        for (const [model, events] of Object.entries(customerDisplayEventListeners)) {
            for (const eventName of events) {
                this.models[model].addEventListener(
                    eventName,
                    this.debounceUpdateCustomerDisplay.bind(this)
                );
            }
        }
    }

    sendOrderToCustomerDisplay() {
        if (["SaverScreen", "LoginScreen"].includes(this.router.currentScreen())) {
            this.customerDisplay.send({
                displayScreenSaver: true,
            });
        } else {
            this.customerDisplay.sendOrder(this.getOrder());
        }
    }

    /**
     * Sets (or clears, when `qrCode` is falsy) the QR code shown on the customer
     * display, standing in for any payment-line QR that would otherwise be shown.
     */
    updateCustomerDisplayQrData(
        qrCode,
        { title = _t("Scan the QR for payment"), payment, extra = {} } = {}
    ) {
        this._customerDisplayQrData = qrCode
            ? {
                  title,
                  ...(payment ? payment.getQrPopupProps() : {}),
                  ...extra,
                  qrCode,
              }
            : null;
        this.debounceUpdateCustomerDisplay();
    }

    get customerDisplayQrData() {
        if (this._customerDisplayQrData) {
            return this._customerDisplayQrData;
        }
        // No QR was explicitly pushed: default to the selected payment line's own
        // QR code while it's mid-processing (e.g. a terminal waiting to be scanned).
        const payment = this.getOrder()?.getSelectedPaymentline();
        return payment?.isProcessing() && payment.qr_code
            ? { title: _t("Scan the QR for payment"), ...payment.getQrPopupProps() }
            : null;
    }

    toggleScanning() {
        if (!this.ui.isCameraScanActive()) {
            const screenName = this.router.currentScreen();
            if (["ProductScreen", "TicketScreen"].includes(screenName)) {
                const params =
                    screenName === "ProductScreen" ? { orderUuid: this.getOrder().uuid } : {};
                this.navigate(screenName, params);
            }
        }
        this.ui.setTicketScreenMobileDisplayMode(this.ui.isCameraScanActive() ? "order" : "cart");
        this.ui.setProductScreenMobileDisplayMode("product");
        this.ui.toggleCameraScan();
    }
}

export const posService = {
    dependencies: PosStore.serviceDependencies,
    async start(env, deps) {
        const store = new PosStore();
        await store.setup(env, deps);
        return proxy(store);
    },
};

registry.category("services").add("pos", posService);
