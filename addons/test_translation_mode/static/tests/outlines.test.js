/** The outlines drawn around texts in the page. */
import { animationFrame, describe, expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { markup } from "@odoo/owl";
import { htmlJoin } from "@web/core/utils/html";
import { contains } from "@web/../tests/web_test_helpers";
import {
    getActiveRow,
    markedText,
    rescan,
    resolvedTerm,
    startTranslateMode,
} from "./translate_mode_test_helpers";

describe.current.tags("desktop");

/**
 * @param {string} state e.g. ".o_test_translation_mode_untranslated", or ""
 * @returns {HTMLElement[]} the outlines of "Outline all", drawn in a layer of
 *  the page, outside of the fixture
 */
function getOutlines(state) {
    // Not the queries of hoot-dom, because they skip the outlines,
    // which are shown in the top layer.
    return [...document.querySelectorAll(`.o_test_translation_mode_attention_outline${state}`)];
}

test('"Outline all" outlines the texts needing attention, a selected term is outlined with a pulse', async () => {
    const terms = [
        resolvedTerm("web", "Oh snap!", ""),
        resolvedTerm("web", "Shortcuts", ""),
        resolvedTerm("web", "In no .pot file", "", "unknown"),
        resolvedTerm("web", "Save", "Enregistrer"),
    ];
    await startTranslateMode(
        htmlJoin(
            terms.map(
                (term, index) =>
                    markup`<p style="position: fixed; left: 40px; top: ${
                        10 + 15 * index
                    }%">${markedText(term)}</p>`
            )
        ),
        { terms }
    );
    // The texts needing attention are those untranslated or not on Weblate.
    await contains(".o_test_translation_mode_outline_all_toggle").click();
    await animationFrame();
    expect(getOutlines(".o_test_translation_mode_untranslated")).toHaveLength(2);
    expect(getOutlines(".o_test_translation_mode_unknown")).toHaveLength(1);
    expect(getOutlines(".o_test_translation_mode_translated")).toHaveLength(0);

    // A term clicked in the panel is selected, and its text is outlined with a pulse.
    await contains(".o_test_translation_mode_term_row:contains(Oh snap!)").click();
    await animationFrame();
    expect(getActiveRow()).toHaveText(/Oh snap!/);
    expect(
        document.querySelectorAll(
            ".o_test_translation_mode_selected_outline.o_test_translation_mode_pulse"
        )
    ).toHaveLength(1);
});

test("outlines are cut where an open menu covers them", async () => {
    const texts = ["Below", "Partly below", "Beside", "In the menu"].map((source) =>
        resolvedTerm("web", source, "", "unknown")
    );
    const [below, partly, beside, inMenu] = texts.map(markedText);
    const service = await startTranslateMode(
        markup`<span class="o-test-below" style="position: fixed; left: 120px; top: 220px">${below}</span>
        <span class="o-test-partly" style="position: fixed; left: 20px; top: 300px">${partly}</span>
        <span class="o-test-beside" style="position: fixed; left: 600px; top: 220px">${beside}</span>
        <div class="o-dropdown--menu dropdown-menu show"
            style="position: fixed; left: 100px; top: 200px; width: 300px; height: 200px; display: block">
            <span class="o-test-in-menu" style="position: fixed; left: 120px; top: 360px">${inMenu}</span>
        </div>`,
        { terms: texts }
    );
    // Only setup here, so through the service. The toggle itself is tested in the test above.
    service.setOutlineAll(true);
    await animationFrame();
    // The outline of a text is around it, with some padding.
    const getOutline = (selector) => {
        const text = queryOne(selector).getBoundingClientRect();
        return getOutlines("").find((outline) => {
            const rect = outline.getBoundingClientRect();
            return (
                rect.left <= text.left && rect.right >= text.right && rect.width < text.width + 20
            );
        });
    };
    expect(getOutline(".o-test-below")).toBe(undefined);
    expect(getOutline(".o-test-partly").style.clipPath).toInclude("evenodd");
    expect(getOutline(".o-test-beside").style.clipPath).toBe("");
    expect(getOutline(".o-test-in-menu").style.clipPath).toBe("");

    // A menu opened over outlines already drawn.
    queryOne(".o-test-beside").insertAdjacentHTML(
        "afterend",
        `<div class="o-dropdown--menu dropdown-menu show"
            style="position: fixed; left: 580px; top: 200px; width: 300px; height: 100px; display: block"/>`
    );
    await rescan(service);
    expect(getOutline(".o-test-beside")).toBe(undefined);
});
