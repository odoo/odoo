import { onWillRender } from "@web/owl2/utils";
import { registry } from "@web/core/registry";
import { useTrackedAsync } from "@point_of_sale/app/hooks/hooks";
import { useLongPress } from "@point_of_sale/app/hooks/long_press_hook";
import { useBarcodeReader } from "@point_of_sale/app/hooks/barcode_reader_hook";
import { _t } from "@web/core/l10n/translation";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import {
    Component,
    onMounted,
    onWillUnmount,
    computed,
    proxy,
    useProps,
    t,
    signal,
    usePlugin,
} from "@odoo/owl";
import { SoundEffectsPlugin } from "@mail/core/common/sound_effects_plugin";
import { PosNumberBufferPlugin } from "@point_of_sale/app/plugins/pos_number_buffer_plugin";
import { CategorySelector } from "@point_of_sale/app/components/category_selector/category_selector";
import { Input } from "@point_of_sale/app/components/inputs/input/input";
import {
    BACKSPACE,
    Numpad,
    getButtons,
    DEFAULT_LAST_ROW,
    SWITCHSIGN,
} from "@point_of_sale/app/components/numpad/numpad";
import { ActionpadWidget } from "@point_of_sale/app/screens/product_screen/action_pad/action_pad";
import { Orderline } from "@point_of_sale/app/components/orderline/orderline";
import { OrderSummary } from "@point_of_sale/app/screens/product_screen/order_summary/order_summary";
import { ProductCard } from "@point_of_sale/app/components/product_card/product_card";
import {
    ControlButtons,
    ControlButtonsPopup,
} from "@point_of_sale/app/screens/product_screen/control_buttons/control_buttons";
import { BarcodeVideoScanner } from "@web/core/barcode/barcode_video_scanner";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { OptionalProductPopup } from "@point_of_sale/app/components/popups/optional_products_popup/optional_products_popup";
import { useRouterParamsChecker } from "@point_of_sale/app/hooks/pos_router_hook";
import { debounce } from "@web/core/utils/timing";
import { useSortable } from "@web/core/utils/sortable_owl";
import { localization } from "@web/core/l10n/localization";

const { DateTime } = luxon;

export class ProductScreen extends Component {
    static template = "point_of_sale.ProductScreen";
    static components = {
        ActionpadWidget,
        Numpad,
        Orderline,
        CategorySelector,
        Input,
        ControlButtons,
        OrderSummary,
        ProductCard,
        BarcodeVideoScanner,
    };

    props = useProps({
        orderUuid: t.string(),
    });

    productsRootRef = signal.ref();

    setup() {
        this.pos = usePos();
        this.ui = this.pos.ui;
        this.dialog = this.pos.dialog;
        this.notification = this.pos.notification;
        this.numberBuffer = usePlugin(PosNumberBufferPlugin);
        this.state = proxy({
            quantityByProductTmplId: {},
        });

        useRouterParamsChecker(this.constructor.name);
        onMounted(() => {
            this.currentOrder.deselectOrderline();
            this.pos.openOpeningControl();
            // Call `reset` when the `onMounted` callback in `numberBuffer.use` is done.
            // We don't do this in the `mounted` lifecycle method because it is called before
            // the callbacks in `onMounted` hook.
            this.numberBuffer.reset();
        });

        onWillRender(() => {
            // If its a shared order it can be paid from another POS
            if (this.currentOrder?.state !== "draft" && !this.isValidatingOrder) {
                const { table_id, preset_id } = this.currentOrder ?? {};
                this.pos.addNewOrder({ table_id, preset_id });
            }
        });

        onWillUnmount(async () => {
            if (
                this.pos.config.use_presets &&
                this.currentOrder &&
                this.currentOrder.preset_id &&
                this.currentOrder.preset_time
            ) {
                if (this.currentOrder.preset_time > DateTime.now()) {
                    this.pos.addPendingOrder([this.currentOrder.id]);
                    await this.pos.syncAllOrders();
                }
            }
            this.pos.searchProductDBState = null;
        });

        this.barcodeReader = this.pos.barcodeReader;
        this.soundEffects = usePlugin(SoundEffectsPlugin);

        useBarcodeReader({
            product: this._barcodeProductAction.bind(this),
            quantity: this._barcodeProductAction.bind(this),
            weight: this._barcodeProductAction.bind(this),
            price: this._barcodeProductAction.bind(this),
            client: this._barcodePartnerAction.bind(this),
            discount: this._barcodeDiscountAction.bind(this),
            gs1: this._barcodeGS1Action.bind(this),
            order: this._barcodeOrderAction.bind(this),
        });

        this.numberBuffer.use({
            useWithBarcode: true,
        });

        this.doLoadSampleData = useTrackedAsync(() => this.pos.loadSampleData());
        this.longPressHandlers = useLongPress((product) => this.pos.onProductInfoClick(product));
        this.onScroll = debounce(this.longPressHandlers.onScroll, 200, { leading: true });

        Object.defineProperty(this.state, "quantityByProductTmplId", {
            get: computed(() =>
                this.currentOrder?.lines?.reduce((acc, ol) => {
                    if (!ol.combo_parent_id) {
                        const productTmplId = ol.product_id.product_tmpl_id.id;
                        acc[productTmplId] = (acc[productTmplId] || 0) + ol.qty;
                    }
                    return acc;
                }, {})
            ),
        });

        useSortable({
            ref: this.productsRootRef,
            elements: ".product-sortable",
            cursor: "move",
            tolerance: 10,
            connectGroups: false,
            enable: () =>
                this.pos.accessRight.canReorderProducts && this.pos.accessRight.canSortProducts,
            preventDrag: (element) => isNaN(Number(element.dataset.productId)),
            onDragStart: () => {
                this.longPressHandlers.onMouseUp();
                this.longPressHandlers.onTouchEnd();
            },
            onDrop: async (params) => this._sortDrop(params),
        });
    }

