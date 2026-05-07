import { DynamicSnippet } from "@website/snippets/s_dynamic_snippet/dynamic_snippet";
import { registry } from "@web/core/registry";

import { utils as uiUtils } from "@web/core/ui/ui_utils";

export class DynamicSnippetCarousel extends DynamicSnippet {
    static selector = ".s_dynamic_snippet_carousel";
    static CHUNK_SIZE = 16;
    dynamicContent = {
        ...this.dynamicContent,
        _root: {
            ...this.dynamicContent._root,
            "t-on-slide.bs.carousel.capture": this.onSlide,
            "t-on-slid.bs.carousel": this.onSlid,
        },
        ".carousel-control-prev": {
            "t-att-class": () => ({ invisible: this.hidePrev }),
        },
        ".dynamic_snippet_template > .carousel > .carousel-inner": {
            "t-att-class": () => ({ invisible: this.isWaitingForRecords() }),
        },
        ".s_dynamic_content_holder": {
            "t-att-class": () => ({ "d-none": !this.isWaitingForRecords() }),
        },
    };

    setup() {
        super.setup();
        this.templateKey = "website.s_dynamic_snippet.carousel";
        this.totalToFetch = parseInt(this.el.dataset.numberOfRecords) || 0;
        this.hasMore = false;
        this.fetchedData = [];
        this.isLoading = false;
        this.scrollMode = this.el.classList.contains("o_carousel_multi_items") ? "single" : "all";
    }

    /**
     * @returns {number} The index of the current active slide.
     */
    getActiveSlideIndex() {
        const slideEls = this.carouselEl.querySelectorAll(".carousel-item");
        return [...slideEls].findIndex((slide) => slide.classList.contains("active"));
    }

    /**
     * @returns {boolean} Whether the "Previous" navigation button is hidden.
     */
    get hidePrev() {
        return this.hasMore && this.index === 0;
    }

    /**
     * @returns {number} The number of slides left before the last loaded
     * records are shown.
     */
    getSlidesLeft() {
        if (this.scrollMode === "single") {
            return this.fetchedData.length - this.recordsPerSlide - this.index;
        }
        return (
            this.carouselEl.querySelectorAll(".carousel-item").length -
            this.getActiveSlideIndex() -
            1
        );
    }

    /**
     * @returns {boolean} Whether the last loaded records are reached while the
     * next ones are still being fetched.
     */
    isWaitingForRecords() {
        return this.isLoading && this.getSlidesLeft() === 0;
    }

    /**
     * @param {Event} ev A Bootstrap Carousel event.
     * @returns {boolean} Whether the carousel slides to the next records.
     */
    isSlidingNext(ev) {
        const isRTL = !!this.el.closest(".o_rtl, [dir='rtl']");
        return ev.direction === (isRTL ? "right" : "left");
    }

    /**
     * Loads the next batch of records if the last loaded ones are close.
     */
    async loadMore() {
        if (!this.hasMore || this.isLoading || this.getSlidesLeft() > 1) {
            return;
        }
        this.isLoading = true;
        this.updateContent();
        try {
            await this.fetchData();
            this.prepareContent();
            this.appendContent();
        } finally {
            this.isLoading = false;
        }
    }

    /**
     * Handles the 'slide' event of the carousel. Called *before* a slide
     * transition.
     *
     * @param {Event} ev The Bootstrap Carousel slide event.
     */
    async onSlide(ev) {
        const isNext = this.isSlidingNext(ev);
        if (isNext ? this.hasMore && this.getSlidesLeft() === 0 : this.hidePrev) {
            ev.preventDefault();
            ev.stopPropagation();
            if (isNext) {
                await this.waitFor(this.loadMore());
            }
        }
    }

    /**
     * Handles the 'slid' event of the carousel. Called *after* a slide
     * transition.
     *
     * @param {Event} ev The Bootstrap Carousel slid event.
     */
    async onSlid(ev) {
        this.index += this.isSlidingNext(ev) ? 1 : -1;
        await this.waitFor(this.loadMore());
    }

    /**
     * @override
     *
     * Fetches the next batch of records and accumulates them into
     * `this.fetchedData`.
     */
    async fetchData() {
        await super.fetchData();
        this.fetchedData.push(...this.data);
        this.hasMore =
            this.fetchedData.length < this.totalToFetch && this.data.length === this.limit;
        this.data = this.fetchedData;
    }

    /**
     * @override
     */
    getRpcParameters() {
        const offset = this.fetchedData.length;
        this.limit = Math.min(DynamicSnippetCarousel.CHUNK_SIZE, this.totalToFetch - offset);
        return {
            ...super.getRpcParameters(),
            limit: this.limit,
            offset,
        };
    }

    /**
     * @override
     *
     * Re-initializes carousel state after the DOM is replaced.
     *
     * The parent's renderContent() removes the old carousel element, so we
     * re-query carouselEl and create a new Bootstrap Carousel instance. The
     * index is reset since the first slide becomes visible after re-render.
     */
    renderContent() {
        super.renderContent();
        this.carouselEl = this.el.querySelector(".carousel");
        if (!this.carouselEl) {
            return;
        }
        this.index = 0;
        this.lastSlideEl = this.carouselEl.querySelector(".carousel-item:last-child");
        this.recordsPerSlide = parseInt(
            this.carouselEl.style.getPropertyValue("--o-carousel-chunk-size")
        );
    }

    /**
     * Adds the slides of the new batch after the last loaded slide.
     */
    appendContent() {
        const templateAreaEl = this.el.querySelector(".dynamic_snippet_template");
        const oldInnerEl = templateAreaEl.querySelector(".carousel-inner");
        const newSlideEls = [...this.renderedContentNode.querySelector(".carousel-inner").children];
        this.lastSlideEl.after(...newSlideEls.slice(oldInnerEl.childElementCount));
        this.lastSlideEl = newSlideEls.at(-1);
        this.services["public.interactions"].startInteractions(templateAreaEl);
    }

    /**
     * @override
     */
    getQWebRenderOptions() {
        const renderOptions = super.getQWebRenderOptions(...arguments);
        const isSingleScroll = this.el.classList.contains("o_carousel_multi_items");
        const scrollMode =
            isSingleScroll && renderOptions.data.length > renderOptions.chunkSize
                ? "single"
                : "all";
        const rowPerSlide = parseInt(uiUtils.isSmall() ? 1 : this.el.dataset.rowPerSlide || 1);
        if (this.hasMore) {
            const slideSize = (isSingleScroll ? 1 : renderOptions.chunkSize) * rowPerSlide;
            const { data } = renderOptions;
            renderOptions.data = data.slice(0, data.length - (data.length % slideSize));
        }
        return Object.assign(renderOptions, {
            hidePrev: this.hasMore,
            interval: parseInt(this.el.dataset.carouselInterval),
            rowPerSlide: rowPerSlide,
            scrollMode: scrollMode,
        });
    }
}

registry
    .category("public.interactions")
    .add("website.dynamic_snippet_carousel", DynamicSnippetCarousel);
