/** The panel, with its list of terms, its search and its layout. */
import { after, animationFrame, describe, expect, test } from "@odoo/hoot";
import { queryAll, queryAllTexts, queryOne, resize } from "@odoo/hoot-dom";
import { EventBus, markup } from "@odoo/owl";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { SIZES } from "@web/core/ui/ui_service";
import { user } from "@web/core/user";
import { contains, getService } from "@web/../tests/web_test_helpers";
import { applyLayout } from "@test_translation_mode/ui/layout";
import { loadPreference } from "@test_translation_mode/ui/preferences";
import {
    markedText,
    rescan,
    resolvedTerm,
    startTranslateMode,
} from "./translate_mode_test_helpers";

describe.current.tags("desktop");

const SAVE = resolvedTerm("web", "Save", "Enregistrer");
const DISCARD = resolvedTerm("web", "Discard", "");
const CUSTOM = resolvedTerm("sale", "Custom text", "", "unknown");

const PAGE = markup`<div class="o_action_manager">
    <span>${markedText(SAVE)}</span>
    <span>${markedText(DISCARD)}</span>
    <span>${markedText(CUSTOM)}</span>
    <span>Azure Interior</span>
</div>`;

/**
 * @returns {string[]} the categories of the panel, with their count and the
 *  texts of the terms shown (collapsed categories show none)
 */
function getListed() {
    return queryAll(".o_test_translation_mode_panel section").map((section) => {
        const count = section.querySelector(".o_test_translation_mode_count").textContent;
        const texts = queryAllTexts(
            ".o_test_translation_mode_shown, .o_test_translation_mode_source",
            {
                root: section,
            }
        );
        return `${section.dataset.category} (${count}): ${texts.join(", ")}`;
    });
}

/**
 * @param {string} text
 * @returns {HTMLElement | undefined} the row of the panel showing this text
 */
function getRow(text) {
    return queryAll(".o_test_translation_mode_panel .o_test_translation_mode_term_row").find(
        (row) => row.textContent.includes(text)
    );
}

test("the panel lists the terms of the page by state, the untranslated first", async () => {
    await startTranslateMode(PAGE, { terms: [SAVE, DISCARD, CUSTOM] });
    // Those not on Weblate are collapsed, because there is nothing to do with them.
    expect(getListed()).toEqual([
        "untranslated (1): Discard",
        "translated (1): Enregistrer, Save",
        "unknown (1): ",
    ]);
    // The legend of the progress bar shows the resolved terms, by state.
    expect(queryAllTexts(".o_test_translation_mode_panel header button .text-muted")).toEqual([
        "untranslated",
        "translated",
        "not on Weblate",
    ]);
    // An unmarked text found in no module is data, so it is not listed.
    expect(queryOne(".o_test_translation_mode_panel").textContent).not.toInclude("Azure Interior");
});

test("the search keeps the terms matching their source, translation or module", async () => {
    await startTranslateMode(PAGE, { terms: [SAVE, DISCARD, CUSTOM] });
    await contains(".o_test_translation_mode_panel input[name=filter-terms]").edit("enreg");
    await animationFrame();
    expect(getListed()).toEqual(["translated (1): Enregistrer, Save"]);
    await contains(".o_test_translation_mode_panel input[name=filter-terms]").edit("sale");
    await animationFrame();
    expect(getListed()).toEqual(["unknown (1): "]);
});

test("clicking a term scrolls to its text, away from the edges of the screen", async () => {
    const COPY = resolvedTerm("web", "Copy Arch", "Copier l'architecture");
    await startTranslateMode(
        markup`<div class="o-test-area" style="position: fixed; inset: 0 auto 0 0; width: 300px; overflow: auto">
            <div class="o-test-text" style="margin: 3000px 0">${markedText(COPY)}</div>
        </div>`,
        { terms: [COPY] }
    );
    await contains(".o_test_translation_mode_panel .o_test_translation_mode_term_row").click();
    await animationFrame();
    expect(queryOne(".o-test-area").scrollTop).toBeGreaterThan(0);
    const rect = queryOne(".o-test-text").getBoundingClientRect();
    // Centered on the screen, away from its edges.
    expect(Math.abs(rect.top + rect.height / 2 - window.innerHeight / 2)).toBeLessThan(1);
});

