import { generateQRCodeDataUrl } from "@point_of_sale/utils";
import { formatCurrency } from "@web/core/currency";
import { filterChangeByCategories, getStrNotes } from "../../models/utils/order_change";
import { _t } from "@web/core/l10n/translation";

const { DateTime } = luxon;
/**
 * This class is a JS copy of the class PosOrderReceipt in Python.
 */
export class GeneratePrinterData {
    constructor() {
        this.setup(...arguments);
    }

    setup({ models, order = false, basicReceipt = false, simplified = false }) {
        this.models = models;
        this.order = order;
        this.basicReceipt = basicReceipt;
        this.simplified = simplified;
    }

    get config() {
        return this.models["pos.config"].get(odoo.pos_config_id);
    }

    get currency() {
        return this.config.currency_id;
    }

    get company() {
        return this.config.company_id;
    }

    get commonExtraData() {
        return {
            // KOTs don't require company data, so it isn't loaded here while using from kitchen.
            company_state_name: this.company?.state_id?.name || "",
            company_country_name: this.company?.country_id?.name || "",
            vat_label: this.company?.country_id?.vat_label || "Tax ID",
        };
    }

    formatCurrency(amount, currency = this.currency) {
        return formatCurrency(amount, currency.id);
    }

    /**
     * Methods bellow are used to generate sale details tickets data
     */
    generateSaleDetailsData(saleDetails) {
        const processData = (products) => {
            const productsByCategory = [];
            for (const productCat of products) {
                const products = productCat.products.reduce((acc, product) => {
                    if (!acc[product.product_id]) {
                        acc[product.product_id] = {
                            name: product.product_name,
                            quantity: 0,
                            total_paid: 0,
                        };
                    }

                    acc[product.product_id].quantity += product.quantity;
                    acc[product.product_id].total_paid += product.total_paid;
                    return acc;
                }, {});
                const productsList = Object.values(products).map((product) => ({
                    ...product,
                    total_paid: this.formatCurrency(product.total_paid),
                }));

                productsByCategory.push({
                    category_name: productCat.name,
                    total_quantity: productCat.qty,
                    products: productsList,
                    total: this.formatCurrency(productCat.total_paid),
                });
            }

            return productsByCategory;
        };

        const processedPayments = saleDetails.payments.map((payment) => ({
            ...payment,
            total: this.formatCurrency(payment.total),
        }));

        const processedTaxes = saleDetails.taxes.map((tax) => ({
            ...tax,
            tax_amount: this.formatCurrency(tax.tax_amount),
        }));

        return {
            company: this.company.raw,
            config: this.config.raw,
            image: {
                logo: this.config.receiptLogoUrl,
            },
            extra_data: {
                ...this.commonExtraData,
                total_paid: this.formatCurrency(saleDetails.currency.total_paid),
                taxes: processedTaxes,
                sold: processData(saleDetails.products),
                refund: processData(saleDetails.refund_products),
                cancel: processData(saleDetails.cancelled_products),
                payments: processedPayments,
                session_state: saleDetails.session_state,
                date: new Date().toLocaleString(),
            },
        };
    }

    /**
     * Methods bellow are used to generate tip tickets data
     */
    generateTipData(name) {
        return {
            company: this.company.raw,
            order: this.order.raw,
            config: this.config.raw,
            image: {
                logo: this.config.receiptLogoUrl,
            },
            extra_data: {
                ...this.commonExtraData,
                date: new Date().toLocaleString(),
                prices: this.generateTaxData(),
                name: name || "",
            },
        };
    }

    /**
     * Methods bellow are used to generate cash move tickets data
     */
    generateCashMoveData({ reason, translatedType, formattedAmount, date }) {
        return {
            company: this.company.raw,
            config: this.config.raw,
            order: this.order.raw,
            image: {
                logo: this.config.receiptLogoUrl,
            },
            extra_data: {
                ...this.commonExtraData,
                reason: reason,
                translated_type: translatedType.toUpperCase(),
                formatted_amount: formattedAmount,
                date: new Date().toLocaleString(),
            },
        };
    }

