import {
    defineWebsiteModels,
    setupWebsiteBuilderWithSnippet,
} from "@website/../tests/builder/website_helpers";
import { redo, undo } from "@html_editor/../tests/_helpers/user_actions";
import { animationFrame, expect, test } from "@odoo/hoot";
import { contains } from "@web/../tests/web_test_helpers";

defineWebsiteModels();

function expectIconGroup(group, { count, icon = "star", isFilled }) {
    const iconSelector = `:iframe .s_rating_${group}_icons i`;
    expect(iconSelector).toHaveCount(count);
    if (count) {
        expect(iconSelector).toHaveAttribute("data-icon", icon);
        expect(`${iconSelector}${isFilled ? ".oi-filled" : ":not(.oi-filled)"}`).toHaveCount(count);
    }
}

function expectRating({ active, inactive }) {
    expectIconGroup("active", active);
    expectIconGroup("inactive", inactive);
    expect(":iframe .s_rating_icons").toHaveAttribute(
        "aria-label",
        `${active.count} out of ${active.count + inactive.count} stars`
    );
}

test("rating snippet should not be user-selectable", async () => {
    await setupWebsiteBuilderWithSnippet("s_rating", { loadIframeBundles: true });
    expect(":iframe .s_rating").toHaveStyle({ "user-select": "none" });
});

test("changing score should update the aria-label", async () => {
    await setupWebsiteBuilderWithSnippet("s_rating", { loadIframeBundles: true });

    await contains(":iframe .s_rating").click();

    await contains("[data-action-id='activeIconsNumber'] input").clear();
    await contains("[data-action-id='activeIconsNumber'] input").fill("2");

    expect(":iframe .s_rating_icons").toHaveAttribute("aria-label", "2 out of 5 stars");

    await contains("[data-action-id='activeIconsNumber'] input").clear();
    await contains("[data-action-id='activeIconsNumber'] input").fill("1");
    await contains("[data-action-id='totalIconsNumber'] input").clear();
    await contains("[data-action-id='totalIconsNumber'] input").fill("0");

    expect(":iframe .s_rating_icons").toHaveAttribute("aria-label", "1 out of 10 stars");
});

test("standard icons are preserved after score change", async () => {
    await setupWebsiteBuilderWithSnippet("s_rating", { loadIframeBundles: true });
    await contains(":iframe .s_rating").click();

    await contains("[data-action-id='activeIconsNumber'] input").edit("2");
    expectRating({
        active: { count: 2, isFilled: true },
        inactive: { count: 3, isFilled: false },
    });
});

test("custom icons are preserved after score change", async () => {
    await setupWebsiteBuilderWithSnippet("s_rating", { loadIframeBundles: true });
    await contains(":iframe .s_rating").click();

    await contains("[data-action-id='customIcon'][data-action-param='customActiveIcon']").click();
    await contains(
        ".o_select_media_dialog .font-icons-icons span[data-icon='favorite']:not(.oi-filled)"
    ).click();
    expectRating({
        active: { count: 3, icon: "favorite", isFilled: false },
        inactive: { count: 2, isFilled: true },
    });

    await contains("[data-action-id='customIcon'][data-action-param='customInactiveIcon']").click();
    await contains(
        ".o_select_media_dialog .font-icons-icons span.oi-filled[data-icon='favorite']"
    ).click();
    expectRating({
        active: { count: 3, icon: "favorite", isFilled: false },
        inactive: { count: 2, icon: "favorite", isFilled: true },
    });

    await contains("[data-action-id='activeIconsNumber'] input").edit("4");
    expectRating({
        active: { count: 4, icon: "favorite", isFilled: false },
        inactive: { count: 1, icon: "favorite", isFilled: true },
    });
});

test("clicking on a rating icon updates the score and aria-label", async () => {
    const { getEditor } = await setupWebsiteBuilderWithSnippet("s_rating", {
        loadIframeBundles: true,
    });
    const editor = getEditor();

    await contains(":iframe .s_rating_inactive_icons i:nth-child(1)").click();
    expectRating({
        active: { count: 4, isFilled: true },
        inactive: { count: 1, isFilled: false },
    });
    expect("[data-action-id='activeIconsNumber'] input").toHaveValue(4);

    await contains(":iframe .s_rating_active_icons i:nth-child(1)").click();
    expectRating({
        active: { count: 1, isFilled: true },
        inactive: { count: 4, isFilled: false },
    });
    expect("[data-action-id='activeIconsNumber'] input").toHaveValue(1);

    undo(editor);
    await animationFrame();
    expectRating({
        active: { count: 4, isFilled: true },
        inactive: { count: 1, isFilled: false },
    });
    expect("[data-action-id='activeIconsNumber'] input").toHaveValue(4);

    redo(editor);
    await animationFrame();
    expectRating({
        active: { count: 1, isFilled: true },
        inactive: { count: 4, isFilled: false },
    });
    expect("[data-action-id='activeIconsNumber'] input").toHaveValue(1);
});

test("clicking the icon of the current score sets the score to 0", async () => {
    const { getEditor } = await setupWebsiteBuilderWithSnippet("s_rating", {
        loadIframeBundles: true,
    });
    const editor = getEditor();
    expect(":iframe .s_rating_icons").toHaveAttribute("aria-label", "3 out of 5 stars");

    await contains(":iframe .s_rating_active_icons i:nth-child(3)").click();
    expectRating({
        active: { count: 0 },
        inactive: { count: 5, isFilled: false },
    });
    expect("[data-action-id='activeIconsNumber'] input").toHaveValue(0);

    undo(editor);
    await animationFrame();
    expectRating({
        active: { count: 3, isFilled: true },
        inactive: { count: 2, isFilled: true },
    });
    expect("[data-action-id='activeIconsNumber'] input").toHaveValue(3);
});
