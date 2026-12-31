import { useLayoutEffect } from "@web/owl2/utils";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { Component, proxy } from "@odoo/owl";
import { Orderline } from "@point_of_sale/app/components/orderline/orderline";
import { useService } from "@web/core/utils/hooks";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { parseFloat } from "@web/views/fields/parsers";
import { OrderDisplay } from "@point_of_sale/app/components/order_display/order_display";
import { ChoseComboPopup } from "@point_of_sale/app/components/popups/chose_combo_popup/chose_combo_popup";

export class OrderSummary extends Component {
    static template = "point_of_sale.OrderSummary";
    static components = {
        Orderline,
        OrderDisplay,
    };
    static props = {};

    setup() {
        super.setup();
        this.numberBuffer = useService("number_buffer");
        this.dialog = useService("dialog");
        this.pos = usePos();
        this.state = proxy({
            potentialCombos: [],
        });

        this.numberBuffer.use({
            triggerAtInput: (...args) => this.updateSelectedOrderline(...args),
            useWithBarcode: true,
        });

        this.updatePotentialCombos();

        useLayoutEffect(
            () => {
                // We update the potential combos when the order changes
                // or the quantity of the items changes.
                this.updatePotentialCombos();
            },
            () => [this.currentOrder.totalQuantity, this.currentOrder.id]
        );
    }

    updatePotentialCombos() {
        this.state.potentialCombos = this.pos.getApplicableProductCombo("limited");
    }

    get currentOrder() {
        return this.pos.selectedOrder;
    }

    clickLine(ev, orderline) {
        ev.stopPropagation();
        this.numberBuffer.reset();

        if (!orderline.isSelected()) {
            this.pos.selectOrderLine(this.currentOrder, orderline);
        } else {
            this.pos.getOrder().uiState.selected_orderline_uuid = null;
        }
    }

    async onOrderlineLongPress(ev, orderline) {
        const order = this.currentOrder;
        order.assertEditable();

        // If combo line, edit its parent instead
        if (orderline.combo_parent_id) {
            orderline = orderline.combo_parent_id;
        }

        // Prevent if already sent to kitchen
        if (typeof order.id === "number") {
            if (orderline.prep_line_ids.length > 0) {
                this.dialog.add(AlertDialog, {
                    title: _t("Cannot edit orderline"),
                    body: _t(
                        "This orderline has already been sent to the kitchen and cannot be edited."
                    ),
                });
                return false;
            }
        }

        // Init orderline
        const productTemplate = orderline.product_id.product_tmpl_id;
        const values = {
            product_tmpl_id: productTemplate,
            product_id: orderline.product_id,
            qty: orderline.qty,
            price_extra: 0,
        };

        // Configurable product
        const beforeValues = { ...values };
        let keepGoing = await this.pos.handleConfigurableProduct(
            values,
            productTemplate,
            {
                line: orderline,
            },
            true
        );
        if (keepGoing === false) {
            return false;
        }

        // Combo product
        keepGoing = await this.pos.handleComboProduct(values, order, true, {
            line: orderline,
        });
        if (keepGoing === false) {
            return false;
        }

        if (JSON.stringify(values) === JSON.stringify(beforeValues)) {
            return false;
        }

        // Price unit
        this.pos.handlePriceUnit(values, order, undefined);

        // Update orderline
        if (values.attribute_value_ids !== undefined) {
            orderline.attribute_value_ids = values.attribute_value_ids.map((a) => a[1]);
        }
        if (values.custom_attribute_value_ids !== undefined) {
            const createManyCustomAttributeValues = values.custom_attribute_value_ids.map(
                (a) => a[1]
            );
            orderline.custom_attribute_value_ids = this.pos.models[
                "product.attribute.custom.value"
            ].createMany(createManyCustomAttributeValues);
        }
        orderline.price_extra = values.price_extra;
        orderline.qty = values.qty;
        if (values.product_id) {
            orderline.product_id = values.product_id;
        }
        if (values.combo_line_ids !== undefined) {
            while (orderline.combo_line_ids.length > 0) {
                this.pos.models["pos.order.line"].delete(orderline.combo_line_ids[0]);
            }
            orderline.combo_line_ids = values.combo_line_ids || [];
        }
        if (values.price_unit !== undefined) {
            orderline.price_unit = values.price_unit;
        }
        orderline.setFullProductName();

        // Try to merge the orderline
        this.pos.tryMergeOrderline(order, orderline, orderline.price_type !== "manual");
        return true;
    }

