import { Mutex } from "@web/core/utils/concurrency";
import { ConnectionLostError, RPCError, rpc } from "@web/core/network/rpc";
import { _t } from "@web/core/l10n/translation";
import { formatCurrency as webFormatCurrency } from "@web/core/currency";
import { markup, proxy, usePlugin } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";
import { cookie } from "@web/core/browser/cookie";
import { serializeDateTime } from "@web/core/l10n/dates";
import { TimeoutPopup } from "@pos_self_order/app/components/timeout_popup/timeout_popup";
import { NetworkConnectionLostPopup } from "@pos_self_order/app/components/network_connectionLost_popup/network_connectionLost_popup";
import { UnavailableProductsDialog } from "@pos_self_order/app/components/unavailable_product_dialog/unavailable_product_dialog";
import { random5Chars, isValidPhone, isValidEmail, getTimeUtil } from "@point_of_sale/utils";
import { getAttributeValues, getOrderLineValues, getBestMatchingVariant } from "./card_utils";
import { initLNA } from "@point_of_sale/app/utils/init_lna";
import { InfoPopup } from "@pos_self_order/app/components/info_popup/info_popup";
import { ComboSuggestion } from "@point_of_sale/app/models/utils/combo_suggestion";
import { compareCategories } from "@point_of_sale/app/models/pos_category";
import { session } from "@web/session";
import { PosDataPlugin } from "@point_of_sale/app/plugins/pos_data_plugin";
import { PosTicketPrinterPlugin } from "@point_of_sale/app/plugins/pos_ticket_printer_plugin";

const { DateTime } = luxon;

export class SelfOrder {
    static serviceDependencies = ["notification", "router", "barcode", "bus_service", "dialog"];

    constructor(...args) {
        const self = proxy(this);
        self.ready = self.setup(...args).then(() => self);
        return self;
    }

    async setup(env, { notification, router, barcode, bus_service, dialog }) {
        this.data = usePlugin(PosDataPlugin);
        this.ticketPrinter = usePlugin(PosTicketPrinterPlugin);
        this.ticketPrinter.init(env);

        // services
        this.notification = notification;
        this.router = router;
        this.env = env;
        this.barcode = barcode;
        this.bus = bus_service;
        this.dialog = dialog;

        // data
        this.models = this.data.models;
        this.session = this.models["pos.session"].get(odoo.pos_session_id);
        this.config = this.models["pos.config"].get(odoo.pos_config_id);
        this.company = this.config.company_id;
        this.currency = this.config.currency_id;

        this.markupDescriptions();
        this.access_token = odoo.access_token;
        this.lastEditedProductId = null;
        this.currentProduct = 0;
        this.priceLoading = false;
        this.rpcLoading = false;
        this.paymentError = false;
        this.selectedOrderUuid = null;
        this.orderSyncMutex = new Mutex();
        this.ordering = false;
        this.orderTakeAwayState = {};
        this.orderSubscribtion = new Set();
        this.productCategories = [];
        this.currentCategory = null;
        this.productByCategIds = {};
        this.availableCategories = [];
        this.pendingComboConversion = null;

        this.env.utils = {
            roundCurrency: (amount) => this.currency.round(amount),
            formatCurrency: (amount) => this.formatMonetary(amount),
        };

        this.initData();
        if (this.config.self_ordering_mode === "kiosk") {
            await this.initKioskData();
        } else {
            await this.initMobileData();
        }

        this.data.connectWebSocket("SESSION_STATE_CHANGED", () => {
            if (!session.test_mode) {
                window.location.reload();
            }
        });
        this.data.connectWebSocket("ORDER_STATE_CHANGED", () => this.getUserDataFromServer());
        this.data.connectWebSocket("SNOOZE_CHANGED", async (payload) => {
            const { deleted_ids, records } = payload;
            if (deleted_ids) {
                const snoozeModel = this.models["pos.snooze"];
                snoozeModel.deleteMany(
                    deleted_ids.map((id) => snoozeModel.get(id)).filter(Boolean)
                );
            }
            if (records.length > 0) {
                await this.models.connectNewData({ "pos.snooze": records });
            }
        });
        this.data.connectWebSocket("PRODUCT_CHANGED", (payload) => {
            const productTemplateIds = payload["product.template"].map((tmpl) => tmpl.id);
            const existingProductIds = this.models["product.template"].filter((tmpl) =>
                productTemplateIds.includes(tmpl.id)
            );
            const hasNewProducts = productTemplateIds.length !== existingProductIds.length;
            this.models.connectNewData(payload);
            if (hasNewProducts) {
                this.initProducts();
            }
            this.availableCategories = this.getAvailableCategories();
        });
        if (this.config.self_ordering_mode === "kiosk") {
            this.data.connectWebSocket("STATUS", ({ status }) => {
                if (status === "closed") {
                    this.ordering = false;
                } else {
                    // reload to get potential new settings
                    // more easier than RPC for now
                    window.location.reload();
                }
            });
            this.data.connectWebSocket("CONFIG_UPDATED", ({ write_date }) => {
                if (write_date > this.config.raw.write_date && !session.test_mode) {
                    window.location.reload();
                }
            });
            this.data.connectWebSocket("PAYMENT_STATUS", ({ payment_result, data }) => {
                if (payment_result === "Success") {
                    const [orderData] = data["pos.order"];
                    const localOrder = this.models["pos.order"].get(orderData.id);
                    if (!localOrder) {
                        return;
                    }
                    orderData.partner_id = localOrder?.raw.partner_id || false;
                    this.models.connectNewData(data);
                    const order = this.models["pos.order"].find(
                        (o) => o.access_token === data["pos.order"][0].access_token
                    );
                    if (["paid", "done"].includes(order?.state)) {
                        this.notification.add(_t("Your order has been paid"), {
                            type: "success",
                        });
                        this.confirmationPage(
                            "order",
                            this.config.self_ordering_mode,
                            order.access_token
                        );
                    }
                } else {
                    this.paymentError = true;
                }
            });
        }
        this.data.connectWebSocket("REMOVE_ORDERS", (data) => {
            this.removeOrdersByAccessTokens(data.deleted_order_tokens);
        });
        barcode.bus.addEventListener("barcode_scanned", (ev) => {
            if (!this.ordering) {
                this.notification.add(_t("We're currently closed"), {
                    type: "danger",
                });
                return;
            }
            const product = this.models["product.product"].filter(
                (p) => p.barcode === ev.detail.barcode
            )?.[0];
            if (!product) {
                this.notification.add(_t("Product not found"), {
                    type: "danger",
                });
                return;
            }
            if (!product.self_order_available) {
                this.notification.add(_t("Product is not available"), {
                    type: "danger",
                });
                return;
            }
            const productTemplate = product.product_tmpl_id;
            if (productTemplate.isConfigurableForSelfOrder) {
                this.router.navigate("product", { id: productTemplate.id });
                return;
            }
            this.addToCart(productTemplate, 1, "", {}, {});
            this.router.navigate("cart");
        });
    }

