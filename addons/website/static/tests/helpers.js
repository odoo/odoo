import { getFixture } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-mock";
import { getService, makeTestApp, onRpc } from "@web/../tests/web_test_helpers";
import { registry } from "@web/core/registry";
import { buildEditableInteractions } from "@website/core/website_edit_service";
import { setupInteractionWhiteList } from "@web/../tests/public/helpers";
import { Website } from "./mock_server/mock_models/website";
import { WebsitePage } from "./mock_server/mock_models/website_page";
import { WebsiteTrack, WebsiteVisitor } from "./mock_server/mock_models/website_visitor";

/**
 * Mocks `/website/get_suggested_links` with the given groups of links, ordered
 * like the server does: the recently used URL sent by the client first, when it
 * is one of the given links. Then, when only `/` is typed, the groups in order;
 * once the user types more, the shortest URLs first.
 *
 * @param {Object} groups `matching_pages`, `last_modified_pages`, `app_urls`
 * @param {Function} [callback] called with the params of each call
 */
export function mockSuggestedLinks(
    { matching_pages = [], last_modified_pages = [], app_urls = [] },
    callback
) {
    onRpc("/website/get_suggested_links", async (request) => {
        const { params } = await request.json();
        callback?.(params);
        const isRecent = (link) => link.value === params.recent_url;
        const allLinks = [...last_modified_pages, ...matching_pages, ...app_urls];
        const recentLink = allLinks.find(isRecent);
        const links = allLinks.filter((link) => !isRecent(link));
        if (params.needle.replaceAll("/", "")) {
            links.sort(
                (a, b) => a.value.length - b.value.length || (a.value < b.value ? -1 : 1)
            );
        }
        return { links: recentLink ? [recentLink, ...links] : links };
    });
}

export async function switchToEditMode(core) {
    core.stopInteractions();
    const activeInteractions = setupInteractionWhiteList.getWhiteList();
    const unmatchedInteractions = activeInteractions ? new Set(activeInteractions) : new Set();
    const builders = registry.category("public.interactions.edit").getEntries();
    for (const [key, builder] of builders) {
        if (activeInteractions && !activeInteractions.includes(key)) {
            builder.isAbstract = true;
        }
        unmatchedInteractions.delete(key);
    }
    if (unmatchedInteractions.size) {
        throw new Error(`White-listed Interaction does not exist: ${[...unmatchedInteractions]}.`);
    }
    const Interactions = builders.map((builder) => builder[1]);
    const editableInteractions = buildEditableInteractions(Interactions);
    core.activate(editableInteractions);
    await animationFrame();
}

/**
 * Sets up the website services with an empty page document and returns a
 * function giving the xmlids of the menus displayed by `website_custom_menus`
 * among `menuXmlids`, for a page whose `<html>` dataset is `dataset`.
 *
 * @param {string[]} menuXmlids
 * @returns {Promise<(dataset: Object) => string[]>}
 */
export async function setupWebsiteCustomMenus(menuXmlids) {
    await makeTestApp();
    const website = getService("website");
    const websiteCustomMenus = getService("website_custom_menus");
    await website.fetchUserGroups();
    await website.fetchWebsites();
    website.currentWebsiteId = 1;
    const iframeEl = document.createElement("iframe");
    iframeEl.hidden = true;
    getFixture().appendChild(iframeEl);
    const pageDocument = iframeEl.contentDocument;
    pageDocument.documentElement.lang = "en-US";
    const sections = menuXmlids.map((xmlid) => ({ xmlid, children: [], childrenTree: [] }));
    return (dataset) => {
        const htmlDataset = pageDocument.documentElement.dataset;
        for (const key of Object.keys(htmlDataset)) {
            delete htmlDataset[key];
        }
        Object.assign(htmlDataset, dataset);
        website.pageDocument = pageDocument;
        return websiteCustomMenus.addCustomMenus(sections).map((menu) => menu.xmlid);
    };
}

export const websiteModels = {
    Website,
    WebsitePage,
    WebsiteTrack,
    WebsiteVisitor,
};
