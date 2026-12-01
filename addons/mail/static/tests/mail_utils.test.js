import { addLink, inlineElement, parseAndTransform, parseEmail } from "@mail/utils/common/format";
import { mergeProps, useSequential } from "@mail/utils/common/hooks";
import { createElementFromContent, getInnerHtml } from "@mail/utils/common/html";
import {
    contains as mailContains,
    defineMailModels,
    openDiscuss,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { insertTextInComposer } from "@mail/../tests/mail_test_helpers_composer";

import { describe, expect, test } from "@odoo/hoot";
import { press, waitFor } from "@odoo/hoot-dom";
import { Component, markup, signal, t, useProps, xml } from "@odoo/owl";

import { mountWithCleanup } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("add_link utility function", () => {
    const testInputs = {
        "http://admin:password@example.com:8/%2020": true,
        "https://admin:password@example.com/test": true,
        "www.example.com:8/test": true,
        "https://127.0.0.5:8069": true,
        "www.127.0.0.5": false,
        "should.notmatch": false,
        "fhttps://test.example.com/test": false,
        "https://www.transifex.com/odoo/odoo-11/translate/#fr/lunch?q=text%3A'La+Tartiflette'": true,
        "https://www.transifex.com/odoo/odoo-11/translate/#fr/$/119303430?q=text%3ATartiflette": true,
        "https://tenor.com/view/chỗgiặt-dog-smile-gif-13860250": true,
        "http://www.boîtenoire.be": true,
        "https://github.com/odoo/enterprise/compare/16.0...odoo-dev:enterprise:16.0-voip-fix_demo_data-tsm?expand=1": true,
        "https://github.com/odoo/enterprise/compare/16.0...16.0-voip-fix_demo_data-tsm?expand=1": true,
        "https://github.com/odoo/enterprise/compare/16.0...chỗgiặt-voip-fix_demo_data-tsm?expand=1": true,
        "https://github.com/odoo/enterprise/compare/chỗgiặt...chỗgiặt-voip-fix_demo_data-tsm?expand=1": true,
        "https://github.com/odoo/enterprise/compare/@...}-voip-fix_demo_data-tsm?expand=1": true,
        "https://x.com": true,
        "http://localhost:8069/mail/message/25": true,
    };

    for (const [content, willLinkify] of Object.entries(testInputs)) {
        const output = parseAndTransform(content, addLink);
        if (willLinkify) {
            expect(output.indexOf("<a ")).toBe(0);
            expect(output.indexOf("</a>")).toBe(output.length - 4);
        } else {
            expect(output.indexOf("<a ")).toBe(-1);
        }
    }
});

test("addLink: utility function and special entities", () => {
    const testInputs = [
        // textContent not unescaped
        [
            markup`<p>https://example.com/?&amp;currency_id</p>`,
            '<p><a target="_blank" rel="noreferrer noopener" href="https://example.com/?&amp;currency_id">https://example.com/?&amp;currency_id</a></p>',
        ],
        // entities not unescaped
        [markup`&amp; &amp;amp; &gt; &lt;`, "&amp; &amp;amp; &gt; &lt;"],
        // > and " not linkified since they are not in URL regex
        [
            markup`<p>https://example.com/&gt;</p>`,
            '<p><a target="_blank" rel="noreferrer noopener" href="https://example.com/">https://example.com/</a>&gt;</p>',
        ],
        [
            markup`<p>https://example.com/"hello"&gt;</p>`,
            '<p><a target="_blank" rel="noreferrer noopener" href="https://example.com/">https://example.com/</a>&quot;hello&quot;&gt;</p>',
        ],
        // & and ' linkified since they are in URL regex
        [
            markup`<p>https://example.com/&amp;hello</p>`,
            '<p><a target="_blank" rel="noreferrer noopener" href="https://example.com/&amp;hello">https://example.com/&amp;hello</a></p>',
        ],
        [
            markup`<p>https://example.com/'yeah'</p>`,
            '<p><a target="_blank" rel="noreferrer noopener" href="https://example.com/&#x27;yeah&#x27;">https://example.com/&#x27;yeah&#x27;</a></p>',
        ],
        [markup`<p>:'(</p>`, "<p>:&#x27;(</p>"],
        [markup`:'(`, ":&#x27;("],
        ["<p>:'(</p>", "&lt;p&gt;:&#x27;(&lt;/p&gt;"],
        [":'(", ":&#x27;("],
        [markup`<3`, "&lt;3"],
        [markup`&lt;3`, "&lt;3"],
        ["<3", "&lt;3"],
        // Already encoded url should not be encoded twice
        [
            markup`https://odoo.com/%5B%5D`,
            `<a target="_blank" rel="noreferrer noopener" href="https://odoo.com/%5B%5D">https://odoo.com/%5B%5D</a>`,
        ],
        [
            markup`https://www.odoo.com/appointment/10552?filter_appointment_type_ids=%5B6706%2C%2B6705%2C%2B5292%2C%2B10552%5D`,
            `<a target="_blank" rel="noreferrer noopener" href="https://www.odoo.com/appointment/10552?filter_appointment_type_ids=%5B6706%2C%2B6705%2C%2B5292%2C%2B10552%5D">https://www.odoo.com/appointment/10552?filter_appointment_type_ids=%5B6706%2C%2B6705%2C%2B5292%2C%2B10552%5D</a>`,
        ],
        [
            markup`www.odoo.com`,
            `<a target="_blank" rel="noreferrer noopener" href="http://www.odoo.com/">www.odoo.com</a>`,
        ],
        [
            markup`https://odoo.com/?q=ỗ`,
            `<a target="_blank" rel="noreferrer noopener" href="https://odoo.com/?q=%E1%BB%97">https://odoo.com/?q=ỗ</a>`,
        ],
        [markup`http://999.999.999.999`, "http://999.999.999.999"],
        [markup`www.example.com:999999`, "www.example.com:999999"],
        [markup`www.example.com:abc`, "www.example.com:abc"],
        [
            markup`http://999.999.999.999 www.odoo.com`,
            `http://999.999.999.999 <a target="_blank" rel="noreferrer noopener" href="http://www.odoo.com/">www.odoo.com</a>`,
        ],
    ];

    for (const [content, result] of testInputs) {
        const output = parseAndTransform(content, addLink);
        expect(output).toBeInstanceOf(markup().constructor);
        expect(output.toString()).toBe(result);
    }
});

test("addLink: linkify inside text node (1 occurrence)", async () => {
    const content = markup`<p>some text https://somelink.com</p>`;
    const linkified = parseAndTransform(content, addLink);
    expect(linkified.startsWith("<p>some text <a")).toBe(true);
    expect(linkified.endsWith("</a></p>")).toBe(true);

    // linkify may add some attributes. Since we do not care of their exact
    // stringified representation, we continue deeper assertion with query
    // selectors.
    const fragment = document.createDocumentFragment();
    const div = document.createElement("div");
    fragment.appendChild(div);
    div.innerHTML = linkified;
    expect(div).toHaveText("some text https://somelink.com");
    await mailContains("a", { target: div });
    expect(div.querySelector(":scope a")).toHaveText("https://somelink.com");
});

test("addLink: linkify inside text node (2 occurrences)", () => {
    // linkify may add some attributes. Since we do not care of their exact
    // stringified representation, we continue deeper assertion with query
    // selectors.
    const content = markup(
        "<p>some text https://somelink.com and again https://somelink2.com ...</p>"
    );
    const linkified = parseAndTransform(content, addLink);
    const fragment = document.createDocumentFragment();
    const div = document.createElement("div");
    fragment.appendChild(div);
    div.innerHTML = linkified;
    expect(div).toHaveText("some text https://somelink.com and again https://somelink2.com ...");
    expect(div.querySelectorAll(":scope a")).toHaveCount(2);
    expect(div.querySelectorAll(":scope a")[0]).toHaveText("https://somelink.com");
    expect(div.querySelectorAll(":scope a")[1]).toHaveText("https://somelink2.com");
});

test("url", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    // see: https://www.ietf.org/rfc/rfc1738.txt
    const messageBody = "https://odoo.com?test=~^|`{}[]#";
    await insertTextInComposer(".o-mail-Composer", messageBody);
    await press("Enter");
    await waitFor(`.o-mail-Message a:contains(${messageBody}):count(1)`);
});

