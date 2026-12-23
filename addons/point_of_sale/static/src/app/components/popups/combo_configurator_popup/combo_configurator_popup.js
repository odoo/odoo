import { Dialog } from "@web/core/dialog/dialog";
import { Component, onWillStart, proxy, useProps, t } from "@odoo/owl";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { ProductCard } from "@point_of_sale/app/components/product_card/product_card";
import { QuantityButtons } from "@point_of_sale/app/components/buttons/quantity_buttons/quantity_buttons";
import { ProductProduct } from "@point_of_sale/app/models/product_product";
import { PosOrderline } from "@point_of_sale/app/models/pos_order_line";
import { ProductTemplate } from "@point_of_sale/app/models/product_template";

export class ComboConfiguratorPopup extends Component {
    static template = "point_of_sale.ComboConfiguratorPopup";
    static components = { ProductCard, Dialog, QuantityButtons };
    props = useProps({
        productTemplate: t.or([t.instanceOf(ProductProduct), t.instanceOf(ProductTemplate)]),
        getPayload: t.function(),
        close: t.function(),
        title: t.string().optional(),
        line: t.instanceOf(PosOrderline).optional(),
        values: t.object().optional(),
    });

    setup() {
        this.pos = usePos();
        this.ui = this.pos.ui;

        let combo = {};
        let selected = undefined;
        let configuration = {};

        // We either have this.props.line (editing an existing combo line)
        // or this.props.values (configuring a new combo to add from pre chosen values)
        // or neither (new combo from scratch)
        if (this.props.line) {
            combo = { ...this.props.line?.selectedComboIds };
            selected = this.props.line?.getAllLinesInCombo()?.reduce((acc, value) => {
                if (!value.combo_item_id) {
                    return acc;
                }

                acc[value.combo_item_id.id] = 1 + (acc[value.combo_item_id.id] || 0);
                return acc;
            }, {});
            configuration = this.props.line?.getAllLinesInCombo().reduce((acc, line) => {
                if (!line.combo_item_id) {
                    return acc;
                }

                acc[line.combo_item_id.id] = {
                    attribute_value_ids: line.attribute_value_ids.map((a) => a.id),
                    price_extra: line.extra_price,
                    attribute_custom_values: line.custom_attribute_value_ids.reduce((acc, val) => {
                        acc[val.custom_product_template_attribute_value_id.id] = val.custom_value;
                        return acc;
                    }, {}),
                };
                return acc;
            }, {});
        } else if (this.props.values) {
            selected = Object.values(this.props.values).reduce((acc, value) => {
                for (const [key, val] of Object.entries(value)) {
                    if (key === "upsell") {
                        continue;
                    }
                    acc[val.combo_item.id] = (acc[val.combo_item.id] || 0) + val.qty;
                }
                return acc;
            }, {});
            configuration = this.configurationFromValues;
        }

        this.state = proxy({
            combo,
            configuration,
            qty: Object.fromEntries(
                this.props.productTemplate.combo_ids.map((combo) => [
                    combo.id,
                    Object.fromEntries(
                        combo.combo_item_ids.map((item) => [
                            item.id,
                            (selected && selected[item.id]) || 0,
                        ])
                    ),
                ])
            ),
        });

        onWillStart(() => {
            this.autoSelectSingleChoices();
            if (!this.hasMultipleChoices() || this.autoConfirmApplicableCombo) {
                this.confirm();
            }
        });
    }

    get title() {
        if (this.props.title) {
            return this.props.title;
        }
        return this.props.productTemplate.display_name;
    }

    get configurationFromValues() {
        const values = this.props.values;
        const conf = {};
        const order = this.pos.getOrder();
        // Track already processed order lines
        order._usedComboLineUuids ||= new Set();
        order._comboLineUuidsToRemainingQty ||= new Map();
        for (const comboId in values) {
            for (const lineUuid in values[comboId]) {
                if (lineUuid === "upsell") {
                    continue;
                }
                const line = this.pos.models["pos.order.line"].getBy("uuid", lineUuid);
                order._comboLineUuidsToRemainingQty.set(lineUuid, line.qty);
            }
        }
        for (const comboId in values) {
            for (const lineUuid in values[comboId]) {
                if (lineUuid === "upsell" || order._usedComboLineUuids.has(lineUuid)) {
                    continue;
                }
                const line = this.pos.models["pos.order.line"].getBy("uuid", lineUuid);
                let remainingQty = order._comboLineUuidsToRemainingQty.get(lineUuid) || 0;
                remainingQty -= values[comboId][lineUuid].qty;
                order._comboLineUuidsToRemainingQty.set(lineUuid, remainingQty);
                if (remainingQty <= 0) {
                    order._usedComboLineUuids.add(lineUuid);
                }
                // Preserve distinct configurations when multiple lines reference the
                // same combo item but have different configuration details.
                conf[`${values[comboId][lineUuid].combo_item.id}_${lineUuid}`] = {
                    attribute_value_ids: line.attribute_value_ids.map((a) => a.id),
                    attribute_custom_values: Object.fromEntries(
                        line.custom_attribute_value_ids.map((c) => [
                            c.custom_product_template_attribute_value_id.id,
                            c.custom_value,
                        ])
                    ),
                    price_extra: line.price_extra,
                };
            }
        }
        return conf;
    }

