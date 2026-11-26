/** The markers, translate mode, and how _t marks the terms of the JavaScript. */
import { afterEach, describe, expect, test } from "@odoo/hoot";
import { markup } from "@odoo/owl";
import { _t, appTranslateFn } from "@web/core/l10n/translation";
import { session } from "@web/session";
import { makeMockEnv, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { isMarkup } from "@web/core/utils/html";
import {
    browserMarkedTerms,
    extractTermIds,
    makeMarker,
    stripMarkers,
    makeTermId,
} from "@test_translation_mode/core/markers";
import { isTranslateMode, translateMode } from "@test_translation_mode/core/mode";

describe.current.tags("headless");

afterEach(() => {
    translateMode.active = false;
});

test("term ids match the server ones", () => {
    // Same values as in tests/test_markers.py.
    expect(makeTermId("web", "Component")).toBe("7a21b9f9c862a89e");
    expect(makeTermId("sale", "漢字 é %s")).toBe("ff1d66ca8d1daad5");
    // A character outside the Basic Multilingual Plane, which is a surrogate pair in JavaScript.
    expect(makeTermId("web", "Save 💾")).toBe("7bdbdb633d1e79d7");
});

test("markers can be stripped, and their term ids extracted", () => {
    const value = makeMarker("web", "Component") + "Composant";
    expect(stripMarkers(value)).toBe("Composant");
    // A marked value at the start of a marked text, e.g. "%s and more".
    expect(stripMarkers(makeMarker("web", "%s and more") + value)).toBe("Composant");
    expect(extractTermIds(`a ${value} b ${value}`)).toEqual([
        "7a21b9f9c862a89e",
        "7a21b9f9c862a89e",
    ]);
    // Other invisible characters (a zero-width space, a right-to-left mark) are not markers.
    expect(extractTermIds("\u200BComposant\u200F")).toEqual([]);
});

test("_t marks its terms in translate mode only", async () => {
    await makeMockEnv();
    expect(String(_t("Hello %s", "you"))).toBe("Hello you");

    translateMode.active = true;
    const marked = String(_t("Hello %s", "you"));
    expect(stripMarkers(marked)).toBe("Hello you");
    // The id is computed from the raw source, not from the formatted string.
    const ids = extractTermIds(marked);
    expect(ids).toHaveLength(1);
    expect(browserMarkedTerms.get(ids[0])[1]).toBe("Hello %s");
});

test("_t keeps returning markup when given markup", async () => {
    await makeMockEnv();
    translateMode.active = true;
    const marked = _t("Hello %s", markup`<b>you</b>`);
    expect(isMarkup(marked)).toBe(true);
    expect(stripMarkers(String(marked))).toBe("Hello <b>you</b>");
    expect(extractTermIds(String(marked))).toHaveLength(1);
});

test("_t leaves texts already marked by the server untouched", async () => {
    await makeMockEnv();
    translateMode.active = true;
    // E.g. the value of a translated field, translated and marked by the server,
    // that some code passes to _t (e.g. _t(order.preset_id.name) in pos_restaurant).
    const serverText = makeMarker("account", "Late") + "Te laat";
    expect(String(_t(serverText))).toBe(serverText);
});

test("texts translated without module nor translation are not marked", async () => {
    await makeMockEnv();
    translateMode.active = true;
    // E.g. a text translated by the server but not marked,
    // that code without module passes to _t. It is a translation, not a source.
    expect(String(appTranslateFn("Propre à la société."))).toBe("Propre à la société.");
    // Texts of modules are marked, even without translation.
    expect(extractTermIds(String(appTranslateFn("Some text", "web")))).toEqual([
        makeTermId("web", "Some text"),
    ]);
});

test("incomplete markers are removed too", () => {
    const value = makeMarker("web", "Component") + "Composant";
    // A marked text cut by some code, e.g. truncated with an ellipsis.
    for (let length = 1; length < 34; length++) {
        // A marker is 17 characters, or 34 UTF-16 code units. Cut it anywhere.
        expect(stripMarkers(value.slice(0, length) + "…")).toBe("…");
    }
    // Other tag characters are kept, because some emoji flags use them.
    const scotland = "\u{1F3F4}\u{E0067}\u{E0062}\u{E0073}\u{E0063}\u{E0074}\u{E007F}";
    expect(stripMarkers(scotland)).toBe(scotland);
});

test("translate mode is found in the debug of the page, of its session, or kept before the loader", () => {
    expect(isTranslateMode("assets,translate")).toBe(true);
    expect(isTranslateMode("")).toBe(false);
    // E.g. the self-ordering kiosk, opened in a new tab without debug in the URL.
    patchWithCleanup(session, { bundle_params: { debug: "translate" } });
    expect(isTranslateMode("")).toBe(true);
    // E.g. the attendance kiosk: no session info, and the logout keeps the debug of the session.
    patchWithCleanup(session, { bundle_params: {} });
    patchWithCleanup(odoo, { __translate_mode_session_debug__: "translate" });
    expect(isTranslateMode("")).toBe(true);
});