test("unmarked texts found by their text are listed, the others are left out", async () => {
    const BELGIUM = resolvedTerm("base", "Belgium", "Belgique");
    const service = await startTranslateMode(
        markup`<div class="o_action_manager">
            <span>A hardcoded label</span>
            <span>Belgique</span>
            <span class="o-test-data">${user.name}</span>
            <span class="o-test-numbers">12/03/2026 10:00</span>
        </div>
        <div class="o-test-outside">Reasoning: Off</div>`,
        { texts: { Belgique: BELGIUM } }
    );
    // A text matching no term is most likely data, so it is not listed.
    expect(getListed()).toEqual(["translated (1): Belgique, Belgium"]);
    expect(getRow("Belgique")).toHaveText(/found by its text/);
    // Some texts are not even looked up. These are data received from the server, numbers,
    // and texts outside of the web client (e.g. added by a browser extension).
    for (const selector of [".o-test-data", ".o-test-numbers", ".o-test-outside"]) {
        expect(service.index.elementIds.has(queryOne(selector))).toBe(false);
    }
});

test("the texts of a dialog are listed, those behind it are hidden", async () => {
    const ERROR = resolvedTerm(
        "base",
        "You cannot create recursive Partner hierarchies.",
        "Pas de récursion."
    );
    const service = await startTranslateMode(markup`<span>${markedText(SAVE)}</span>`, {
        terms: [SAVE, ERROR],
    });
    getService("dialog").add(AlertDialog, { body: markedText(ERROR) });
    await rescan(service);
    expect(getRow("Pas de récursion.")).not.toHaveClass("o_test_translation_mode_hidden");
    expect(getRow("Enregistrer")).toHaveClass("o_test_translation_mode_hidden");
});

test("the choices of the user are kept for the next pages", async () => {
    await startTranslateMode("");
    expect(loadPreference("outlineAll")).toBe(false);
    expect(loadPreference("panelOpen")).toBe(true);
    await contains(".o_test_translation_mode_outline_all_toggle").click();
    await contains(".o_test_translation_mode_panel button[aria-label='Close the panel']").click();
    expect(loadPreference("outlineAll")).toBe(true);
    expect(loadPreference("panelOpen")).toBe(false);
    expect(".o_test_translation_mode_reopen").toHaveCount(1);
});

test("the web client lays its views out for the room left by the panel", async () => {
    // E.g. the chatter is below forms while the panel is open, beside them once it is closed.
    const ui = { bus: new EventBus() };
    after(() => applyLayout(ui, false));
    await resize({ width: 1600 });
    applyLayout(ui, true);
    expect(ui.size).toBe(SIZES.XL);
    applyLayout(ui, false);
    expect(ui.size).toBe(SIZES.XXL);
    // Never smaller than medium, which would switch the web client to its mobile layout.
    await resize({ width: 1000 });
    applyLayout(ui, true);
    expect(ui.size).toBe(SIZES.MD);
});

test("stopping gives the page its room back, even right after a resize", async () => {
    const service = await startTranslateMode("");
    expect(document.documentElement).toHaveClass("o_test_translation_mode_panel_open");
    window.dispatchEvent(new Event("resize"));
    service.stop();
    // The layout scheduled by the resize is not applied after the stop.
    await animationFrame();
    expect(document.documentElement).not.toHaveClass("o_test_translation_mode_panel_open");
});

test("the bars, dialogs and notifications fixed to the window stay left of the panel", async () => {
    // E.g. the toolbar of surveys. Under the panel, it could not be clicked.
    await startTranslateMode(
        markup`<div class="o-test-toolbar position-fixed top-0 end-0">Toolbar</div>`
    );
    getService("dialog").add(AlertDialog, { body: "Dialog" });
    getService("notification").add("Notification", { sticky: true });
    await animationFrame();
    const { left } = queryOne(".o_test_translation_mode_panel").getBoundingClientRect();
    for (const selector of [".o-test-toolbar", ".o_dialog .modal", ".o_notification"]) {
        expect(queryOne(selector).getBoundingClientRect().right).toBeLessThan(left + 1);
    }
});
