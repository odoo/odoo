import { roundPrecision } from "@web/core/utils/numbers";
import { Base } from "../related_models";
import { accountTaxHelpers } from "@account/helpers/account_tax";
import { _t } from "@web/core/l10n/translation";
import { formatCurrency } from "@web/core/currency";
import { computeComboItems } from "../utils/compute_combo_items";

export class ProductTemplateAccounting extends Base {
    static pythonModel = "product.template";

    get config() {
        return this.models["pos.config"].get(odoo.pos_config_id);
    }

    prepareProductBaseLineForTaxesComputationExtraValues(opts = {}) {
        const { price = false, pricelist = false, fiscalPosition = false, priceExtra = 0 } = opts;
        const isVariant = Boolean(this?.product_tmpl_id);
        const config = this.models["pos.config"].getFirst();
        const productTemplate = isVariant ? this.product_tmpl_id : this;
        const baseP = productTemplate.getPrice(
            pricelist,
            1,
            priceExtra,
            false,
            isVariant ? this : false
        );
        const priceUnit = price || price === 0 ? price : baseP;
        const currency = config.currency_id;

        let taxes = this.taxes_id;

        // Fiscal position.
        if (fiscalPosition) {
            taxes = fiscalPosition.getTaxesAfterFiscalPosition(taxes);
        }

        return {
            currency_id: currency,
            product_id: this,
            quantity: 1,
            price_unit: priceUnit,
            tax_ids: taxes,
            ...opts,
        };
    }

    // Port of _get_product_price on product.pricelist.
    //
    // Anything related to UOM can be ignored, the POS will always use
    // the default UOM set on the product and the user cannot change
    // it.
    //
    // Pricelist items do not have to be sorted. All
    // product.pricelist.item records are loaded with a search_read
    // and were automatically sorted based on their _order by the
    // ORM. After that they are added in this order to the pricelists.
    getPrice(
        pricelist,
        quantity,
        price_extra = 0,
        recurring = false,
        variant = false,
        original_line = false,
        related_lines = []
    ) {
        // In case of nested pricelists, it is necessary that all pricelists are made available in
        // the POS. Display a basic alert to the user in the case where there is a pricelist item
        // but we can't load the base pricelist to get the price when calling this method again.
        // As this method is also call without pricelist available in the POS, we can't just check
        // the absence of pricelist.
        if (recurring && !pricelist) {
            alert(
                _t(
                    "An error occurred when loading product prices. " +
                        "Make sure all pricelists are available in the POS."
                )
            );
        }

        const product = variant;
        const productTmpl = variant.product_tmpl_id || this;
        const standardPrice = variant ? variant.standard_price : this.standard_price;
        const basePrice = variant ? variant.lst_price : this.list_price;
        let price = basePrice + (price_extra || 0);

        if (!pricelist) {
            return price;
        }

        if (original_line && original_line.isLotTracked() && product) {
            related_lines.push(
                ...original_line.order_id.lines.filter((line) => line.product_id.id == product.id)
            );
            quantity = related_lines.reduce((sum, line) => sum + line.getQuantity(), 0);
        }

        let rule = null;

        // 1. Variant Rules
        if (product) {
            const productRules = pricelist.getRulesByProductId(product.id);
            rule = pricelist.findBestRule(productRules, quantity);
        }

        // 2. Template Rules
        if (!rule) {
            const tmplRules = pricelist.getRulesByTmplId(productTmpl.id);
            rule = pricelist.findBestRule(tmplRules, quantity);
        }

        // 3. Category Rules
        if (!rule) {
            const categoryRulesIds = pricelist.getCategoryRulesIds(this.parentCategories);
            if (categoryRulesIds.length > 0) {
                const categoryRules =
                    this.models["product.pricelist.item"].readMany(categoryRulesIds);
                rule = pricelist.findBestRule(categoryRules, quantity);
            }
        }

        // 4. Global Rules
        if (!rule) {
            const globalRulesIds = pricelist.getGlobalRulesIds();
            if (globalRulesIds.length > 0) {
                const globalRules = this.models["product.pricelist.item"].readMany(globalRulesIds);
                rule = pricelist.findBestRule(globalRules, quantity);
            }
        }

        if (!rule) {
            return price;
        }

        if (rule.base === "pricelist") {
            if (rule.base_pricelist_id) {
                price = this.getPrice(rule.base_pricelist_id, quantity, price_extra, true, variant);
            }
        } else if (rule.base === "standard_price") {
            price = standardPrice;
        }

        const posCurrency = this.models["pos.config"].getFirst().currency_id;
        const pricelistCurrency = pricelist.currency_id;
        const needsCurrencyConversion =
            pricelistCurrency && posCurrency && pricelistCurrency.id !== posCurrency.id;

        if (needsCurrencyConversion) {
            price *= pricelistCurrency.rate / posCurrency.rate;
        }

        if (rule.compute_price === "fixed") {
            price = rule.fixed_price;
        } else if (rule.compute_price === "percentage") {
            price = price - price * ((rule.percent_price || 0) / 100);
        } else {
            var price_limit = price;
            price -= price * ((rule.price_discount || 0) / 100);
            if (rule.price_round) {
                price = roundPrecision(price, rule.price_round);
            }
            if (rule.price_surcharge) {
                price += rule.price_surcharge;
            }
            if (rule.price_min_margin) {
                price = Math.max(price, price_limit + rule.price_min_margin);
            }
            if (rule.price_max_margin) {
                price = Math.min(price, price_limit + rule.price_max_margin);
            }
        }

        if (needsCurrencyConversion) {
            price *= posCurrency.rate / pricelistCurrency.rate;
        }

        // This return value has to be rounded with round_di before
        // being used further. Note that this cannot happen here,
        // because it would cause inconsistencies with the backend for
        // pricelist that have base == 'pricelist'.
        return price;
    }

