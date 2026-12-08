import { accountTaxHelpers } from "@account/helpers/account_tax";

/**
 * Re-round each price-included line alone and fold `delta_total_excluded` into its totals
 * without mutating order totals or `taxes_data`. Price-excluded groups are skipped.
 */
export function roundBaseLinesTaxDetailsPerLine(baseLines, company) {
    const companyCurrency = company.currency_id;
    // Match `round_tax_details_base_lines` grouping and price-excluded mode.
    const getGroupKey = (baseLine) =>
        JSON.stringify([
            Boolean(baseLine.is_refund),
            baseLine.currency_id.id,
            baseLine.computation_key,
        ]);
    const hasPriceExcludedTax = (baseLine) =>
        baseLine.tax_details.taxes_data.some(
            (taxData) =>
                !taxData.price_include &&
                !baseLine.currency_id.isZero(taxData.tax_amount_currency) &&
                !companyCurrency.isZero(taxData.tax_amount)
        );

    const excludedGroupKeys = new Set(baseLines.filter(hasPriceExcludedTax).map(getGroupKey));
    const includedBaseLines = excludedGroupKeys.size
        ? baseLines.filter((baseLine) => !excludedGroupKeys.has(getGroupKey(baseLine)))
        : baseLines;
    const reRoundPerLine =
        company.tax_calculation_rounding_method === "round_globally" &&
        includedBaseLines.length > 1;

    for (const baseLine of includedBaseLines) {
        const taxDetails = baseLine.tax_details;
        let sourceDetails = taxDetails;
        if (reRoundPerLine) {
            const perLineBaseLine = {
                ...baseLine,
                tax_details: {
                    ...taxDetails,
                    taxes_data: taxDetails.taxes_data.map((taxData) => ({ ...taxData })),
                },
            };
            accountTaxHelpers.round_base_lines_tax_details([perLineBaseLine], company);
            sourceDetails = perLineBaseLine.tax_details;
        }
        for (const [suffix, currency] of [
            ["_currency", baseLine.currency_id],
            ["", companyCurrency],
        ]) {
            const delta = sourceDetails[`delta_total_excluded${suffix}`];
            for (const field of [`total_excluded${suffix}`, `total_included${suffix}`]) {
                taxDetails[field] = currency.round(sourceDetails[field] + delta);
            }
            taxDetails[`delta_total_excluded${suffix}`] = 0.0;
        }
    }
}