    /**
     * Return the current table based on the URL identifier
     * This is the only way to be sure of the table the user is using
     * If we rely on the order table, there could be mismatches if the user
     * scanned another QR code after creating the order.
     */
    get currentTable() {
        if (this.config.self_ordering_service_mode === "dynamic_qr") {
            const order = this.currentOrder;
            return order.self_ordering_table_id || order.table_id || null;
        }
        const tableIdentifier = this.router.getTableIdentifier();
        const table = this.models["restaurant.table"].find((t) => t.identifier === tableIdentifier);
        return table || null;
    }

    get currentTableIdentifier() {
        if (this.config.self_ordering_service_mode === "dynamic_qr") {
            const order = this.currentOrder;
            return order.self_ordering_table_id?.identifier || order.table_id?.identifier || null;
        }
        return this.router.getTableIdentifier() ?? null;
    }

    get isDynamicQrBlocked() {
        return this.config.self_ordering_service_mode === "dynamic_qr" && !this.ordering;
    }

    get selfService() {
        const presets = this.models["pos.preset"].getAll();
        return this.config.use_presets && presets.length > 0
            ? this.currentOrder?.preset_id?.service_at
            : this.config.self_ordering_service_mode;
    }

    get isSessionOpened() {
        return this.session?.state === "opened";
    }

    getAvailableCategories() {
        let now = luxon.DateTime.now();
        now = now.hour + now.minute / 60;
        const availableCategories = this.productCategories
            .filter((c) =>
                (c.associatedProducts || this.productByCategIds[c.id] || []).some(
                    (p) => p.self_order_available
                )
            )
            .sort(compareCategories);
        return availableCategories.filter((c) => {
            const hourStart = c.hour_after;
            const hourUntil = c.hour_until;
            if (hourStart === hourUntil || (hourStart === 0 && hourUntil === 24)) {
                // if equal, it means open the whole day
                return true;
            } else if (hourStart < hourUntil) {
                // in this case, if current time is in between, then shop is open
                return now >= hourStart && now <= hourUntil;
            } else {
                // in this case, if current time is in between, then shop is closed
                return !(now >= hourStart && now <= hourUntil);
            }
        });
    }
    computeAvailableCategories() {
        this.availableCategories = this.getAvailableCategories();
        if (!this.isCategoryAvailable(this.currentCategory?.id)) {
            this.currentCategory = this.availableCategories[0];
        }
    }

    get topCategories() {
        const topCategories = [];
        for (const category of this.availableCategories) {
            let topCategory = category;
            for (const parent of category.allParents || []) {
                if (!parent.self_order_available) {
                    break;
                }
                topCategory = parent;
            }
            if (!topCategories.includes(topCategory)) {
                topCategories.push(topCategory);
            }
        }
        return topCategories.sort(compareCategories);
    }

    isCategoryAvailable(categId) {
        return this.availableCategories.find((c) => c.id === categId);
    }

    removeLine(line) {
        this.currentOrder.removeOrderline(line);
    }

    _shouldDeliveryBeFree() {
        const preset = this.currentOrder?.preset_id;
        const freeDeliveryMin = preset?.free_delivery_min_amount || 0;
        if (!freeDeliveryMin) {
            return false;
        }
        const deliveryProductId = preset?.delivery_product_id?.id;
        const nonDeliveryLines = this.currentOrder.lines.filter(
            (line) => line.product_id?.id !== deliveryProductId
        );
        const totalData = this.currentOrder.getPriceWithOptions({ lines: nonDeliveryLines });
        const td = totalData.taxDetails;
        const orderTotal = this.currency.round(
            this.isTaxesIncludedInPrice() ? td.total_amount_no_rounding : td.base_amount_currency
        );
        return orderTotal >= freeDeliveryMin;
    }

