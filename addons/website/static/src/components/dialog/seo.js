import { useLayoutEffect } from "@web/owl2/utils";
import { _t } from "@web/core/l10n/translation";
import { deduceURLfromText } from "@html_editor/main/link/utils";
import { pyToJsLocale, jsToPyLocale, formatList, normalize } from "@web/core/l10n/utils";
import { htmlToTextContentInline } from "@mail/utils/common/format";
import { rpc } from "@web/core/network/rpc";
import { unique } from "@web/core/utils/arrays";
import { escapeRegExp } from "@web/core/utils/strings";
import { useService, useAutofocus } from "@web/core/utils/hooks";
import { isVisible } from "@web/core/utils/ui";
import { CheckBox } from "@web/core/checkbox/checkbox";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { MediaDialog } from "@html_editor/main/media/media_dialog/media_dialog";
import { getMimetype } from "@html_editor/utils/image";
import { PLATFORMS } from "@html_editor/main/media/media_dialog/video_selector";
import { WebsiteDialog } from "./dialog";
import { lcpMeasurement } from "./lcp_measurement_utils";
import {
    Component,
    markup,
    onMounted,
    onWillStart,
    onWillUnmount,
    proxy,
    signal,
    t,
    useApp,
    useEffect,
    useProps,
} from "@odoo/owl";
import wUtils from "@website/js/utils";

// This replaces \b, because accents(e.g. à, é) are not seen as word boundaries.
// Javascript \b is not unicode aware, and words beginning or ending by accents won't match \b
const WORD_SEPARATORS_REGEX =
    "([\\u2000-\\u206F\\u2E00-\\u2E7F'!\"#\\$%&\\(\\)\\*\\+,\\-\\.\\/:;<=>\\?¿¡@\\[\\]\\^_`\\{\\|\\}~\\s]+|^|$)";

// The most keywords worth setting for SEO purposes.
const MAX_KEYWORDS = 10;

const normalizeKeyword = (keyword) => keyword.replaceAll(/,+\s*/g, " ").trim();

const includesKeyword = (keywords, keyword) =>
    keywords.some((kw) => normalize(kw) === normalize(keyword));

export const seoContext = proxy({
    description: "",
    keywords: [],
    // The keywords saved or generated so far, kept or removed: generating again
    // must not bring back those the user removed.
    generatedKeywords: [],
    title: "",
    seoName: "",
    metaImage: "",
    defaultTitle: "",
    hasNoImageWarning: true,
    hasNoVideoWarning: true,
    altAttributes: [],
    videoDescriptionAttributes: [],
    hasDelayedTranslation: false,
    brokenLinks: [],
    checkedLinks: false,
    headingIssues: [],
});

export const addGeneratedKeywords = (seoContext, candidates) => {
    for (const candidate of candidates) {
        if (seoContext.keywords.length >= MAX_KEYWORDS) {
            break;
        }
        const keyword = normalizeKeyword(candidate);
        if (
            keyword &&
            !includesKeyword(seoContext.keywords, keyword) &&
            !includesKeyword(seoContext.generatedKeywords, keyword)
        ) {
            seoContext.keywords.push(keyword);
            seoContext.generatedKeywords.push(keyword);
        }
    }
};

const LINK_CHECK_BASE_OPTIONS = {
    method: "GET",
    referrerPolicy: "no-referrer",
    credentials: "omit",
};
const LINK_CHECK_MANUAL_OPTIONS = { ...LINK_CHECK_BASE_OPTIONS, redirect: "manual" };
const LINK_CHECK_NO_CORS_OPTIONS = { ...LINK_CHECK_BASE_OPTIONS, mode: "no-cors" };
const VIDEO_THUMBNAIL_FALLBACK = "/website/static/src/img/snippets_thumbs/s_video.svg";
// Platforms rendered as a scaled-down iframe preview instead of a thumbnail image.
const IFRAME_PREVIEW_PLATFORMS = new Set(["facebook", "instagram", "twitch", "gDrive"]);

/**
 * Returns the video data (platform, thumbnail url, ...) that the provider
 * handling `src` extracts from it, or null if no provider matches.
 *
 * @param {string} [src]
 * @returns {Object|null}
 */
const getVideoData = (src) => {
    if (!src) {
        return null;
    }
    let url = src.trim();
    if (url.startsWith("//")) {
        url = `https:${url}`;
    }
    for (const platform of Object.values(PLATFORMS)) {
        const urlMatch = platform.isValidVideoUrl(url);
        if (urlMatch) {
            return platform.getVideoUrlData(urlMatch);
        }
    }
    return null;
};

const inspectLink = async (url, options) => {
    try {
        const response = await fetch(url, options);
        if (response.type === "opaqueredirect") {
            return "external_redirect";
        }
        if (response.status >= 400) {
            return "error";
        }
        return "ok";
    } catch {
        return "failed";
    }
};

const checkLinkStatus = async (url, { useNoCorsFallback = false } = {}) => {
    let status = await inspectLink(url, LINK_CHECK_BASE_OPTIONS);
    if (status === "failed") {
        const fallbackStatus = await inspectLink(url, LINK_CHECK_MANUAL_OPTIONS);
        status = fallbackStatus === "external_redirect" ? "ok" : fallbackStatus;
    }
    if (useNoCorsFallback && status === "failed") {
        status = await inspectLink(url, LINK_CHECK_NO_CORS_OPTIONS);
    }
    return status;
};