    /**
     * Methods bellow are used to generate receipts tickets data
     */
    generateTaxData() {
        const data = this.order._constructPriceData();
        const discount = this.order.getTotalDiscount();
        const rounding = this.order.appliedRounding;

        return {
            same_tax_base: data.taxDetails.same_tax_base,
            discount_amount: discount ? this.formatCurrency(discount) : false,
            rounding_amount: rounding ? this.formatCurrency(rounding) : false,
            tax_amount: this.formatCurrency(data.taxDetails.tax_amount),
            total_amount: this.formatCurrency(data.taxDetails.total_amount),
            subtotal_amount: this.formatCurrency(data.taxDetails.base_amount_currency),
            taxes: data.taxDetails.subtotals[0]?.tax_groups?.map((tax) => ({
                name: tax.group_name,
                label: tax.group_label,
                amount: this.formatCurrency(tax.tax_amount),
                amount_base: this.formatCurrency(tax.base_amount_currency),
            })),
        };
    }

    generateQrCode(value) {
        if (!value) {
            return null;
        }
        return generateQRCodeDataUrl(value);
    }

    generateComboLineStrings(comboParent) {
        return comboParent.combo_line_ids.map((childLine) => {
            const childLineName = `${childLine.qty} ${childLine.full_product_name}`;
            return childLine.customer_note
                ? `${childLineName}${_t("(Note: %s)", childLine.customer_note)}`
                : childLineName;
        });
    }

    generateLineData() {
        const showUnitPrice = this.getCountriesToDisplayUnitPrice().includes(
            this.company?.country_id?.code
        );
        return this.order.getOrderlines().map((line) => {
            const productData = { ...line.product_id.raw };
            productData.display_name = line.isDiscountLine
                ? line.getFullProductName()
                : line.product_id.name;
            return {
                ...line.raw,
                product_data: productData,
                attribute_value_ids: line.constructAttributeString().replaceAll(", ", " - "),
                child_combo_lines: this.generateComboLineStrings(line),
                product_uom_name: line.product_id.uom_id?.name || "",
                tax_group_labels: line.taxGroupLabels,
                unit_price:
                    line.combo_line_ids.length && line.qty
                        ? formatCurrency(line.displayPrice / Math.abs(line.qty), line.currency.id)
                        : line.currencyDisplayPriceUnit,
                product_unit_price: line.product_id.displayPriceUnit,
                price_subtotal_incl: line.currencyDisplayPrice,
                is_service_fee_line: line.isServiceFeeLine(),
                service_fee_display_info: line.getServiceFeeDisplayInfo(),
                show_unit_price: Math.abs(line.qty) != 1 || showUnitPrice,
                no_discount_price: formatCurrency(line.displayPriceNoDiscount, line.currency.id),
            };
        });
    }

    getCountriesToDisplayUnitPrice() {
        // Override this method to include additional country codes where the unit price should be displayed on the receipt.
        return ["SA", "PE", "VN", "TW", "BR", "PL", "AR"];
    }

    displayComboLines() {
        // Override this method to print each combo item on its own line, as a fiscal item of its own
        return false;
    }

    generatePaymentData() {
        return this.order.payment_ids
            .filter((line) => !line.is_change)
            .map((line) => ({
                ...line.raw,
                payment_method_data: { name: line.payment_method_id?.name || "" },
                amount: this.formatCurrency(line.amount_currency || line.amount, line.currency),
            }));
    }

