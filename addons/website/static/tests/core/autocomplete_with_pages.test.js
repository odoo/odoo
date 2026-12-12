import { describe, expect, test, getFixture } from "@odoo/hoot";
import {
    advanceTime,
    animationFrame,
    manuallyDispatchProgrammaticEvent,
    queryAllTexts,
} from "@odoo/hoot-dom";
import { contains, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { defineMailModels, startServer } from "@mail/../tests/mail_test_helpers";
import { UrlAutoComplete } from "@website/components/autocomplete_with_pages/url_autocomplete";
import { AutoCompleteWithPages } from "@website/components/autocomplete_with_pages/autocomplete_with_pages";
import { render } from "@web/owl2/utils";
import { patch } from "@web/core/utils/patch";
import wUtils from "@website/js/utils";

defineMailModels();

describe.current.tags("desktop");

test("event on targetDropdown does not crash when the inner input ref is gone", async () => {
    // This component is mounted on a URL input living in a dialog (e.g. Edit
    // Menu), and binds its listeners to that external input, which outlives its
    // own hidden input. When the dialog closes, the input is removed while a
    // blur/change/click is still in flight, so a handler can run after
    // `inputRef()` has been cleared. Here we force that state and fire those
    // events; without the guard the handlers crash reading `inputRef().value`.
    const targetDropdown = document.createElement("input");
    getFixture().appendChild(targetDropdown);

    let component;
    patch(AutoCompleteWithPages.prototype, {
        setup() {
            super.setup();
            component = this;
        },
    });

    await mountWithCleanup(UrlAutoComplete, {
        props: {
            options: {},
            loadOptionsSource: () => [],
            targetDropdown,
        },
    });

    expect(component.inputRef()).not.toBe(null);

    // Detach the inner input subtree, then force a render so OWL sweeps the
    // now-disconnected ref to null (component and its listeners stay alive).
    component.inputRef().closest(".o-autocomplete").remove();
    render(component, true);
    await animationFrame();
    expect(component.inputRef()).toBe(null);

    manuallyDispatchProgrammaticEvent(targetDropdown, "change");
    manuallyDispatchProgrammaticEvent(targetDropdown, "click");
    manuallyDispatchProgrammaticEvent(targetDropdown, "blur");
    await animationFrame();

    expect(component.inputRef()).toBe(null);
});

test("suggestions are rendered as a flat list of selectable urls", async () => {
    // The menu editor and the SEO dialog mount this component on their own URL
    // input: they have to display the same flat list as the link popover, i.e.
    // one selectable url per row.
    onRpc("/website/get_suggested_links", () => ({
        matching_pages: [{ value: "/page1", label: "/page1 (Page 1)" }],
        last_modified_pages: [{ value: "/page2", label: "/page2 (Page 2)" }],
        app_urls: [{ value: "/app1", label: "/app1 (App 1)" }],
    }));

    const targetDropdown = document.createElement("input");
    targetDropdown.className = "o_test_url_input";
    getFixture().appendChild(targetDropdown);

    await mountWithCleanup(UrlAutoComplete, {
        props: {
            options: {},
            loadOptionsSource: wUtils.loadOptionsSource,
            targetDropdown,
        },
    });

    await contains(".o_test_url_input").edit("/page", { confirm: false });
    await advanceTime(250);

    // The last modified pages come first, then the matching pages, then the
    // apps urls.
    expect(queryAllTexts(".o-autocomplete--dropdown-item")).toEqual([
        "/page2 (Page 2)",
        "/page1 (Page 1)",
        "/app1 (App 1)",
    ]);
    // Every suggestion is selectable: rows without `onSelect` are rendered as a
    // `span` instead of an `a`.
    expect(".o-autocomplete--dropdown-item > a").toHaveCount(3);
});

test("recently used URLs are isolated per website and ignored in the backend", async () => {
    onRpc("/website/get_suggested_links", () => ({
        matching_pages: [{ value: "/page1", label: "/page1 (Page 1)" }],
        last_modified_pages: [{ value: "/page2", label: "/page2 (Page 2)" }],
        app_urls: [],
    }));
    await startServer();

    const makeBody = (websiteId) => ({
        ownerDocument: {
            documentElement: {
                dataset: websiteId ? { websiteId } : {},
            },
        },
    });

    const websiteOneBody = makeBody("1");
    const websiteTwoBody = makeBody("2");
    const backendBody = makeBody();

    const getLabels = async (body) =>
        (await wUtils.loadOptionsSource("/page", body, () => {})).map(
            (item) => item.label
        );

    wUtils.setRecentlyUsedUrl("/page1", websiteOneBody);
    wUtils.setRecentlyUsedUrl("/page2", websiteTwoBody);
    wUtils.setRecentlyUsedUrl("/page1", backendBody);

    expect(await getLabels(websiteOneBody)).toEqual([
        "/page1 (Page 1)",
        "/page2 (Page 2)",
    ]);
    expect(await getLabels(websiteTwoBody)).toEqual([
        "/page2 (Page 2)",
        "/page1 (Page 1)",
    ]);
    expect(await getLabels(backendBody)).toEqual([
        "/page2 (Page 2)",
        "/page1 (Page 1)",
    ]);
});
