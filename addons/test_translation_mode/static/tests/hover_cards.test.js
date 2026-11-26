/** When and for which element HoverCards shows a card. */
import { advanceTime, describe, expect, getFixture, test } from "@odoo/hoot";
import { freezeTime, queryOne } from "@odoo/hoot-dom";
import {
    HoverCards,
    LEAVE_DELAY,
    SHOW_DELAY,
} from "@test_translation_mode/ui/hover_card/hover_cards";
import { TermIndex } from "@test_translation_mode/scan/scan";

describe.current.tags("headless");

/**
 * Move the pointer to the corner of an element.
 *
 * @param {HoverCards} hoverCards
 * @param {Element} el
 */
function movePointer(hoverCards, el) {
    const { left, top } = el.getBoundingClientRect();
    hoverCards.pointerMove({
        target: el,
        clientX: left + 1,
        clientY: top + 1,
        pointerType: "mouse",
    });
}

/**
 * A page with two texts and an area without text, and hover cards for it.
 */
function setup() {
    // The delays are short.
    // On the real clock, a timer could fire before the test checks that it has not yet.
    freezeTime();
    const fixture = getFixture();
    fixture.innerHTML = `
        <div><span class="a">Save</span> <span class="b">Discard</span></div>
        <div class="empty" style="height: 50px"></div>
        <div class="o_test_translation_mode_hover_card">Card</div>`;
    const [a, b, empty, card] = [".a", ".b", ".empty", ".o_test_translation_mode_hover_card"].map(
        (selector) => queryOne(selector)
    );
    const index = new TermIndex();
    index.add(["save"], a, "text");
    index.add(["discard"], b, "text");
    index.indexElements();
    const state = { hoverCard: null };
    const hoverCards = new HoverCards(state);
    hoverCards.update(index);
    const move = (el) => movePointer(hoverCards, el);
    const click = (el) => hoverCards.pointerDown({ target: el, stopImmediatePropagation() {} });
    const shown = () => state.hoverCard?.ids || null;
    return { a, b, empty, card, index, hoverCards, move, click, shown };
}

test("a card is shown once the pointer rests on a text, and hidden later once it leaves", async () => {
    const { a, empty, move, shown } = setup();
    move(a);
    await advanceTime(SHOW_DELAY - 10);
    expect(shown()).toBe(null);
    await advanceTime(10);
    expect(shown()).toEqual(["save"]);
    // Leaving takes longer, so the pointer can reach the card.
    move(empty);
    await advanceTime(SHOW_DELAY);
    expect(shown()).toEqual(["save"]);
    await advanceTime(LEAVE_DELAY - SHOW_DELAY);
    expect(shown()).toBe(null);
});

test("the pointer reaching the card keeps it", async () => {
    const { a, empty, card, hoverCards, move, shown } = setup();
    move(a);
    await advanceTime(SHOW_DELAY);
    move(empty);
    move(card);
    expect(hoverCards.pointerInCard).toBe(true);
    await advanceTime(LEAVE_DELAY * 2);
    expect(shown()).toEqual(["save"]);
    move(empty);
    expect(hoverCards.pointerInCard).toBe(false);
});

test("a clicked text keeps its card hidden until the pointer goes to another text", async () => {
    const { a, b, move, click, shown } = setup();
    move(a);
    await advanceTime(SHOW_DELAY);
    click(a);
    expect(shown()).toBe(null);
    move(a);
    await advanceTime(LEAVE_DELAY);
    expect(shown()).toBe(null);
    move(b);
    await advanceTime(SHOW_DELAY);
    expect(shown()).toEqual(["discard"]);
    move(a);
    await advanceTime(LEAVE_DELAY);
    expect(shown()).toEqual(["save"]);
});

test("the card of a removed text is dropped at the next update", async () => {
    const { a, index, hoverCards, move, shown } = setup();
    move(a);
    await advanceTime(SHOW_DELAY);
    expect(shown()).toEqual(["save"]);
    a.remove();
    hoverCards.update(index);
    expect(shown()).toBe(null);
});

test("the card tells where each of its terms is shown", async () => {
    freezeTime();
    const fixture = getFixture();
    fixture.innerHTML = `<div title="Tip"><button aria-label="Close"><span>Save</span></button></div>`;
    const span = queryOne("span");
    const index = new TermIndex();
    index.add(["save"], span, "text");
    index.add(["tip"], queryOne("div"), "title");
    index.add(["close"], queryOne("button"), "aria-label");
    index.indexElements();
    const state = { hoverCard: null };
    const hoverCards = new HoverCards(state);
    hoverCards.update(index);
    movePointer(hoverCards, span);
    await advanceTime(SHOW_DELAY);
    expect(state.hoverCard.ids).toEqual(["save", "tip", "close"]);
    expect(state.hoverCard.places).toEqual({
        save: ["text"],
        tip: ["title"],
        close: ["aria-label"],
    });
});
