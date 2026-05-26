import { expect, mockFetch, test } from "@odoo/hoot";
import { queryAllTexts } from "@odoo/hoot-dom";
import { contains, mockService, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { defineWebsiteModels } from "@website/../tests/builder/website_helpers";
import { MetaKeywords, seoContext, TitleDescription } from "@website/components/dialog/seo";

defineWebsiteModels();

const fillVideoTitles = (seoContext) =>
    TitleDescription.prototype.fillVideoTitles.call({ seoContext });

test("fill empty video descriptions with the video title", async () => {
    mockFetch((input) => {
        expect.step(String(input));
        return { title: "YouTube title" };
    });
    const videoDescriptionAttributes = [
        { description: "", platform: "youtube", video_id: "Dpq87YCHmJc" },
        { description: "My own description", platform: "youtube", video_id: "W0JQcpGLSFw" },
        { description: "", platform: "facebook", video_id: "123" },
        { description: "" },
    ];
    await fillVideoTitles({ hasDelayedTranslation: false, videoDescriptionAttributes });
    expect.verifySteps([
        "https://www.youtube.com/oembed?format=json&url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DDpq87YCHmJc",
    ]);
    expect(videoDescriptionAttributes.map((video) => video.description)).toEqual([
        "YouTube title",
        "My own description",
        "",
        "",
    ]);
    expect(videoDescriptionAttributes.map((video) => Boolean(video.updated))).toEqual([
        true,
        false,
        false,
        false,
    ]);
});

test("fill nothing when the page has delayed translations", async () => {
    mockFetch(() => expect.step("fetch"));
    const video = { description: "", platform: "youtube", video_id: "Dpq87YCHmJc" };
    await fillVideoTitles({ hasDelayedTranslation: true, videoDescriptionAttributes: [video] });
    expect.verifySteps([]);
    expect(video.description).toBe("");
});

const mountMetaKeywords = async ({ words = [], keywords = [] }) => {
    const pageDocument = new DOMParser().parseFromString(
        words.map((word) => `<p>${word}</p>`).join(""),
        "text/html"
    );
    mockService("website", { pageDocument });
    onRpc("/website/get_languages", () => [["en_US", "en", "English"]]);
    onRpc("/website/seo_suggest", () => "[]");
    seoContext.keywords = [...keywords];
    seoContext.generatedKeywords = [];
    await mountWithCleanup(MetaKeywords);
};

test("generate keywords next to the user's own, up to 10", async () => {
    const words = "chairs tables lights carpet mirror drawer closet pillow plants office design";
    await mountMetaKeywords({ words: words.split(" "), keywords: ["home decor"] });
    await contains("button:text(Generate keywords)").click();
    expect(queryAllTexts(".o_seo_keyword_row .fw-bold")).toEqual([
        "home decor",
        ...words.split(" ").slice(0, 9),
    ]);
    expect("button:text(Generate keywords)").toHaveCount(0);
    expect("input[aria-label=Keyword]").toHaveAttribute("placeholder", "Avoid too many keywords");
});

test("generating again only adds keywords not suggested yet", async () => {
    await mountMetaKeywords({ words: ["chairs", "tables"] });
    await contains("button:text(Generate keywords)").click();
    expect(queryAllTexts(".o_seo_keyword_row .fw-bold")).toEqual(["chairs", "tables"]);

    // A removed keyword does not come back, even after removing them all.
    await contains(".o_seo_keyword_row:has(.fw-bold:text(tables)) .oe_remove").click();
    await contains("button:text(Generate keywords)").click();
    expect(queryAllTexts(".o_seo_keyword_row .fw-bold")).toEqual(["chairs"]);

    await contains("button:text(Remove all keywords)").click();
    await contains("button:text(Generate keywords)").click();
    expect(".o_seo_keyword_row .fw-bold").toHaveCount(0);
    expect(queryAllTexts(".o_seo_keywords span.text-danger")).toEqual([
        "No new keywords found in this page's content.",
    ]);
});

test("report one keyword error at a time", async () => {
    await mountMetaKeywords({ words: ["chairs"], keywords: ["chairs"] });
    await contains("input[aria-label=Keyword]").edit("chairs", { confirm: false });
    expect(queryAllTexts(".o_seo_keywords span.text-danger")).toEqual([
        "The keyword chairs already exists.",
    ]);
    expect("button:text(Add)").not.toBeEnabled();

    await contains("button:text(Generate keywords)").click();
    expect(queryAllTexts(".o_seo_keywords span.text-danger")).toEqual([
        "No new keywords found in this page's content.",
    ]);

    await contains("input[aria-label=Keyword]").edit("chairs ", { confirm: false });
    expect(queryAllTexts(".o_seo_keywords span.text-danger")).toEqual([
        "The keyword chairs already exists.",
    ]);
});

test("keywords differing only in case are duplicates", async () => {
    await mountMetaKeywords({ words: ["chairs", "tables"], keywords: ["Chairs"] });
    await contains("button:text(Generate keywords)").click();
    expect(queryAllTexts(".o_seo_keyword_row .fw-bold")).toEqual(["Chairs", "tables"]);

    await contains("input[aria-label=Keyword]").edit("TABLES", { confirm: false });
    expect(queryAllTexts(".o_seo_keywords span.text-danger")).toEqual([
        "The keyword TABLES already exists.",
    ]);
    expect("button:text(Add)").not.toBeEnabled();
});