    async _sortDrop({ element, previous, next }) {
        const elementId = Number(element.dataset.productId);
        if (isNaN(elementId)) {
            return;
        }
        let currentSeq = 0;
        while (previous) {
            if (previous.dataset.pos_sequence) {
                currentSeq = Number(previous.dataset.pos_sequence) + 1;
                break;
            }
            previous = previous.previousElementSibling;
        }
        if (!currentSeq) {
            currentSeq = 1;
        }

        const sequenceById = { [elementId]: currentSeq };

        while (next) {
            if (next == element) {
                next = next.nextElementSibling;
                if (!next) {
                    break;
                }
            }
            const nextSeq = Number(next.dataset.pos_sequence);
            if (nextSeq > currentSeq) {
                break;
            }
            currentSeq += 1;
            const nextId = Number(next.dataset.productId);
            if (!isNaN(nextId)) {
                sequenceById[nextId] = currentSeq;
            }
            next = next.nextElementSibling;
        }

        // Force a rerender on the screen
        for (const [id, seq] of Object.entries(sequenceById)) {
            const record = this.pos.models["product.template"].get(Number(id));
            record?.update({ pos_sequence: seq });
        }
        await this.pos.data.call("product.template", "set_pos_sequence", [sequenceById]);
    }

    onPointerDown(event, product) {
        if (isNaN(Number(product.id))) {
            return;
        }
        if (event.pointerType == "mouse") {
            this.longPressHandlers.onMouseDown(event, product);
            return;
        }
        this.longPressHandlers.onTouchStart(product);
    }