const getSeo = async (self, onlyKeywords = false) => {
    const pageTextContentEl =
        self.website.pageDocument.querySelector("main") || self.website.pageDocument.body;
    const lang = self.state.language || "en";
    const tagWeights = {
        h1: 5,
        h2: 4,
        h3: 3,
        a: 2,
        p: 1,
    };
    const maxNGrams = 2;

    const getKeywordsFromText = (text, weight, wordCounts) => {
        const segmenter = new Intl.Segmenter(lang, { granularity: "word" });
        const segmentedText = segmenter.segment(text);
        const words = [...segmentedText]
            .filter((s) => s.isWordLike)
            .map((s) => s.segment.toLowerCase())
            .filter((word) => !/[0-9]+/.test(word));
        const singleWordsLength = words.length;
        for (let nGram = maxNGrams; nGram > 1; nGram--) {
            for (let i = 0; i <= singleWordsLength - nGram; i++) {
                if (words[i].length > 4 && words[i + nGram - 1].length > 4) {
                    words.push(words.slice(i, i + nGram).join(" "));
                }
            }
        }
        if (words) {
            words
                .filter((word) => word.length > 4)
                .forEach((word) => {
                    if (!wordCounts[word]) {
                        wordCounts[word] = 0;
                    }
                    wordCounts[word] += weight * (word.length - 3);
                });
        }
    };

    const jaccardSimilarity = (str1, str2) => {
        const set1 = new Set(str1.replace(/\s+/g, "").split(""));
        const set2 = new Set(str2.replace(/\s+/g, "").split(""));

        const intersection = new Set([...set1].filter((item) => set2.has(item)));
        const union = new Set([...set1, ...set2]);

        return intersection.size / union.size;
    };

    const extractKeywords = () => {
        const wordCounts = {};

        Object.keys(tagWeights).forEach((tag) => {
            const elements = pageTextContentEl.getElementsByTagName(tag);
            for (const element of elements) {
                getKeywordsFromText(element.innerText, tagWeights[tag], wordCounts);
            }
        });

        const keywords = Object.entries(wordCounts)
            .sort((a, b) => b[1] - a[1])
            .slice(0, 100);

        for (let i = 0; i < keywords.length; i++) {
            for (let j = 0; j < keywords.length; j++) {
                if (i == j || keywords[i][1] === 0) {
                    continue;
                }
                if (jaccardSimilarity(keywords[i][0], keywords[j][0]) > 0.5) {
                    keywords[i][1] += keywords[j][1];
                    keywords[j][1] = 0;
                }
            }
        }
        const sortedKeywords = keywords
            .sort((a, b) => b[1] - a[1])
            .filter((entry) => entry[1] > 0)
            .map((entry) => entry[0]);
        return sortedKeywords;
    };

    const extractDescription = () => {
        let subtitlesEls = pageTextContentEl.querySelectorAll(
            "[class*='subtitle'],[class*='lead'],[data-oe-field*='subtitle'],[data-oe-field*='description']"
        );
        subtitlesEls = Array.from(subtitlesEls).filter(
            (el) => isVisible(el) && el.innerText.trim()
        );
        if (subtitlesEls.length) {
            return subtitlesEls[0].innerText.trim();
        }
        let headersEls = pageTextContentEl.querySelectorAll("h2,h3");
        headersEls = Array.from(headersEls).filter(
            (el) => isVisible(el) && el.innerText.trim().replace(/[\W\d]/g, "")
        );
        if (headersEls.length) {
            return headersEls.map((el) => el.innerText.trim().replace(/\s+/g, " ")).join(", ");
        }
        return self.seoContext.title || self.seoContext.description || "";
    };

    addGeneratedKeywords(self.seoContext, extractKeywords());
    if (!onlyKeywords) {
        self.seoContext.title = htmlToTextContentInline(self.seoContext.defaultTitle);
        self.seoContext.description = extractDescription();
    }
};

/**
 * Check the headings of the given content: The page should contain a single
 * <h1>, and heading levels which never skip a level when going deeper (e.g.
 * "h1 > h2 > h3 > h3 > h2" is valid, "h1 > h3 > h2" is not).
 *
 * @param {HTMLElement} contentEl
 * @returns {string[]} the issues found, empty if the headings are valid
 */
function getHeadingIssues(contentEl) {
    const levels = [...contentEl.querySelectorAll("h1, h2, h3, h4, h5, h6")].map((headingEl) =>
        parseInt(headingEl.tagName[1])
    );
    const issues = [];
    const h1Count = levels.filter((level) => level === 1).length;
    if (!h1Count) {
        issues.push(_t("H1 tag is missing"));
    } else if (h1Count > 1) {
        issues.push(_t("One and only one H1 tag should be present in your page"));
    }
    // Without <h1>, the missing level is already reported: start the check as
    // if it was there, so that a page starting with an <h2> is not reported
    // twice.
    let previousLevel = h1Count ? 0 : 1;
    for (const level of levels) {
        if (level > previousLevel + 1) {
            issues.push(_t("Heading elements should appear in a sequentially-descending order"));
            break;
        }
        previousLevel = level;
    }
    return issues;
}

/**
 * Render the given page with `edit_translations`, which marks the terms whose
 * translation is delayed, and tell whether it has any.
 *
 * @param {string} pageUrl
 * @returns {Promise<boolean>}
 */
async function fetchDelayedTranslations(pageUrl) {
    const url = new URL(pageUrl);
    url.searchParams.set("edit_translations", "1");
    try {
        const response = await fetch(url);
        if (!response.ok) {
            throw new Error(`${response.status} ${response.statusText}`);
        }
        const doc = new DOMParser().parseFromString(await response.text(), "text/html");
        return !!doc.querySelector("#wrap .o_delay_translation");
    } catch (error) {
        console.warn(`Could not load delayed translations for ${url}`, error);
        return true;
    }
}

class MetaImage extends Component {
    static template = "website.MetaImage";
    props = useProps({
        active: t.boolean(),
        src: t.string(),
        custom: t.boolean(),
        selectImage: t.function(),
    });
}

class ImageSelector extends Component {
    static template = "website.ImageSelector";
    static components = {
        MetaImage,
    };
    props = useProps({
        previewDescription: t.string(),
        defaultTitle: t.string(),
        hasSocialDefaultImage: t.boolean(),
        pageImages: t.array(),
        url: t.string(),
    });

