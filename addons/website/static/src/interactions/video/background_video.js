import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";

import { uniqueId } from "@web/core/utils/functions";
import { setupAutoplay, triggerAutoplay } from "@website/utils/videos";
import { verifyHttpsUrl } from "@website/utils/misc";

export class BackgroundVideo extends Interaction {
    static selector = ".o_background_video";
    dynamicSelectors = {
        ...this.dynamicSelectors,
        _dropdown: () => this.el.closest(".dropdown-menu")?.parentElement,
        _modal: () => this.el.closest("modal"),
    };
    dynamicContent = {
        _document: {
            // We don't add the optional cookies warning for background videos
            // so that the fallback message doesn't appear behind the content.
            "t-on-optionalCookiesAccepted.once": () => {
                if (this.iframeEl) {
                    this.iframeEl.src = this.videoSrc;
                }
            },
        },
        _window: {
            "t-on-resize": this.throttled(this.adjustIframe),
        },
        _dropdown: {
            "t-on-shown.bs.dropdown": this.throttled(this.adjustIframe),
        },
        _modal: {
            "t-on-show.bs.modal": () => (this.hideVideoContainer = true),
            "t-on-shown.bs.modal": () => (this.hideVideoContainer = false),
        },
        ".o_bg_video_container": {
            "t-att-class": () => ({
                "d-none": this.hideVideoContainer,
            }),
        },
    };

    setup() {
        this.hideVideoContainer = false;
        this.videoSrc = this.getVideoSrc();
        this.iframeID = uniqueId("o_bg_video_iframe_");
        this.iframeEl = null;
        this.bgVideoContainer = null;
    }

    start() {
        if (!this.videoSrc) {
            return;
        }
        const promise = setupAutoplay(this.videoSrc, !!this.el.dataset.needCookiesApproval);
        if (promise) {
            this.waitFor(promise).then(this.protectSyncAfterAsync(this.appendBgVideo));
        }
        this.__adjustIframe = this.throttled(this.adjustIframe);
        const resizeObserver = new ResizeObserver(this.__adjustIframe.bind(this));
        // A change in an element padding does not trigger the resizeObserver so
        // both inner and outer element are observed for any resizing.
        resizeObserver.observe(this.el.parentElement);
        resizeObserver.observe(this.el);
    }

    /**
     * Returns the source of the video, fixing the saved source of Vimeo
     * background videos added while their embed URL was badly built:
     * - the privacy hash of unlisted videos was kept in the path (e.g.
     *   `/video/<id>/<hash>`), which Vimeo does not accept, instead of the `h`
     *   parameter;
     * - the parameters ensuring that videos do not track visitors and do not
     *   pause each other (background videos always autoplay) were missing.
     *
     * @returns {string}
     */
    getVideoSrc() {
        const src = this.el.dataset.bgVideoSrc;
        if (!src) {
            return "";
        }
        const verifiedUrl = verifyHttpsUrl(src);
        if (!verifiedUrl) {
            return "";
        }
        if (!/^(https?:)?\/\/player\.vimeo\.com\//.test(src)) {
            return verifiedUrl.href;
        }
        const url = new URL(src, window.location.href);
        const [, videoId, hash] = url.pathname.match(/^\/video\/([^/]+)\/([^/]+)\/?$/) || [];
        if (hash) {
            url.pathname = `/video/${videoId}`;
            url.searchParams.set("h", hash);
        }
        url.searchParams.set("dnt", "1");
        url.searchParams.set("autopause", "0");
        return url.href;
    }

    adjustIframe() {
        if (!this.iframeEl) {
            return;
        }

        this.iframeEl.classList.remove("show");

        const wrapperWidth = this.el.clientWidth;
        const wrapperHeight = this.el.clientHeight;
        const relativeRatio = wrapperWidth / wrapperHeight / (16 / 9);

        if (this.el.closest(".s_ecomm_categories_showcase_block")) {
            // Chrome-only: percentage sizing makes the video in "Categories
            // Showcase" snippet jitter on hover, so force pixel values while
            // keeping the ratio.
            const iframeHeight = Math.round(
                relativeRatio >= 1 ? wrapperWidth * (9 / 16) : wrapperHeight
            );
            const iframeWidth = Math.round(
                relativeRatio >= 1 ? wrapperWidth : wrapperHeight * (16 / 9)
            );
            this.iframeEl.style.height = `${iframeHeight}px`;
            this.iframeEl.style.width = `${iframeWidth}px`;
        } else if (relativeRatio >= 1.0) {
            this.iframeEl.style.width = "100%";
            this.iframeEl.style.height = relativeRatio * 100 + "%";
            this.iframeEl.style.insetInlineStart = "0";
            this.iframeEl.style.insetBlockStart = (-(relativeRatio - 1.0) / 2) * 100 + "%";
        } else {
            this.iframeEl.style.width = (1 / relativeRatio) * 100 + "%";
            this.iframeEl.style.height = "100%";
            this.iframeEl.style.insetInlineStart = (-(1 / relativeRatio - 1.0) / 2) * 100 + "%";
            this.iframeEl.style.insetBlockStart = "0";
        }

        void this.iframeEl.offsetWidth; // Force style addition
        this.iframeEl.classList.add("show");
    }

    appendBgVideo() {
        const allowedCookies = !this.el.dataset.needCookiesApproval;

        const oldContainer =
            this.bgVideoContainer || this.el.querySelector(":scope > .o_bg_video_container");
        oldContainer?.remove();

        this.renderAt(
            "website.background.video",
            {
                videoSrc: allowedCookies ? this.videoSrc : "about:blank",
                iframeID: this.iframeID,
            },
            this.el,
            "afterbegin"
        );

        this.bgVideoContainer = this.el.querySelector(":scope > .o_bg_video_container");
        this.iframeEl = this.bgVideoContainer.querySelector(".o_bg_video_iframe");
        this.addListener(
            this.iframeEl,
            "load",
            () => {
                this.bgVideoContainer.querySelector(".o_bg_video_loading")?.remove();
                // When there is a "slide in (left or right) animation" element,
                // we need to adjust the iframe size once it has been loaded,
                // otherwise an horizontal scrollbar may appear.
                this.adjustIframe();
            },
            { once: true }
        );

        this.adjustIframe();
        triggerAutoplay(this.iframeEl);
    }
}

registry.category("public.interactions").add("website.background_video", BackgroundVideo);

registry.category("public.interactions.edit").add("website.background_video", {
    Interaction: BackgroundVideo,
});
