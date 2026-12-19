import { describe, expect, mockFetch, test } from "@odoo/hoot";
import { prepareSeoMetadataValues, TitleDescription } from "@website/components/dialog/seo";

describe.current.tags("headless");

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

const metadata = {
    title: "Fresh bread in Brussels",
    description: "Sourdough baked every morning.",
    keywords: ["bakery", "sourdough"],
};

test("prepares the metadata values of an editable page", () => {
    const data = {
        can_edit_seo: true,
        default_lang_code: "en_US",
        website_meta_title: "",
        website_meta_description: "",
        website_meta_keywords: "",
    };
    expect(prepareSeoMetadataValues(data, metadata, "en_US")).toEqual({
        website_meta_title: "Fresh bread in Brussels",
        website_meta_description: "Sourdough baked every morning.",
        website_meta_keywords: "bakery,sourdough",
    });
});

test("only prepares the fields the record can hold", () => {
    const data = {
        can_edit_seo: false,
        default_lang_code: "en_US",
        website_meta_title: "",
        website_meta_keywords: "",
    };
    expect(prepareSeoMetadataValues(data, metadata, "en_US")).toEqual({
        website_meta_keywords: "bakery,sourdough",
    });
});

test("does not use a translation as source when the default language is empty", () => {
    const data = {
        can_edit_seo: true,
        default_lang_code: "en_US",
        website_meta_title: "",
        website_meta_description: "",
        website_meta_keywords: "",
        default_website_meta_title: "Bakery",
    };
    expect(prepareSeoMetadataValues(data, metadata, "fr_BE")).toEqual({
        website_meta_title: "Fresh bread in Brussels",
        website_meta_description: { en_US: "", fr_BE: "Sourdough baked every morning." },
        website_meta_keywords: { en_US: "", fr_BE: "bakery,sourdough" },
    });
});