    ensureDeliveryLine() {
        const preset = this.currentOrder?.preset_id;
        if (preset?.service_at !== "delivery") {
            return;
        }
        const deliveryProduct = preset.delivery_product_id;
        const deliveryTemplate = deliveryProduct?.product_tmpl_id;
        if (!deliveryProduct || !deliveryTemplate) {
            return;
        }
        const existingLine = this.currentOrder.lines.find(
            (line) => line.product_id?.id === deliveryProduct.id
        );
        if (this._shouldDeliveryBeFree()) {
            if (existingLine) {
                this.removeLine(existingLine);
            }
            return;
        }
        if (existingLine) {
            return;
        }
        const newLine = this.models["pos.order.line"].create(
            getOrderLineValues(this, deliveryTemplate, 1, "", {}, {}, {})
        );
        newLine.price_unit = preset.delivery_product_price;
        newLine.full_product_name = deliveryTemplate.name;
    }

    getTimingOptions(preset) {
        const availabilities = preset.availabilities;
        const options = { categories: {} };
        for (const [date, slots] of Object.entries(availabilities)) {
            options.categories[date] = {
                id: date,
                subCategories: {},
            };
            for (const slot of Object.values(slots)) {
                if (!options.categories[date].subCategories[slot.periode]) {
                    let periodeName = _t("Full Day");
                    switch (slot.periode) {
                        case "morning":
                            periodeName = _t("Morning");
                            break;
                        case "afternoon":
                            periodeName = _t("Afternoon");
                            break;
                        case "evening":
                            periodeName = _t("Evening");
                            break;
                    }
                    options.categories[date].subCategories[slot.periode] = {
                        id: slot.periode,
                        name: periodeName,
                        options: [],
                    };
                }
                options.categories[date].subCategories[slot.periode].options.push({
                    id: slot.time,
                    name: this.getTime(slot.datetime),
                    disabled: slot.isFull,
                });
            }
        }
        for (const dateId of Object.keys(options.categories)) {
            if (
                Object.keys(options.categories[dateId].subCategories).length === 0 ||
                Object.values(options.categories[dateId].subCategories).every(
                    (subCateg) => subCateg.options.length === 0
                )
            ) {
                delete options.categories[dateId];
            }
        }
        return options;
    }

    async syncPresetSlotAvaibility(preset) {
        try {
            const presetAvailabilities = await rpc(`/pos-self-order/get-slots`, {
                access_token: this.access_token,
                preset_id: preset.id,
            });
            preset.computeAvailabilities(presetAvailabilities.usage_utc);
        } catch {
            console.info("Offline mode, cannot update the slot avaibility");
        }
    }

    resetTip() {
        const tipLine = this.currentOrder.lines.find((l) => l.isTipLine());
        if (!tipLine) {
            return;
        }
        // Synced tip lines are zeroed instead of deleted to avoid server-side issues (especially in pay-after-meal mode).
        if (tipLine.isSynced) {
            tipLine.setUnitPrice(0);
        } else {
            tipLine.delete();
        }
        this.currentOrder.setTip(false);
    }

    async addToCart(
        productTemplate,
        qty,
        customer_note,
        selectedValues = {},
        customValues = {},
        comboValues = {}
    ) {
        if (productTemplate.isDeletedCombination(getAttributeValues(selectedValues, this.models))) {
            return;
        }
        this.resetTip();
        const values = getOrderLineValues(
            this,
            productTemplate,
            qty,
            customer_note,
            selectedValues,
            customValues,
            comboValues
        );
        const newLine = this.models["pos.order.line"].create(values);
        const lineToMerge = this.currentOrder.lines.find(
            (l) => l.canBeMergedWith(newLine) && l.id !== newLine.id
        );

        if (lineToMerge) {
            lineToMerge.setQuantity(lineToMerge.qty + newLine.qty);
            newLine.delete();
        }
    }
    async confirmationPage(screen_mode, device, access_token) {
        if (!access_token) {
            throw new Error("No access token provided for confirmation page");
        }

        this.router.navigate("confirmation", {
            orderAccessToken: access_token || this.currentOrder.access_token,
            screenMode: screen_mode,
        });
        this.resetCategorySelection();
    }

    resetCategorySelection() {
        if (!this.kioskMode) {
            return;
        }
        this.availableCategories = this.getAvailableCategories();
        this.currentCategory = this.availableCategories[0];
    }

    get paymentMethods() {
        return this.models["pos.payment.method"].filter(
            (pm) => pm.type !== "cash" || pm.payment_provider
        );
    }
    hasPaymentMethod() {
        return this.config.self_ordering_mode === "kiosk" && this.paymentMethods.length > 0;
    }

    async confirmOrder() {
        const payAfter = this.config.self_ordering_pay_after; // each, meal
        const device = this.config.self_ordering_mode; // kiosk, mobile
        const service = this.selfService; // table, counter, delivery

        let order = this.currentOrder;
        const orderHasChanges = Object.keys(order.changes).length > 0;

        // Stand number page will recall this function after the stand number is set
        if (
            service === "table" &&
            !order.isTakeaway &&
            device === "kiosk" &&
            !order.table_stand_number
        ) {
            this.router.navigate("stand_number");
            return;
        }

        order = await this.sendDraftOrderToServer();

        if (!order) {
            return;
        }

        // When no payment methods redirect to confirmation page
        // the client will be able to pay at counter
        if (!(this.hasPaymentMethod() && order.priceIncl)) {
            let screenMode = "pay";

            if (orderHasChanges) {
                screenMode = payAfter === "meal" ? "order" : "pay";
            }

            this.confirmationPage(screenMode, device, order.access_token);
        } else {
            // In meal mode, first time the customer validate his order, we send it to the server
            // and we redirect him to the confirmation page, the next time he validate his order
            // if the order is already saved on the server, we redirect him to the payment page
            // In each mode, we redirect the customer to the payment page directly
            if (payAfter === "meal" && orderHasChanges) {
                await this.sendDraftOrderToServer();
                this.confirmationPage("order", device, order.access_token);
            } else {
                this.router.navigate("payment");
            }
        }
    }

