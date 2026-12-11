import { cookie as cookieManager } from "@web/core/browser/cookie";

export class EventBus extends EventTarget {
    trigger(name, payload) {
        this.dispatchEvent(new CustomEvent(name, { detail: payload }));
    }
}

export function getClosestLiEls(selector) {
    return Array.from(document.querySelectorAll(selector), (el) => el.closest("li"));
}

/**
 * Unhide elements that are hidden by default and that should be visible
 * according to the snippet visibility option.
 */
export function unhideConditionalElements() {
    // Create CSS rules in a dedicated style tag according to the snippet
    // visibility option's computed ones (saved as data attributes).
    const styleEl = document.createElement("style");
    styleEl.id = "conditional_visibility";
    document.head.appendChild(styleEl);
    const conditionalEls = document.querySelectorAll('[data-visibility="conditional"]');

    const desktopMegaMenuLiEls = getClosestLiEls(
        "header#top nav:not(.o_header_mobile) .o_mega_menu_toggle"
    );
    const mobileMegaMenuLiEls = getClosestLiEls(
        "header#top nav.o_header_mobile .o_mega_menu_toggle"
    );
    for (const conditionalEl of conditionalEls) {
        // For mega menu block, add conditional visibility to the navbar link
        if (conditionalEl.parentElement.classList.contains("o_mega_menu")) {
            const desktopMegaMenuLiEl = conditionalEl.closest("li");
            const index = desktopMegaMenuLiEls.indexOf(desktopMegaMenuLiEl);
            const mobileMegaMenuLiEl = mobileMegaMenuLiEls[index];

            const visibilityId = conditionalEl.dataset.visibilityId;
            desktopMegaMenuLiEl.dataset.visibilityId = visibilityId;
            mobileMegaMenuLiEl.dataset.visibilityId = visibilityId;
        }
        const selectors = conditionalEl.dataset.visibilitySelectors;
        styleEl.sheet.insertRule(`${selectors} { display: none !important; }`);
    }

    // Now remove the classes that makes them always invisible
    for (const conditionalEl of conditionalEls) {
        conditionalEl.classList.remove("o_conditional_hidden");
    }
}

/**
 * Hide the elements that are out of their visibility datetime range. The
 * server removes these elements from the HTML document, but not when branding
 * is active (edit mode or translation mode). In this case, this function hides
 * them.
 */
export function hideOutOfDatetimeRangeElements() {
    const conditionalEls = document.querySelectorAll('[data-visibility="conditional"]');
    const now = Math.floor(Date.now() / 1000);
    for (const conditionalEl of conditionalEls) {
        const visibleFrom = Number(conditionalEl.dataset.visibilityFrom) || null;
        const visibleUntil = Number(conditionalEl.dataset.visibilityUntil) || null;
        if ((visibleFrom && now < visibleFrom) || (visibleUntil && now >= visibleUntil)) {
            conditionalEl.classList.add("o_datetime_range_hidden");
        }
    }
}

export function setUtmsHtmlDataset() {
    const htmlEl = document.documentElement;
    const cookieNamesToDataNames = {
        utm_source: "utmSource",
        utm_medium: "utmMedium",
        utm_campaign: "utmCampaign",
    };
    for (const [name, dsName] of Object.entries(cookieNamesToDataNames)) {
        const cookie = cookieManager.get(`odoo_${name}`);
        if (cookie) {
            // Remove leading and trailing " and '
            htmlEl.dataset[dsName] = cookie.replace(/(^["']|["']$)/g, "");
        }
    }
}

/**
 * Performs a basic check to make sure a link's protocol is http(s), mainly to
 * deny `javascript:` URLs.
 *
 * @param {string} link
 * @returns {URL|""} URL if the protocol is http(s), empty string otherwise
 */
export function verifyHttpsUrl(link) {
    let url;
    try {
        url = new URL(link, window.location.href);
    } catch {
        // The link is not a valid URL.
        return "";
    }
    if (!/https?:/.test(url.protocol)) {
        return "";
    }
    return url;
}

/**
 * @param {string} href
 * @param {Object} [preview]
 * @param {boolean} [preview.draft] show the website's draft
 * @param {number|false} [preview.version] show this version of the website
 * @returns {string} `href` with the params of the given preview, the live
 *   website by default
 */
export function withPreviewParams(href, { draft = false, version = false } = {}) {
    const url = new URL(href, window.location.origin);
    url.searchParams.delete("draft_preview");
    url.searchParams.delete("website_version");
    if (version) {
        url.searchParams.set("website_version", version);
    } else if (draft) {
        url.searchParams.set("draft_preview", "1");
    }
    return url.origin === window.location.origin ? url.pathname + url.search + url.hash : url.href;
}

export function withDraftParam(href) {
    return withPreviewParams(href, { draft: true });
}

/**
 * Shows a page of the website in the given window, at its live state, at its
 * draft or at one of its versions. Only the path of `href` is used, so the
 * window cannot be sent out of the website.
 *
 * @param {Window} contentWindow
 * @param {Object} [options]
 * @param {string} [options.href] the page to show, the current one by default
 * @param {boolean} [options.isNewEntry] add an entry to the browser history
 * @param {boolean} [options.draft]
 * @param {number|false} [options.version]
 */
export function showPreview(
    contentWindow,
    { href = contentWindow.location.href, isNewEntry = false, ...preview } = {}
) {
    const url = new URL(withPreviewParams(href, preview), window.location.origin);
    const path = url.pathname + url.search + url.hash;
    const { location } = contentWindow;
    if (isNewEntry) {
        location.assign(path);
    } else if (url.hash && path === location.pathname + location.search + location.hash) {
        // replacing a URL by itself only scrolls to its anchor
        location.reload();
    } else {
        location.replace(path);
    }
}