test("url with comma at the end", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    const messageBody = "Go to https://odoo.com, it's great!";
    await insertTextInComposer(".o-mail-Composer", messageBody);
    await press("Enter");
    await waitFor(".o-mail-Message a:contains(https://odoo.com):count(1)");
    await waitFor(`.o-mail-Message-content:contains("${messageBody}"):count(1)`);
});

test("url with dot at the end", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    const messageBody = "Go to https://odoo.com. It's great!";
    await insertTextInComposer(".o-mail-Composer", messageBody);
    await press("Enter");
    await waitFor(".o-mail-Message a:contains(https://odoo.com):count(1)");
    await waitFor(`.o-mail-Message-content:contains("${messageBody}"):count(1)`);
});

test("url with semicolon at the end", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    const messageBody = "Go to https://odoo.com; it's great!";
    await insertTextInComposer(".o-mail-Composer", messageBody);
    await press("Enter");
    await waitFor(".o-mail-Message a:contains(https://odoo.com):count(1)");
    await waitFor(`.o-mail-Message-content:contains("${messageBody}"):count(1)`);
});

test("url with ellipsis at the end", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    const messageBody = "Go to https://odoo.com... it's great!";
    await insertTextInComposer(".o-mail-Composer", messageBody);
    await press("Enter");
    await waitFor(".o-mail-Message a:contains(https://odoo.com):count(1)");
    await waitFor(`.o-mail-Message-content:contains("${messageBody}"):count(1)`);
});

