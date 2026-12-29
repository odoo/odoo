import { parseSelector } from "@mail/convert_inline/css_parsers";
import { describe, expect, test } from "@odoo/hoot";

/**
 * @param {Array<[string, string, Array<number>]>} cases
 *        [input, expected selector, expected specificity]
 */
function checkSelectors(cases) {
    for (const [input, selector, specificity] of cases) {
        const selectorList = parseSelector(input);
        expect(selectorList.selector).toBe(selector, { message: input });
        expect(selectorList.specificity).toMatchObject(specificity, { message: input });
    }
}

/**
 * @param {Array<[string, string, string, Array<number>]>} cases
 *        [input, parent selector, expected selector, expected specificity]
 */
function checkNestedSelectors(cases) {
    for (const [input, parentSelector, selector, specificity] of cases) {
        const selectorList = parseSelector(input, parentSelector);
        const message = `${input} (parent: ${parentSelector})`;
        expect(selectorList.selector).toBe(selector, { message });
        expect(selectorList.specificity).toMatchObject(specificity, { message });
    }
}

describe("CSS selector to AST and specificity computation (parseSelector)", () => {
    test("Baseline sanity", async () => {
        checkSelectors([
            ["div", "div", [0, 0, 1]],
            [".a", ".a", [0, 1, 0]],
            ["#id", "#id", [1, 0, 0]],
            ["*", "*", [0, 0, 0]],
        ]);
    });

    test("Selector lists (comma groups) + `max group wins`", async () => {
        checkSelectors([["div, #id, .class", "div,#id,.class", [1, 0, 0]]]);
    });

    test("Combinators + whitespace normalization", async () => {
        checkSelectors([
            ["ul#nav li.active > a:hover", "ul#nav li.active>a:hover", [1, 2, 3]],
            [".row > *", ".row>*", [0, 1, 0]],
            ["div>span", "div>span", [0, 0, 2]],
            ["div     span", "div span", [0, 0, 2]],
            ["div   >   span", "div>span", [0, 0, 2]],
        ]);
    });

    test("Attribute selectors (quotes, escapes, operators)", async () => {
        checkSelectors([
            ["[data-x]", "[data-x]", [0, 1, 0]],
            [`div[class~="x"][id="y"]`, `div[class~="x"][id="y"]`, [0, 2, 1]],
            [`a[href^="https"]:not([download])`, `a[href^="https"]:not([download])`, [0, 2, 1]],
            ["[data-x='a\\]b']", "[data-x='a\\]b']", [0, 1, 0]],
        ]);
    });

    test("Pseudo-elements + legacy pseudo-elements", async () => {
        checkSelectors([
            ["a::before", "a::before", [0, 0, 2]],
            ["a:before", "a::before", [0, 0, 2]],
        ]);
    });

    test("Escapes in identifiers", async () => {
        checkSelectors([
            [".md\\:block", ".md\\:block", [0, 1, 0]],
            ["#\\31 23", "#\\31 23", [1, 0, 0]],
            [".a\\+b", ".a\\+b", [0, 1, 0]],
        ]);
    });

    describe("Pseudo-classes", () => {
        test(":where zeroes-out", async () => {
            checkSelectors([
                ["*:where(#x.foo)", "*:where(#x.foo)", [0, 0, 0]],
                ["div:where(.a, #b).c", "div:where(.a, #b).c", [0, 1, 1]],
                ["a:not(:where(#x), .y)", "a:not(:where(#x), .y)", [0, 1, 1]],
            ]);
        });

        test(":is()/:not() max-of-argument-list behavior", async () => {
            checkSelectors([
                [":is(.a, #b, div.c)", ":is(.a, #b, div.c)", [1, 0, 0]],
                ["section:is(.a, #b)", "section:is(.a, #b)", [1, 0, 1]],
                [":not(.a, #b)", ":not(.a, #b)", [1, 0, 0]],
                [":is(:where(.a), :not(.b, #c))", ":is(:where(.a), :not(.b, #c))", [1, 0, 0]],
                [":not(:is(.a, .b), :where(#id))", ":not(:is(.a, .b), :where(#id))", [0, 1, 0]],
            ]);
        });

        test(":is() ignores pseudo-elements (forgiving selector list)", async () => {
            checkSelectors([
                [":is(.a, #b::before) .c", ":is(.a, #b::before) .c", [0, 2, 0]],
                [":is(.a, #b:before) .c", ":is(.a, #b:before) .c", [0, 2, 0]],
                [":is(#b::before) .c", ":is(#b::before) .c", [0, 1, 0]],
                [":is(:is(#b::after), .a) .c", ":is(:is(#b::after), .a) .c", [0, 2, 0]],
                [".a, #b::before", ".a,#b::before", [1, 0, 1]],
            ]);
        });

        test(":has() (relative selectors, leading combinators)", async () => {
            checkSelectors([
                ["div:has(> .item)", "div:has(> .item)", [0, 1, 1]],
                ["div:has(> #x, .y)", "div:has(> #x, .y)", [1, 0, 1]],
                ["div:has(> :not(.a, #b))", "div:has(> :not(.a, #b))", [1, 0, 1]],
            ]);
        });

        test(":nth-child() and of <selector-list>", async () => {
            checkSelectors([
                ["li:nth-child(2n+1)", "li:nth-child(2n+1)", [0, 1, 1]],
                [
                    "li:nth-child(2n+1 of .a, #b, div.c)",
                    "li:nth-child(2n+1 of .a, #b, div.c)",
                    [1, 1, 1],
                ],
                [
                    "li:nth-child(n-1 of.a, #b, div.c)",
                    "li:nth-child(n-1 of.a, #b, div.c)",
                    [1, 1, 1],
                ],
                [":nth-child(odd of .a, #b)", ":nth-child(odd of .a, #b)", [1, 1, 0]],
                [":nth-child(2n+1 of :not(.a, #b))", ":nth-child(2n+1 of :not(.a, #b))", [1, 1, 0]],
                [
                    `:nth-child(2n+1 of [data-x="a of b"])`,
                    `:nth-child(2n+1 of [data-x="a of b"])`,
                    [0, 2, 0],
                ],
                [":nth-child(2n+1 of .a\\, .b)", ":nth-child(2n+1 of .a\\, .b)", [0, 3, 0]],
            ]);
        });
    });
});