    get autoConfirmApplicableCombo() {
        return (
            this.props.values &&
            this.isConfirmButtonEnabled() &&
            !Object.values(this.props.values).some((acc) => Object.keys(acc).includes("upsell"))
        );
    }

    shouldShowCombo(combo) {
        const items = combo.combo_item_ids;
        return items.length > 1 || combo.qty_max > 1 || items[0]?.product_id?.isConfigurable();
    }

    autoSelectSingleChoices() {
        this.props.productTemplate.combo_ids.forEach((combo) => {
            if (
                combo.combo_item_ids.length === 1 &&
                !combo.combo_item_ids[0].product_id.isConfigurable()
            ) {
                this.state.qty[combo.id][combo.combo_item_ids[0].id] = 1;
            }
        });
    }

    hasMultipleChoices() {
        return this.props.productTemplate.combo_ids.some((combo) => this.shouldShowCombo(combo));
    }

    isConfirmButtonEnabled() {
        return Object.keys(this.state.qty).every((comboId) => {
            const combo = this.pos.models["product.combo"].get(comboId);
            return (
                combo.included_qty == 0 || this.totalQuantityForCombo(comboId) >= combo.included_qty
            );
        });
    }

    formattedComboPrice(comboItem) {
        const extraPrice = comboItem.extra_price;
        if (this.pos.currency.isZero(extraPrice)) {
            return "";
        }
        const formattedPrice = this.pos.formatCurrency(Math.abs(extraPrice), this.pos.currency.id, {
            trailingZeros: false,
        });
        return extraPrice > 0 ? `+ ${formattedPrice}` : `- ${formattedPrice}`;
    }

    getSelectedComboItems() {
        const itemsIncluded = [];
        const itemsExtra = [];
        const comboFreeQtyTracker = {};
        const configurationKeys = Object.keys(this.state.configuration);
        Object.values(this.state.qty).forEach((comboItems) => {
            Object.entries(comboItems)
                .filter(([, qty]) => qty > 0)
                .forEach(([itemId, qty]) => {
                    const comboItemId = this.pos.models["product.combo.item"].get(itemId);
                    const comboId = comboItemId.combo_id.id;
                    const comboFreeQty = comboItemId.combo_id.included_qty;

                    if (!comboFreeQtyTracker[comboId]) {
                        comboFreeQtyTracker[comboId] = 0;
                    }

                    const idStr = String(comboItemId.id);
                    const comboConfigurationsKeys = configurationKeys.filter((key) =>
                        String(key).startsWith(idStr)
                    );
                    if (comboConfigurationsKeys.length === 0) {
                        comboConfigurationsKeys.push(comboItemId.id);
                    }

                    // Build a map of qty per configuration key from values prop
                    const qtyPerKey = {};
                    if (this.props.values && comboConfigurationsKeys.length > 1) {
                        const values = this.props.values[comboId] || {};
                        for (const key of comboConfigurationsKeys) {
                            const lineUuid = String(key).substring(idStr.length + 1);
                            qtyPerKey[key] = values[lineUuid]?.qty || 0;
                        }
                    } else {
                        // Single configuration: all qty belongs to it
                        qtyPerKey[comboConfigurationsKeys[0]] = qty;
                    }

                    let remainingFreeQty = comboFreeQty - comboFreeQtyTracker[comboId];
                    for (const key of comboConfigurationsKeys) {
                        const keyQty = qtyPerKey[key] || 0;
                        if (keyQty <= 0) {
                            continue;
                        }
                        if (remainingFreeQty > 0) {
                            const includedQty = Math.min(keyQty, remainingFreeQty);
                            itemsIncluded.push({
                                combo_item_id: comboItemId,
                                configuration: this.state.configuration[key],
                                qty: includedQty,
                            });
                            comboFreeQtyTracker[comboId] += includedQty;
                            remainingFreeQty -= includedQty;
                            const extraQty = keyQty - includedQty;
                            if (extraQty > 0) {
                                itemsExtra.push({
                                    combo_item_id: comboItemId,
                                    configuration: this.state.configuration[key],
                                    qty: extraQty,
                                });
                            }
                        } else {
                            itemsExtra.push({
                                combo_item_id: comboItemId,
                                configuration: this.state.configuration[key],
                                qty: keyQty,
                            });
                        }
                    }
                });
        });

        return [itemsIncluded, itemsExtra];
    }