    setup() {
        this.website = useService("website");
        this.dialogs = useService("dialog");
        this.notification = useService("notification");

        this.seoContext = proxy(seoContext);

        const firstImageId = this.props.hasSocialDefaultImage ? "social_default_image" : "logo";
        const firstImageSrc = `/web/image/website/${encodeURIComponent(
            this.website.currentWebsite.id
        )}/${firstImageId}`;
        const firstImage = {
            src: firstImageSrc,
            active: this.areSameImages(firstImageSrc, this.seoContext.metaImage),
            custom: false,
        };

        this.state = proxy({
            images: [
                firstImage,
                ...this.props.pageImages.map((src) => ({
                    src,
                    active: this.areSameImages(src, this.seoContext.metaImage),
                    custom: false,
                })),
            ],
        });

        if (
            this.seoContext.metaImage &&
            !this.state.images
                .map(({ src }) => this.getImagePathname(src))
                .includes(this.getImagePathname(this.seoContext.metaImage))
        ) {
            this.state.images.push({
                src: this.seoContext.metaImage,
                active: true,
                custom: true,
            });
        }

        if (!this.activeMetaImage) {
            this.selectImage(this.state.images[0].src);
        }
    }

    get activeMetaImage() {
        const activeImage = this.state.images.find(({ active }) => active);
        return activeImage && activeImage.src;
    }

    getImagePathname(src) {
        return new URL(src, this.website.pageDocument.location.origin).pathname;
    }

    areSameImages(src1, src2) {
        return this.getImagePathname(src1) === this.getImagePathname(src2);
    }

    selectImage(src) {
        this.state.images = this.state.images.map((img) => {
            img.active = img.src === src;
            return img;
        });
        this.seoContext.metaImage = src;
    }

    openMediaDialog() {
        this.dialogs.add(MediaDialog, {
            onlyImages: true,
            resModel: "ir.ui.view",
            useMediaLibrary: true,
            save: async (image) => {
                let existingImage;
                const src = image.getAttribute("src");
                if ((await getMimetype(image)) === "image/svg+xml") {
                    this.notification.add(
                        _t("SVG images are not supported. Please select a PNG, JPG, WEBP, or GIF"),
                        { type: "danger" }
                    );
                    return;
                }
                this.state.images = this.state.images.map((img) => {
                    img.active = false;
                    if (img.src === src) {
                        existingImage = img;
                        img.active = true;
                    }
                    return img;
                });
                if (!existingImage) {
                    this.state.images.push({
                        src: src,
                        active: true,
                        custom: true,
                    });
                }
                this.seoContext.metaImage = src;
            },
        });
    }
}

class Keyword extends Component {
    static template = "website.Keyword";
    props = useProps({
        language: t.string(),
        keyword: t.string(),
        addKeyword: t.function(),
        removeKeyword: t.function(),
    });

    setup() {
        this.website = useService("website");

        this.seoContext = proxy(seoContext);

        this.state = proxy({
            suggestions: [],
        });

        this.translatedStrings = {
            usedInH1: _t('"%(keyword)s" is used in page first level heading', {
                keyword: this.props.keyword,
            }),
            notUsedInH1: _t('"%(keyword)s" is not used in page first level heading', {
                keyword: this.props.keyword,
            }),
            usedInH2: _t('"%(keyword)s" is used in page second level heading', {
                keyword: this.props.keyword,
            }),
            notUsedInH2: _t('"%(keyword)s" is not used in page second level heading', {
                keyword: this.props.keyword,
            }),
            usedInTitle: _t('"%(keyword)s" is used in page title', {
                keyword: this.props.keyword,
            }),
            notUsedInTitle: _t('"%(keyword)s" is not used in page title', {
                keyword: this.props.keyword,
            }),
            usedInDescription: _t('"%(keyword)s" is used in page description', {
                keyword: this.props.keyword,
            }),
            notUsedInDescription: _t('"%(keyword)s" is not used in page description', {
                keyword: this.props.keyword,
            }),
            usedInContent: _t('"%(keyword)s" is used in page content', {
                keyword: this.props.keyword,
            }),
            notUsedInContent: _t('"%(keyword)s" is not used in page content', {
                keyword: this.props.keyword,
            }),
            suggestionTag: (suggestion) => _t('Add "%(suggestion)s"', { suggestion }),
            googleTrendsTitle: _t("See Google Trends about '%(keyword)s'", {
                keyword: this.props.keyword,
            }),
            removeBtn: _t('Remove "%(keyword)s"', { keyword: this.props.keyword }),
        };

        onMounted(async () => {
            const suggestions = await rpc("/website/seo_suggest", {
                lang: jsToPyLocale(this.props.language),
                keywords: this.props.keyword,
            });
            const regex = new RegExp(
                WORD_SEPARATORS_REGEX + escapeRegExp(this.props.keyword) + WORD_SEPARATORS_REGEX,
                "gi"
            );
            this.state.suggestions = [
                ...new Set(
                    JSON.parse(suggestions)
                        .map((word) => word.replace(regex, "").trim())
                        .filter(Boolean)
                ),
            ].slice(0, 5);
        });
    }

    isKeywordIn(string) {
        return new RegExp(
            WORD_SEPARATORS_REGEX + escapeRegExp(this.props.keyword) + WORD_SEPARATORS_REGEX,
            "gi"
        ).test(string);
    }

    getGoogleTrendsURL() {
        return `https://trends.google.com/trends/explore?q=${encodeURIComponent(
            this.props.keyword
        )}`;
    }

    getHeaders(tag) {
        return Array.from(
            this.website.pageDocument.documentElement.querySelectorAll(`#wrap ${tag}`)
        ).map((header) => header.textContent);
    }

    getBodyText() {
        return this.website.pageDocument.body.textContent;
    }

    get usedInH1() {
        return this.isKeywordIn(this.getHeaders("h1"));
    }

    get usedInH2() {
        return this.isKeywordIn(this.getHeaders("h2"));
    }

    get usedInTitle() {
        return this.isKeywordIn(this.seoContext.title || this.seoContext.defaultTitle);
    }

