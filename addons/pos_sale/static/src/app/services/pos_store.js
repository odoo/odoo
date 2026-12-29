import { effect, untrack } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { parseFloat } from "@web/views/fields/parsers";
import { SelectionPopup } from "@point_of_sale/app/components/popups/selection_popup/selection_popup";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { enhancedButtons, DECIMAL } from "@point_of_sale/app/components/numpad/numpad";
import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { accountTaxHelpers } from "@account/helpers/account_tax";
import { location } from "@web/core/browser/browser";

patch(PosStore.prototype, {
    async setup() {
        const url = new URL(location.href);
        const soId = parseInt(url.searchParams.get("pay_sale_order")) || false;
        if (soId) {
            url.searchParams.delete("pay_sale_order");
            window.history.replaceState(window.history.state, "", url);
        }
        this.pendingSaleOrderId = soId;
        await super.setup(...arguments);
        if (soId) {
            this.payWhenLoggedIn(soId);
        }
    },
    payWhenLoggedIn(soId) {
        let done = false;
        let dispose = null;
        // The login screens set the cashier before they navigate away: wait for both.
        dispose = effect(() => {
            const screen = this.router.currentScreen();
            if (
                done ||
                !this.accessRight.cashier ||
                ["LoginScreen", "SaverScreen"].includes(screen)
            ) {
                return;
            }
            done = true;
            dispose?.();
            untrack(() => this.payPendingSaleOrder(soId));
        });
        if (done) {
            dispose();
        }
    },
    async payPendingSaleOrder(soId) {
        // resume a draft order that already settles this sale order instead of settling it twice
        const existingOrder = this.getOpenOrders().find((order) =>
            order.lines.some(
                (line) => line.sale_order_origin_id?.id === soId && line.sale_order_line_id
            )
        );
        if (existingOrder) {
            this.pendingSaleOrderId = false;
            this.setOrder(existingOrder);
        } else {
            let saleOrder;
            this.ui.block();
            try {
                saleOrder = await this._getSaleOrder(soId);
            } catch (error) {
                console.error(error);
                this.pendingSaleOrderId = false;
                this.notification.add(_t("Could not load the sale order for payment."), {
                    type: "danger",
                });
                return;
            } finally {
                this.ui.unblock();
            }
            // don't mix the sale order into a restored draft order
            if (!this.getOrder() || this.getOrder().lines.length) {
                this.addNewOrder();
            }
            this.pendingSaleOrderId = false;
            // In restaurant, race with FloorScreen: its resetTable() removes this order before
            // settleSO() adds lines. Navigating to ProductScreen avoids it.
            this.navigate("ProductScreen", { orderUuid: this.getOrder().uuid });
            // not blocked: settleSO may ask the cashier (pos_sale_stock's SN/Lots dialog)
            await this._processSaleOrder(saleOrder, { settle: true });
        }
        if (this.getOrder().lines.length) {
            await this.pay();
        }
    },
    shouldSelectPreset(order) {
        return !this.pendingSaleOrderId && super.shouldSelectPreset(order);
    },
    async onClickSaleOrder(clickedOrderId) {
        const sale_order = await this._getSaleOrder(clickedOrderId);
        await this._processSaleOrder(sale_order);
    },
    async _processSaleOrder(sale_order, { settle = false } = {}) {
        const currentSaleOrigin = this.getOrder()
            .getOrderlines()
            .find((line) => line.sale_order_origin_id)?.sale_order_origin_id;
        if (currentSaleOrigin?.id) {
            const linkedSO = await this._getSaleOrder(currentSaleOrigin.id);
            if (
                linkedSO.partner_id?.id !== sale_order.partner_id?.id ||
                linkedSO.partner_invoice_id?.id !== sale_order.partner_invoice_id?.id ||
                linkedSO.partner_shipping_id?.id !== sale_order.partner_shipping_id?.id
            ) {
                this.addNewOrder({
                    partner_id: sale_order.partner_id,
                });
                this.notification.add(_t("A new order has been created."));
            }
        }
        if (sale_order.partner_id) {
            this.getOrder().setPartner(sale_order.partner_id);
        }

        // Fiscal position should be set after the partner is set
        // to ensure that the fiscal position is correctly computed
        // based on sale order.
        const orderFiscalPos = sale_order.fiscal_position_id;
        this.getOrder().update({
            fiscal_position_id: orderFiscalPos,
        });

        const selectedOption = settle
            ? "settle"
            : await makeAwaitable(this.dialog, SelectionPopup, {
                  title: _t("What do you want to do?"),
                  list: [
                      { id: "0", label: _t("Settle the order"), item: "settle" },
                      {
                          id: "1",
                          label: _t("Apply a down payment (percentage)"),
                          item: "dpPercentage",
                      },
                      {
                          id: "2",
                          label: _t("Apply a down payment (fixed amount)"),
                          item: "dpAmount",
                      },
                  ],
              });
        if (!selectedOption) {
            return;
        }
        selectedOption == "settle"
            ? await this.settleSO(sale_order, orderFiscalPos)
            : await this.downPaymentSO(sale_order, selectedOption == "dpPercentage");
        this.selectOrderLine(this.getOrder(), this.getOrder().lines.at(-1));
    },
    async _getSaleOrder(id) {
        const result = await this.data.callRelated("sale.order", "load_sale_order_from_pos", [
            id,
            this.config.id,
        ]);
        const sale_order = result["sale.order"][0];
        const customValueIds = (sale_order.order_line || []).flatMap(
            (l) => l.raw.product_custom_attribute_value_ids || []
        );
        if (customValueIds.length) {
            await this.data.read("product.attribute.custom.value", customValueIds);
        }
        return sale_order;
    },
    getConvertedQuantityFromSaleOrderline(convertedLine, _soLine) {
        // A delivered line can still be unpaid, `_get_qty_to_move` avoids delivering it twice
        return convertedLine.product_uom_qty - convertedLine.qty_invoiced;
    },
    async settleSO(sale_order, orderFiscalPos) {
        const order = this.getOrder();
        const lineCountBeforeSettle = order.lines.length;
        // Suppress expensive reactive work (order summary and customer display
        // re-renders, loyalty updates) for the whole settle. Not in uiState:
        // that is persisted, so a reload mid-settle would restore a stuck flag.
        order._isSettlingSO = true;
        try {
            if (sale_order.pricelist_id) {
                this.getOrder().setPricelist(sale_order.pricelist_id);
            }
            let previousProductLine = null;

            const converted_lines = await this.data.call("sale.order.line", "read_converted", [
                sale_order.order_line.map((l) => l.id),
            ]);
            const state = this.initLoadState();
            for (const line of sale_order.order_line) {
                if (this.isSaleOrderLineNote(line)) {
                    if (previousProductLine) {
                        const previousNote = previousProductLine.customer_note;
                        previousProductLine.customer_note = previousNote
                            ? previousNote + "--" + line.name
                            : line.name;
                    }
                    continue;
                }

                if (line.is_downpayment) {
                    line.product_id = this.config.down_payment_product_id;
                } else if (!line.display_type && !line.product_id) {
                    line.product_id = this.config.default_product_id;
                }

                const taxes =
                    orderFiscalPos?.getTaxesAfterFiscalPosition(line.tax_ids) || line.tax_ids;
                const newLineValues = {
                    product_tmpl_id: line.product_id?.product_tmpl_id,
                    product_id: line.product_id,
                    qty: line.product_uom_qty,
                    price_unit: line.price_unit,
                    price_type: "automatic",
                    tax_ids: taxes.map((tax) => ["link", tax]),
                    sale_order_origin_id: sale_order,
                    sale_order_line_id: line,
                    customer_note: line.customer_note,
                    description: line.name,
                    order_id: this.getOrder(),
                    attribute_value_ids: [
                        ...(line.product_no_variant_attribute_value_ids || [])
                            .filter((ptav) => !ptav.is_custom)
                            .map((ptav) => ["link", ptav]),
                        ...(line.product_custom_attribute_value_ids || []).flatMap(
                            ({ custom_product_template_attribute_value_id: ptav }) =>
                                ptav ? [["link", ptav]] : []
                        ),
                    ],
                    custom_attribute_value_ids: (line.product_custom_attribute_value_ids || []).map(
                        (cav) => [
                            "create",
                            {
                                custom_product_template_attribute_value_id:
                                    cav.custom_product_template_attribute_value_id,
                                custom_value: cav.custom_value,
                            },
                        ]
                    ),
                };
                if (["line_section", "line_subsection"].includes(line.display_type)) {
                    continue;
                }
                const converted_line = converted_lines.find((l) => l.id === line.id);
                newLineValues.qty = this.getConvertedQuantityFromSaleOrderline(
                    converted_line,
                    line
                );
                if (!newLineValues.qty || newLineValues.qty === 0) {
                    continue;
                }

                if (line.is_downpayment) {
                    newLineValues.extra_tax_data =
                        accountTaxHelpers.reverse_quantity_base_line_extra_tax_data(
                            line.extra_tax_data
                        );
                }
                const newLine = await this.addLineToCurrentOrder(newLineValues, {}, false);
                previousProductLine = newLine;
                await this.updateSOLines(line, converted_line, newLine, newLineValues, state);
            }
        } finally {
            order._isSettlingSO = false;
        }
        // Add a down payment for transactions when automatic invoice is disabled
        const paidDiff = this.getOrder().amount_total - sale_order.amount_unpaid;
        const currency = sale_order.currency_id || this.currency;
        if (currency.isPositive(sale_order.amount_paid) && !currency.isZero(paidDiff)) {
            this.addDownPaymentProductOrderlineToOrder(sale_order, -paidDiff, false);
        }

        if (order.lines.length === lineCountBeforeSettle) {
            this.notification.add(_t("There is nothing left to settle on this sale order."), {
                type: "warning",
            });
        }
    },

    async updateSOLines(line, convertedLine, newLine, newLineValues, state) {
        newLine.setUnitPrice(convertedLine.price_unit);
        newLine.setDiscount(line.discount);
        this.splitSOLine(line, convertedLine, newLine, newLineValues, state);
    },

    splitSOLine(line, convertedLine, newLine, newLineValues, state) {
        const productUnit = line.product_id.uom_id;
        if (!productUnit || productUnit.is_pos_groupable) {
            return [];
        }

        const splittedLines = [];
        let remainingQuantity = newLine.qty;
        const priceUnit = newLine.price_unit;

        newLineValues.product_id = newLine.product_id;
        newLine.delete();

        while (!productUnit.isZero(remainingQuantity)) {
            const splittedLine = this.models["pos.order.line"].create({
                ...newLineValues,
            });
            splittedLine.setQuantity(Math.min(remainingQuantity, 1.0), true);
            splittedLine.setUnitPrice(priceUnit);
            splittedLine.setDiscount(line.discount);

            remainingQuantity -= splittedLine.qty;
            splittedLines.push(splittedLine);
        }

        return splittedLines;
    },

    prepareSoBaseLineForTaxesComputationExtraValues(so, soLine) {
        const extraValues = { currency_id: so.currency_id || this.company.currency_id };
        return {
            ...extraValues,
            quantity: soLine.is_downpayment ? -1 : soLine.product_uom_qty,
            tax_ids: soLine.tax_ids,
            partner_id: so.partner_id,
            product_id: soLine.product_id,
            extra_tax_data: soLine.is_downpayment
                ? accountTaxHelpers.reverse_quantity_base_line_extra_tax_data(soLine.extra_tax_data)
                : soLine.extra_tax_data,
        };
    },
    getSaleOrderBaseLines(saleOrder) {
        const baseLines = [];
        for (const saleOrderLine of saleOrder.order_line.filter((soLine) => !soLine.display_type)) {
            baseLines.push(
                accountTaxHelpers.prepare_base_line_for_taxes_computation(
                    saleOrderLine,
                    this.prepareSoBaseLineForTaxesComputationExtraValues(saleOrder, saleOrderLine)
                )
            );
        }
        accountTaxHelpers.add_tax_details_in_base_lines(baseLines, this.company);
        accountTaxHelpers.round_base_lines_tax_details(baseLines, this.company);
        return baseLines;
    },
    getDownPaymentBaseAmount(baseLines) {
        const fixedBaseLines = accountTaxHelpers.dispatch_taxes_into_new_base_lines(
            baseLines,
            this.company,
            (baseLine, taxData) => !accountTaxHelpers.can_be_discounted(taxData.tax)
        );
        const baseLinesAggregatedValues = accountTaxHelpers.aggregate_base_lines_tax_details(
            fixedBaseLines,
            (_baseLine, _taxData) => true
        );
        const valuesPerGroupingKey =
            accountTaxHelpers.aggregate_base_lines_aggregated_values(baseLinesAggregatedValues);
        return Object.values(valuesPerGroupingKey).reduce(
            (total, values) => total + values.base_amount_currency + values.tax_amount_currency,
            0
        );
    },

    async downPaymentSO(saleOrder, isPercentage) {
        const colorClassMap = {
            [DECIMAL.value]: "o_colorlist_numpad o_colorlist_color_6",
            Backspace: "o_colorlist_numpad o_colorlist_color_1",
            "+10": "o_colorlist_numpad o_colorlist_color_10",
            "+20": "o_colorlist_numpad o_colorlist_color_10",
            "+50": "o_colorlist_numpad o_colorlist_color_10",
            "-": "o_colorlist_numpad o_colorlist_color_3",
        };

        const baseAmount = isPercentage
            ? this.getDownPaymentBaseAmount(this.getSaleOrderBaseLines(saleOrder))
            : 0;
        const payload = await makeAwaitable(this.dialog, NumberPopup, {
            title: _t("Down Payment"),
            subtitle: _t("Due balance: %s", this.formatCurrency(saleOrder.amount_unpaid)),
            buttons: enhancedButtons().map((button) => ({
                ...button,
                class: `${colorClassMap[button.value] || ""}`,
            })),
            confirmButtonLabel: _t("Apply"),
            formatDisplayedValue: (x) => (isPercentage ? `${x} %` : x),
            feedback: (buffer) =>
                isPercentage && buffer
                    ? `(${this.formatCurrency((baseAmount * parseFloat(buffer)) / 100)})`
                    : "",
        });
        if (!payload) {
            return;
        }

        const amount = parseFloat(payload);
        this.addDownPaymentProductOrderlineToOrder(saleOrder, amount, isPercentage);
    },
    addDownPaymentProductOrderlineToOrder(saleOrder, amount, isPercentage) {
        let percentage_value = 0;
        if (isPercentage) {
            percentage_value = amount;
        }
        const saleOrderLines = saleOrder.order_line.filter((soLine) => !soLine.display_type);
        const baseLines = this.getSaleOrderBaseLines(saleOrder);
        if (isPercentage) {
            amount = (this.getDownPaymentBaseAmount(baseLines) * amount) / 100.0;
        }

        const downPaymentProduct = this.config.down_payment_product_id;
        const groupingFunction = (base_line) => ({
            grouping_key: { product_id: downPaymentProduct },
            raw_grouping_key: { product_id: downPaymentProduct.id },
        });
        const downPaymentBaseLines = accountTaxHelpers.prepare_down_payment_lines(
            baseLines.filter((baseLine) => !baseLine.record.is_downpayment),
            this.company,
            "fixed",
            amount,
            {
                computation_key: "down_payment", // TODO: won't work with multiple down payment on the same order... is it a problem?
                grouping_function: groupingFunction,
            }
        );

        // Update the pos order.
        for (const baseLine of downPaymentBaseLines) {
            // Find the sale order lines that are impacted by this down payment line.
            const taxIds = new Set(baseLine.tax_ids.map((tax) => tax.id));
            const matchedSaleOrderLines = [];
            for (const saleOrderLine of saleOrderLines) {
                // TODO: use '!saleOrderLine.is_down_payment' instead?
                // TODO: 'product_id' is always set on a SO line, correct?
                if (
                    !saleOrderLine.product_id ||
                    saleOrderLine.product_id.id === downPaymentProduct.id
                ) {
                    continue;
                }

                const saleOrderLineTaxIds = saleOrderLine.tax_ids.map((tax) => tax.id);
                if (
                    saleOrderLineTaxIds.length === taxIds.size &&
                    saleOrderLineTaxIds.every((taxId) => taxIds.has(taxId))
                ) {
                    matchedSaleOrderLines.push(saleOrderLine);
                }
            }

            this.addLineToCurrentOrder({
                pos: this,
                order: saleOrder,
                product_id: baseLine.product_id,
                product_tmpl_id: baseLine.product_id.product_tmpl_id,
                price: baseLine.price_unit,
                price_unit: baseLine.price_unit,
                price_type: "automatic",
                sale_order_origin_id: saleOrder,
                down_payment_details: matchedSaleOrderLines.map((saleOrderLine) => ({
                    product_name: saleOrderLine.product_id.display_name,
                    product_uom_qty: saleOrderLine.product_uom_qty,
                    price_unit: saleOrderLine.price_unit,
                    total: saleOrderLine.price_total,
                    percentage_value: isPercentage ? percentage_value : 0,
                })),
                tax_ids: [["link", ...baseLine.tax_ids]],
                extra_tax_data: accountTaxHelpers.export_base_line_extra_tax_data(baseLine),
            });
        }
    },
    selectOrderLine(order, line) {
        super.selectOrderLine(...arguments);
        if (
            line &&
            this.config.down_payment_product_id &&
            line.product_id.id === this.config.down_payment_product_id.id
        ) {
            this.numpadMode = "price";
        }
    },
    setPartnerToCurrentOrder(partner) {
        if (partner.sale_warn_msg) {
            this.dialog.add(AlertDialog, {
                title: _t("Warning for %s", partner.name),
                body: partner.sale_warn_msg,
            });
        }
        super.setPartnerToCurrentOrder(partner);
    },
    addLineToCurrentOrder(vals, opt = {}, configure = true) {
        if (!vals.product_tmpl_id && vals.product_id) {
            vals.product_tmpl_id = vals.product_id.product_tmpl_id;
        }

        const productTemplate = vals.product_tmpl_id;
        if (productTemplate.sale_line_warn_msg) {
            this.dialog.add(AlertDialog, {
                title: _t("Warning for %s", productTemplate.name),
                body: productTemplate.sale_line_warn_msg,
            });
        }
        return super.addLineToCurrentOrder(vals, opt, configure);
    },
    isSaleOrderLineNote(orderline) {
        return orderline.display_type === "line_note";
    },
    initLoadState() {
        return {};
    },
});
