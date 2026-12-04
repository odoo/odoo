export const computeComboItems = (
    parentProduct,
    childLineConf,
    pricelist,
    decimalPrecision,
    productTemplateAttributeValueById,
    childLineExtra = [],
    currency_id = false
) => {
    const comboItems = [];
    const parentLstPrice = parentProduct.getPrice(pricelist, 1, 0, false, parentProduct);

    const getComboWeights = (confs) => {
        const hasBasePrice = confs.some((conf) => conf.combo_item_id.combo_id.base_price);
        const getWeight = (combo) => (hasBasePrice ? combo.base_price : 1);
        const totalConfWeight = confs.reduce(
            (acc, conf) => acc + getWeight(conf.combo_item_id.combo_id) * conf.qty,
            0
        );
        return [getWeight, totalConfWeight];
    };

    let [getWeight, totalWeight] = getComboWeights(childLineConf);

    const getAttributesPriceExtra = (attributeValueIds) =>
        (attributeValueIds ?? [])
            .filter((attr) => attr?.attribute_id?.create_variant !== "always")
            .map((attr) => attr?.price_extra || 0)
            .reduce((acc, price) => acc + price, 0);

    let sequenceCounter = 0;
    const mapSequence = parentProduct.combo_ids.reduce((acc, combo) => {
        combo.combo_item_ids.forEach((item) => {
            acc[item.id] = sequenceCounter++;
        });
        return acc;
    }, {});
    const sortBySequence = (a, b) =>
        (mapSequence[a.combo_item_id.id] ?? Infinity) -
        (mapSequence[b.combo_item_id.id] ?? Infinity);
    // Sorted as the combo lines: the split last line must be the same when the combo is added
    // (configurator order) and when its prices are recomputed
    childLineConf.sort(sortBySequence);

    let remainingTotal = parentLstPrice;
    const ProductPrice = currency_id || decimalPrecision.find((dp) => dp.name === "Product Price");
    if (
        childLineConf[childLineConf.length - 1]?.qty > 1 &&
        (childLineConf[childLineConf.length - 1]?.parentQty ?? 1) === 1
    ) {
        childLineConf[childLineConf.length - 1].qty -= 1;
        childLineConf.push({ ...childLineConf[childLineConf.length - 1], qty: 1 });
    }
    for (const conf of childLineConf) {
        const comboItem = conf.combo_item_id;
        const combo = comboItem.combo_id;
        const parentCoef = conf.parentQty || 1;
        let priceUnit = ProductPrice.round(
            (getWeight(combo) * parentLstPrice * parentCoef) / totalWeight
        );
        remainingTotal -= (priceUnit * conf.qty) / parentCoef;

        if (conf === childLineConf[childLineConf.length - 1]) {
            priceUnit += remainingTotal;
            remainingTotal = 0;
        }
        const attribute_value_ids = conf.configuration?.attribute_value_ids?.map(
            (id) => productTemplateAttributeValueById[id]
        );

        const totalPriceExtra =
            priceUnit + getAttributesPriceExtra(attribute_value_ids) + comboItem.extra_price;
        comboItems.push({
            combo_item_id: comboItem,
            price_unit: totalPriceExtra,
            attribute_value_ids:
                attribute_value_ids || comboItem.product_id?.product_template_attribute_value_ids,
            attribute_custom_values: conf.configuration?.attribute_custom_values || {},
            qty: conf.qty,
        });
    }

    if (remainingTotal !== 0) {
        [getWeight, totalWeight] = getComboWeights(childLineExtra);
    }

    // Process extra child lines using combo 'base_price'
    for (const extra of childLineExtra) {
        const comboItem = extra.combo_item_id;
        const combo = comboItem.combo_id;
        let priceUnit = ProductPrice.round(combo.base_price);
        if (remainingTotal !== 0) {
            const remaining = ProductPrice.round((getWeight(combo) * parentLstPrice) / totalWeight);
            priceUnit += remaining;
            remainingTotal -= remaining * extra.qty;

            if (comboItem.id == childLineExtra[childLineExtra.length - 1].combo_item_id.id) {
                priceUnit += remainingTotal / extra.qty;
            }
        }
        const attribute_value_ids = extra.configuration?.attribute_value_ids.map(
            (id) => productTemplateAttributeValueById[id]
        );

        const totalPriceExtra =
            priceUnit + getAttributesPriceExtra(attribute_value_ids) + comboItem.extra_price;
        comboItems.push({
            combo_item_id: comboItem,
            price_unit: totalPriceExtra,
            attribute_value_ids:
                attribute_value_ids || comboItem.product_id?.product_template_attribute_value_ids,
            attribute_custom_values: extra.configuration?.attribute_custom_values || {},
            qty: extra.qty,
        });
    }

    comboItems.sort(sortBySequence);
    return comboItems;
};