    async updateSelectedOrderline({ buffer, key }) {
        const order = this.pos.getOrder();
        const selectedLine = order.getSelectedOrderline();
        // Handling negation of value on first input
        if (buffer === "-0" && key == "-") {
            if (this.pos.numpadMode === "quantity" && !selectedLine.refunded_orderline_id) {
                buffer = selectedLine.getQuantity() * -1;
            } else if (this.pos.numpadMode === "discount") {
                buffer = selectedLine.getDiscount() * -1;
            } else if (this.pos.numpadMode === "price") {
                const inversePrice = selectedLine.price_unit * -1;
                const shouldTakeLineTotal = selectedLine.product_id.to_weight;
                buffer = inversePrice * (shouldTakeLineTotal ? selectedLine.getQuantity() : 1);
            }
            this.numberBuffer.state.buffer = buffer.toString();
        }
        // This validation must not be affected by `disallowLineQuantityChange`
        if (selectedLine && selectedLine.isTipLine() && this.pos.numpadMode !== "price") {
            /**
             * You can actually type numbers from your keyboard, while a popup is shown, causing
             * the number buffer storage to be filled up with the data typed. So we force the
             * clean-up of that buffer whenever we detect this illegal action.
             */
            this.numberBuffer.reset();
            if (key === "Backspace") {
                this._setValue("remove");
            } else {
                this.dialog.add(AlertDialog, {
                    title: _t("Cannot modify a tip"),
                    body: _t("Customer tips, cannot be modified directly"),
                });
            }
            return;
        }

        if (selectedLine?.isServiceFeeLine() && order.preset_id?.service_fee_type !== "fixed") {
            this.numberBuffer.reset();
            if (key === "Backspace") {
                this.dialog.add(AlertDialog, {
                    title: _t("Cannot modify a service fee"),
                    body: _t("Service fees cannot be modified from the order."),
                });
            }
            return;
        }

        if (
            selectedLine &&
            this.pos.numpadMode === "quantity" &&
            this.pos.disallowLineQuantityChange()
        ) {
            await this._showDecreaseQuantityPopup();
            if (selectedLine.getQuantity() === 0) {
                this._setValue("remove");
            }
            return;
        } else if (
            selectedLine &&
            this.pos.numpadMode === "discount" &&
            this.pos.restrictLineDiscountChange()
        ) {
            this.numberBuffer.reset();
            const inputNumber = await makeAwaitable(this.dialog, NumberPopup, {
                startingValue: selectedLine.getDiscount() || 10,
                title: _t("Set the new discount"),
            });
            if (inputNumber) {
                await this.pos.setDiscountFromUI(selectedLine, inputNumber);
            }
            return;
        } else if (
            selectedLine &&
            this.pos.numpadMode === "price" &&
            this.pos.restrictLinePriceChange()
        ) {
            this.numberBuffer.reset();
            const inputNumber = await makeAwaitable(this.dialog, NumberPopup, {
                startingValue: selectedLine.prices.total_excluded_currency,
                title: _t("Set the new price"),
            });
            if (inputNumber) {
                await this.setLinePrice(selectedLine, inputNumber);
            }
            return;
        }
        const val = buffer === null ? "remove" : buffer;
        this._setValue(val);
        if (val == "remove") {
            this.numberBuffer.reset();
            this.pos.numpadMode = "quantity";
        }
    }

