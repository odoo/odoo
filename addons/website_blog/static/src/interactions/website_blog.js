import { scrollFixedOffset, scrollTo } from "@html_builder/utils/scrolling";
import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { location } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { addLoadingEffect } from "@web/core/utils/ui";
import { verifyHttpsUrl } from "@website/utils/misc";
import { BlogNavSheet } from "./components/blog_nav_sheet";

export class WebsiteBlog extends Interaction {
    static selector = ".website_blog";
    dynamicContent = {
        _window: {
            "t-on-pageshow": this.onPageShow,
        },
        _body: {
            "t-att-style": () => ({
                overflow: this.loadingNextPage ? "hidden" : undefined,
            }),
        },
        ".o_wblog_sheet_trigger": {
            "t-on-click": this.onBlogSheetTriggerClick,
        },
        ".o_wblog_next_button": {
            "t-on-click.prevent": this.onNextBlogClick,
        },
        ".o_twitter, .o_facebook, .o_linkedin, .o_google, .o_twitter_complete, .o_facebook_complete, .o_linkedin_complete, .o_google_complete":
            {
                "t-on-click.prevent": this.onShareArticleClick,
            },
        ".o_sticky_reactive": {
            "t-att-style": () => ({
                top: `${this.position || this.defaultPosition}px`,
                transition: "top 0.2s",
            }),
        },
    };

    setup() {
        this.defaultPosition = this._isCompactListOrSplitGridView() ? 0 : 16;
        // The sidebar becomes sticky once the scroll reaches the table of
        // content.
        if (this._hasBlogTableOfContent()) {
            const blogToCEl = this.el.querySelector("#o_wblog_post_sidebar .o_wblog_toc");
            this.defaultPosition -= blogToCEl.offsetTop;
        }
        this.position = this.defaultPosition;
        this.loadingNextPage = false;
    }

    start() {
        this._adaptToHeaderChange();
        this.registerCleanup(
            this.services.website_menus.registerCallback(this._adaptToHeaderChange.bind(this))
        );
    }

    onBlogSheetTriggerClick() {
        const navEl = this.el.querySelector(".o_wblog_category");
        const blogs = [...navEl.querySelectorAll("a")].map((a) => ({
            name: a.textContent.trim(),
            href: a.getAttribute("href"),
            active: a.classList.contains("active"),
        }));
        this.services.bottom_sheet.add(this.el, BlogNavSheet, { blogs });
    }

    /**
     * @param {MouseEvent} ev
     */
    async onNextBlogClick(ev) {
        this.removeLoadingEffect = addLoadingEffect(ev.currentTarget);
        const blogNextContainerEl = ev.currentTarget.closest("#o_wblog_next_container");
        const nextInfo = blogNextContainerEl.querySelector("#o_wblog_next_post_info").dataset;
        const recordCoverContainerEl = blogNextContainerEl.querySelector(
            ".o_record_cover_container"
        );
        const classes = nextInfo.size.split(" ");
        recordCoverContainerEl.classList.add(...classes, nextInfo.textContent);
        blogNextContainerEl
            .querySelectorAll(".o_wblog_toggle")
            .forEach((el) => el.classList.toggle("d-none"));
        // Appending a placeholder so that the cover can scroll to the top of the
        // screen, regardless of its height.
        this.nextPlaceholderEl = document.createElement("div");
        this.nextPlaceholderEl.style.minHeight = "100vh";
        this.insert(
            this.nextPlaceholderEl,
            this.el.querySelector("#o_wblog_next_container"),
            "beforeend"
        );
        const nextUrl = verifyHttpsUrl(nextInfo.url);
        await this.forumScrollAction(blogNextContainerEl, 300, () => (location.href = nextUrl));
    }

    /**
     * @param {MouseEvent} ev
     */
    onShareArticleClick(ev) {
        let url = "";
        const blogPostTitle = document.querySelector(".o_wblog_post_name").textContent || "";
        const articleURL = location.href;
        if (ev.currentTarget.classList.contains("o_twitter")) {
            const tweetText = _t("Amazing blog article: %(title)s! Check it live: %(url)s", {
                title: blogPostTitle,
                url: articleURL,
            });
            url =
                "https://twitter.com/intent/tweet?tw_p=tweetbutton&text=" +
                encodeURIComponent(tweetText);
        } else if (ev.currentTarget.classList.contains("o_facebook")) {
            url = "https://www.facebook.com/sharer/sharer.php?u=" + encodeURIComponent(articleURL);
        } else if (ev.currentTarget.classList.contains("o_linkedin")) {
            url =
                "https://www.linkedin.com/sharing/share-offsite/?url=" +
                encodeURIComponent(articleURL);
        }
        window.open(url, "", "menubar=no, width=500, height=400");
    }

    /**
     * Unfreezes the page when it is restored from the back/forward cache.
     *
     * @param {PageTransitionEvent} ev
     */
    onPageShow(ev) {
        if (!ev.persisted) {
            return;
        }
        this.loadingNextPage = false;
        this.removeLoadingEffect?.();
        this.removeLoadingEffect = undefined;
        this.nextPlaceholderEl?.remove();
    }

    /**
     * @param {HTMLElement} el - the element we are scrolling to
     * @param {Integer} duration - scroll animation duration
     * @param {Function} callback - to be executed after the scroll is performed
     */
    async forumScrollAction(el, duration, callback) {
        await this.waitFor(scrollTo(el, { duration }));
        this.loadingNextPage = true;
        callback();
    }

    //--------------------------------------------------------------------------
    // Private
    //--------------------------------------------------------------------------

    /**
     * @private
     */
    _adaptToHeaderChange() {
        const position = this.defaultPosition + scrollFixedOffset(this.el.ownerDocument);
        if (this.position !== position) {
            this.position = position;
            this.el.style.setProperty("--wblog-sticky-top", `${position}px`);
            this.updateContent();
        }
    }

    /**
     * Checks if the layout is "Compact" list view or "Split" grid view (which
     * require zero top default position).
     * (by looking for specific elements that are only present in these views)
     *
     * @private
     * @returns {boolean}
     */
    _isCompactListOrSplitGridView() {
        return (
            !!this.el.querySelector(".o_wblog_compact_list_month_header") ||
            !!this.el.querySelector(".o_wblog_split_grid_view_container")
        );
    }

    /**
     * Checks if we are in a blog post with the table of content enabled in the
     * sidebar.
     *
     * @private
     * @returns {boolean}
     */
    _hasBlogTableOfContent() {
        return !!this.el.querySelector("#o_wblog_post_sidebar .o_wblog_toc");
    }
}

registry.category("public.interactions").add("website_blog.website_blog", WebsiteBlog);