    getBaseLine(opts = {}) {
        const vals = opts.overridedValues || {};
        const { price = false, pricelist = false, fiscalPosition = false, priceExtra = 0 } = vals;

        return accountTaxHelpers.prepare_base_line_for_taxes_computation(
            {},
            this.prepareProductBaseLineForTaxesComputationExtraValues({
                price,
                pricelist,
                fiscalPosition,
                priceExtra,
                ...vals,
            })
        );
    }

    get displayPriceUnit() {
        return formatCurrency(this.getDisplayPrice(), this.config.currency_id.id);
    }

    /**
     * Return the product price including any global rounding adjustment.
     */
    getDisplayPrice(opts = {}) {
        const config = this.config;
        const withTax = opts.withTax ?? config.iface_tax_included === "total";
        const taxDetails = this.getTaxDetails(opts);
        const price = withTax ? taxDetails.total_included : taxDetails.total_excluded;
        return config.currency_id.round(price + (taxDetails.delta_total_excluded || 0.0));
    }

    getTaxDetails(opts = {}) {
        const config = this.config;
        const baseLine = this.getBaseLine(opts);
        accountTaxHelpers.add_tax_details_in_base_line(baseLine, config.company_id);
        accountTaxHelpers.round_base_lines_tax_details([baseLine], config.company_id);
        return baseLine.tax_details;
    }

    getComboTaxDetails(opts = {}) {
        const choices = [];
        const extraChoices = [];
        for (const combo of this.combo_ids) {
            let cheaps;
            const items = combo.combo_item_ids;

            if (combo.qty_free === 0) {
                cheaps = [...items].sort((a, b) => a.product_id.lst_price - b.product_id.lst_price);
            } else {
                cheaps = [...items].sort((a, b) => a.extra_price - b.extra_price);
            }

            const item = cheaps[0];
            let configuration = undefined;

            if (item.product_id.isConfigurable()) {
                const attrValIds = [];
                let priceExtra = 0;
                for (const attr of item.product_id.attribute_line_ids) {
                    const attrVals = attr.product_template_value_ids;
                    const sortedByCheaper = [...attrVals].sort(
                        (a, b) => a.price_extra - b.price_extra
                    );
                    attrValIds.push(sortedByCheaper[0].id);
                    priceExtra += sortedByCheaper[0].price_extra;
                }

                configuration = {
                    attribute_custom_values: [],
                    attribute_value_ids: attrValIds,
                    price_extra: priceExtra,
                };
            }

            const data = {
                combo_item_id: item,
                qty: combo.qty_free || 1,
                configuration: configuration,
            };

            if (combo.qty_free === 0) {
                extraChoices.push(data);
            } else {
                choices.push(data);
            }
        }

        const combos = this.getComboPrice(
            choices,
            extraChoices,
            opts.overridedValues?.pricelist || false
        );
        const overridedValues = opts.overridedValues || {};
        const baseLines = combos.map((combo) =>
            combo.combo_item_id.product_id.getBaseLine({
                ...opts,
                overridedValues: {
                    product_id: combo.combo_item_id.product_id,
                    quantity: combo.qty,
                    price: combo.price_unit,
                    ...overridedValues,
                },
            })
        );
        accountTaxHelpers.add_tax_details_in_base_lines(baseLines, this.config.company_id);
        for (const baseLine of baseLines) {
            accountTaxHelpers.round_base_lines_tax_details([baseLine], this.config.company_id);
        }

        let taxDetails = baseLines.length > 0 ? baseLines[0].tax_details : null;
        for (let i = 1; i < baseLines.length; i++) {
            taxDetails = accountTaxHelpers.merge_tax_details(taxDetails, baseLines[i].tax_details);
        }
        return taxDetails;
    }

    getComboPrice(childLineConf = [], extraLineConf = [], pricelist = false) {
        return computeComboItems(
            this.product_variant_ids[0],
            childLineConf,
            pricelist,
            this.models["decimal.precision"].getAll(),
            this.models["product.template.attribute.value"].getAllBy("id"),
            extraLineConf,
            this.config.currency_id
        );
    }
}
