/** Finding the terms of the page, and their visibility. */
import { after, animationFrame, describe, expect, getFixture, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { markup } from "@odoo/owl";
import { CanvasText } from "@test_translation_mode/scan/canvas_texts";
import { makeMarker, makeTermId } from "@test_translation_mode/core/markers";
import { scanPage, TermIndex } from "@test_translation_mode/scan/scan";
import { rpcBus } from "@web/core/network/rpc";
import { setElementContent } from "@web/core/utils/html";
import {
    isLookupCandidate,
    MAX_RPC_SERVER_STRINGS,
    startCollectingServerStrings,
    stopCollectingServerStrings,
} from "@test_translation_mode/scan/unmarked_texts";

describe.current.tags("headless");

test("texts behind the dialog in front are not visible, the tab title is", () => {
    const fixture = getFixture();
    fixture.innerHTML = `<span class="save">Save</span><canvas width="100" height="50"></canvas>`;
    const index = new TermIndex();
    index.add(["save"], queryOne(".save"), "text");
    const drawn = new CanvasText(queryOne("canvas"), ["drawn"], {
        x: 0,
        y: 0,
        width: 40,
        height: 10,
    });
    index.add(["drawn"], drawn, "canvas");
    // The tab title is listed, but not as an element of the page.
    index.add(["title"], document.documentElement, "tab-title");
    index.indexElements();
    expect(index.elementIds.has(document.documentElement)).toBe(false);
    expect(index.getVisibleOccurrences("title")).toEqual([]);
    expect(["save", "drawn", "title"].map((id) => index.isVisible(id))).toEqual([true, true, true]);

    fixture.insertAdjacentHTML(
        "beforeend",
        `<div class="modal show d-block"><span class="ok">Ok</span></div>`
    );
    index.add(["ok"], queryOne(".ok"), "text");
    expect(["save", "drawn", "title", "ok"].map((id) => index.isVisible(id))).toEqual([
        false,
        false,
        true,
        true,
    ]);
});

test("the scan finds the terms of the texts, attributes and values of the page, and of its iframes", async () => {
    const fixture = getFixture();
    setElementContent(
        fixture,
        markup`
        <span class="o-test-text">${makeMarker("web", "Save")}Enregistrer</span>
        <button class="o-test-tooltip" title="${makeMarker(
            "web",
            "Discard changes"
        )}Annuler les modifications">x</button>
        <input class="o-test-value" value="${makeMarker("web", "Search")}Rechercher"/>
        <div class="o-test-field" data-translate-mode-markers="${makeMarker(
            "mail",
            "Body"
        )}"><p>Corps</p></div>
        <div data-translate-mode-ignore=""><span>${makeMarker("web", "Ours")}Les nôtres</span></div>
        <iframe class="o-test-frame"/>`
    );
    const frame = queryOne("iframe");
    await animationFrame();
    setElementContent(
        frame.contentDocument.body,
        markup`<p>${makeMarker("web", "Framed")}Encadré</p>`
    );
    document.title = makeMarker("base", "Users") + "Utilisateurs";
    const { index } = scanPage();
    /** @returns {[string, string][]} where a term is shown: [class or tag, place] */
    const getOccurrences = (module, source) =>
        (index.occurrences.get(makeTermId(module, source)) || []).map(({ element, place }) => [
            element.className || element.tagName,
            place,
        ]);
    expect(getOccurrences("web", "Save")).toEqual([["o-test-text", "text"]]);
    expect(getOccurrences("web", "Discard changes")).toEqual([["o-test-tooltip", "title"]]);
    // Once for its value attribute, once for its value property.
    expect(getOccurrences("web", "Search")).toEqual([
        ["o-test-value", "value"],
        ["o-test-value", "value"],
    ]);
    expect(getOccurrences("mail", "Body")).toEqual([
        ["o-test-field", "data-translate-mode-markers"],
    ]);
    expect(getOccurrences("web", "Framed")).toEqual([["P", "text"]]);
    // Our own elements (the panel, the hover cards...) are not part of the page.
    expect(getOccurrences("web", "Ours")).toEqual([]);
    // The browser draws tooltips and the tab title itself, so their markers are taken out.
    expect(queryOne(".o-test-tooltip").title).toBe("Annuler les modifications");
    expect(document.title).toBe("Utilisateurs");
});

test("texts received from the server are data, never looked up by their text", () => {
    startCollectingServerStrings();
    after(stopCollectingServerStrings);
    getFixture().innerHTML = `<div class="o_action_manager"><span>Text</span></div>`;
    const span = queryOne("span");
    const isLookedUp = (text) => isLookupCandidate(text, span);
    // As triggered by rpc().
    const receive = (result) =>
        rpcBus.trigger("RPC:RESPONSE", { data: { params: {} }, settings: {}, result });

    receive({ name: "Oldest record name" });
    expect(isLookedUp("Oldest record name")).toBe(false);
    expect(isLookedUp("Some text of a view")).toBe(true);
    // Beyond the limit, the oldest are forgotten first.
    // The strings of the page (see pageServerStrings), like "Odoo", never are.
    receive(Array.from({ length: MAX_RPC_SERVER_STRINGS }, (_, i) => `Record name ${i}`));
    expect(isLookedUp("Oldest record name")).toBe(true);
    // They are forgotten one at a time, so the others are still remembered.
    expect(isLookedUp("Record name 0")).toBe(false);
    expect(isLookedUp(`Record name ${MAX_RPC_SERVER_STRINGS - 1}`)).toBe(false);
    expect(isLookedUp("Odoo")).toBe(false);
});