test("url with number in subdomain", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    const messageBody = "https://www.45017478-master-all.runbot134.odoo.com/odoo";
    await insertTextInComposer(".o-mail-Composer", messageBody);
    await press("Enter");
    await waitFor(
        ".o-mail-Message a:contains(https://www.45017478-master-all.runbot134.odoo.com/odoo):count(1)"
    );
});

test("parseEmail", () => {
    const testCases = {
        "": ["", ""],
        "   ": ["", ""],
        '"Shrek" <shrek@example.com>': ["Shrek", "shrek@example.com"],
        '"Gwonam \\"Squadallah\\" <CEO>" <gwonam@example.com>': [
            'Gwonam "Squadallah" <CEO>',
            "gwonam@example.com",
        ],
        "pinky<pinky@example.com>": ["pinky", "pinky@example.com"],
        "morshu\t<morshu@example.com>": ["morshu", "morshu@example.com"],
        '"titouan <EpicVIP>"<titouan@example.com>': ["titouan <EpicVIP>", "titouan@example.com"],
        " <roblox@example.com>": ["roblox@example.com", "roblox@example.com"],
        "minecraft>roblox <hey@example.com>": ["minecraft>roblox", "hey@example.com"],
        "Barry <barry@example.com>, Adam <adam@example.com>": ["Barry", "barry@example.com"],
        " dofus@example.com ": ["dofus@example.com", "dofus@example.com"],
        "<voiture@example.com>": ["voiture@example.com", "voiture@example.com"],
        "Marc Demo": ["Marc Demo", ""],
        "  Mitchell Admin  ": ["Mitchell Admin", ""],
    };
    for (const [input, expected] of Object.entries(testCases)) {
        expect(parseEmail(input)).toEqual(expected);
    }
});