    get currentOrder() {
        if (this.selectedOrderUuid) {
            const currentOrder = this.models["pos.order"].getBy("uuid", this.selectedOrderUuid);
            if (currentOrder && this.isOrderAvailable(currentOrder)) {
                return currentOrder;
            }
        }

        const existingOrder = this.models["pos.order"].find((o) => this.isOrderAvailable(o));
        if (existingOrder) {
            this.selectedOrderUuid = existingOrder.uuid;
            return existingOrder;
        }
        return this.createNewOrder();
    }

    getOrder() {
        return this.currentOrder;
    }

    isOrderAvailable(order) {
        const isDraft = order.state === "draft";
        const isPaid = order.state === "paid";
        const isZeroAmount = order.amount_total === 0;
        const isKiosk = this.config.self_ordering_mode === "kiosk";

        return (
            isDraft ||
            (isPaid && isZeroAmount && isKiosk) ||
            (isPaid && this.router.activeSlot === "confirmation")
        );
    }

    createNewOrder() {
        const autoSelectedPresets =
            this.models["pos.preset"].length === 1 && this.config.use_presets;

        const fiscalPosition = autoSelectedPresets
            ? this.config.default_preset_id?.fiscal_position_id
            : this.config.default_fiscal_position_id;

        const pricelist = autoSelectedPresets
            ? this.config.default_preset_id?.pricelist_id
            : this.config.pricelist_id;

        return this.models["pos.order"].create({
            company_id: this.company,
            ticket_code: random5Chars(),
            session_id: this.session,
            config_id: this.config,
            fiscal_position_id: fiscalPosition,
            pricelist_id: pricelist,
            preset_id: autoSelectedPresets ? this.config.default_preset_id : false,
        });
    }

    get kioskMode() {
        return this.config.self_ordering_mode === "kiosk";
    }

    markupDescriptions() {
        for (const product of this.models["product.template"].getAll()) {
            product.public_description = product.public_description
                ? markup(product.public_description)
                : "";
        }
    }

    initProducts() {
        const categories = this.config.limit_categories
            ? this.config.iface_available_categ_ids
            : this.models["pos.category"].getAll();
        // Categories unavailable in self order are never displayed in the menu. Their products
        // are still loaded so that they remain selectable as combo choices.
        this.productCategories = categories.filter((c) => c.self_order_available);
        this.productByCategIds = this.models["product.template"].getAllBy("pos_categ_ids");

        const excludedProductTemplateIds = new Set(
            this.models["product.product"]
                .filter((p) => p._is_pos_special_product)
                .map((p) => p.product_tmpl_id?.id)
                .filter(Boolean)
        );

        for (const category_id in this.productByCategIds) {
            this.productByCategIds[category_id] = this.productByCategIds[category_id].filter(
                (p) => !excludedProductTemplateIds.has(p.id)
            );
        }
        const productWoCat = this.models["product.template"].filter(
            (p) => p.pos_categ_ids.length === 0 && !excludedProductTemplateIds.has(p.id)
        );

        if (productWoCat.length && !this.config.iface_available_categ_ids.length) {
            this.productCategories.push({
                id: 0,
                hour_after: 0,
                hour_until: 24,
                name: _t("Uncategorised"),
            });
            this.productByCategIds["0"] = productWoCat;
        }

        this.comboSuggestion = new ComboSuggestion(
            this.models,
            this.currency,
            this.company,
            this.config
        );
    }

    initHardware() {
        if (this.config.self_ordering_mode !== "kiosk") {
            return;
        }

        for (const pm of this.models["pos.payment.method"].getAll()) {
            const PaymentInterface = registry
                .category("pos_payment_providers")
                .get(pm.payment_provider, null);
            pm.payment_interface = PaymentInterface ? new PaymentInterface(this, pm) : null;
        }
        // In case of kiosk set last printer as default printer
        this.ticketPrinter.defaultPrinter = this.ticketPrinter.receiptPrinters.at(-1);
        if (this.ticketPrinter.useLna) {
            initLNA(this.notification);
        }
    }

    initData() {
        this.initProducts();
        this._initLanguages();
        this.initHardware();
    }

    _initLanguages() {
        const languages = this.config.self_ordering_available_language_ids;
        this.currentLanguage = languages.find((l) => l.code === cookie.get("frontend_lang"));
        if (languages && !this.currentLanguage) {
            this.currentLanguage = this.config.self_ordering_default_language_id;
        }
        languages?.forEach((lg) => {
            // To display  "Français (BE)"  instead of "French (BE) / Français (BE)"
            lg.display_name = lg.name.split("/").pop();
        });
        cookie.set("frontend_lang", this.currentLanguage?.code || "en_US");
    }

    isProductAvailable(product) {
        return (
            !product.pos_categ_ids.length ||
            product.pos_categ_ids.some((categ) => this.isCategoryAvailable(categ.id))
        );
    }

    getOptionalProducts(productTemplate) {
        return productTemplate.pos_optional_product_ids.filter(
            (product) => product.self_order_available && this.isProductAvailable(product)
        );
    }

    formatDateTime(dt) {
        const day = dt.hasSame(DateTime.now(), "day") ? _t("Today") : dt.toFormat("cccc");
        return `${day} ${dt.toFormat("d/L")} - ${this.getTime(dt)}`;
    }