    _setValue(val) {
        const { numpadMode } = this.pos;
        let selectedLine = this.currentOrder.getSelectedOrderline();
        if (selectedLine) {
            if (numpadMode === "quantity") {
                if (selectedLine.combo_parent_id) {
                    selectedLine = selectedLine.combo_parent_id;
                }
                if (val === "remove") {
                    this.currentOrder.removeOrderline(selectedLine);
                } else {
                    const result = selectedLine.setQuantity(
                        val,
                        Boolean(selectedLine.combo_line_ids?.length)
                    );
                    if (result !== true) {
                        this.dialog.add(AlertDialog, result);
                        this.numberBuffer.reset();
                    }
                }
            } else if (numpadMode === "discount" && val !== "remove") {
                if (selectedLine.combo_parent_id) {
                    selectedLine = selectedLine.combo_parent_id;
                }
                this.pos.setDiscountFromUI(selectedLine, val);
            } else if (numpadMode === "price" && val !== "remove") {
                this.setLinePrice(selectedLine, val);
            }
        }
    }

    async setLinePrice(line, price) {
        line.price_type = "manual";
        if (line.product_id.to_weight) {
            const parsedPrice = typeof price === "number" ? price : parseFloat(price);
            const val = line.price_unit ? parsedPrice / line.price_unit : 0;
            line.setQuantity(val, false);
        } else {
            line.setUnitPrice(price);
        }
    }

