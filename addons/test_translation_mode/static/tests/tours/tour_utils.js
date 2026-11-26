/**
 * Helpers shared by the tours of translate mode.
 */

/** A marker, or a part of one, which is made of TAG characters. */
export const MARKER_RE = /[\u{E0000}-\u{E007F}]/u;

/**
 * Fail the tour unless `condition` holds.
 *
 * @param {unknown} condition
 * @param {string} message what went wrong
 */
export function check(condition, message) {
    if (!condition) {
        throw new Error(message);
    }
}

/**
 * @param {string} module
 * @param {string} [state] e.g. "translated", or any state of a resolved term by
 *  default
 * @returns {string} the selector of the rows of the panel listing a term of `module`
 */
export function panelRow(module, state) {
    // By default, the term is resolved, so not pending and known.
    // The selector has no comma, because tours split selectors on them.
    const stateClass = state
        ? `.o_test_translation_mode_${state}`
        : ":not(.o_test_translation_mode_pending):not(.o_test_translation_mode_unknown)";
    return `.o_test_translation_mode_panel .o_test_translation_mode_term_row${stateClass}:has(.o_test_translation_mode_module:contains(/^${module}$/))`;
}

/**
 * @param {string} module
 * @returns {string} the selector of the hover card showing a term of `module`
 */
export function hoverCard(module) {
    return `.o_test_translation_mode_hover_card:has(.o_test_translation_mode_module:contains(/^${module}$/))`;
}