    getNextOpening() {
        const now = DateTime.now();
        const today = now.startOf("day");
        const presets = this.models["pos.preset"].filter((p) => p.use_timing);

        const openings = presets
            .flatMap((p) => p.attendance_ids)
            .map((att) => {
                // Odoo: "0" = Monday; luxon: 1 = Monday
                const daysUntil = (Number(att.dayofweek) - (now.weekday - 1) + 7) % 7;
                const opening = today.plus({
                    days: daysUntil,
                    minutes: Math.round(att.hour_from * 60),
                });
                return opening > now ? opening : opening.plus({ days: 7 });
            });

        return openings.length ? DateTime.min(...openings) : null;
    }

    async getNextAvailableSlot(from = DateTime.now()) {
        const presets = this.models["pos.preset"].filter((p) => p.use_timing);
        await Promise.all(presets.map((p) => this.syncPresetSlotAvaibility(p)));

        const slots = presets.flatMap((preset) =>
            Object.values(preset.availabilities)
                .flat()
                .filter((slot) => !slot.isFull && slot.datetime >= from)
                .map((slot) => ({ preset, datetime: slot.datetime }))
        );
        if (!slots.length) {
            return null;
        }
        const datetime = DateTime.min(...slots.map((s) => s.datetime));
        return {
            datetime,
            presets: slots.filter((s) => s.datetime.equals(datetime)).map((s) => s.preset),
        };
    }

    async initKioskData() {
        if (this.session && this.access_token) {
            this.ordering = true;
        }

        window.addEventListener("click", (event) => {
            clearTimeout(this.idleTimout);
            this.timeoutPopup?.();
            this.idleTimout = setTimeout(() => {
                if (this.router.activeSlot !== "payment" && this.router.activeSlot !== "default") {
                    this.timeoutPopup = this.dialog.add(TimeoutPopup, {
                        onTimeout: () => {
                            this.dialog.closeAll();
                            this.router.navigate("default");
                        },
                    });
                }
            }, 1000 * 90);
        });
    }

    async initMobileData() {
        if (
            this.access_token &&
            !this.config.getActiveSnooze("self-ordering") &&
            this.config.self_ordering_mode !== "consultation" &&
            (this.session || this.models["pos.preset"].filter((p) => p.use_timing).length > 0)
        ) {
            if (this.config.self_ordering_service_mode === "dynamic_qr") {
                this.selectedOrderUuid = null;
                this.ordering = false;
                const orderIdentifier = this.router.getOrderIdentifier();
                if (orderIdentifier) {
                    await this.getUserDataFromServer([orderIdentifier], {
                        pushOrphanedLines: false,
                    });
                    const order = this.models["pos.order"].find(
                        (o) => o.access_token === orderIdentifier
                    );
                    if (order?.state === "draft") {
                        this.selectedOrderUuid = order.uuid;
                        this.ordering = true;
                    }
                }
            } else {
                await this.getUserDataFromServer();
                this.ordering = true;
            }

            if (!this.isSessionOpened && !this.isDynamicQrBlocked) {
                const nextOpening = this.getNextOpening();
                const nextSlot = await this.getNextAvailableSlot(nextOpening ?? DateTime.now());
                this.dialog.add(InfoPopup, {
                    text: _t("We're closed right now"),
                    card: nextSlot
                        ? {
                              title: _t("Next available slot"),
                              subtitle: this.formatDateTime(nextSlot.datetime),
                              aside: nextSlot.presets.map((p) => p.name).join(" - "),
                          }
                        : undefined,
                    subtext: nextOpening
                        ? _t("Opens %s", this.formatDateTime(nextOpening))
                        : undefined,
                    buttons: [
                        {
                            text: nextSlot ? _t("Order for later") : _t("Close"),
                            onClick: () => {
                                this.dialog.closeAll();
                            },
                        },
                    ],
                });
            }
        }
    }

    removeOrdersByAccessTokens(orderAccessTokens = []) {
        // Remove orders and their dependent records locally and from IndexedDB
        this.models["pos.order"]
            .filter((o) => orderAccessTokens.includes(o.access_token))
            .forEach((o) => this.data.localDeleteCascade(o));
    }

    isValidSelection(slot, partner) {
        const preset = this.currentOrder.preset_id || {};
        const { id, name, email, phone, street, city, country_id, zip } = partner || {};
        const partnerInfo = this.config._has_google_places_api_key
            ? name && phone && street && city && country_id && zip
            : name && phone && street;

        const selectedPartner = typeof id === "number" && !isNaN(id);
        const validPartnerInfos = partnerInfo || selectedPartner;

        return (
            (!preset.needsSlot || DateTime.fromSQL(slot).isValid) &&
            (!preset.needsName || name) &&
            (!preset.needsEmail || selectedPartner || isValidEmail(email)) &&
            (!preset.needsPartner || validPartnerInfos) &&
            (!preset.needsPhone || selectedPartner || isValidPhone(phone))
        );
    }

