/**
 * Translate mode follows the reading direction.
 * Hover cards are aligned with the start of the lines: the left in a left-to-right language,
 * the right in a right-to-left one.
 */
import { describe, expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { markup } from "@odoo/owl";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";
import { localization } from "@web/core/l10n/localization";
import {
    getHoverCard,
    hoverAt,
    markedText,
    resolvedTerm,
    startTranslateMode,
} from "./translate_mode_test_helpers";

describe.current.tags("desktop");

const DISCARD = resolvedTerm("web", "Discard", "Annuler");

test("the card is aligned with the start of its text, the right in a right-to-left language", async () => {
    const page = markup`<span class="o-test-text" style="position: fixed; left: 500px; top: 100px; display: inline-block; width: 300px">${markedText(
        DISCARD
    )}</span>`;
    await startTranslateMode(page, { terms: [DISCARD] });
    const text = () => queryOne(".o-test-text").getBoundingClientRect();
    await hoverAt(queryOne(".o-test-text"));
    expect(Math.round(getHoverCard().getBoundingClientRect().left)).toBe(Math.round(text().left));

    patchWithCleanup(localization, { direction: "rtl" });
    await hoverAt(document.body, { x: 5, y: window.innerHeight - 5 });
    await hoverAt(queryOne(".o-test-text"));
    expect(Math.round(getHoverCard().getBoundingClientRect().right)).toBe(Math.round(text().right));
});

test("in a right-to-left language, the card is left of the menu holding its text", async () => {
    await startTranslateMode(
        markup`<div class="dropdown-menu show" style="position: fixed; left: 600px; top: 30%">
            <a class="dropdown-item o-test-item">${markedText(DISCARD)}</a>
        </div>`,
        { terms: [DISCARD] }
    );
    patchWithCleanup(localization, { direction: "rtl" });
    await hoverAt(queryOne(".o-test-item"));
    const menu = queryOne(".dropdown-menu").getBoundingClientRect();
    expect(getHoverCard().getBoundingClientRect().right).toBeLessThan(menu.left);
});