    generateReceiptData() {
        const baseUrl = this.config._base_url;
        const company = this.company;
        const url = `${baseUrl}/pos/ticket?order_uuid=${this.order.uuid}&oscan_order=true`;
        const useQrCode =
            company.point_of_sale_ticket_portal_url_display_mode !== "url" && this.order.finalized;
        const orderQrCode =
            this.config.iface_printbill && !this.order.finalized
                ? this.generateQrCode(`${baseUrl}/?order_uuid=${this.order.uuid}&oscan_order=true`)
                : false;
        const useTips = this.config.set_tip_after_payment && this.order.displayPrice > 0;
        const tipPercentages = [
            this.config.tip_percentage_1,
            this.config.tip_percentage_2,
            this.config.tip_percentage_3,
        ];
        const tipsConfiguration = useTips
            ? tipPercentages.map((p) => [
                  `${p}%`,
                  this.formatCurrency(this.order.displayPrice * (p / 100)),
              ])
            : false;

        const serviceFeeLines = this.order.serviceFeeLines;
        let serviceFee = false;
        const serviceFeeLine = serviceFeeLines?.[0];
        if (serviceFeeLine) {
            serviceFee = {
                amount: serviceFeeLine.currencyDisplayPrice,
                qty: serviceFeeLine.qty,
                name: serviceFeeLine.getFullProductName(),
            };
        }

        const order = this.order.raw;
        let amount_return_currency = false;
        if (this.order.amount_return && this.order.payment_ids[0]?.isDifferentCurrency) {
            amount_return_currency = this.formatCurrency(
                this.order.amount_return * this.order.orderCurrency.rate,
                this.order.orderCurrency
            );
        }
        const change = Math.abs(this.order.change);
        let change_amount = change ? this.formatCurrency(change) : false;
        if (change && this.order.payment_ids[0]?.isDifferentCurrency) {
            change_amount = this.formatCurrency(
                change * this.order.orderCurrency.rate,
                this.order.orderCurrency
            );
        }
        return {
            order: {
                ...order,
                amount_return: this.order.amount_return
                    ? this.formatCurrency(this.order.amount_return)
                    : false,
                amount_return_currency: amount_return_currency,
            },
            config: this.config.raw,
            company: this.company.raw,
            partner: this.order.partner_id ? this.order.partner_id.raw : false,
            preset: this.order.preset_id ? this.order.preset_id.raw : false,
            lines: this.generateLineData(),
            payments: this.generatePaymentData(),
            image: {
                invoice_qr_code: useQrCode ? this.generateQrCode(url) : false,
                order_qr_code: orderQrCode,
                logo: this.config.receiptLogoUrl,
            },
            conditions: {
                basic_receipt: this.basicReceipt,
                simplified_receipt: this.simplified,
                display_vat: this.config._IS_VAT,
                display_qr_code: useQrCode,
                display_url: company.point_of_sale_ticket_portal_url_display_mode != "qr_code",
                use_self_invoicing: company.point_of_sale_use_ticket_qr_code,
                module_pos_restaurant: this.config.module_pos_restaurant,
                display_combo_lines: this.displayComboLines(),
            },
            extra_data: {
                ...this.commonExtraData,
                partner_vat_label: this.order.partner_id?.country_id?.vat_label || "Tax ID",
                tips_configuration: useTips ? tipsConfiguration : false,
                preset_datetime: this.order.presetDateTime,
                self_invoicing_url: `${baseUrl}/pos/ticket`,
                prices: this.generateTaxData(),
                cashier_name: this.order.getCashierName(),
                formated_date_order: this.order.formatDateOrTime("date_order", "datetime"),
                service_fee: serviceFee,
                total_item_count: this.order.totalItemQuantity,
                change_amount: change_amount,
            },
        };
    }

    /**
     * Methods bellow are used to generate preparations tickets data
     */
    preparePreparationGroupedData(changes) {
        const dataChanges = changes.data || [];
        if (dataChanges && dataChanges.some((c) => c.group)) {
            const comboParents = {};
            const childParentUuids = new Set();
            for (const change of dataChanges) {
                if (change.combo_line_ids?.length) {
                    comboParents[change.uuid] = change;
                }
                if (change.combo_parent_uuid) {
                    childParentUuids.add(change.combo_parent_uuid);
                }
            }

            const groupedData = dataChanges.reduce((acc, c) => {
                if (c.combo_line_ids?.length && childParentUuids.has(c.uuid)) {
                    return acc;
                }
                const { name = "", index = Infinity } = c.group || {};
                if (!acc[name]) {
                    acc[name] = { name, index, data: [] };
                }
                acc[name].data.push(c);
                return acc;
            }, {});

            for (const group of Object.values(groupedData)) {
                const seenParents = new Set();
                for (let i = 0; i < group.data.length; i++) {
                    const line = group.data[i];
                    const parentUuid = line.combo_parent_uuid;
                    if (parentUuid && !seenParents.has(parentUuid) && comboParents[parentUuid]) {
                        seenParents.add(parentUuid);
                        group.data.splice(i, 0, { ...comboParents[parentUuid] });
                        i++;
                    }
                }
            }

            changes.groupedData = Object.values(groupedData).sort((a, b) => a.index - b.index);
        }
        return changes;
    }

    generatePreparationChanges(orderChange, categoryIdsSet, opts = {}) {
        const isPartOfCombo = (line) =>
            line.combo_line_ids?.length ||
            line.combo_parent_uuid ||
            this.models["product.product"].get(line.product_id).type == "combo";
        const comboChanges = orderChange.addedQuantity.filter(isPartOfCombo);
        const normalChanges = orderChange.addedQuantity.filter((line) => !isPartOfCombo(line));
        normalChanges.sort((a, b) => {
            const sequenceA = a.pos_categ_sequence;
            const sequenceB = b.pos_categ_sequence;
            if (sequenceA === 0 && sequenceB === 0) {
                return a.pos_categ_id - b.pos_categ_id;
            }

            return sequenceA - sequenceB;
        });
        orderChange.addedQuantity = [...comboChanges, ...normalChanges];
        // Force print all changes without filtering by categories.
        if (opts.forcePrint) {
            return orderChange;
        }
        return filterChangeByCategories(categoryIdsSet, orderChange, this.models, opts);
    }

