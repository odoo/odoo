/** The hover cards as the service shows them in a page. */
import { animationFrame, describe, expect, test } from "@odoo/hoot";
import { pointerDown, queryFirst, queryOne } from "@odoo/hoot-dom";
import { markup } from "@odoo/owl";
import { htmlJoin } from "@web/core/utils/html";
import { MARKER_START } from "@test_translation_mode/core/markers";
import {
    getHoverCard,
    getHoverCardSources,
    hoverAt,
    isOnTop,
    markedText,
    rescan,
    resolvedTerm,
    startTranslateMode,
} from "./translate_mode_test_helpers";

describe.current.tags("desktop");

const DISCARD = resolvedTerm("web", "Discard", "Annuler");
const DISCARD_CHANGES = resolvedTerm("web", "Discard changes", "Annuler les modifications");

test("no card for an empty area, and never an outline of the whole page", async () => {
    // A container holding a term in an attribute not shown on hover,
    // e.g. the `string` of the apps of the settings, and a text in it.
    await startTranslateMode(
        markup`<div class="o_action_manager" style="position: fixed; inset: 0"
            string="${markedText(DISCARD)}">
            <span class="text">${markedText(DISCARD_CHANGES)}</span>
        </div>`,
        { terms: [DISCARD, DISCARD_CHANGES] }
    );
    const outline = () => queryFirst(".o_test_translation_mode_selected_outline");
    // The text gets its card, and the outline of the text only.
    await hoverAt(queryOne(".text"));
    expect(getHoverCardSources()).toEqual(["Discard changes"]);
    expect(outline()).not.toBe(null);
    expect(outline().getBoundingClientRect().width).toBeLessThan(window.innerWidth * 0.9);
    // The container around it gets no card, so there is no outline of the whole page.
    await hoverAt(queryOne(".o_action_manager"), {
        x: window.innerWidth - 10,
        y: window.innerHeight - 10,
    });
    expect(getHoverCard()).toBe(null);
    expect(outline()).toBe(null);
    await hoverAt(document.body);
    expect(getHoverCard()).toBe(null);
    expect(outline()).toBe(null);
});

test("the card of a text drawn on a canvas, below an overlay, is above everything", async () => {
    const service = await startTranslateMode(
        markup`<div class="position-fixed bottom-0 start-0 m-5 bg-white">
            <canvas width="300" height="60"/>
            <div class="o-test-overlay position-absolute top-0 start-0 w-100 h-100"/>
        </div>`,
        { terms: [DISCARD] }
    );
    const canvas = queryOne("canvas");
    const context = canvas.getContext("2d");
    context.font = "20px sans-serif";
    context.textBaseline = "middle";
    context.fillText(markedText(DISCARD), 10, 30);
    await rescan(service);
    expect(".o_test_translation_mode_panel .o_test_translation_mode_term_row").toHaveText(
        /Drawn text/
    );

    const rect = canvas.getBoundingClientRect();
    await hoverAt(queryOne(".o-test-overlay"), { x: rect.left + 20, y: rect.top + 30 });
    expect(getHoverCardSources()).toEqual(["Discard"]);
    expect(".o_test_translation_mode_hover_card a[href*='weblate']").toHaveCount(1);
    // E.g. a dropdown opened over the canvas.
    queryOne(".o-test-overlay").insertAdjacentHTML(
        "afterend",
        `<div style="position: fixed; inset: 0; z-index: 100000; background: white"/>`
    );
    expect(isOnTop(getHoverCard())).toBe(true);
});

test("the card of a customizable select lists its selected option, that of a native select all its options", async () => {
    const terms = [
        resolvedTerm("spreadsheet", "Weeks", "Semaines"),
        resolvedTerm("spreadsheet", "Months", "Mois"),
    ];
    // Options with their label in a span, as in the granularity menu of charts.
    const select = (appearance, top) => markup`
        <select class="o-test-${appearance}" style="position: fixed; left: 40px; top: ${top}; appearance: ${appearance}">
            ${htmlJoin(
                terms.map((term) => markup`<option><span>${markedText(term)}</span></option>`)
            )}
        </select>`;
    const service = await startTranslateMode(
        htmlJoin([select("base-select", "40%"), select("auto", "60%")]),
        {
            terms,
        }
    );
    const custom = queryOne(".o-test-base-select");
    const native = queryOne(".o-test-auto");
    custom.selectedIndex = native.selectedIndex = 1;
    await rescan(service);
    // The browser draws the options of a native select, so no marker may stay.
    expect(native.innerText).toInclude("Mois");
    expect(native.innerText).not.toInclude(MARKER_START);
    expect(custom.innerHTML).toInclude(MARKER_START);

    await hoverAt(custom);
    expect(getHoverCardSources()).toEqual(["Months"]);
    // The card is above the other layers, e.g. the picker of a select.
    const layer = document.createElement("div");
    layer.popover = "manual";
    layer.style.cssText = "inset: 0; width: 100vw; height: 100vh; margin: 0";
    custom.after(layer);
    layer.showPopover();
    await hoverAt(native);
    expect(getHoverCardSources()).toEqual(["Weeks", "Months"]);
    expect(isOnTop(getHoverCard())).toBe(true);
});

