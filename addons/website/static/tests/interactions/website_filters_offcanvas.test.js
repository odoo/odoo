import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";

import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, click, queryOne, waitUntil } from "@odoo/hoot-dom";

import { browser, location } from "@web/core/browser/browser";
import { onRpc } from "@web/../tests/web_test_helpers";

setupInteractionWhiteList("website.website_filters_offcanvas");

describe.current.tags("interaction_dev");

function listingUrl(tags) {
    return tags.length ? `/listing?tags=${tags.join(",")}` : "/listing";
}

/**
 * Listing page as the server renders it for the selected tags: each option
 * leads to the selection toggling it, Clear Filters to no selection.
 *
 * @param {string[]} tags
 */
function renderListing(tags) {
    const toggle = (tag) =>
        tags.includes(tag) ? tags.filter((t) => t !== tag) : [...tags, tag].sort();
    return `
        <div id="results">${tags.join(" ") || "none"}</div>
        <div id="panel" class="o_website_filters_offcanvas" data-refresh-selectors="#results,#panel">
            <div class="offcanvas-body" style="height: 20px; overflow: auto;">
                ${["blue", "red"]
                    .map(
                        (tag) => `
                            <input type="checkbox" class="o_option_${tag}" style="display: block; height: 50px;"
                                data-filter-url="${listingUrl(toggle(tag))}"${
                            tags.includes(tag) ? " checked" : ""
                        }/>`
                    )
                    .join("")}
            </div>
            <button class="o_clear" data-filter-url="/listing">Clear Filters</button>
        </div>
    `;
}

/**
 * Serve the listing page fetched by the panel to refresh itself.
 *
 * @param {(tags: string[]) => any} [render]
 */
function onListing(render = renderListing) {
    onRpc(
        "/listing",
        (request) => {
            const url = new URL(request.url);
            expect.step(decodeURIComponent(url.pathname + url.search));
            return render(url.searchParams.get("tags")?.split(",") || []);
        },
        { pure: true }
    );
}

async function startListing(tags = []) {
    browser.history.replaceState(null, "", listingUrl(tags));
    await startInteractions(renderListing(tags));
}

function waitForResults(text) {
    return waitUntil(() => queryOne("#results").textContent === text);
}

test("selecting an option refreshes the page without reloading it", async () => {
    onListing();
    await startListing();
    await click(".o_option_red");
    await waitForResults("red");
    expect(".o_option_red").toBeChecked();
    expect(location.pathname + location.search).toBe("/listing?tags=red");

    await click(".o_option_blue");
    await waitForResults("blue red");
    expect(".o_option_blue").toBeChecked();
    expect(".o_option_red").toBeChecked();
    expect.verifySteps(["/listing?tags=red", "/listing?tags=blue,red"]);
});

test("Clear Filters refreshes the page without any selection", async () => {
    onListing();
    await startListing(["blue", "red"]);
    await click(".o_clear");
    await waitForResults("none");
    expect(".o_option_blue").not.toBeChecked();
    expect(".o_option_red").not.toBeChecked();
    expect(location.search).toBe("");
    expect.verifySteps(["/listing"]);
});

test("only the last page requested is applied", async () => {
    const slowPage = Promise.withResolvers();
    onListing(async (tags) => {
        if (tags.includes("red")) {
            await slowPage.promise;
        }
        return renderListing(tags);
    });
    await startListing(["blue"]);
    await click(".o_option_red");
    expect(".offcanvas-body").toHaveClass("pe-none");
    await click(".o_clear");
    await waitForResults("none");
    expect(".offcanvas-body").not.toHaveClass("pe-none");

    // the page of red, requested before, arrives last and is ignored
    slowPage.resolve();
    await animationFrame();
    expect("#results").toHaveText("none");
    expect(location.search).toBe("");
    expect.verifySteps(["/listing?tags=blue,red", "/listing"]);
});

test("going back and forward restores the selections", async () => {
    onListing();
    await startListing();
    await click(".o_option_red");
    await waitForResults("red");
    await click(".o_option_blue");
    await waitForResults("blue red");
    expect.verifySteps(["/listing?tags=red", "/listing?tags=blue,red"]);
    const historyLength = browser.history.length;

    browser.history.back();
    await waitForResults("red");
    browser.history.back();
    await waitForResults("none");
    browser.history.forward();
    await waitForResults("red");
    expect(".o_option_red").toBeChecked();
    expect(".o_option_blue").not.toBeChecked();
    expect.verifySteps(["/listing?tags=red", "/listing", "/listing?tags=red"]);
    // going through the history does not add entries to it
    expect(browser.history.length).toBe(historyLength);
});

test("the panel keeps its scroll position", async () => {
    onListing();
    await startListing();
    queryOne(".offcanvas-body").scrollTop = 30;
    await click(".o_option_blue");
    await waitForResults("blue");
    expect(queryOne(".offcanvas-body").scrollTop).toBe(30);
    expect.verifySteps(["/listing?tags=blue"]);
});

test("the page is loaded when it cannot be refreshed", async () => {
    onListing(() => new Response("", { status: 500 }));
    await startListing();
    await click(".o_option_red");
    await waitUntil(() => location.search === "?tags=red");
    expect("#results").toHaveText("none");
    expect.verifySteps(["/listing?tags=red"]);
});
