/** Asking the server about the terms and texts of the page. */
import { advanceTime, Deferred, describe, expect, getFixture, test } from "@odoo/hoot";
import { freezeTime } from "@odoo/hoot-dom";
import { makeMockEnv, makeServerError, onRpc } from "@web/../tests/web_test_helpers";
import {
    MAX_TERMS_PER_CALL,
    RETRY_DELAY,
    TermResolver,
} from "@test_translation_mode/resolve/resolve";
import { TermIndex } from "@test_translation_mode/scan/scan";

describe.current.tags("headless");

const TERMS_ROUTE = "/test_translation_mode/resolve_terms";
const TEXTS_ROUTE = "/test_translation_mode/resolve_texts";

/**
 * A scan result, with the marked terms by id and the unmarked texts.
 *
 * @param {Record<string, Element>} marked
 * @param {Record<string, string>} [unmarkedTexts] text by id
 * @param {Document} [doc]
 */
function makeScan(marked, unmarkedTexts = {}, doc = document) {
    const index = new TermIndex();
    const unmarked = new Map();
    for (const [id, el] of Object.entries(marked)) {
        index.add([id], el, "text");
    }
    for (const [id, text] of Object.entries(unmarkedTexts)) {
        index.add([id], doc.body, "text");
        unmarked.set(id, { text, doc });
    }
    index.indexElements();
    return { index, unmarked };
}

function makeTerm(module, source) {
    return { module, source, translation: source, state: "translated", link: false };
}

test("each term is asked once", async () => {
    await makeMockEnv();
    const asked = [];
    onRpc(TERMS_ROUTE, async (request) => {
        const { params } = await request.json();
        asked.push(params.term_ids);
        return Object.fromEntries(params.term_ids.map((id) => [id, makeTerm("web", id)]));
    });
    const terms = {};
    const resolver = new TermResolver(terms);
    const el = document.createElement("span");
    await resolver.resolveScan(makeScan({ a: el, b: el }));
    await resolver.resolveScan(makeScan({ a: el, b: el, c: el }));
    expect(asked).toEqual([["a", "b"], ["c"]]);
    expect(Object.keys(terms)).toEqual(["a", "b", "c"]);
});

test("large scans are asked in batches", async () => {
    await makeMockEnv();
    const asked = [];
    onRpc(TERMS_ROUTE, async (request) => {
        const { params } = await request.json();
        asked.push(params.term_ids.length);
        return Object.fromEntries(params.term_ids.map((id) => [id, makeTerm("web", id)]));
    });
    const terms = {};
    const el = document.createElement("span");
    const marked = {};
    for (let i = 0; i <= MAX_TERMS_PER_CALL; i++) {
        marked[`t${i}`] = el;
    }
    await new TermResolver(terms).resolveScan(makeScan(marked));
    expect(asked).toEqual([MAX_TERMS_PER_CALL, 1]);
    expect(Object.keys(terms)).toHaveLength(MAX_TERMS_PER_CALL + 1);
});

test("terms of a failed call are asked again at the next scan", async () => {
    await makeMockEnv();
    let fail = true;
    const asked = [];
    onRpc(TERMS_ROUTE, async (request) => {
        const { params } = await request.json();
        asked.push(params.term_ids);
        if (fail) {
            throw makeServerError({ message: "Server down" });
        }
        return Object.fromEntries(params.term_ids.map((id) => [id, makeTerm("web", id)]));
    });
    let textsAsked = 0;
    onRpc(TEXTS_ROUTE, () => {
        textsAsked++;
        if (fail) {
            throw makeServerError({ message: "Server down" });
        }
        return {};
    });
    const terms = {};
    const resolver = new TermResolver(terms);
    const scan = makeScan({ a: document.body }, { u: "Some data" });
    await resolver.resolveScan(scan);
    expect(terms).toEqual({});
    expect(textsAsked).toBe(1);

    fail = false;
    await resolver.resolveScan(scan);
    expect(asked).toEqual([["a"], ["a"]]);
    expect(textsAsked).toBe(2);
    expect(Object.keys(terms).sort()).toEqual(["a", "u"]);
});

test("the terms marked by the JavaScript of a page in an iframe are sent too", async () => {
    await makeMockEnv();
    const sent = [];
    onRpc(TERMS_ROUTE, async (request) => {
        const { params } = await request.json();
        sent.push(params.browser_marked_terms);
        return {};
    });
    // The page in the iframe (e.g. the website preview) runs its own copy of markers.js,
    // with its own browserMarkedTerms.
    const iframe = document.createElement("iframe");
    getFixture().append(iframe);
    const markers = { browserMarkedTerms: new Map([["f", ["website", "No results found."]]]) };
    iframe.contentWindow.odoo = {
        loader: { modules: new Map([["@test_translation_mode/core/markers", markers]]) },
    };
    await new TermResolver({}).resolveScan(makeScan({ f: iframe.contentDocument.body }));
    expect(sent).toEqual([{ f: ["website", "No results found."] }]);
});

test("after a failed call, a scan is asked for later, even if the page doesn't change", async () => {
    await makeMockEnv();
    let fail = true;
    onRpc(TERMS_ROUTE, async (request) => {
        if (fail) {
            throw makeServerError({ message: "Server down" });
        }
        const { params } = await request.json();
        return Object.fromEntries(params.term_ids.map((id) => [id, makeTerm("web", id)]));
    });
    let retries = 0;
    const resolver = new TermResolver({}, { onRetry: () => retries++ });
    const scan = makeScan({ a: document.body });
    freezeTime();
    await resolver.resolveScan(scan);
    await advanceTime(RETRY_DELAY.min);
    expect(retries).toBe(1);
    // The delay doubles after each failure, e.g. while the server is down.
    await resolver.resolveScan(scan);
    await advanceTime(RETRY_DELAY.min);
    expect(retries).toBe(1);
    await advanceTime(RETRY_DELAY.min);
    expect(retries).toBe(2);
    // Once a call succeeds, no more retries.
    fail = false;
    await resolver.resolveScan(scan);
    await advanceTime(RETRY_DELAY.max);
    expect(retries).toBe(2);
});

test("texts are looked up after every marked term, with their modules as hints", async () => {
    await makeMockEnv();
    const firstCall = new Deferred();
    const steps = [];
    onRpc(TERMS_ROUTE, async (request) => {
        const { params } = await request.json();
        steps.push(`terms ${params.term_ids}`);
        if (params.term_ids.includes("a")) {
            await firstCall;
        }
        const modules = { a: "sale", b: "sale", c: "stock" };
        return Object.fromEntries(params.term_ids.map((id) => [id, makeTerm(modules[id], id)]));
    });
    let hints;
    onRpc(TEXTS_ROUTE, async (request) => {
        const { params } = await request.json();
        steps.push(`texts ${params.texts}`);
        hints = params.hints;
        return {};
    });
    const resolver = new TermResolver({});
    const el = document.createElement("span");
    // The second scan only adds a text, so it waits for the call of the first.
    const first = resolver.resolveScan(makeScan({ a: el, b: el }));
    const second = resolver.resolveScan(makeScan({ a: el, b: el, c: el }, { u: "Order" }));
    firstCall.resolve();
    await Promise.all([first, second]);
    expect(steps).toEqual(["terms a,b", "terms c", "texts Order"]);
    expect(hints).toEqual({ Order: ["sale", "stock"] });
});