    get usedInDescription() {
        return this.isKeywordIn(this.seoContext.description);
    }

    get usedInContent() {
        return this.isKeywordIn(this.getBodyText());
    }
}

export class MetaKeywords extends Component {
    static template = "website.MetaKeywords";
    static components = {
        Keyword,
    };
    props = useProps({});

    setup() {
        this.website = useService("website");

        this.seoContext = proxy(seoContext);

        this.state = proxy({
            language: "",
            keyword: "",
            noNewKeywords: false,
        });

        onWillStart(async () => {
            this.languages = await rpc("/website/get_languages");
            this.state.language = this.getLanguage();
        });
    }

    async provideKeywords() {
        const keywordCount = this.seoContext.keywords.length;
        await getSeo(this, true);
        this.state.noNewKeywords = this.seoContext.keywords.length === keywordCount;
    }

    onKeyup(ev) {
        // Add keyword on enter.
        if (ev.key === "Enter") {
            this.addKeyword(this.state.keyword);
        }
    }

    getLanguage() {
        return pyToJsLocale(
            this.website.pageDocument.documentElement.getAttribute("lang") || "en-US"
        );
    }

    hasTooManyKeywords() {
        return this.seoContext.keywords.length >= MAX_KEYWORDS;
    }

    addKeyword(keyword) {
        keyword = normalizeKeyword(keyword);
        if (keyword && !includesKeyword(this.seoContext.keywords, keyword)) {
            this.seoContext.keywords.push(keyword);
            this.state.keyword = "";
        }
    }

    removeKeyword(keyword) {
        this.seoContext.keywords = this.seoContext.keywords.filter((kw) => kw !== keyword);
    }

    removeAllKeywords() {
        this.seoContext.keywords = [];
    }

    hasKeyword() {
        return includesKeyword(this.seoContext.keywords, normalizeKeyword(this.state.keyword));
    }
}

class SEOPreview extends Component {
    static template = "website.SEOPreview";
    props = useProps({
        isIndexed: t.boolean(),
        title: t.string(),
        description: t.string(),
        url: t.string(),
    });

    setup() {
        this.website = useService("website");
        this.seoContext = proxy(seoContext);
        this.favicon = `/web/image/website/${encodeURIComponent(
            this.website.currentWebsite.id
        )}/favicon`;
    }

    get urlToBreadcrumbs() {
        const MAX_LENGTH = 45;
        const REPLACEMENT = "…";
        let translatedPage = false;
        if (this.website.currentWebsite.metadata.langName !== undefined) {
            translatedPage = true;
        }
        const urlObj = new URL(this.props.url);
        const hostname = urlObj.hostname;
        const path = decodeURI(urlObj.pathname);

        const segments = path.split("/").filter((segment) => segment);
        // Remove non-readable elements (numeric parts)
        const readableSegments = segments.map((segment) => {
            // Remove numeric suffixes (e.g., "astronomy-2" becomes "astronomy")
            const noNumericSuffix = segment.replace(/-\d+$/, "");
            // Replace dashes with spaces and remove numbers
            return noNumericSuffix.replace(/-/g, " ").replace(/\d+/g, "");
        });
        // Capitalise the first word of each segment
        let capitalisedSegments = readableSegments.map(
            (segment) => segment.replace(/\b\w/, (char) => char.toUpperCase()) // Capitalise each word
        );
        // Remove the localisation part if it's there
        if (translatedPage) {
            capitalisedSegments = capitalisedSegments.slice(1);
        }
        capitalisedSegments.unshift(`https://${hostname}`);
        // Manage the truncated parts if it's too long
        let lastIndexOfEllipsis = null;
        while (
            capitalisedSegments.length > 2 &&
            capitalisedSegments.join("   ").length > MAX_LENGTH
        ) {
            let replaced = false;
            for (let index = 1; index < capitalisedSegments.length - 1; index++) {
                if (capitalisedSegments[index] !== REPLACEMENT) {
                    capitalisedSegments[index] = REPLACEMENT;
                    replaced = true;
                    lastIndexOfEllipsis = index;
                    break;
                }
            }
            if (!replaced) {
                break;
            }
        }
        if (lastIndexOfEllipsis) {
            capitalisedSegments = capitalisedSegments.filter(
                (item, index) => item !== REPLACEMENT || index === lastIndexOfEllipsis
            );
        }
        return capitalisedSegments.join(" › ");
    }

    get description() {
        if (this.props.description?.length > 160) {
            return this.props.description.substring(0, 159) + "…";
        } else if (!this.props.description?.length) {
            return _t(
                "If you don't write one, the description will be generated by the search engines based on the content of your page."
            );
        }
        return this.props.description || "";
    }
}
export class TitleDescription extends Component {
    static template = "website.TitleDescription";
    props = useProps({
        canEditSeo: t.boolean(),
        canEditDescription: t.boolean(),
        canEditUrl: t.boolean(),
        canEditTitle: t.boolean(),
        seoNameHelp: t.string(),
        seoNameDefault: t.string().optional(),
        isIndexed: t.boolean(),
        isPublished: t.boolean().optional(),
        visibility: t.string().optional(),
        openPageProperties: t.function(),
        defaultTitle: t.string(),
        previewDescription: t.string(),
        url: t.string(),
    });
    static components = {
        SEOPreview,
    };
    autofocusRef = signal.ref();

    setup() {
        this.seoContext = proxy(seoContext);
        this.website = useService("website");
        this.canOpenPageProperties = useService("website_custom_menus")
            .get("website.menu_page_properties")
            .isDisplayed(this.env);
        useAutofocus({ ref: this.autofocusRef });

        this.state = proxy({
            language: this.getLanguage(),
        });
        this.previousSeoName = this.seoContext.seoName;

        this.maxRecommendedDescriptionSize = 160;
        this.minRecommendedDescriptionSize = 50;

        this.titleTooltip = _t(
            'Add your own title or leave empty to use "%(defaultTitle)s". Your page title should contain max 65 characters.',
            { defaultTitle: this.props.defaultTitle }
        );

        // Update the title when its input value changes
        useLayoutEffect(
            () => {
                document.title = this.title;
            },
            () => [this.seoContext.title]
        );

        // Restore the original title when unmounting the component
        let initialTitle;
        onMounted(() => {
            initialTitle = document.title;
        });
        onWillUnmount(() => (document.title = initialTitle));
    }