test("isSequential doesn't execute intermediate call.", async () => {
    const sequential = useSequential();
    let index = 0;
    const sequence = () => {
        index++;
        const i = index;
        return sequential(async () => {
            expect.step(i.toString());
            return new Promise((r) => setTimeout(() => r(i), 1));
        });
    };
    const result = await Promise.all([sequence(), sequence(), sequence(), sequence(), sequence()]);
    expect(result).toEqual([1, undefined, undefined, undefined, 5]);
    expect.verifySteps(["1", "5"]);
});

test("useSequential aborts the signal of the ongoing call once a newer call is made", async () => {
    const sequential = useSequential();
    const signals = [];
    const call = () =>
        sequential(async (signal) => {
            signals.push(signal);
            await new Promise((r) => setTimeout(r, 1));
        });
    await Promise.all([call(), call()]);
    expect(signals.map((signal) => signal.aborted)).toEqual([true, false]);
});

test("mergeProps keeps a merged plain prop up to date", async () => {
    class Child extends Component {
        static template = xml`<span class="o-value" t-out="this.props.value"/>`;
        setup() {
            this.props = useProps({ label: t.string().optional() });
            mergeProps(this.props, useProps({ value: t.number() }));
        }
    }
    class Parent extends Component {
        static components = { Child };
        static template = xml`<Child value="this.value()"/>`;
        value = signal(1);
    }
    const parent = await mountWithCleanup(Parent);
    await waitFor(".o-value:text(1):count(1)");
    parent.value.set(2);
    await waitFor(".o-value:text(2):count(1)");
});

function inlineHtml(content) {
    return getInnerHtml(inlineElement(createElementFromContent(content)));
}

test("inlineElement replaces br with spaces", () => {
    expect(inlineHtml(markup`a<br/>b`).toString()).toBe("a\u00a0b");
});

test("inlineElement inserts spaces between adjacent block elements", () => {
    expect(inlineHtml(markup`<div>Before</div><p>After</p>`).toString()).toBe("Before\u00a0After");
});

test("inlineElement inserts spaces between list items", () => {
    expect(inlineHtml(markup`<p>Fruits</p><ul><li>Apple</li><li>Banana</li></ul>`).toString()).toBe(
        "Fruits\u00a0Apple\u00a0Banana"
    );
});

test("inlineElement copies rel and target attributes from links", () => {
    expect(
        inlineHtml(
            markup`<a href="https://odoo.com" target="_blank" rel="noreferrer noopener" id="link-id">Odoo</a>`
        ).toString()
    ).toBe(
        '<a href="https://odoo.com" target="_blank" rel="noreferrer noopener">https://odoo.com</a>'
    );
});

test("inlineElement keeps the text formats of the composer", () => {
    expect(
        inlineHtml(
            markup`<p><strong style="color: red;">bold</strong> <em>italic</em> <u>underline</u> <s>strike</s> <code class="o_inline_code" id="c">code</code></p>`
        ).toString()
    ).toBe(
        '<strong>bold</strong> <em>italic</em> <u>underline</u> <s>strike</s> <code class="o_inline_code">code</code>'
    );
    expect(
        inlineHtml(
            markup`<strong>a <em>b</em> <a href="https://odoo.com">Odoo</a> <a href="#" class="o_mail_redirect">@Bob</a></strong>`
        ).toString()
    ).toBe(
        '<strong>a <em>b</em> <a href="https://odoo.com">https://odoo.com</a> <a href="#" class="o_mail_redirect">@Bob</a></strong>'
    );
});

test("inlineHtml keeps only the text of JS-handled links", () => {
    expect(
        inlineHtml(
            markup`<a href="#" data-oe-type="highlight" data-oe-id="1">Pinned.</a> <a href="#" data-oe-type="pin-menu">See all.</a> <a href="/mail/view?model=res.partner&amp;res_id=3" data-oe-model="res.partner" data-oe-id="3">Mitchell</a>`
        ).toString()
    ).toBe("Pinned. See all. Mitchell");
});
