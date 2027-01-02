import { expect, getFixture, press, test } from "@odoo/hoot";
import { contains, getService, makeMockEnv } from "@web/../tests/web_test_helpers";
import { defineWebsiteModels } from "../builder/website_helpers";

defineWebsiteModels();

test("escape is left to the modal opened in the website preview", async () => {
    await makeMockEnv();
    const iframeEl = document.createElement("iframe");
    iframeEl.srcdoc = `
        <div class="modal" style="display: none">Search</div>
        <div class="modal" data-bs-keyboard="false">Cookies bar</div>
        <div class="o_dialog"><div class="modal"><button>Close</button></div></div>
    `;
    const loaded = new Promise((resolve) => (iframeEl.onload = resolve));
    getFixture().append(iframeEl);
    await loaded;
    getService("website").currentWebsiteId = 1;
    getService("website").pageDocument = iframeEl.contentDocument;
    getService("hotkey").registerIframe(iframeEl);
    iframeEl.contentWindow.addEventListener("keydown", (ev) => expect.step(ev.key));

    await contains(":iframe button").focus();
    await press("Escape");
    expect.verifySteps(["Escape"]);
    expect(document.body).not.toHaveClass("o_website_fullscreen");

    iframeEl.contentDocument.querySelector(".o_dialog").remove();
    await press("Escape");
    expect.verifySteps([]);
    expect(document.body).toHaveClass("o_website_fullscreen");
    await press("Escape");
    expect(document.body).not.toHaveClass("o_website_fullscreen");
});