    //--------------------------------------------------------------------------
    // Getters
    //--------------------------------------------------------------------------

    get visibilityWarning() {
        const reasons = [];
        if (this.props.isPublished === false) {
            reasons.push(_t("unpublished"));
        }
        if (this.props.visibility && this.props.visibility !== "public") {
            reasons.push(_t("restricted to some visitors"));
        }
        if (!this.props.isIndexed) {
            reasons.push(_t("hidden from search engines"));
        }
        return reasons.length
            ? _t("This page is %(reasons)s.", { reasons: formatList(reasons) })
            : "";
    }

    get seoNameUrl() {
        return this.previousSeoName || this.props.seoNameDefault;
    }

    get seoNamePre() {
        return this.pathname.split(this.seoNameUrl)[0];
    }

    get seoNamePost() {
        return this.pathname.split(this.seoNameUrl).slice(-1)[0]; // at least the -id theorically
    }

    get pathname() {
        return decodeURI(new URL(this.props.url).pathname);
    }

    get url() {
        if (this.seoContext.seoName) {
            return this.props.url.replace(this.seoNameUrl, this.seoContext.seoName);
        }
        return this.props.url.replace(this.seoNameUrl, this.props.seoNameDefault);
    }

    get title() {
        return this.seoContext.title || this.props.defaultTitle;
    }

    get description() {
        return this.seoContext.description || "";
    }

    get descriptionWarning() {
        if (!this.seoContext.description) {
            return false;
        }
        if (this.seoContext.description.length < this.minRecommendedDescriptionSize) {
            return _t("%(count)s/%(limit)s chars min.", {
                count: markup`<span class="text-warning">${this.seoContext.description.length}</span>`,
                limit: this.minRecommendedDescriptionSize,
            });
        } else if (this.seoContext.description.length > this.maxRecommendedDescriptionSize) {
            return _t("%(count)s/%(limit)s chars max.", {
                count: markup`<span class="text-warning">${this.seoContext.description.length}</span>`,
                limit: this.maxRecommendedDescriptionSize,
            });
        }
        return false;
    }

    getLanguage() {
        return pyToJsLocale(
            this.website.pageDocument.documentElement.getAttribute("lang") || "en-US"
        );
    }

    //--------------------------------------------------------------------------
    // Handlers
    //--------------------------------------------------------------------------

    async autoFill() {
        getSeo(this);
        await this.fillVideoTitles();
    }

    /**
     * Fill the empty video descriptions with the title of the video, for the
     * providers exposing one.
     */
    async fillVideoTitles() {
        if (this.seoContext.hasDelayedTranslation) {
            return;
        }
        const videos = this.seoContext.videoDescriptionAttributes.filter(
            (video) => !video.description.trim()
        );
        await Promise.allSettled(
            videos.map(async (video) => {
                const title = await PLATFORMS[video.platform]?.getTitle?.(video.video_id);
                if (title && !video.description.trim()) {
                    video.description = title;
                    video.updated = true;
                }
            })
        );
    }

    scrollToCheck(id) {
        document.getElementById(id).scrollIntoView({ behavior: "smooth" });
    }

    /**
     * @private
     * @param {InputEvent} ev
     */
    _updateInputValue(ev) {
        this.seoContext.seoName = wUtils.slugify(ev.target.value);
    }
}

export class BrokenLink extends Component {
    static template = "website.BrokenLink";

    props = useProps({ link: t.object() });

    urlInputRef = signal.ref();

    setup() {
        this.website = useService("website");
        this.link = this.props.link;

        this.state = proxy({
            checkingLink: false,
        });

        const app = useApp();
        useEffect(() => {
            const input = this.urlInputRef();
            if (!input) {
                return;
            }
            const options = {
                body: this.website.pageDocument.body,
                websiteId: this.website.currentWebsite?.id,
                position: "bottom-fit",
                urlChosen: () => {
                    this.link.newLink = input.value;
                },
            };
            const unmountAutocompleteWithPages = wUtils.autocompleteWithPages(app, input, options);
            return () => unmountAutocompleteWithPages();
        });
    }

    async modifyLink(link) {
        this.state.checkingLink = true;
        let broken = false;
        link.newLink = deduceURLfromText(link.newLink) || link.newLink;
        let url;
        try {
            const base = link.newLink.startsWith("/") ? window.origin : undefined;
            url = new URL(link.newLink, base);
        } catch {
            url = null;
            broken = true;
        }
        if (url?.protocol === "http:" || url?.protocol === "https:") {
            const sameOrigin = url.origin === window.location.origin;
            const targetUrl = sameOrigin ? url.pathname + url.search : url.href;
            const status = await checkLinkStatus(targetUrl, {
                useNoCorsFallback: !sameOrigin,
            });
            broken = status === "error" || status === "failed";
        }
        link.broken = broken;
        link.validLink = !broken ? link.newLink : null;
        this.state.checkingLink = false;
    }

    removeLink(link) {
        link.newLink = "";
        link.broken = false;
        link.remove = true;
    }

    checkButtonDisabled(link) {
        return (
            this.state.checkingLink ||
            !link.newLink.trim().length ||
            link.newLink.trim() == link.oldLink ||
            link.validLink == link.newLink.trim()
        );
    }
}

export class SeoChecks extends Component {
    static template = "website.SeoChecks";
    static components = {
        CheckBox,
        BrokenLink,
    };
    props = useProps({
        isDefaultLang: t.boolean(),
    });