    addComboParents(lines) {
        const presentUuids = new Set(lines.map((line) => line.uuid));
        const result = [];
        for (const line of lines) {
            const parentUuid = line.combo_parent_uuid;
            if (parentUuid && !presentUuids.has(parentUuid)) {
                const parent = this.order.lines.find((l) => l.uuid === parentUuid);
                if (parent) {
                    presentUuids.add(parentUuid);
                    result.push({
                        ...this.order.dataMaker(parent, parent.qty).data,
                        note: false,
                        customer_note: false,
                    });
                }
            }
            result.push(line);
        }
        return result;
    }

    generatePreparationReceipts(orderChange, categoryIdsSet, opts = {}) {
        const changes = this.generatePreparationChanges(orderChange, categoryIdsSet, opts);
        const receiptsData = [];
        if (changes.addedQuantity.length) {
            receiptsData.push(
                this.preparePreparationGroupedData({
                    title: _t("NEW"),
                    data: changes.addedQuantity,
                })
            );
        }

        if (changes.removedQuantity.length) {
            receiptsData.push(
                this.preparePreparationGroupedData({
                    title: _t("CANCELLED"),
                    data: changes.removedQuantity,
                })
            );
        }

        if (changes.noteUpdate.length) {
            const { noteUpdateTitle, printNoteUpdateData = true } = orderChange;
            receiptsData.push(
                this.preparePreparationGroupedData({
                    title: noteUpdateTitle || _t("NOTE UPDATE"),
                    data: printNoteUpdateData ? this.addComboParents(changes.noteUpdate) : [],
                })
            );
        }

        // Print a separate order note ticket only if no other tickets exist
        if (
            !receiptsData.length &&
            (orderChange.internal_note || orderChange.general_customer_note)
        ) {
            receiptsData.push(this.preparePreparationGroupedData({ title: "", data: [] }));
        }
        return receiptsData;
    }

    generatePreparationData(categoryIdsSet, opts = { orderChange: null }) {
        const order = this.order;
        const override = opts.orderChange;
        let orderChange = override || order.getChanges({ cancelled: opts.cancelled });
        const reprint = opts.explicitReprint;
        if (!opts.prepOrderLines) {
            orderChange = [orderChange];
        }

        if (reprint && opts.orderDone) {
            return [];
        }

        const receipts = [];
        const changes = orderChange.filter(Boolean);
        for (const change of changes) {
            const data = this.generatePreparationReceipts(change, categoryIdsSet, opts);
            for (const changeData of data) {
                receipts.push({
                    changes: changeData,
                    order: order.raw,
                    // Kitchen may have multiple configs, so use the order's config to print on receipt.
                    config: this.order.config_id.raw,
                    // KOTs don't require company data, so it isn't loaded here while using from kitchen.
                    company: this.company?.raw,
                    partner: order.partner_id ? order.partner_id.raw : false,
                    preset: order.preset_id ? order.preset_id.raw : false,
                    extra_data: {
                        ...this.commonExtraData,
                        prefix: _t("Order"),
                        order_label: order.floating_order_name || false,
                        reprint: Boolean(reprint),
                        time: DateTime.now().toFormat("HH:mm"),
                        internal_note: getStrNotes(change.internal_note) || false,
                        general_customer_note: change.general_customer_note || false,
                        employee_name: order.employee_id?.name || order.user_id?.name || false,
                        preset_time: order.presetDateTime || false,
                        // This is only used to generate a barcode on the preparation ticket.
                        prepTicketBarcode: opts.prepBarcode || false,
                        customer: order.preset_id ? this.getPresetCustomerInfo() : false,
                    },
                    conditions: {
                        module_pos_restaurant: this.order.config_id.module_pos_restaurant,
                    },
                    _rawChange: reprint ? null : changes[0],
                });
            }
        }

        return receipts;
    }
    getPresetCustomerInfo() {
        const order = this.order;
        const partner = order.partner_id;
        const address = partner
            ? [partner.street, partner.street2, partner.city, partner.zip]
                  .filter(Boolean)
                  .join(", ") || false
            : false;
        const info = {
            email: order.email || false,
            phone: order.mobile || false,
            address: address,
        };
        return Object.values(info).some(Boolean) ? info : false;
    }
}