describe("CSS nesting selector resolution (parseSelector with parentSelector)", () => {
    test("Root level nesting selector represents `:scope` with zero specificity", async () => {
        checkSelectors([
            ["&", "&", [0, 0, 0]],
            [".foo&", ".foo&", [0, 1, 0]],
        ]);
        const simpleSelectors = parseSelector(".foo&")[0].simpleSelectorList;
        expect(simpleSelectors.map((s) => s.selector)).toEqual([".foo", "&"]);
    });

    test("Nesting selector is replaced by `:is(parent)`", async () => {
        checkNestedSelectors([
            ["& .b", ".a", ":is(.a) .b", [0, 2, 0]],
            ["&:hover .icon, .x&", ".card", ":is(.card):hover .icon,.x:is(.card)", [0, 3, 0]],
            ["& &", ".a", ":is(.a) :is(.a)", [0, 2, 0]],
            [":not(&) .b, .c &", ".a .z", ":not(:is(.a .z)) .b,.c :is(.a .z)", [0, 3, 0]],
            [":has(> &)", ".a", ":has(> :is(.a))", [0, 1, 0]],
        ]);
    });

    test("Relative selectors (without `&`) are prefixed by `:is(parent)`", async () => {
        checkNestedSelectors([
            [".b", ".a", ":is(.a) .b", [0, 2, 0]],
            ["> .b, + .c", ".a", ":is(.a)>.b,:is(.a)+.c", [0, 2, 0]],
        ]);
    });

    test("Selectors starting with a combinator are relative, even with `&`", async () => {
        checkNestedSelectors([
            ["+ &", ".a", ":is(.a)+:is(.a)", [0, 2, 0]],
            ["& + &", ".a", ":is(.a)+:is(.a)", [0, 2, 0]],
            ["> & .b", ".a", ":is(.a)>:is(.a) .b", [0, 3, 0]],
            ["+ &", ".card, #promo", ":is(.card, #promo)+:is(.card, #promo)", [2, 0, 0]],
        ]);
    });

    test("Escaped or quoted `&` are not nesting selectors", async () => {
        checkNestedSelectors([
            ["\\& .b", ".a", ":is(.a) \\& .b", [0, 2, 1]],
            [`[data-x="&,"] &`, ".a", `[data-x="&,"] :is(.a)`, [0, 2, 0]],
        ]);
    });

    test("Specificity of a nesting selector is the max of the parent list", async () => {
        checkNestedSelectors([
            [".title", ".card, #promo", ":is(.card, #promo) .title", [1, 1, 0]],
            [
                "& > .item",
                ":is(.card, #promo) .title",
                ":is(:is(.card, #promo) .title)>.item",
                [1, 2, 0],
            ],
        ]);
    });

    test("Parent complex selectors with a pseudo-element are ignored for the specificity", async () => {
        // `&` can not represent pseudo-elements (same specificity as Chrome)
        checkNestedSelectors([
            [".c", ".a, .b::before", ":is(.a, .b::before) .c", [0, 2, 0]],
            [".c", ".a, #b::before", ":is(.a, #b::before) .c", [0, 2, 0]],
            [".c", ".a, .b.d::before", ":is(.a, .b.d::before) .c", [0, 2, 0]],
        ]);
    });
});