    async setup() {
        this.website = useService("website");
        this.seoContext = proxy(seoContext);
        const {
            metadata: { mainObject, seoObject, path },
        } = this.website.currentWebsite;
        this.object = seoObject || mainObject;
        this.state = proxy({
            checkingLinks: false,
            counterLinks: 0,
            totalLinks: 0,
        });
        onWillStart(async () => {
            const { altAttributes, videoDescriptionAttributes } = await this.getMediaAttributes();
            this.seoContext.altAttributes = altAttributes;
            this.seoContext.videoDescriptionAttributes = videoDescriptionAttributes;
            this.loadVideoPreviews();
            this.seoContext.hasDelayedTranslation =
                !this.props.isDefaultLang && (await fetchDelayedTranslations(path));
        });
        onMounted(() => {
            this.getBrokenLinks();
        });
        useEffect(() => {
            this.seoContext.hasNoImageWarning = !this.seoContext.altAttributes.some(
                (alt) => !alt.decorative && !alt.alt.trim()
            );
            this.seoContext.hasNoVideoWarning = !this.seoContext.videoDescriptionAttributes.some(
                (video) => !video.description.trim()
            );
        });
    }

    async getMediaAttributes() {
        const uniqueRecords = new Set();

        // Select all relevant <img> and video elements in the editable page.
        const mediaEls = this.website.pageDocument.documentElement.querySelectorAll(
            "#wrapwrap img, #wrapwrap .media_iframe_video"
        );

        mediaEls.forEach((el) => {
            // Find the closest ancestor element containing Odoo metadata.
            const recordEl = el.closest("[data-oe-model][data-oe-field][data-oe-id]");
            if (!recordEl) {
                return; // Skip media without a proper metadata wrapper.
            }

            const model = recordEl.dataset.oeModel;
            const id = recordEl.dataset.oeId;
            const field = recordEl.dataset.oeField;
            const type = recordEl.dataset.oeType;

            // Only include media that belong to static content definitions.
            if ((model !== "ir.ui.view" || field !== "arch") && type !== "html") {
                return;
            }

            // Build a unique signature string to avoid duplicates.
            uniqueRecords.add(`${model}||${id}||${field}||${type}`);
        });

        // Transform the Set of unique strings back into structured objects.
        const models = Array.from(uniqueRecords).map((entry) => {
            const [model, id, field, type] = entry.split("||");
            return { model, id: parseInt(id), field, type };
        });

        const results = await rpc("/website/get_media_elements", { models });
        const { img: altAttributes = [], video: videoDescriptionAttributes = [] } = Object.groupBy(
            JSON.parse(results),
            (el) => el.type
        );
        return { altAttributes, videoDescriptionAttributes };
    }

    /**
     * Sets the video previews without waiting for the thumbnails fetched from
     * the platform's API, so that they don't delay the dialog.
     */
    async loadVideoPreviews() {
        await Promise.allSettled(
            this.seoContext.videoDescriptionAttributes.map(async (video) => {
                // Kept if the provider has no thumbnail or fails to return one.
                video.thumbnail_url = VIDEO_THUMBNAIL_FALLBACK;
                const videoData = getVideoData(video.src);
                if (!videoData) {
                    return;
                }
                // Kept to fetch the video title on "Generate".
                video.platform = videoData.platform;
                video.video_id = videoData.videoId;
                if (IFRAME_PREVIEW_PLATFORMS.has(videoData.platform)) {
                    video.preview_url = videoData.embedUrl;
                    return;
                }
                video.thumbnail_url = (await videoData.thumbnailUrl) || VIDEO_THUMBNAIL_FALLBACK;
            })
        );
    }

    async getBrokenLinks() {
        this.state.checkingLinks = true;
        this.state.counterLinks = 1;
        const hrefEls = this.website.pageDocument.documentElement.querySelectorAll(
            "#wrapwrap a[href]:not(.oe_unremovable)"
        );
        let links = Array.from(hrefEls)
            .filter((a) => {
                const href = a.href;
                // Check if the href is not empty and belongs to the same origin as the
                // current page
                return (
                    href !== "" &&
                    href.startsWith("http") &&
                    new URL(href).origin === window.location.origin &&
                    a.getAttribute("href") !== "#"
                );
            })
            .map((el, index) => {
                const recordEl = el.closest(
                    "[data-res-model][data-res-id], [data-oe-model][data-oe-id]"
                );
                if (
                    !recordEl ||
                    ((recordEl.dataset.oeModel !== "ir.ui.view" ||
                        recordEl.dataset.oeField !== "arch") &&
                        recordEl.dataset.oeType !== "html")
                ) {
                    return false;
                }
                const hashIndex = el.href.indexOf("#");
                const cleanedUrl = hashIndex !== -1 ? el.href.substring(0, hashIndex) : el.href;
                const path = new URL(cleanedUrl);
                let label = "";
                let isImageLink = false;
                const textContent = el.textContent.trim();
                if (textContent) {
                    label = textContent;
                } else {
                    const imgLinkEl = el.querySelector("img");
                    if (imgLinkEl?.src) {
                        label = imgLinkEl.src.split("/").pop();
                        isImageLink = true;
                    } else if (el.querySelector(".oi")) {
                        label =
                            el.ariaLabel || el.title || el.href.split("/").filter(Boolean).pop();
                        isImageLink = true;
                    }
                }
                return {
                    link: path.pathname + path.search,
                    rawHref: el.getAttribute("href").split("#")[0],
                    res_model: recordEl.dataset.resModel || recordEl.dataset.oeModel,
                    res_id: parseInt(recordEl.dataset.resId || recordEl.dataset.oeId, 10),
                    field: recordEl.dataset.oeField || null,
                    label: label,
                    isImageLink: isImageLink,
                    position: index,
                };
            })
            .filter(Boolean);
        const seen = new Set();
        links = links.filter((item) => {
            const key = `${item.link}::${item.res_model || ""}::${item.res_id || ""}::${
                item.field || ""
            }`;
            if (seen.has(key)) {
                return false;
            }
            seen.add(key);
            return true;
        });
        this.state.totalLinks = links.length;
        const brokenLinks = [];
        const promises = links.map(async (link) => {
            // Let the browser follow internal redirects; most site routes land here.
            const status = await checkLinkStatus(link.link);

            if (status === "error" || status === "failed") {
                brokenLinks.push(link);
            }

            this.state.counterLinks++;
        });
        await Promise.all(promises);
        this.state.checkingLinks = false;
        this.seoContext.checkedLinks = true;
        // Keep links order in the DOM.
        brokenLinks.sort((a, b) => a.position - b.position);
        this.seoContext.brokenLinks = brokenLinks.map((link) => ({
            oldLink: link.rawHref,
            newLink: link.rawHref,
            broken: true,
            remove: false,
            res_model: link.res_model,
            res_id: link.res_id,
            field: link.field,
            label: link.label,
            isImageLink: link.isImageLink,
            validLink: null,
        }));
    }
}