    /**
     * @param {Object} [options={}]
     * @param {(value: string) => string} [options.formatDisplayedValue]
     * @param {(value: string) => string} [options.parseQuantityValue]
     */
    async _showDecreaseQuantityPopup(options = {}) {
        this.numberBuffer.reset();
        let inputNumber = await makeAwaitable(this.dialog, NumberPopup, {
            title: _t("Set the new quantity"),
            formatDisplayedValue: options.formatDisplayedValue,
        });
        if (inputNumber) {
            inputNumber = options.parseQuantityValue
                ? options.parseQuantityValue(inputNumber)
                : inputNumber;
            const newQuantity = inputNumber && inputNumber !== "" ? parseFloat(inputNumber) : null;
            return await this.updateQuantityNumber(newQuantity);
        }
    }
    async updateQuantityNumber(newQuantity) {
        if (newQuantity !== null) {
            let selectedLine = this.currentOrder.getSelectedOrderline();
            if (selectedLine.combo_parent_id) {
                selectedLine = selectedLine.combo_parent_id;
            }
            const currentQuantity = selectedLine.getQuantity();
            if (newQuantity >= currentQuantity) {
                selectedLine.setQuantity(newQuantity, Boolean(selectedLine.combo_line_ids?.length));
            } else if (newQuantity >= selectedLine.uiState.savedQuantity) {
                await this.handleDecreaseUnsavedLine(newQuantity);
            } else {
                await this.handleDecreaseLine(newQuantity);
            }
            return true;
        }
        return false;
    }
    async handleDecreaseUnsavedLine(newQuantity) {
        let selectedLine = this.currentOrder.getSelectedOrderline();
        if (selectedLine.combo_parent_id) {
            selectedLine = selectedLine.combo_parent_id;
        }
        const decreaseQuantity = selectedLine.getQuantity() - newQuantity;
        selectedLine.setQuantity(newQuantity, Boolean(selectedLine.combo_line_ids?.length));
        return decreaseQuantity;
    }
    async handleDecreaseLine(newQuantity) {
        let selectedLine = this.currentOrder.getSelectedOrderline();
        if (selectedLine.combo_parent_id) {
            selectedLine = selectedLine.combo_parent_id;
        }
        let current_saved_quantity = selectedLine.uiState.savedQuantity;
        const decreaseLineUuid = selectedLine.uiState.decreaseLineUuid;
        if (decreaseLineUuid) {
            const decreaseLine = this.currentOrder.lines.find(
                (line) => line.uuid === decreaseLineUuid
            );
            if (decreaseLine?.qty < 0) {
                current_saved_quantity += decreaseLine.qty;
            }
        }
        const newLine = this.getNewLine();
        const decreasedQuantity = current_saved_quantity - newQuantity;
        if (decreasedQuantity != 0) {
            newLine.setQuantity(-decreasedQuantity + newLine.getQuantity(), true);
        }
        if (newLine !== selectedLine && selectedLine.uiState.savedQuantity != 0) {
            selectedLine.setQuantity(
                selectedLine.uiState.savedQuantity,
                Boolean(selectedLine.combo_line_ids?.length)
            );
        }
        return decreasedQuantity;
    }
    getNewLine() {
        let selectedLine = this.currentOrder.getSelectedOrderline();
        if (selectedLine.combo_parent_id) {
            selectedLine = selectedLine.combo_parent_id;
        }
        let newLine = selectedLine;
        if (selectedLine.uiState.savedQuantity != 0) {
            const existingUuid = selectedLine.uiState.decreaseLineUuid;
            if (existingUuid) {
                const existing = selectedLine.order_id.lines.find(
                    (line) => line.uuid === existingUuid
                );
                if (existing?.qty < 0) {
                    return existing;
                }
            }
            const data = selectedLine.serializeForORM({ keepCommands: true });
            delete data.id;
            delete data.uuid;
            newLine = this.pos.models["pos.order.line"].create(
                {
                    ...data,
                    order_id: selectedLine.order_id,
                    refunded_orderline_id: selectedLine.refunded_orderline_id,
                },
                false,
                true
            );
            newLine.setQuantity(0);
            selectedLine.uiState.decreaseLineUuid = newLine.uuid;
        }
        return newLine;
    }
    get isComboApplicable() {
        return this.state.potentialCombos.length > 0;
    }
    getSortedBestPotentialCombos() {
        const bestCombos = {
            applicable: [],
            upsell: [],
        };
        this.pos.getApplicableProductCombo("combinations").forEach((applicable) => {
            applicable.comboPrice = applicable.productTmpl.getPrice(
                this.currentOrder.pricelist_id,
                applicable.combinationsQty
            );
            applicable.numberOfUpsell = Object.values(applicable.combinations[0]).reduce(
                (acc, combo) => {
                    if (combo.upsell) {
                        return acc + 1;
                    }
                    return acc;
                },
                0
            );
            if (applicable.numberOfUpsell > 0) {
                bestCombos.upsell.push(applicable);
            } else {
                bestCombos.applicable.push(applicable);
            }
        });
        bestCombos.applicable.sort((a, b) => b.comboPrice - a.comboPrice);
        bestCombos.upsell.sort((a, b) => {
            if (a.numberOfUpsell === b.numberOfUpsell) {
                return b.comboPrice - a.comboPrice;
            }
            return a.numberOfUpsell - b.numberOfUpsell;
        });
        return bestCombos;
    }
    get bestComboName() {
        let name = `
            ${this.state.potentialCombos[0].quantity} ${this.state.potentialCombos[0].productTmpl.display_name}`;
        if (this.state.potentialCombos.length > 1) {
            name += " + Others";
        }
        return name;
    }
    async applyBestCombo(keepOpen = false) {
        let comboToApply = false;
        const bestPotentialCombos = this.getSortedBestPotentialCombos();
        if (
            bestPotentialCombos.upsell.length + bestPotentialCombos.applicable.length >
            (keepOpen ? 0 : 1)
        ) {
            comboToApply = await makeAwaitable(this.dialog, ChoseComboPopup, {
                potentialCombos: bestPotentialCombos,
            });
        } else if (bestPotentialCombos.applicable.length == 1) {
            comboToApply = bestPotentialCombos.applicable[0];
        } else if (bestPotentialCombos.upsell.length == 1) {
            comboToApply = bestPotentialCombos.upsell[0];
        }
        if (comboToApply) {
            // Apply combo
            comboToApply = this.pos.getApplicableProductCombo("full", comboToApply.productTmpl);
            await this.pos.createComboFromLines(
                comboToApply[0].productTmpl,
                comboToApply[0].combinations
            );
            // If more combo applicable left, keep popup opened
            await this.applyBestCombo(true);
        }
    }
}