    getNumpadButtons() {
        const colorClassMap = {
            [localization.decimalPoint]: "o_colorlist_numpad o_colorlist_color_6",
            Backspace: "o_colorlist_numpad o_colorlist_color_1",
            "-": "o_colorlist_numpad o_colorlist_color_3",
        };

        const order = this.currentOrder;
        const defaultLastRowValues =
            DEFAULT_LAST_ROW.map((button) => button.value) + [BACKSPACE.value];

        return getButtons(DEFAULT_LAST_ROW, [
            {
                value: "quantity",
                text: _t("Qty"),
                disabled:
                    order?.getSelectedOrderline()?.isServiceFeeLine() &&
                    order?.preset_id?.service_fee_type === "percent",
            },
            {
                value: "discount",
                text: _t("%"),
                disabled:
                    this.pos.accessRight.disableLinediscount ||
                    order?.getSelectedOrderline()?.isServiceFeeLine(),
            },
            {
                value: "price",
                text: _t("Price"),
                disabled:
                    this.pos.accessRight.disablePriceButton ||
                    order?.getSelectedOrderline()?.isPartOfCombo(),
            },
            {
                ...BACKSPACE,
                disabled:
                    this.pos.accessRight.disableBackSpaceButton &&
                    !order.getSelectedOrderline()?.isDirty(),
            },
        ]).map((button) => ({
            ...button,
            disabled:
                button.disabled ||
                (button.value === SWITCHSIGN.value && !this.pos.accessRight.canSwitchSign) ||
                (order?.getSelectedOrderline()?.isServiceFeeLine() &&
                    order?.preset_id?.service_fee_type === "percent"),
            class: `
                ${defaultLastRowValues.includes(button.value) ? "" : ""}
                ${colorClassMap[button.value] || ""}
                ${this.pos.numpadMode === button.value ? "active" : ""}
                ${button.value === "quantity" ? "numpad-qty rounded-0" : ""}
                ${button.value === "price" ? "numpad-price rounded-0" : ""}
                ${button.value === "discount" ? "numpad-discount rounded-0" : ""}
            `,
        }));
    }
    onNumpadClick(buttonValue) {
        if (["quantity", "discount", "price"].includes(buttonValue)) {
            this.numberBuffer.capture();
            this.numberBuffer.reset();
            this.pos.numpadMode = buttonValue;
            return;
        }
        if (this.pos.getOrder().isRefund && buttonValue !== "Backspace") {
            return this.dialog.add(AlertDialog, {
                title: _t("%s update not allowed", this.pos.numpadMode),
                body: _t("You can not change the %s of the refund order.", this.pos.numpadMode),
            });
        }
        this.numberBuffer.sendKey(buttonValue);
    }
    get currentOrder() {
        return this.pos.getOrder();
    }
    get total() {
        return this.currentOrder?.currencyDisplayPrice || 0;
    }
    get items() {
        return this.pos.formatProductQty(
            this.currentOrder.lines?.reduce((items, line) => items + line.qty, 0) ?? 0,
            false
        );
    }
    getProductName(product) {
        return product.name;
    }
    get barcodeVideoScannerProps() {
        return {
            facingMode: "environment",
            onResult: (result) => {
                this.barcodeReader.scan(result);
            },
            onError: console.error,
            delayBetweenScan: 2000,
            cssClass: "w-100 h-100",
        };
    }
    async _getProductByBarcode(code) {
        let product = this.pos.models["product.product"].getBy("barcode", code.base_code);

        if (!product) {
            const productPackaging = this.pos.models["product.uom"].getBy(
                "barcode",
                code.base_code
            );
            product = productPackaging && productPackaging.product_id;
        }

        // GS1 GTINs are zero-padded to a fixed length, but product barcodes may be stored
        // without the leading zeros. Compute the stripped version as a fallback candidate.
        const strippedBarcode = /^0\d+$/.test(code.base_code)
            ? String(parseInt(code.base_code, 10))
            : null;

        if (!product && strippedBarcode) {
            product = this.pos.models["product.product"].getBy("barcode", strippedBarcode);
            if (!product) {
                const productPackaging = this.pos.models["product.uom"].getBy(
                    "barcode",
                    strippedBarcode
                );
                product = productPackaging && productPackaging.product_id;
            }
        }

        if (!product) {
            const barcodesToSearch = strippedBarcode
                ? [code.base_code, strippedBarcode]
                : [code.base_code];
            await this.pos.loadNewProducts([
                ["product_variant_ids.barcode", "in", barcodesToSearch],
            ]);

            // After loading, the local model contains all variants of the matched template.
            // Look up the specific variant by barcode instead of taking the first one.
            product =
                this.pos.models["product.product"].getBy("barcode", code.base_code) ||
                (strippedBarcode &&
                    this.pos.models["product.product"].getBy("barcode", strippedBarcode));
        }

        return product;
    }
    async _barcodeProductAction(code) {
        const product = await this._getProductByBarcode(code);
        if (!product) {
            this.soundEffects.play("scan-error");
            this.barcodeReader.showNotFoundNotification(code);
            return;
        }
        this.soundEffects.play("beep");

        if (!(await this.pos.canAddProductToCurrentOrder(product.product_tmpl_id))) {
            return;
        }

        const allocation = this.pos.autoCourseAllocation(product);
        const line = await this.pos.addLineToCurrentOrder(
            { product_id: product, product_tmpl_id: product.product_tmpl_id },
            { code, hideUoMSelection: true },
            product.needToConfigure()
        );
        this.pos.cleanAutoCourseAllocation(line, allocation);

        this.numberBuffer.reset();
        if (line) {
            this.showOptionalProductPopupIfNeeded(product);
        }
    }
    async _getPartnerByBarcode(code) {
        let partner = this.pos.models["res.partner"].getBy("barcode", code.code);
        if (!partner) {
            partner = await this.pos.data.searchRead("res.partner", [["barcode", "=", code.code]]);
            partner = partner.length > 0 && partner[0];
        }
        return partner;
    }
    async _barcodeOrderAction(code) {
        const uuid = this.pos.getScannedOrderUuid(code.code);
        const order = await this.pos.loadScannedOrder(uuid);
        if (!order) {
            this.soundEffects.play("scan-error");
            this.barcodeReader.showNotFoundNotification(code);
            return;
        }
        this.soundEffects.play("beep");
        this.pos.ui.stopCameraScan();
        if (order.finalized) {
            this.pos.navigate("TicketScreen", { orderUuid: order.uuid, autoSelectOrder: false });
        } else {
            await this.pos.openExistingOrder(order);
        }
    }
    async _barcodePartnerAction(code) {
        const partner = await this._getPartnerByBarcode(code);
        if (partner) {
            this.soundEffects.play("beep");
            if (this.currentOrder.getPartner() !== partner) {
                this.pos.setPartnerToCurrentOrder(partner);
            }
            return;
        }
        this.soundEffects.play("scan-error");
        this.barcodeReader.showNotFoundNotification(code);
    }
    _barcodeDiscountAction(code) {
        var last_orderline = this.currentOrder.getLastOrderline();
        if (last_orderline) {
            this.pos.setDiscountFromUI(last_orderline, code.value);
        }
    }
    /**
     * Add a product to the current order using the product identifier and lot number from parsed results.
     * This function retrieves the product identifier and lot number from the `parsed_results` parameter.
     * It then uses these values to retrieve the product and add it to the current order.
     */
    async _barcodeGS1Action(parsed_results) {
        const productBarcode = parsed_results.find((element) => element.type === "product");
        const lotBarcode = parsed_results.find((element) => element.type === "lot");
        const qty = parsed_results.find((element) => element.type === "quantity");
        const product = await this._getProductByBarcode(productBarcode);

        if (!product) {
            this.soundEffects.play("scan-error");
            this.barcodeReader.showNotFoundNotification(
                parsed_results.find((element) => element.type === "product")
            );
            return;
        }
        this.soundEffects.play("beep");

        if (!(await this.pos.canAddProductToCurrentOrder(product.product_tmpl_id))) {
            return;
        }

        const vals = { product_id: product, product_tmpl_id: product.product_tmpl_id };
        if (
            qty &&
            product.uom_id &&
            qty.rule?.associated_uom_id &&
            product.uom_id.id == qty.rule.associated_uom_id[0]
        ) {
            vals.qty = qty.value;
        } else {
            const uoms = this.pos.models["product.uom"];
            const packaging =
                uoms.getBy("barcode", productBarcode.code) ||
                uoms.getBy("barcode", productBarcode.code.replace(/^0+/, ""));
            if (
                packaging &&
                product.product_tmpl_id
                    .getPackagingUoms(product)
                    .some((uom) => uom.id === packaging.uom_id.id)
            ) {
                vals.product_uom_id = packaging.uom_id;
            } else if (packaging) {
                vals.qty = packaging.uom_id.factor / product.product_tmpl_id.uom_id.factor;
            }
        }

        const line = await this.pos.addLineToCurrentOrder(
            vals,
            { code: lotBarcode, hideUoMSelection: true },
            product.needToConfigure()
        );
        this.numberBuffer.reset();
        if (line) {
            this.showOptionalProductPopupIfNeeded(product);
        }
    }
    displayAllControlPopup() {
        this.dialog.add(ControlButtonsPopup);
    }