export class OptimizeSEODialog extends Component {
    static template = "website.OptimizeSEODialog";
    static components = {
        WebsiteDialog,
        TitleDescription,
        ImageSelector,
        MetaKeywords,
        SeoChecks,
        BrokenLink,
    };
    props = useProps({
        close: t.function(),
    });

    setup() {
        this.website = useService("website");
        this.dialogs = useService("dialog");
        this.orm = useService("orm");
        this.websiteCustomMenus = useService("website_custom_menus");

        this.title = _t("Search Engine Optimization");
        this.saveButton = _t("Save");
        this.size = "xl";
        this.contentClass = "oe_seo_configuration";
        seoContext.hasNoImageWarning = true;
        seoContext.hasNoVideoWarning = true;
        seoContext.checkedLinks = false;

        onWillStart(async () => {
            // Wait for the preview iframe because this dialog reads directly
            // from the iframe DOM.
            await this.waitForIframe();
            const {
                metadata: { mainObject, seoObject, path, langName },
            } = this.website.currentWebsite;
            this.object = seoObject || mainObject;
            this.data = await rpc("/website/get_seo_data", {
                res_id: this.object.id,
                res_model: this.object.model,
                main_object_id: mainObject.id,
                main_object_model: mainObject.model,
            });

            if (this.data.multi_lang) {
                this.title += ` — ${langName || this.data.lang.name}`;
            }
            this.canEditSeo = this.data.can_edit_seo;
            this.canEditDescription = this.canEditSeo && "website_meta_description" in this.data;
            this.canEditTitle = this.canEditSeo && "website_meta_title" in this.data;
            // split URL to only decode the path (not the query string)
            const { origin, pathname, search, hash } = new URL(path);
            const decodedPathname = decodeURI(pathname);
            // The URL must not be customizable if it does not contain an editable slug.
            const editableSlugPattern = new RegExp(
                `.*/(${this.data.seo_name || ""}|${this.data.seo_name_default || ""})-\\d+.*`
            );
            this.canEditUrl =
                this.canEditSeo && Boolean(decodedPathname.match(editableSlugPattern));

            // If website.page, hide the google preview & tell user his page is currently unindexed
            this.isIndexed = "website_indexed" in this.data ? this.data.website_indexed : true;
            this.seoNameHelp = _t(
                "This value will be escaped to be compliant with all major browsers and used in url. Keep it empty to use the default name of the record."
            );
            this.previousSeoName = this.canEditUrl && this.data.seo_name;
            seoContext.seoName = this.previousSeoName;
            if (this.canEditUrl) {
                this.seoNameDefault = this.data.seo_name_default;
            }

            const storedDescription = this.canEditDescription
                ? this.data.website_meta_description
                : "";
            this.isDefaultLang = this.data.lang?.code === this.data.default_lang_code;
            seoContext.description = storedDescription || this.getMeta({ name: "description" });
            this.previewDescription = _t(
                "Your page description should be between 50 and 160 characters long."
            );
            this.defaultTitle = this.getMeta({ name: "default_title" }) || "";
            seoContext.defaultTitle = this.defaultTitle;
            // Prefill the title with the one used when none is set.
            seoContext.title = this.canEditTitle
                ? this.data.website_meta_title || this.defaultTitle
                : "";
            this.url = origin + decodedPathname + search + hash;
            seoContext.headingIssues = getHeadingIssues(
                this.pageDocumentElement.querySelector("main")
            );

            seoContext.metaImage =
                this.data.website_meta_og_img || this.getMeta({ property: "og:image" });
            this.previousMetaImage = seoContext.metaImage;

            this.pageImages = await this.getImages();
            this.socialPreviewDescription = _t(
                "The description will be generated by social media based on page content unless you specify one."
            );
            this.hasSocialDefaultImage = this.data.has_social_default_image;

            this.canEditKeywords = "website_meta_keywords" in this.data;
            if (this.canEditKeywords) {
                const keywords = this.data.website_meta_keywords
                    .split(",")
                    .map((el) => el.trim())
                    .filter(Boolean);
                // Duplicates may have been saved, but the list needs unique keys.
                seoContext.keywords = unique(keywords);
            } else {
                seoContext.keywords = [];
            }
            seoContext.generatedKeywords = [...seoContext.keywords];
            this.initialSeoState = JSON.stringify(this.getEditableSeoState());
        });
    }

    getEditableSeoState() {
        return {
            title: seoContext.title,
            description: seoContext.description,
            seoName: seoContext.seoName,
            metaImage: seoContext.metaImage,
            keywords: seoContext.keywords,
        };
    }

    /**
     * Whether saving would write anything: the page images, videos and broken
     * links are only written when the user changed them.
     */
    isDirty() {
        return (
            JSON.stringify(this.getEditableSeoState()) !== this.initialSeoState ||
            seoContext.altAttributes.some((img) => img.updated) ||
            seoContext.videoDescriptionAttributes.some((video) => video.updated) ||
            seoContext.brokenLinks.some(
                (link) => link.oldLink !== link.newLink || link.remove === true
            )
        );
    }