    cancelOrder() {
        if (
            this.config.self_ordering_mode === "kiosk" &&
            this.hasPaymentMethod() &&
            typeof this.currentOrder.id === "number"
        ) {
            this.cancelBackendOrder();
            return;
        }

        const lineToDelete = [];
        for (const line of this.currentOrder.lines) {
            const changes = line.changes;
            if (Object.values(changes).some((v) => v)) {
                const lastChange = this.currentOrder.uiState.lineChanges[line.uuid];
                if (!lastChange) {
                    lineToDelete.push(line);
                } else {
                    line.update({
                        qty: lastChange.qty,
                        customer_note: changes["customer_note"],
                        attribute_value_ids: changes["attribute_value_ids"]
                            ? JSON.parse(changes["attribute_value_ids"]).map((a) => [
                                  "link",
                                  this.models["product.template.attribute.value"].get(a),
                              ])
                            : [],
                        custom_attribute_value_ids: changes["custom_attribute_value_ids"]
                            ? JSON.parse(changes["custom_attribute_value_ids"]).map((a) => [
                                  "link",
                                  this.models["product.attribute.custom.value"].get(a),
                              ])
                            : [],
                    });
                }
            }
        }

        for (const line of lineToDelete) {
            line.delete();
        }

        this.currentOrder.general_customer_note =
            this.currentOrder.uiState.synced_general_customer_note;
        this.currentOrder.recomputeChanges();
        if (Math.max(this.currentOrder.lines.map((l) => l.qty)) <= 0) {
            this.router.navigate("default");
            this.data.localDeleteCascade(this.currentOrder);
            this.selectedOrderUuid = null;
        }
    }

    async cancelBackendOrder() {
        try {
            await rpc("/pos-self-order/remove-order", {
                access_token: this.access_token,
                order_id: this.currentOrder.id,
                order_access_token: this.currentOrder.access_token,
            });
            this.currentOrder.state = "cancel";
            this.router.navigate("default");
        } catch (error) {
            this.handleErrorNotification(error);
        }
    }

    shouldUpdateLastOrderChange() {
        return this.config.self_ordering_mode !== "kiosk";
    }

    async sendDraftOrderToServer() {
        return this.orderSyncMutex.exec(() => this._sendDraftOrderToServer());
    }

    async _sendDraftOrderToServer() {
        const order = this.currentOrder;
        const hasTipLine = this.config.tip_product_id && order.lines.some((l) => l.isTipLine());
        // tip is excluded from `changes`, so a tip-only update still needs a sync
        if (
            (Object.keys(order.changes).length === 0 &&
                !hasTipLine &&
                !order.hasGeneralNoteChange) ||
            order.lines.length === 0
        ) {
            return order;
        }

        try {
            order.setOrderPrices();
            const tableIdentifier = this.currentTableIdentifier;
            if (this.shouldUpdateLastOrderChange()) {
                order.updateLastOrderChange();
            }
            const data = await rpc(
                `/pos-self-order/process-order/${this.config.self_ordering_mode}`,
                {
                    order: order.serializeForORM(),
                    access_token: this.access_token,
                    table_identifier: tableIdentifier, // Always trust URL one, is the one user scanned
                }
            );
            const syncedOrder = this.models.connectNewData(data)["pos.order"][0];
            if (syncedOrder.uuid !== order.uuid) {
                this.orderTakeAwayState[syncedOrder.uuid] = this.orderTakeAwayState[order.uuid];
                delete this.orderTakeAwayState[order.uuid];
                order.delete();
            }
            this.data.debouncedSynchronizeLocalDataInIndexedDB();

            if (this.config.self_ordering_pay_after === "each") {
                this.selectedOrderUuid = null;
            }

            syncedOrder.recomputeChanges();
            return syncedOrder;
        } catch (error) {
            this.handleErrorNotification(error, [order.access_token]);
            return false;
        }
    }

    async getUserDataFromServer(tokens = [], opts = {}) {
        return this.orderSyncMutex.exec(() => this._getUserDataFromServer(tokens, opts));
    }

    async _getUserDataFromServer(tokens = [], { pushOrphanedLines = true } = {}) {
        const tableIdentifier = this.currentTableIdentifier;
        const dbAccessToken = this.models["pos.order"]
            .filter((o) => o.state === "draft" && o.isSynced && o.access_token)
            .map((order) => ({
                access_token: order.access_token,
                state: order.state,
                write_date: serializeDateTime(order.write_date.plus({ seconds: 1 })),
            }));

        // Token given in argument are probably not in the local database
        // so write_date is set to 1970-01-01 00:00:00
        const argTokens = tokens.map((token) => ({
            access_token: token,
            write_date: "1970-01-01 00:00:00",
        }));

        const accessTokens = [...dbAccessToken, ...argTokens];
        if (Object.keys(accessTokens).length === 0 && !tableIdentifier) {
            return;
        }

        const pendingDeltas = this._computePendingDeltas();

        try {
            const data = await rpc(`/pos-self-order/get-user-data/`, {
                access_token: this.access_token,
                order_access_tokens: accessTokens,
                table_identifier: tableIdentifier,
            });
            const result = this.models.connectNewData(data);

            let openOrder = null;
            if (tokens.length === 0) {
                openOrder = result["pos.order"]?.find((o) => o.state === "draft");
            } else {
                openOrder = tokens
                    .map((token) =>
                        result["pos.order"]?.find(
                            (o) => o.state === "draft" && o.access_token === token
                        )
                    )
                    .find(Boolean);
            }
            if (openOrder) {
                if (this.router.activeSlot !== "confirmation") {
                    this.selectedOrderUuid = openOrder.uuid;

                    // Remove all other open orders in draft and add orderline in the current order
                    const lineCmd = [];
                    for (const order of this.models["pos.order"].filter(
                        (o) =>
                            o.state === "draft" &&
                            o.uuid !== openOrder.uuid &&
                            !tokens.includes(o.access_token)
                    )) {
                        if (pushOrphanedLines) {
                            lineCmd.push(...order.lines);
                        }
                        order.delete();
                    }

                    if (pushOrphanedLines) {
                        openOrder.update({ lines: [["link", ...lineCmd]] });
                    }
                }

                this._reapplyPendingDeltas(openOrder, pendingDeltas);
            }
            this.data.debouncedSynchronizeLocalDataInIndexedDB();
        } catch (error) {
            this.handleErrorNotification(
                error,
                this.models["pos.order"].map((order) => order.access_token)
            );
        }
    }

