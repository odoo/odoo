import * as urlUtils from "@html_editor/utils/url";
import { rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";
import { UrlAutoComplete } from "@website/components/autocomplete_with_pages/url_autocomplete";

const RECENTLY_USED_URL = "website.recently_used_url";

/**
 * Return the website-specific localStorage key for the recently used URL.
 * Return null outside of the website editor, where there is no website.
 *
 * @param {number} [websiteId]
 * @returns {string|null}
 */
function getRecentlyUsedUrlKey(websiteId) {
    return websiteId ? `${RECENTLY_USED_URL}.${websiteId}` : null;
}

/**
 * Stores the URL that was just set on a link, a button or an image, so that it
 * can be suggested first the next time a URL has to be chosen.
 *
 * @param {string} url
 * @param {number} [websiteId]
 */
function setRecentlyUsedUrl(url, websiteId) {
    const key = getRecentlyUsedUrlKey(websiteId);
    // Only remember internal page URLs for a website, not anchors or external links.
    if (!key || !url.startsWith("/")) {
        return;
    }
    localStorage.setItem(key, url);
}

/**
 * Allows to load anchors from a page.
 *
 * @param {string} url
 * @param {Node} body the editable for which to recover anchors
 * @returns {Deferred<string[]>}
 */
function loadAnchors(url, body) {
    return new Promise(function (resolve, reject) {
        if (url === window.location.pathname || url[0] === "#") {
            resolve(body ? body.outerHTML : document.body.outerHTML);
        } else if (url.length && !url.startsWith("http")) {
            // TODO: Might be broken with ReplaceMedia (NBY) and LinkTools
            fetch(window.location.origin + url)
                .then((response) => response.text())
                .then((text) => {
                    const parser = new DOMParser();
                    const doc = parser.parseFromString(text, "text/html");
                    return doc.body;
                })
                .then(resolve, reject);
        } else {
            // avoid useless query
            resolve();
        }
    })
        .then(function (response) {
            const fragment = new DOMParser().parseFromString(response, "text/html");
            const anchorEls = fragment.querySelectorAll(
                `[id][data-anchor="true"], .modal[id][data-display="onClick"]`
            );
            const anchors = Array.from(anchorEls).map((el) => "#" + el.id);

            // Always suggest the top and the bottom of the page as internal link
            // anchor even if the header and the footer are not in the DOM. Indeed,
            // the "scrollTo" function handles the scroll towards those elements
            // even when they are not in the DOM.
            if (!anchors.includes("#top")) {
                anchors.unshift("#top");
            }
            if (!anchors.includes("#bottom")) {
                anchors.push("#bottom");
            }
            return anchors;
        })
        .catch((error) => {
            console.debug(error);
            return [];
        });
}

/**
 * Creates an Owl root for the given component using the provided app, mounts it
 * into a new container appended to the document body, and returns a cleanup
 * function that destroys the root and removes the container.
 *
 * @param {import("@odoo/owl").App} app
 * @param {typeof import("@odoo/owl").Component} ComponentClass the OWL component to mount
 * @param {Object} props
 * @returns {Function} cleanup function
 */
export function mountAutocompleteComponent(app, ComponentClass, props) {
    const container = document.createElement("div");
    container.classList.add("ui-widget", "ui-autocomplete", "ui-widget-content", "border-0");
    document.body.appendChild(container);

    const root = app.createRoot(ComponentClass, { props });
    root.mount(container);

    return () => {
        root.destroy();
        container.remove();
    };
}

/**
 * Allows the given input to propose existing website URLs.
 *
 * @param {import("@odoo/owl").App} app
 * @param {HTMLInputElement} input
 * @param {Object} [options]
 */
function autocompleteWithPages(app, input, options = {}) {
    return mountAutocompleteComponent(app, UrlAutoComplete, {
        options,
        loadOptionsSource,
        dropdownTarget: input,
    });
}

/**
 * Fetches autocomplete suggestions for the URL input.
 *
 * Depending on the entered term:
 * - If it starts with `#`, returns anchor suggestions found in the given DOM.
 * - If it starts with `http` or is empty, returns no suggestions to avoid
 *   unnecessary RPC calls.
 * - Otherwise, fetches suggested internal links from the backend via a single
 *   `/website/get_suggested_links` RPC and formats them as selectable items.
 *
 * The backend filters each group on the term. Items are returned in this
 * order:
 * 1. the recently used URL of the website, when it still exists and matches
 *    the term,
 * 2. matching pages from the five most recently modified website pages,
 * 3. the pages matching the term,
 * 4. the app urls.
 * The backend returns each URL once, with its most descriptive label.
 *
 * @param {string} term Current value of the URL input.
 * @param {HTMLElement} body Document body used to search for anchor targets.
 * @param {Function} onSelect
 *    Callback invoked when an autocomplete item is selected.
 * @param {number} [websiteId] Website of the recently used URL to suggest.
 * @returns {Promise<Array<Object>>} Array of autocomplete options objects.
 */
async function loadOptionsSource(term, body, onSelect, websiteId) {
    const makeItem = (item) => ({
        cssClass: "ui-autocomplete-item",
        label: item.label,
        onSelect: () => onSelect(item.value),
    });

    if (term[0] === "#") {
        const anchors = await loadAnchors(term, body);
        return anchors.map((anchor) => makeItem({ label: anchor, value: anchor }), this);
    } else if (term.startsWith("http") || term.length === 0) {
        // avoid useless call to /website/get_suggested_links
        return [];
    }

    const key = getRecentlyUsedUrlKey(websiteId);
    const { links } = await rpc("/website/get_suggested_links", {
        needle: term,
        limit: 15,
        recent_url: key ? localStorage.getItem(key) : null,
    });
    return links.map(makeItem);
}

export async function isImageFile(file) {
    const header = new Uint8Array(await file.slice(0, 512).arrayBuffer());
    const start = String.fromCharCode(...header);
    return (
        start.startsWith("\x89PNG") ||
        start.startsWith("\xff\xd8\xff") ||
        start.startsWith("GIF8") ||
        (start.startsWith("RIFF") && start.slice(8, 12) === "WEBP") ||
        /<svg[\s>]/i.test(start)
    );
}

/**
 * Converts a base64 SVG into a base64 PNG.
 *
 * @param {string|HTMLImageElement} src - an URL to a SVG or a *loaded* image
 *      with such an URL. This allows the call to potentially be a bit more
 *      efficient in that second case.
 * @returns {Promise<string>} a base64 PNG (as result of a Promise)
 */
export async function svgToPNG(src) {
    return _exportToPNG(src, "svg+xml");
}

/**
 * Converts a base64 WEBP into a base64 PNG.
 *
 * @param {string|HTMLImageElement} src - an URL to a WEBP or a *loaded* image
 *     with such an URL. This allows the call to potentially be a bit more
 *     efficient in that second case.
 * @returns {Promise<string>} a base64 PNG (as result of a Promise)
 */
export async function webpToPNG(src) {
    return _exportToPNG(src, "webp");
}

/**
 * Converts a formatted base64 image into a base64 PNG.
 *
 * @private
 * @param {string|HTMLImageElement} src - an URL to a image or a *loaded* image
 *     with such an URL. This allows the call to potentially be a bit more
 *     efficient in that second case.
 * @param {string} format - the format of the image
 * @returns {Promise<string>} a base64 PNG (as result of a Promise)
 */
async function _exportToPNG(src, format) {
    function checkImg(imgEl) {
        // Firefox does not support drawing SVG to canvas unless it has width
        // and height attributes set on the root <svg>.
        return imgEl.naturalHeight !== 0;
    }
    function toPNGViaCanvas(imgEl) {
        const canvas = document.createElement("canvas");
        canvas.width = imgEl.width;
        canvas.height = imgEl.height;
        canvas.getContext("2d").drawImage(imgEl, 0, 0);
        return canvas.toDataURL("image/png");
    }

    // In case we receive a loaded image and that this image is not problematic,
    // we can convert it to PNG directly.
    if (src instanceof HTMLImageElement) {
        const loadedImgEl = src;
        if (checkImg(loadedImgEl)) {
            return toPNGViaCanvas(loadedImgEl);
        }
        src = loadedImgEl.src;
    }

    // At this point, we either did not receive a loaded image or the received
    // loaded image is problematic => we have to do some asynchronous code.
    return new Promise((resolve) => {
        const imgEl = new Image();
        imgEl.onload = () => {
            if (format !== "svg+xml" || checkImg(imgEl)) {
                resolve(imgEl);
                return;
            }

            // Set arbitrary height on image and attach it to the DOM to force
            // width computation.
            imgEl.height = 1000;
            imgEl.style.opacity = 0;
            document.body.appendChild(imgEl);

            const request = new XMLHttpRequest();
            request.open("GET", imgEl.src, true);
            request.onload = () => {
                // Convert the data URI to a SVG element
                const parser = new DOMParser();
                const result = parser.parseFromString(request.responseText, "text/xml");
                const svgEl = result.getElementsByTagName("svg")[0];

                // Add the attributes Firefox needs and remove the image from
                // the DOM.
                svgEl.setAttribute("width", imgEl.width);
                svgEl.setAttribute("height", imgEl.height);
                imgEl.remove();

                // Convert the SVG element to a data URI
                const svg64 = btoa(new XMLSerializer().serializeToString(svgEl));
                const finalImg = new Image();
                finalImg.onload = () => {
                    resolve(finalImg);
                };
                finalImg.src = `data:image/svg+xml;base64,${svg64}`;
            };
            request.send();
        };
        imgEl.src = src;
    }).then((loadedImgEl) => toPNGViaCanvas(loadedImgEl));
}

/**
 * Generates a Google Maps URL based on the given parameter.
 *
 * @param {DOMStringMap} dataset
 * @returns {string} a Google Maps URL
 */
export function generateGMapLink(dataset) {
    return (
        "https://maps.google.com/maps?q=" +
        encodeURIComponent(dataset.mapAddress) +
        "&t=" +
        encodeURIComponent(dataset.mapType) +
        "&z=" +
        encodeURIComponent(dataset.mapZoom) +
        "&ie=UTF8&iwloc=&output=embed"
    );
}

/**
 * Returns the name or the id of the Facebook page targeted by the given link.
 *
 * @param {string} url
 * @returns {string|undefined}
 */
export function getFacebookPageId(url) {
    // Patterns matched by the regex (all relate to existing pages,
    // in spite of the URLs containing "profile.php" or "people"):
    // - https://www.facebook.com/<pagewithaname>
    // - http://www.facebook.com/<page.with.a.name>
    // - www.facebook.com/<fbid>
    // - facebook.com/profile.php?id=<fbid>
    // - www.facebook.com/<name>-<fbid>  - NB: the name doesn't matter
    // - www.fb.com/people/<name>/<fbid>  - same
    // - m.facebook.com/p/<name>-<fbid>  - same
    // The regex is kept as a huge one-liner for performance as it is
    // compiled once on script load. The only way to split it on several
    // lines is with the RegExp constructor, which is compiled on runtime.
    const match = url
        .trim()
        .match(
            /^(https?:\/\/)?((www\.)?(fb|facebook)|(m\.)?facebook)\.com\/(((profile\.php\?id=|people\/([^/?#]+\/)?|(p\/)?[^/?#]+-)(?<id>[0-9]{12,16}))|(?<nameid>[\w.]+))($|[/?# ])/
        );
    return match?.groups.nameid || match?.groups.id;
}

/**
 * Returns the parsed data coming from the data-for element for the given form.
 *
 * @param {string} formId
 * @param {HTMLElement} parentEl
 * @returns {Object|undefined} the parsed data
 */
export function getParsedDataFor(formId, parentEl) {
    const dataForEl = parentEl.querySelector(`[data-for='${formId}']`);
    if (!dataForEl) {
        return;
    }
    return JSON.parse(
        dataForEl.dataset.values
            // replaces `True` by `true` if they are after `,` or `:` or `[`
            .replace(/([,:[]\s*)True/g, "$1true")
            // replaces `False` and `None` by `""` if they are after `,` or `:` or `[`
            .replace(/([,:[]\s*)(False|None)/g, '$1""')
            // replaces the `'` by `"` if they are before `,` or `:` or `]` or `}`
            .replace(/'(\s*[,:\]}])/g, '"$1')
            // replaces the `'` by `"` if they are after `{` or `[` or `,` or `:`
            .replace(/([{[:,]\s*)'/g, '$1"')
    );
}

/**
 * Deep clones children or parses a string into elements, with or without
 * <script> elements.
 *
 * @param {DocumentFragment|HTMLElement|String} content
 * @param {Boolean} [keepScripts=false] - whether to keep script tags or not.
 * @returns {DocumentFragment}
 */
export function cloneContentEls(content, keepScripts = false) {
    let copyFragment;
    if (typeof content === "string") {
        copyFragment = new Range().createContextualFragment(content);
    } else {
        copyFragment = new DocumentFragment();
        const els = [...content.children].map((el) => el.cloneNode(true));
        copyFragment.append(...els);
    }
    if (!keepScripts) {
        copyFragment.querySelectorAll("script").forEach((scriptEl) => scriptEl.remove());
    }
    return copyFragment;
}

/**
 * Converts a string into a URL-friendly slug.
 *
 * @param {string} value - The string to slugify.
 * @returns {string} The slugified string.
 */
export function slugify(value) {
    // `NFKC` as in `http_routing` python `slugify()`
    return !value
        ? ""
        : value
              .trim()
              .normalize("NFKC")
              .toLowerCase()
              .replace(/[\p{P}\s]+/gu, "-") // Replace punctuation and spaces with hyphens
              .replace(/[^\p{L}\p{M}\p{N}\w-]+/gu, "") // Remove all non-unicode-word chars
              .replace(/^-+|-+$/g, ""); // Remove leading and trailing hyphens
}

patch(urlUtils, {
    isAbsoluteURLInCurrentDomain(url, env = null) {
        const res = super.isAbsoluteURLInCurrentDomain(url, env);
        if (res) {
            return true;
        }

        const w = env?.services.website.currentWebsite;
        if (!w) {
            return false;
        }

        // Make sure that while being on abc.odoo.com, if you edit a link and
        // enter an absolute URL using your real domain, it is still considered
        // to be added as relative, preferably.
        // In the past, you could not edit your website from abc.odoo.com if you
        // properly configured your real domain already.
        let origin;
        try {
            // Needed: "http:" would crash
            origin = new URL(url, window.location.origin).origin;
        } catch {
            return false;
        }
        return `${origin}/`.startsWith(w.domain);
    },
});

export default {
    loadAnchors: loadAnchors,
    autocompleteWithPages: autocompleteWithPages,
    loadOptionsSource: loadOptionsSource,
    setRecentlyUsedUrl: setRecentlyUsedUrl,
    svgToPNG: svgToPNG,
    webpToPNG: webpToPNG,
    generateGMapLink: generateGMapLink,
    slugify: slugify,
};
