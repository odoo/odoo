import { location } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { KeepLast } from "@web/core/utils/concurrency";
import { redirect } from "@web/core/utils/urls";
import { Interaction } from "@web/public/interaction";

/**
 * Apply the filters of a website listing page without reloading it.
 *
 * Every control carries in `data-filter-url` the URL it leads to, built server
 * side, so no filter encoding lives here: fetch that URL and swap the regions
 * listed in `data-refresh-selectors`. The panel being one of them, its options
 * and counters are re-rendered against the new selection while it stays open.
 */
export class WebsiteFiltersOffcanvas extends Interaction {
    static selector = ".o_website_filters_offcanvas";

    dynamicContent = {
        "[data-filter-url]": {
            "t-on-click": (ev) => this.applyFilters(ev.currentTarget.dataset.filterUrl),
        },
        _window: {
            "t-on-popstate": this.onPopState,
        },
    };

    setup() {
        this.refreshSelectors = this.el.dataset.refreshSelectors
            .split(",")
            .map((selector) => selector.trim())
            .filter(Boolean);
        this.keepLast = new KeepLast();
    }

    onPopState(ev) {
        if (ev.state?.filterUrl) {
            this.applyFilters(ev.state.filterUrl, { pushHistory: false });
        }
    }

    async applyFilters(url, { pushHistory = true } = {}) {
        const loadingEl = this.el.querySelector(".offcanvas-body");
        loadingEl.classList.add("opacity-50", "pe-none");

        let response;
        let newDocument;
        try {
            const page = fetch(url).then(async (response) => {
                if (!response.ok) {
                    throw new Error(response.statusText);
                }
                return [
                    response,
                    new DOMParser().parseFromString(await response.text(), "text/html"),
                ];
            });
            // Only apply the last page requested, e.g. when going back twice quickly.
            [response, newDocument] = await this.waitFor(this.keepLast.add(page));
        } catch {
            redirect(url);
            return;
        }
        loadingEl.classList.remove("opacity-50", "pe-none");

        const regions = this.refreshSelectors
            .map((selector) => [
                document.querySelector(selector),
                newDocument.querySelector(selector),
            ])
            .filter(([currentEl, newEl]) => currentEl && newEl);

        const { scrollTop } = loadingEl;

        const interactions = this.services["public.interactions"];
        for (const [currentEl, newEl] of regions) {
            for (const el of currentEl === this.el ? [...currentEl.children] : [currentEl]) {
                interactions.stopInteractions(el);
            }
            currentEl.replaceChildren(...newEl.childNodes);
        }

        // The clicked section only matters to the server for this request.
        const pageUrl = new URL(response.url, location.href);
        pageUrl.searchParams.delete("pinned_section_id");
        if (pushHistory && pageUrl.href !== location.href) {
            if (!history.state?.filterUrl) {
                history.replaceState({ filterUrl: location.href }, "", location.href);
            }
            history.pushState({ filterUrl: pageUrl.href }, "", pageUrl.href);
        }

        for (const [currentEl] of regions) {
            interactions.startInteractions(currentEl);
        }

        this.el.querySelector(".offcanvas-body").scrollTop = scrollTop;
    }
}

registry
    .category("public.interactions")
    .add("website.website_filters_offcanvas", WebsiteFiltersOffcanvas);
