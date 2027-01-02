const LINK_CHECK_BASE_OPTIONS = {
    method: "GET",
    referrerPolicy: "no-referrer",
    credentials: "omit",
};
const LINK_CHECK_MANUAL_OPTIONS = { ...LINK_CHECK_BASE_OPTIONS, redirect: "manual" };
const LINK_CHECK_NO_CORS_OPTIONS = { ...LINK_CHECK_BASE_OPTIONS, mode: "no-cors" };

export class EventBus extends EventTarget {
    trigger(name, payload) {
        this.dispatchEvent(new CustomEvent(name, { detail: payload }));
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
 * @param {string} url
 * @param {Object} options options of `fetch`
 * @returns {Promise<string>} "ok", "error", "failed" or "external_redirect"
 */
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

/**
 * Request the given URL to tell whether it is broken.
 *
 * @param {string} url
 * @param {Object} [options]
 * @param {boolean} [options.useNoCorsFallback] retry without CORS, for the
 *     URLs of other origins
 * @returns {Promise<string>} "ok", or "error" / "failed" if the link is broken
 */
export const checkLinkStatus = async (url, { useNoCorsFallback = false } = {}) => {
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