    /** Pending local qty edits not yet synced, keyed by line, to reapply after a refresh. */
    _computePendingDeltas() {
        const pendingDeltas = new Map();
        for (const line of this.models["pos.order.line"].filter((l) => l.isSynced)) {
            const delta = line.getPendingQtyDelta();
            if (delta) {
                pendingDeltas.set(line, delta);
            }
        }
        return pendingDeltas;
    }

    /** Reapplies pending deltas on top of the refreshed qty, removing lines dropped to 0 or below. */
    _reapplyPendingDeltas(openOrder, pendingDeltas) {
        const refreshedBaselines = new Map();
        for (const [line, delta] of pendingDeltas) {
            if (line.order_id?.uuid !== openOrder.uuid) {
                continue;
            }
            const refreshedQty = line.qty;
            const newQty = refreshedQty + delta;
            if (newQty <= 0) {
                openOrder.removeOrderline(line);
            } else {
                line.qty = newQty;
                refreshedBaselines.set(line.uuid, refreshedQty);
            }
        }

        openOrder.recomputeChanges();
        for (const [uuid, refreshedQty] of refreshedBaselines) {
            if (openOrder.uiState.lineChanges[uuid]) {
                openOrder.uiState.lineChanges[uuid].qty = refreshedQty;
            }
        }
    }

    /** Snapshot of the order's state, synced lines and general note, to detect server-side changes. */
    _syncedOrderSnapshot(order) {
        return JSON.stringify([
            order.state,
            order.general_customer_note,
            order.lines
                .filter((l) => l.isSynced)
                .map((l) => [l.id, l.product_id.id, l.qty, l.price_unit])
                .sort((a, b) => a[0] - b[0]),
        ]);
    }

    /** Refreshes the order and warns if it changed server-side, instead of paying silently. */
    async canProceedToPay() {
        const order = this.currentOrder;
        if (!order.access_token) {
            return true;
        }
        const before = this._syncedOrderSnapshot(order);
        this.rpcLoading = true;
        try {
            await this.getUserDataFromServer([order.access_token]);
        } catch (error) {
            this.handleErrorNotification(error, [order.access_token]);
            return false;
        } finally {
            this.rpcLoading = false;
        }

        const refreshedOrder = this.models["pos.order"].getBy("uuid", this.selectedOrderUuid);
        const changed = refreshedOrder && this._syncedOrderSnapshot(refreshedOrder) !== before;

        if (this.selectedOrderUuid !== order.uuid || changed) {
            this.notification.add(
                _t("Your order was just updated. Please review your cart before paying."),
                { type: "warning" }
            );
            return false;
        }
        return true;
    }

    isOrder() {
        if (!this.currentOrder || !this.currentOrder.lines.length) {
            this.router.navigate("default");
        }
    }

    handleErrorNotification(error, accessToken = []) {
        this.rpcLoading = false;

        let message = _t("An error has occurred");
        let cleanOrders = false;

        if (error instanceof RPCError) {
            if (error.data.name === "werkzeug.exceptions.Unauthorized") {
                message = _t("You're not authorized to perform this action");
                cleanOrders = true;
            } else if (error.data.name === "werkzeug.exceptions.NotFound") {
                message = _t("Orders not found on server");
                cleanOrders = true;
            } else if (error?.data?.name === "odoo.exceptions.UserError") {
                message = error.data.message;
            }
        } else if (error instanceof ConnectionLostError) {
            this.dialog.add(NetworkConnectionLostPopup, {
                close: () => this.dialog.closeAll(),
                access_token: this.access_token,
            });
            return;
        } else if (typeof error === "string") {
            message = error;
        }

        this.notification.add(message, {
            type: "danger",
        });

        if (accessToken && cleanOrders) {
            this.selectedOrderUuid = null;

            for (const index in this.orders) {
                if (accessToken.includes(this.orders[index].access_token)) {
                    this.orders.splice(index, 1);
                }
            }
        }
    }

    formatMonetary(price) {
        return webFormatCurrency(price, this.currency.id);
    }

    // Used to override inside `pos_self_order_deposit`
    skipCartVerification(_line) {
        return false;
    }

    verifyCart() {
        let result = true;
        const unavailableProducts = new Set();
        this.availableCategories = this.getAvailableCategories();

        const deliveryProductId = this.currentOrder.preset_id?.delivery_product_id?.id;
        for (const line of this.currentOrder.unsentLines) {
            if (line.combo_parent_id?.uuid || this.skipCartVerification(line)) {
                continue;
            }
            if (deliveryProductId && line.product_id?.id === deliveryProductId) {
                continue;
            }

            const lineChanges = this.currentOrder.uiState.lineChanges[line.uuid];
            const alreadySent = lineChanges
                ? Object.values(this.currentOrder.uiState.lineChanges[line.uuid]).every((v) => !v)
                : false;

            const wrongChild = line.combo_line_ids.find((l) => !l.product_id.self_order_available);
            const lineAvailable =
                line.product_id?.self_order_available &&
                this.isProductAvailable(line.product_id.product_tmpl_id);
            if (wrongChild || !lineAvailable) {
                if (alreadySent) {
                    line.qty = alreadySent.qty;
                    line.customer_note = alreadySent.customer_note;
                    line.selected_attributes = alreadySent.selected_attributes;
                } else {
                    const productName = !lineAvailable
                        ? line.product_id?.name
                        : wrongChild?.product_id?.name;

                    if (productName) {
                        unavailableProducts.add(productName);
                    }
                    // Remove all children and parent if any product is unavailable
                    line.combo_line_ids.forEach((childLine) => {
                        childLine.delete();
                    });
                    line.delete();
                }
                result = false;
            }
        }

        if (unavailableProducts.size) {
            const productNames = Array.from(unavailableProducts);
            const goBackIfCartEmpty = () => {
                if (!this.currentOrder.unsentLines.length) {
                    this.router.back();
                }
            };
            this.dialog.add(UnavailableProductsDialog, {
                productNames: productNames,
                onClose: goBackIfCartEmpty,
            });
        }
        return result;
    }