    async onClickProduct(product, combo_item) {
        const productTmpl = product.product_tmpl_id;
        const combo = combo_item.combo_id;
        if (
            !this.state.qty[combo.id][combo_item.id] &&
            !(await this.pos.canAddProductToCurrentOrder(productTmpl))
        ) {
            return;
        }
        if (productTmpl.needToConfigure()) {
            this.onClickConfigurableProduct(product, combo_item, combo);
        } else {
            this.onClickSimpleProduct(combo_item, combo);
        }
    }

    resetSingleQtyMaxCombo(combo) {
        if (combo.qty_max === 1) {
            for (const itemId in this.state.qty[combo.id]) {
                this.state.qty[combo.id][itemId] = 0;
            }
        }
    }

    async onClickSimpleProduct(combo_item, combo) {
        this.resetSingleQtyMaxCombo(combo);
        if (this.totalQuantityForCombo(combo.id) < combo.qty_max) {
            this.state.qty[combo.id][combo_item.id] += 1;
        }
    }

    async onClickConfigurableProduct(product, combo_item, combo) {
        const isSingleQtyChoice = combo.qty_max === 1;
        if (this.totalQuantityForCombo(combo.id) < combo.qty_max || isSingleQtyChoice) {
            if (this.state.qty[combo.id][combo_item.id] > 0 && !isSingleQtyChoice) {
                this.state.qty[combo.id][combo_item.id] += 1;
            } else {
                const allLines = this.props.line?.getAllLinesInCombo() || [];
                const line = allLines
                    .filter((l) => l.combo_item_id)
                    .find((l) => l.combo_item_id.id === combo_item.id);

                const payload = await this.pos.openConfigurator(product.product_tmpl_id, {
                    hideAlwaysVariants: true,
                    forceVariantValue: product.product_template_variant_value_ids,
                    line,
                    comboItem: combo_item,
                });

                if (payload) {
                    this.resetSingleQtyMaxCombo(combo);
                    this.state.configuration[combo_item.id] = payload;
                    this.state.qty[combo.id][combo_item.id] = 1;
                }
            }
        }
    }

    confirm() {
        this.props.getPayload(this.getSelectedComboItems());
        this.props.close();
    }

    showQuantityButtons(combo_item) {
        return (
            this.state.qty[combo_item.combo_id.id][combo_item.id] && combo_item.combo_id.qty_max > 1
        );
    }

    setQuantity(combo_item, quantity) {
        //Make sure quantity is within the bounds [0, combo_id.qty_max]
        const combo_id = combo_item.combo_id;
        const maxQtyAvailable =
            combo_id.qty_max -
            this.totalQuantityForCombo(combo_id.id) +
            this.state.qty[combo_id.id][combo_item.id];
        quantity = Math.max(0, Math.min(quantity, maxQtyAvailable));
        this.state.qty[combo_id.id][combo_item.id] = quantity;
    }

    totalQuantityForCombo(comboId) {
        return Object.values(this.state.qty[comboId]).reduce((total, qty) => total + qty, 0);
    }

    formatTotalPrice(productTemplate) {
        // `productTemplate.list_price` already covers each combo choice's `included_qty` share
        // (whatever item is picked), plus that item's own `extra_price` markup. Quantity beyond
        // `included_qty` is priced like a standalone product, at its own normal sale price, with
        // no combo-specific `extra_price` applied — same rule as `getComboPrice`, used once the
        // combo is confirmed (see `pos_store.js:handleComboProduct`).
        //
        // This can't just call `getComboPrice` directly: that method assumes a complete,
        // exactly-`included_qty` selection to prorate correctly, which isn't guaranteed yet while
        // the customer is still picking items in this popup.
        const [itemsIncluded, itemsExtra] = this.getSelectedComboItems();
        const pricelist = this.pos.getOrder()?.pricelist_id || this.pos.config.pricelist_id;
        const includedExtraPrice = itemsIncluded.reduce(
            (total, item) => total + item.qty * item.combo_item_id.extra_price,
            0
        );
        const extraQtyPrice = itemsExtra.reduce((total, item) => {
            const priceUnit = item.combo_item_id.product_id.getPrice(
                pricelist,
                item.qty,
                0,
                false,
                item.combo_item_id.product_id
            );
            return total + item.qty * priceUnit;
        }, 0);
        return this.pos.formatCurrency(
            productTemplate.list_price + includedExtraPrice + extraQtyPrice
        );
    }

    getSelectedComboItemsText(combo) {
        return combo.included_qty > 1
            ? `${Math.min(this.totalQuantityForCombo(combo.id), combo.included_qty)}/${
                  combo.included_qty
              }`
            : "1";
    }
}
