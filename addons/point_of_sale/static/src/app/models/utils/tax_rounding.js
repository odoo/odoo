import { accountTaxHelpers } from "@account/helpers/account_tax";

/**
 * Re-round each price-included line individually and fold `delta_total_excluded` into its totals.
 *
 * Under `round_globally` (Round per Tax), `round_base_lines_tax_details` splits rounding deltas
 * across lines in a group and keeps the remainder in `delta_total_excluded`. Re-rounding per line
 * keeps line prices independent of neighboring lines while preserving order totals computed before
 * calling this helper. Groups in price-excluded mode are left untouched.
 */
export function roundBaseLinesTaxDetailsPerLine(baseLines, company) {
    const companyCurrency = company.currency_id;
    // Same grouping key and price-excluded mode detection as `round_tax_details_base_lines`.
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
    // Single lines are already rounded individually.
    const reRoundPerLine =
        company.tax_calculation_rounding_method === "round_globally" &&
        includedBaseLines.length > 1;

    for (const baseLine of includedBaseLines) {
        if (reRoundPerLine) {
            accountTaxHelpers.round_base_lines_tax_details([baseLine], company);
        }
        const taxDetails = baseLine.tax_details;
        for (const [suffix, currency] of [
            ["_currency", baseLine.currency_id],
            ["", companyCurrency],
        ]) {
            const delta = taxDetails[`delta_total_excluded${suffix}`];
            for (const field of [`total_excluded${suffix}`, `total_included${suffix}`]) {
                taxDetails[field] = currency.round(taxDetails[field] + delta);
            }
            taxDetails[`delta_total_excluded${suffix}`] = 0.0;
        }
    }
}