    getProductPriceInfo(productTemplate, product) {
        const order = this.currentOrder;
        const pricelist = order.preset_id?.pricelist_id || this.config.pricelist_id;
        const productVariant = product || getBestMatchingVariant(this.models, productTemplate, []);
        const price = productTemplate.getPrice(pricelist, 1, 0, false, productVariant);
        const taxesData = (productVariant || productTemplate).getTaxDetails({
            overridedValues: {
                price,
                fiscalPosition: order.fiscal_position_id || false,
            },
        });
        return { pricelist_price: price, ...taxesData };
    }
    getProductDisplayPrice(productTemplate, product) {
        const taxesData = this.getProductPriceInfo(productTemplate, product);
        if (this.isTaxesIncludedInPrice()) {
            return taxesData.total_included;
        } else {
            return taxesData.total_excluded;
        }
    }

    isTaxesIncludedInPrice() {
        return this.config.iface_tax_included === "total";
    }

    /**
     * Removes or decrements the standalone lines that were converted into a combo line.
     */
    applyPendingComboConversion() {
        const conversion = this.pendingComboConversion;
        if (!conversion) {
            return;
        }
        for (const [lineUuid, qty] of Object.entries(conversion.concernedLinesQty)) {
            const line = this.models["pos.order.line"].getBy("uuid", lineUuid);
            if (!line) {
                continue;
            }
            const newQty = line.qty - qty;
            if (newQty > 0) {
                line.setQuantity(newQty);
            } else {
                // Remove fully consumed source lines so the cart only keeps the new combo parent.
                line.order_id.removeOrderline(line);
            }
        }

        this.pendingComboConversion = null;
    }
    showDownloadButton(order) {
        return this.config.self_ordering_mode === "mobile" && order.state === "paid";
    }
    async downloadReceipt(order) {
        if (!order.id || typeof order.id !== "number") {
            return;
        }

        const safeToken = encodeURIComponent(order.access_token);
        const link = document.createElement("a");
        link.href = `/pos-self-order/receipt/${order.id}?access_token=${safeToken}`;
        link.click();
    }

    get availablePresets() {
        let presets = this.models["pos.preset"].getAll();

        if (!this.isSessionOpened && this.ordering) {
            presets = presets.filter((preset) => preset.use_timing);
        }

        if (this.config.self_ordering_service_mode === "dynamic_qr") {
            return presets.filter((preset) => preset.service_at === "table");
        }

        return this.currentTableIdentifier !== null || this.kioskMode
            ? presets
            : presets.filter((preset) => preset.service_at !== "table");
    }

    hasPresets() {
        return this.config.use_presets && this.availablePresets.length > 1;
    }
    getTime(date) {
        return getTimeUtil(date);
    }

    getPendingPaymentLine(provider) {
        const currentPaymentLine = this.currentOrder.getSelectedPaymentline();
        return currentPaymentLine?.payment_method_id?.payment_provider === provider
            ? currentPaymentLine
            : null;
    }

    calculateOrderLineTotals(changes) {
        return Object.entries(changes).reduce(
            (acc, [key, { qty }]) => {
                const line = this.models["pos.order.line"].getBy("uuid", key);
                if (line && qty && qty > 0) {
                    if (line.isTipLine()) {
                        return acc;
                    }
                    if (!line.combo_parent_id) {
                        acc.count += qty;
                    }
                    const prices = line.getPriceDetailsWithQty(qty);
                    acc.priceWithTax += prices.total_included;
                    acc.priceWithoutTax += prices.total_excluded;
                    acc.tax += prices.taxes_data.reduce((acc, tax) => acc + tax.tax_amount, 0);
                }
                return acc;
            },
            { priceWithTax: 0, priceWithoutTax: 0, count: 0, tax: 0 }
        );
    }

    get orderLineNotSend() {
        return this.calculateOrderLineTotals(this.currentOrder.changes);
    }

    get orderLineSent() {
        return this.calculateOrderLineTotals(this.currentOrder.uiState.lineChanges);
    }

    get kioskBackgroundImageUrl() {
        const imageId = this.config._self_ordering_image_background_ids[0];
        if (imageId) {
            return `url('/web/image/ir.attachment/${imageId}/raw')`;
        }
        return "none";
    }
}

export const selfOrderService = {
    dependencies: SelfOrder.serviceDependencies,
    async start(env, services) {
        return new SelfOrder(env, services).ready;
    },
};

registry.category("services").add("self_order", selfOrderService);

/**
 * @returns {SelfOrder}
 */
export function useSelfOrder() {
    return useService("self_order");
}
