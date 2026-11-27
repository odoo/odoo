import { expirableStorage } from "@im_livechat/core/common/expirable_storage";
import { location } from "@web/core/browser/browser";

export const HISTORY_STORAGE_KEY = "im_livechat_history";
const HISTORY_LIMIT = 15;

/** @returns {string[]} the last pages visited, sent to the operator of a live chat. */
export function getPageHistory() {
    const data = expirableStorage.getItem(HISTORY_STORAGE_KEY);
    return data ? JSON.parse(data) : [];
}

/** Adds the current page to the pages visited. */
export function updatePageHistory() {
    const page = location.href.replace(/^.*\/\/[^/]+/, "");
    const urlHistory = getPageHistory();
    if (!urlHistory.includes(page)) {
        urlHistory.push(page);
        if (urlHistory.length > HISTORY_LIMIT) {
            urlHistory.shift();
        }
        expirableStorage.setItem(
            HISTORY_STORAGE_KEY,
            JSON.stringify(urlHistory),
            60 * 60 * 24 // kept for 1 day
        );
    }
}