    openPageProperties() {
        const openPageProperties = () =>
            this.websiteCustomMenus.open({ xmlid: "website.menu_page_properties" });
        if (!this.isDirty()) {
            this.props.close();
            openPageProperties();
            return;
        }
        this.dialogs.add(ConfirmationDialog, {
            title: _t("Unsaved changes"),
            body: _t("You made changes to your page's SEO settings, do you want to save them?"),
            confirmLabel: _t("Save and go to Page Properties"),
            cancelLabel: _t("Go back"),
            confirm: async () => {
                await this.save();
                // Saving reloads the page, which closes every dialog: open the
                // properties once the page is loaded.
                const pageLoaded = Promise.withResolvers();
                this.website.isNavigatingToAnotherPage = pageLoaded;
                await pageLoaded.promise;
                await openPageProperties();
            },
            cancel: () => {},
        });
    }

    async waitForIframe() {
        await new Promise((resolve) => {
            const iframeEl = document.querySelector(
                ".o_iframe_container > iframe:not(.o_ignore_in_tour)"
            );
            if (!iframeEl || iframeEl.contentDocument?.readyState === "complete") {
                return resolve();
            }
            iframeEl.addEventListener("load", resolve, { once: true });
        });
    }

    get pageDocumentElement() {
        return this.website.pageDocument.documentElement;
    }

    async getImages() {
        const imageEls = this.pageDocumentElement.querySelectorAll("#wrap img");
        const imageSources = await Promise.all(
            Array.from(imageEls)
                .filter((img) => img.naturalHeight > 200 && img.naturalWidth > 200)
                .map(async (img) =>
                    (await getMimetype(img)) === "image/svg+xml" ? null : img.getAttribute("src")
                )
        );
        return [...new Set(imageSources.filter(Boolean))];
    }

    getMeta({ name, property }) {
        let query = "";
        if (name) {
            query = `meta[name="${name}"]`;
        }
        if (property) {
            query = `meta[property="${property}"]`;
        }
        const el = this.pageDocumentElement.querySelector(query);
        if (name === "keywords") {
            // Keywords might contain spaces which makes them fail the content
            // check. Trim the strings to prevent this from happening.
            const parsed = el && el.content.split(",").map((kw) => kw.trim());
            return parsed && parsed[0] ? [...new Set(parsed)] : [];
        }
        return el && el.content;
    }

    async save() {
        const data = {};
        if (this.canEditTitle) {
            // Keep the title empty while it is the default one, so that it
            // follows the default title if the latter changes.
            data.website_meta_title =
                seoContext.title === this.defaultTitle ? "" : seoContext.title;
        }
        if (this.canEditDescription) {
            data.website_meta_description = seoContext.description;
        }
        if (this.canEditKeywords) {
            data.website_meta_keywords = seoContext.keywords.join(",");
        }
        if (this.canEditUrl) {
            if (seoContext.seoName !== this.previousSeoName) {
                data.seo_name = seoContext.seoName;
            }
        }
        if (seoContext.metaImage !== this.previousMetaImage) {
            data.website_meta_og_img = seoContext.metaImage;
        }

        const currentLang = this.website.currentWebsite.metadata.lang;
        const defaultLang = this.data.default_lang_code;
        // Avoid using translated SEO fields as fallback/base values when the
        // default language is empty.
        for (const fieldName of [
            "website_meta_title",
            "website_meta_description",
            "website_meta_keywords",
        ]) {
            if (
                data[fieldName] &&
                currentLang !== defaultLang &&
                !this.data[`default_${fieldName}`]
            ) {
                data[fieldName] = {
                    [defaultLang]: "",
                    [currentLang]: data[fieldName],
                };
            }
        }

        Object.assign(data, await lcpMeasurement.measureLcpImages(this.website.pageDocument));

        await this.orm.write(this.object.model, [this.object.id], data, {
            context: {
                lang: currentLang,
                website_id: this.website.currentWebsite.id,
            },
        });

        const modifiedLinks = seoContext.brokenLinks.filter(
            (link) => link.oldLink !== link.newLink || link.remove === true
        );
        if (modifiedLinks.length) {
            await rpc("/website/update_broken_links", { links: modifiedLinks });
            // Only remember a replacement link once it is saved.
            const lastReplacedLink = modifiedLinks.findLast((link) => !link.remove);
            if (lastReplacedLink) {
                wUtils.setRecentlyUsedUrl(lastReplacedLink.newLink, this.website.currentWebsite.id);
            }
        }
        const rpcCalls = [];
        const updatedAlts = seoContext.altAttributes.filter((img) => img.updated);
        const updatedVideoDescriptions = seoContext.videoDescriptionAttributes.filter(
            (video) => video.updated
        );
        if (!this.isDefaultLang) {
            const translationsByRecord = {};
            for (const media of [...updatedAlts, ...updatedVideoDescriptions]) {
                const key = `${media.res_model}::${media.res_id}::${media.field}`;
                translationsByRecord[key] ??= {
                    model: media.res_model,
                    id: media.res_id,
                    fieldName: media.field,
                    translations: {},
                };
                const text = media.type === "video" ? media.description : media.alt;
                translationsByRecord[key].translations[media.source_sha] = (text || "").trim();
            }
            for (const record of Object.values(translationsByRecord)) {
                rpcCalls.push(
                    rpc("/website/field/translation/update", {
                        model: record.model,
                        record_id: [record.id],
                        field_name: record.fieldName,
                        translations: {
                            [currentLang]: record.translations,
                        },
                    })
                );
            }
        } else if (updatedAlts.length || updatedVideoDescriptions.length) {
            rpcCalls.push(
                rpc("/website/update_media_elements", {
                    elements: [...updatedAlts, ...updatedVideoDescriptions],
                })
            );
        }

        await Promise.all(rpcCalls);

        this.website.goToWebsite({
            path: this.url.replace(
                this.previousSeoName || this.seoNameDefault,
                seoContext.seoName || this.seoNameDefault
            ),
        });
    }
}
