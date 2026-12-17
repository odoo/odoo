import { expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { redo, undo } from "@html_editor/../tests/_helpers/user_actions";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

const languageIconHTML = `<i class="oi" data-icon="translate" data-header-icon="language" aria-hidden="true"></i>`;
const searchIconHTML = `<i class="oi" data-icon="search" data-header-icon="search"></i>`;

/**
 * A header shows its icons twice, in the desktop and the mobile navbar.
 */
const headerHTML = `
    <header id="top" data-name="Header">
        <nav class="navbar">
            <div class="o_desktop"><a><div>${languageIconHTML}</div></a>${searchIconHTML}</div>
            <div class="o_mobile"><a><div>${languageIconHTML}</div></a>${searchIconHTML}</div>
        </nav>
    </header>
`;

test("replacing a header icon in the builder", async () => {
    const { getEditor } = await setupWebsiteBuilder("", {
        headerContent: headerHTML,
        loadIframeBundles: true,
    });

    // Clicking a header icon shows the double click hint, like other icons.
    await contains(":iframe .o_desktop [data-header-icon=language]").click();
    expect("span:contains('Double-click to edit')").toHaveCount(1);

    // Double clicking it opens the icon dialog, on its Icons tab only.
    await contains(":iframe .o_desktop [data-header-icon=language]").dblclick();
    await waitFor(".modal .font-icons-icons");
    expect(".modal .nav-tabs .nav-link").toHaveCount(1);
    expect(".modal .nav-tabs .nav-link").toHaveText("Icons");

    // The picked icon replaces its desktop and mobile copies...
    await contains(".modal .font-icons-icons .oi-filled[data-icon=favorite]").click();
    await waitFor(":iframe .o_mobile [data-header-icon=language][data-icon=favorite]");
    expect(":iframe [data-header-icon=language][data-icon=favorite].oi-filled").toHaveCount(2);
    // ...and leaves the other header icons unchanged.
    expect(":iframe [data-header-icon=search][data-icon=search]:not(.oi-filled)").toHaveCount(2);

    // Undo and redo switch both copies.
    undo(getEditor());
    expect(":iframe [data-header-icon=language][data-icon=translate]:not(.oi-filled)").toHaveCount(
        2
    );
    redo(getEditor());
    expect(":iframe [data-header-icon=language][data-icon=favorite].oi-filled").toHaveCount(2);

    // The save stores the icon on the website, not in the view.
    onRpc("ir.ui.view", "save", () => {
        expect.step("view save");
        return true;
    });
    onRpc("website", "set_header_icons", ({ args }) => {
        expect.step(args);
        return true;
    });
    await contains(".o_hb_snippets_top_actions button[data-action='save']").click();
    expect.verifySteps([[1, { language: { icon: "favorite", filled: true } }]]);
});

test("a restricted editor cannot replace header icons", async () => {
    onRpc("res.users", "has_group", ({ args }) => args[1] !== "website.group_website_designer");
    await setupWebsiteBuilder("", {
        headerContent: headerHTML,
        loadIframeBundles: true,
    });

    await contains(":iframe .o_desktop [data-header-icon=language]").click();
    await animationFrame();
    expect("span:contains('Double-click to edit')").toHaveCount(0);

    await contains(":iframe .o_desktop [data-header-icon=language]").dblclick();
    await animationFrame();
    expect(".modal").toHaveCount(0);
});