test("a long card scrolls under the pointer, and keeps the dropdown holding its text open", async () => {
    const terms = Array.from({ length: 40 }, (_, i) =>
        resolvedTerm("web", `Field ${i}`, `Champ ${i}`)
    );
    const service = await startTranslateMode(
        markup`<select style="position: fixed; left: 40px; top: 40px">
            ${htmlJoin(terms.map((term) => markup`<option>${markedText(term)}</option>`))}
        </select>`,
        { terms }
    );
    // With the outlines of all texts, which are drawn again on each scan.
    // Only setup here, so through the service. The toggle itself is tested in outlines.test.js.
    service.setOutlineAll(true);
    await hoverAt(queryOne("select"));
    const card = getHoverCard();
    expect(card.scrollHeight).toBeGreaterThan(card.clientHeight);

    // The pointer is on the card and scrolls it.
    // Nothing in the page moves, so nothing is drawn again, and the card is never hidden
    // (the browser would stop the scrolling).
    let hidden = 0;
    const layer = card.closest(".o_test_translation_mode_layer");
    const hidePopover = layer.hidePopover;
    layer.hidePopover = function () {
        hidden++;
        return hidePopover.call(this);
    };
    await hoverAt(card);
    card.scrollTop = 600;
    let redraws = 0;
    const onPageMoved = service.onPageMoved;
    service.onPageMoved = () => redraws++;
    card.dispatchEvent(new Event("scroll"));
    service.onPageMoved = onPageMoved;
    // The page changes meanwhile. It is scanned again, and its outlines are raised.
    await rescan(service);
    service.raiseLayers();
    await animationFrame();
    expect(getHoverCard()).toBe(card);
    expect(card.scrollTop).toBeGreaterThan(300);
    expect(redraws).toBe(0);
    expect(hidden).toBe(0);

    // Pressing the card (e.g. its scrollbar) is no click outside of the dropdown
    // or popover holding the text. They must stay open.
    let pressedOutside = 0;
    const onPointerDown = () => pressedOutside++;
    document.addEventListener("pointerdown", onPointerDown);
    await pointerDown(card);
    document.removeEventListener("pointerdown", onPointerDown);
    expect(pressedOutside).toBe(0);
    expect(getHoverCard()).toBe(card);
});

test("the card is beside menus, not over them, except the menu bars of the layout", async () => {
    const overlaps = (a, b) =>
        a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
    const service = await startTranslateMode(
        markup`<nav class="o_menu_sections"><a role="menuitem">${markedText(DISCARD)}</a></nav>
        <button class="o-test-toggle" style="position: fixed; left: 40px; top: 20%">${markedText(
            DISCARD
        )}</button>
        <div class="dropdown-menu show" style="position: fixed; left: 40px; top: 30%">
            <a class="dropdown-item o-test-item">${markedText(DISCARD_CHANGES)}</a>
        </div>`,
        { terms: [DISCARD, DISCARD_CHANGES] }
    );
    const menu = queryOne(".dropdown-menu").getBoundingClientRect();
    await hoverAt(queryOne(".o-test-item"));
    expect(getHoverCardSources()).toEqual(["Discard changes"]);
    expect(overlaps(getHoverCard().getBoundingClientRect(), menu)).toBe(false);

    await hoverAt(queryOne(".o_menu_sections a"));
    expect(getHoverCardSources()).toEqual(["Discard"]);
    expect(service.state.hoverCard.beside).toBe(null);

    // The card of the toggle of an open dropdown is beside the dropdown.
    const toggle = queryOne(".o-test-toggle");
    toggle.setAttribute("aria-haspopup", "true");
    toggle.setAttribute("aria-expanded", "true");
    await hoverAt(toggle);
    expect(getHoverCardSources()).toEqual(["Discard"]);
    expect(overlaps(getHoverCard().getBoundingClientRect(), menu)).toBe(false);
});

test("the placeholder of an empty paragraph of the HTML editor shows its card", async () => {
    const HINT = resolvedTerm("base", "Internal notes...", "Notes internes...");
    await startTranslateMode(
        markup`<p class="o-test-hint" style="height: 24px" o-we-hint-text="${markedText(
            HINT
        )}"></p>`,
        { terms: [HINT] }
    );
    await hoverAt(queryOne(".o-test-hint"));
    expect(getHoverCardSources()).toEqual(["Internal notes..."]);
    expect(".o_test_translation_mode_hover_card .o_test_translation_mode_place").toHaveText(
        "o-we-hint-text"
    );
});