    toggleProductMobileScreenDisplayMode() {
        this.pos.ui.stopCameraScan();
        this.pos.ui.toggleProductMobileScreenDisplayMode();
    }

    getProductImage(product) {
        return product.getImageUrl();
    }

    get searchWord() {
        return this.pos.searchProductWord.trim();
    }

    async addProductToOrder(product) {
        if (!(await this.pos.canAddProductToCurrentOrder(product))) {
            return;
        }
        const options = {};
        if (this.searchWord && product.isConfigurable()) {
            const searchWord = this.searchWord;
            const searchedProduct = product.product_variant_ids.filter(
                (p) =>
                    (p.barcode && p.barcode.includes(searchWord)) ||
                    (p.default_code &&
                        p.default_code.toLowerCase().includes(searchWord.toLowerCase()))
            );
            if (searchedProduct.length === 1) {
                options["presetVariant"] = searchedProduct[0];
            }
        }
        const line = await this.pos.addLineToCurrentOrder({ product_tmpl_id: product }, options);
        if (line) {
            this.showOptionalProductPopupIfNeeded(product);
        }

        return line;
    }
    showOptionalProductPopupIfNeeded(product) {
        if (product.pos_optional_product_ids?.length) {
            this.dialog.add(OptionalProductPopup, {
                productTemplate: product,
            });
        }
    }

    async fastValidate(paymentMethod) {
        try {
            this.isValidatingOrder = true;
            await this.pos.validateOrderFast(paymentMethod);
        } finally {
            this.isValidatingOrder = false;
        }
    }
}

registry.category("pos_pages").add("ProductScreen", {
    name: "ProductScreen",
    component: ProductScreen,
    route: `/pos/ui/${odoo.pos_config_id}/product/{string:orderUuid}`,
    params: {
        orderUuid: true,
        orderFinalized: false,
    },
});
