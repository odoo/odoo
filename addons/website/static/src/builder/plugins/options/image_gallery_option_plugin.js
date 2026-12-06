import { registry } from "@web/core/registry";
import { Plugin, shared } from "@html_editor/plugin";
import { loadImageInfo } from "@html_editor/utils/image_processing";
import { updateCarouselIndicators } from "../carousel_option_plugin";
import { BuilderAction } from "@html_builder/core/builder_action";
import { hasMediaOnly, isMediaElement } from "@html_editor/utils/dom_info";
import { selectElements } from "@html_editor/utils/dom_traversal";
import { forwardToThumbnail } from "@html_builder/utils/utils_css";
import { ClassAction } from "@html_builder/core/core_builder_action_plugin";
import { uuid } from "@web/core/utils/strings";
import { _t } from "@web/core/l10n/translation";

const galleryMediaSelector =
    ":is(img, a.o_link_readonly, span.oi.object-fit-cover, div.media_iframe_video):not(.o_carousel_controllers *)";

// Protect the last media and the columns containing all media (grid or float
// mode), so that the gallery cannot be emptied.
function containsAllGalleryMedia(node) {
    const galleryEl = node.closest?.(".s_image_gallery");
    if (!galleryEl || node === galleryEl) {
        return false;
    }
    const mediaEls = [...galleryEl.querySelectorAll(galleryMediaSelector)];
    return mediaEls.length > 0 && mediaEls.every((mediaEl) => node.contains(mediaEl));
}

export class ImageGalleryOptionPlugin extends Plugin {
    static id = "imageGalleryOption";
    static dependencies = [
        "media",
        "dom",
        "history",
        "operation",
        "selection",
        "builderOptions",
        "imagePostProcess",
        "websiteBridge",
    ];
    static shared = shared([
        "processImages",
        "getMode",
        "setImages",
        "restoreSelection",
        "getColumns",
    ]);
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        builder_actions: {
            AddImageAction,
            SetImageGalleryLayoutAction,
            SetImageGalleryColumnsAction,
            IndicatorsStyleClassAction,
            UpdateGalleryControllersOrderAction,
        },
        remove_disabled_reason_providers: (el) => {
            if (containsAllGalleryMedia(el)) {
                return _t("You cannot remove the last element. Replace it instead.");
            }
        },
        // Also blocks the keyboard (Delete, Backspace, cut), while letting the
        // media go with the whole gallery.
        properties: { predicate: containsAllGalleryMedia, removable: "cascade" },
        gallery_items_providers: this.getGalleryItems.bind(this),
        reorder_items_processors: this.reorderGalleryItems.bind(this),
        on_will_remove_handlers: this.onWillRemove.bind(this),
        on_removed_handlers: this.onRemoved.bind(this),
        clean_for_save_processors: this.cleanForSave.bind(this),
        on_media_replaced_handlers: ({ newMediaEl }) => this.updateCarouselThumbnail(newMediaEl),
        on_image_updated_handlers: ({ imageEl }) => this.updateCarouselThumbnail(imageEl),
        on_image_saved_handlers: ({ imageEl }) => this.updateCarouselThumbnail(imageEl),
        on_snippet_dropped_handlers: ({ snippetEl }) => {
            const carousels = snippetEl.querySelectorAll(".s_image_gallery .carousel");
            this.addCarouselListener(carousels);
            this.addUniqueIds(carousels);
        },
        on_cloned_handlers: ({ cloneEl }) => {
            const carousels = cloneEl.querySelectorAll(".s_image_gallery .carousel");
            this.addUniqueIds(carousels);
        },
        // Make sure s_image_gallery elements are not editable, while keeping
        // the media they contain editable (+ compatibility with older
        // versions).
        content_editable_providers: this.getContentEditableEls.bind(this),
        content_not_editable_providers: this.getContentNotEditableEls.bind(this),
        dropzone_selectors: {
            selector: ".s_image_gallery .row > div",
            dropNear: ".s_image_gallery .row > div",
            dropLockWithin: ".s_image_gallery",
        },
    };

    setup() {
        const slideshowCarousels = this.document.querySelectorAll(".s_image_gallery .carousel");
        this.addCarouselListener(slideshowCarousels);
    }

    addUniqueIds(carousels) {
        for (const carousel of carousels) {
            const id = `slideshow_${uuid()}`;
            carousel.id = id;
            const controllerButtons = carousel.querySelectorAll(".o_carousel_controllers button");
            for (const button of controllerButtons) {
                button.setAttribute("data-bs-target", `#${id}`);
            }
        }
    }

    addCarouselListener(slideshowCarousels) {
        for (const carousel of slideshowCarousels) {
            this.addDomListener(carousel, "slid.bs.carousel", this.onCarouselSlid);
        }
    }

    restoreSelection(imageToSelect, isPreviewing) {
        if (imageToSelect && !isPreviewing) {
            // Activate the containers of the equivalent cloned image.
            this.dependencies.builderOptions.setNextTarget(imageToSelect);
        }
    }

    /**
     * Gets the gallery images to reorder.
     *
     * @param {HTMLElement} activeItemEl the current active image
     * @param {String} optionName
     * @returns {Array<HTMLElement>}
     */
    getGalleryItems(activeItemEl, optionName) {
        let itemEls = [];
        if (optionName === "GalleryImageList") {
            const galleryEl = activeItemEl.closest(".s_image_gallery");
            const containerEl = this.getContainer(galleryEl);
            itemEls = this.getImageHolder(containerEl);
        }
        return itemEls;
    }

    /**
     * Updates the DOM with the reordered images.
     *
     * @param {HTMLElement} activeItemEl the active item
     * @param {Array<HTMLElement>} itemEls the reordered elements
     * @param {String} optionName
     */
    reorderGalleryItems(activeItemEl, itemEls, optionName) {
        if (optionName === "GalleryImageList") {
            const galleryEl = activeItemEl.closest(".s_image_gallery");

            // Update the content with the new order.
            itemEls.forEach((itemEl, i) => {
                const imgEl = this.getImageElement(itemEl);
                imgEl.dataset.index = i;
            });
            const mode = this.getMode(galleryEl);
            this.setImages(galleryEl, mode, itemEls);

            // Update the active slide if it is a carousel.
            if (mode === "slideshow") {
                const newPosition = itemEls.indexOf(activeItemEl);
                const carouselEl = galleryEl.querySelector(".carousel");
                const carouselItemEls = carouselEl.querySelectorAll(".carousel-item");
                carouselItemEls.forEach((itemEl, i) => {
                    itemEl.classList.toggle("active", i === newPosition);
                });
                updateCarouselIndicators(carouselEl, newPosition);

                // Activate the active image.
                const activeImageEl = galleryEl.querySelector(".carousel-item.active img");
                this.dependencies.builderOptions.setNextTarget(activeImageEl);
            }
        }
        return activeItemEl;
    }

    /**
     * Set the images in the gallery by following the wanted layout
     * @param {Element} imageGalleryElement
     * @param {String('slideshow'|'masonry'|'grid'|'nomode')} mode
     * @param {Element[]} images
     */
    setImages(imageGalleryElement, mode, images) {
        if (mode !== this.getMode(imageGalleryElement)) {
            imageGalleryElement.classList.remove("o_nomode", "o_masonry", "o_grid", "o_slideshow");
            imageGalleryElement.classList.add(`o_${mode}`);
        }
        switch (mode) {
            case "masonry":
                this.masonry(imageGalleryElement, images);
                break;
            case "grid":
                this.grid(imageGalleryElement, images);
                break;
            case "nomode":
                this.nomode(imageGalleryElement, images);
                break;
            case "slideshow":
                this.slideshow(imageGalleryElement, images);
                break;
        }
    }

    /**
     * @param {Element} imageGalleryElement
     * @param {Element[]} images
     */
    masonry(imageGalleryElement, images) {
        const columnsNumber = this.getColumns(imageGalleryElement);
        const colClass = "col-lg-" + 12 / columnsNumber;
        const columns = [];

        const row = document.createElement("div");
        row.classList.add("row", "s_nb_column_fixed");
        this.getContainer(imageGalleryElement).replaceChildren(row);

        for (let i = 0; i < columnsNumber; i++) {
            const column = document.createElement("div");
            column.classList.add("o_masonry_col", "o_snippet_not_selectable", colClass);
            row.append(column);
            columns.push(column);
        }

        // Dispatch images in columns by always putting the next one in the smallest height column
        for (const imageEl of images) {
            let min = Infinity;
            let smallestColEl;
            for (const colEl of columns) {
                const imagesInCol = colEl.querySelectorAll("img");
                const lastImageRect =
                    imagesInCol.length &&
                    imagesInCol[imagesInCol.length - 1].getBoundingClientRect();
                const height = lastImageRect
                    ? Math.round(lastImageRect.top + lastImageRect.height)
                    : 0;
                if (height < min) {
                    min = height;
                    smallestColEl = colEl;
                }
            }
            smallestColEl.append(imageEl);
        }
    }

    /**
     * Displays the images with the "grid" layout.
     *
     * @param {Element} imageGalleryElement
     * @param {Element[]} images
     */
    grid(imageGalleryElement, images) {
        const columnsNumber = this.getColumns(imageGalleryElement);
        const colClass = "col-lg-" + 12 / columnsNumber;

        const container = this.getContainer(imageGalleryElement);
        let row = document.createElement("div");
        row.classList.add("row", "s_nb_column_fixed");
        container.replaceChildren(row);

        for (const [index, img] of images.entries()) {
            const col = this.document.createElement("div");
            col.classList.add(colClass);
            col.appendChild(img);
            row.appendChild(col);
            if ((index + 1) % columnsNumber === 0) {
                row = document.createElement("div");
                row.classList.add("row", "s_nb_column_fixed");
                container.appendChild(row);
            }
        }
    }

    nomode(imageGalleryElement, itemEls) {
        const row = this.document.createElement("div");
        row.classList.add("row", "s_nb_column_fixed");
        const container = this.getContainer(imageGalleryElement);
        container.replaceChildren(row);
        for (const itemEl of itemEls) {
            const imgEl = this.getImageElement(itemEl);
            let wrapClass = "col-lg-3";
            if (imgEl.width >= imgEl.height * 2 || imgEl.width > 600) {
                wrapClass = "col-lg-6";
            }

            const wrap = this.document.createElement("div");
            wrap.classList.add(wrapClass);
            wrap.appendChild(itemEl);
            row.appendChild(wrap);
        }
    }

    slideshow(imageGalleryElement, itemEls) {
        const container = this.getContainer(imageGalleryElement);
        const currentInterval = imageGalleryElement.querySelector(".carousel")?.dataset.bsInterval;
        const carouselEl = imageGalleryElement.querySelector(".carousel");
        const colorContrast =
            carouselEl && carouselEl.classList.contains("carousel-dark") ? "carousel-dark" : " ";

        const imagesData = itemEls.map((itemEl) => {
            const imgEl = this.getImageElement(itemEl);
            const linkEl = itemEl.tagName === "A" ? itemEl : null;
            return { imgEl, linkEl };
        });

        const images = imagesData.map((data) => data.imgEl);
        const slideshowEl = this.dependencies.websiteBridge.renderToElement(
            "website.s_image_gallery_slideshow",
            {
                images: images,
                index: 0,
                interval: currentInterval || 0,
                ride: !currentInterval ? "false" : "carousel",
                id: "slideshow_" + new Date().getTime(),
                colorContrast,
                copyAttributes: true,
                getIndicatorLabel: (itemPosition, total) =>
                    this.dependencies.websiteBridge._t("Slide %(itemPosition)s of %(total)s", {
                        itemPosition,
                        total,
                    }),
                hasPauseBtn: carouselEl.classList.contains("o_carousel_pause_btn_hidden"),
            }
        );
        if (carouselEl) {
            carouselEl.removeEventListener("slid.bs.carousel", this.onCarouselSlid);
        }
        container.replaceChildren(slideshowEl);
        slideshowEl
            .querySelectorAll("img:not(.o_carousel_controllers img)")
            .forEach((img, index) => {
                img.setAttribute("data-index", index);
                if (imagesData[index]?.linkEl) {
                    const linkEl = imagesData[index].linkEl.cloneNode(false);
                    img.before(linkEl);
                    linkEl.append(img);
                }
            });
        if (images.length) {
            slideshowEl
                .querySelector(".carousel .o_carousel_controllers")
                ?.classList.remove("d-none");
            slideshowEl.querySelector(".carousel .carousel-inner")?.classList.remove("d-none");
        } else {
            imageGalleryElement.style.removeProperty("height");
            slideshowEl.querySelector(".carousel .o_carousel_controllers")?.classList.add("d-none");
            slideshowEl.querySelector(".carousel .carousel-inner")?.classList.add("d-none");
        }
        updateGalleryControllersOrder(imageGalleryElement);
        this.addDomListener(slideshowEl, "slid.bs.carousel", this.onCarouselSlid);
    }

    onCarouselSlid(ev) {
        // When the carousel slides, update the builder options to select the active image
        const activeImageEl = ev.target.querySelector(".carousel-item.active img");
        this.dependencies.builderOptions.updateContainers(activeImageEl);
    }

    async processImages(editingElement, newImages = [], { replaceAll = false } = {}) {
        await this.transformImagesToWebp(newImages);
        this.setImageProperties(editingElement, newImages, { replaceAll });
        if (replaceAll) {
            return { images: newImages };
        }
        const { clonedImgs, imageToSelect } = await this.cloneContainerImages(editingElement);
        return { images: [...clonedImgs, ...newImages], imageToSelect };
    }

    setImageProperties(imageGalleryElement, images, { replaceAll = false } = {}) {
        const lastImage = !replaceAll && this.getImages(imageGalleryElement).at(-1);
        let lastIndex = lastImage ? this.getIndex(lastImage) : -1;
        for (const image of images) {
            image.classList.add(
                "d-block",
                "mh-100",
                "mw-100",
                "mx-auto",
                "rounded",
                "object-fit-cover"
            );
            image.dataset.index = ++lastIndex;
        }
    }

    async transformImagesToWebp(images) {
        const process = async (img) => {
            const newDataset = await loadImageInfo(img);
            const { mimetypeBeforeConversion } = { ...img.dataset, ...newDataset };
            if (
                mimetypeBeforeConversion &&
                !["image/gif", "image/svg+xml", "image/webp"].includes(mimetypeBeforeConversion)
            ) {
                // Convert to webp but keep original width.
                const update = await this.dependencies.imagePostProcess.processImage({
                    img,
                    newDataset: {
                        formatMimetype: "image/webp",
                        ...newDataset,
                    },
                });
                update();
            }
        };
        return await Promise.all(images.map(process));
    }

    async cloneContainerImages(imageGalleryElement) {
        const imagesHolder = this.getImageHolder(imageGalleryElement);
        const clonedImgs = [];
        const imgLoaded = [];
        let imageToSelect;
        const currentContainers = this.dependencies.builderOptions.getContainers();
        for (const image of imagesHolder) {
            // Only on Chrome: appended images are sometimes invisible
            // and not correctly loaded from cache, we use a clone of the
            // image to force the loading.
            const newImg = image.cloneNode(true);
            const imgEl = newImg.tagName === "IMG" ? newImg : newImg.querySelector(":scope > img");
            imgEl.loading = "eager";
            imgLoaded.push(
                imgEl.decode().then(() => {
                    imgEl.loading = "lazy";
                })
            );
            if (currentContainers.at(-1)?.element === image) {
                imageToSelect = newImg;
            }
            clonedImgs.push(newImg);
        }
        await Promise.allSettled(imgLoaded);
        return { clonedImgs, imageToSelect };
    }

    /**
     * Get the image target's layout mode (slideshow, masonry, grid or nomode).
     *
     * @returns {String('slideshow'|'masonry'|'grid'|'nomode')}
     */
    getMode(imageGalleryElement) {
        if (imageGalleryElement.classList.contains("o_masonry")) {
            return "masonry";
        }
        if (imageGalleryElement.classList.contains("o_grid")) {
            return "grid";
        }
        if (imageGalleryElement.classList.contains("o_nomode")) {
            return "nomode";
        }
        return "slideshow";
    }

    getImages(currentContainer) {
        const imgs = currentContainer.querySelectorAll("img:not(.o_carousel_controllers img)");
        return [...imgs].sort((imgA, imgB) => this.getIndex(imgA) - this.getIndex(imgB));
    }

    getIndex(img) {
        return parseInt(img.dataset.index) || 0;
    }

    getImageHolder(currentContainer) {
        const images = this.getImages(currentContainer);
        return [...images].map((image) => image.closest("a") || image);
    }

    getColumns(imageGalleryElement) {
        return parseInt(imageGalleryElement.dataset.columns) || 3;
    }

    getContainer(imageGalleryElement) {
        return imageGalleryElement.querySelector(
            ".container, .container-fluid, .o_container_small"
        );
    }

    onWillRemove(toRemoveEl) {
        // If the removed element is an image from a gallery, store the gallery
        // element for `onRemoved`.
        if (toRemoveEl.matches(".s_image_gallery img:not(.o_carousel_controllers img)")) {
            this.imageRemovedGalleryElement = toRemoveEl.closest(".s_image_gallery");
        }
    }

    onRemoved() {
        // If the removed element is an image from a gallery, relayout the
        // gallery.
        if (this.imageRemovedGalleryElement) {
            const mode = this.getMode(this.imageRemovedGalleryElement);
            const images = this.getImageHolder(this.imageRemovedGalleryElement);
            this.setImages(this.imageRemovedGalleryElement, mode, images);
            this.imageRemovedGalleryElement = undefined;
        }
    }

    cleanForSave(rootEl) {
        // A gallery can still become empty in other ways (e.g. changing the
        // layout of a gallery with only videos), so it must not be saved.
        for (const galleryEl of rootEl.querySelectorAll(".s_image_gallery")) {
            if (!galleryEl.querySelector(galleryMediaSelector)) {
                galleryEl.remove();
            }
        }
        return rootEl;
    }

    updateCarouselThumbnail(mediaEl) {
        if (mediaEl.matches(".s_image_gallery img")) {
            forwardToThumbnail(mediaEl);
        }
    }

    getImageElement(el) {
        return el.tagName === "IMG" ? el : el.querySelector("img");
    }

    getContentEditableEls(rootEl) {
        return [...selectElements(rootEl, ".s_image_gallery *")].filter(
            (el) =>
                !el.closest(".o_carousel_controllers") &&
                (isMediaElement(el) || el.tagName === "IMG")
        );
    }

    getContentNotEditableEls(rootEl) {
        return [
            ...selectElements(
                rootEl,
                ".s_image_gallery .row > *, .s_image_gallery .carousel-inner > *"
            ),
        ].filter((el) => hasMediaOnly(el, !!el.closest(".o_grid, .o_nomode, .o_slideshow")));
    }
}

export class AddImageAction extends BuilderAction {
    static id = "addImage";
    static dependencies = ["media", "imageGalleryOption", "builderOptions"];
    setup() {
        this.canTimeout = false;
    }
    async apply({ editingElement, params: { replaceAll = false } = {} }) {
        await this.dependencies.media.openMediaDialog({
            onlyImages: true,
            multiImages: true,
            save: async (images) => {
                const { images: processedImages } =
                    await this.dependencies.imageGalleryOption.processImages(
                        editingElement,
                        images,
                        { replaceAll }
                    );
                if (processedImages.length) {
                    const mode = this.dependencies.imageGalleryOption.getMode(editingElement);
                    this.dependencies.imageGalleryOption.setImages(
                        editingElement,
                        mode,
                        processedImages
                    );
                    if (replaceAll) {
                        this.dependencies.builderOptions.setNextTarget(editingElement);
                    }
                }
            },
        });
    }
}
export class SetImageGalleryLayoutAction extends BuilderAction {
    static id = "setImageGalleryLayout";
    static dependencies = ["imageGalleryOption"];
    load({ editingElement }) {
        return this.dependencies.imageGalleryOption.processImages(editingElement);
    }
    apply({ isPreviewing, editingElement, params: { mainParam: mode }, loadResult }) {
        if (mode !== this.dependencies.imageGalleryOption.getMode(editingElement)) {
            this.dependencies.imageGalleryOption.setImages(editingElement, mode, loadResult.images);
            this.dependencies.imageGalleryOption.restoreSelection(
                loadResult.imageToSelect,
                isPreviewing
            );
        }
    }
    isApplied({ editingElement, params: { mainParam: mode } }) {
        return mode === this.dependencies.imageGalleryOption.getMode(editingElement);
    }
}
export class SetImageGalleryColumnsAction extends BuilderAction {
    static id = "setImageGalleryColumns";
    static dependencies = ["imageGalleryOption"];
    load({ editingElement }) {
        return this.dependencies.imageGalleryOption.processImages(editingElement);
    }
    apply({ isPreviewing, editingElement, params: { mainParam: columns }, loadResult }) {
        if (columns !== this.dependencies.imageGalleryOption.getColumns(editingElement)) {
            editingElement.dataset.columns = columns;
            this.dependencies.imageGalleryOption.setImages(
                editingElement,
                this.dependencies.imageGalleryOption.getMode(editingElement),
                loadResult.images
            );
            this.dependencies.imageGalleryOption.restoreSelection(
                loadResult.imageToSelect,
                isPreviewing
            );
        }
    }
    isApplied({ editingElement, params: { mainParam: columns } }) {
        return columns === this.dependencies.imageGalleryOption.getColumns(editingElement);
    }
}

export class IndicatorsStyleClassAction extends ClassAction {
    static id = "indicatorsStyle";
    apply({ editingElement, params: { mainParam: className } }) {
        super.apply(...arguments);
        if (editingElement.matches(".s_image_gallery_indicators_outline")) {
            // Remove the outline helper when the chosen indicator style no
            // longer offers that option.
            if (
                ![
                    "s_image_gallery_indicators_squared",
                    "s_image_gallery_indicators_rounded",
                ].includes(className)
            ) {
                editingElement.classList.remove("s_image_gallery_indicators_outline");
            }
        }
    }
}

/**
 * Moves the slideshow controllers in the DOM so that their order matches the
 * visual order of the selected "Control" layout. This way, the keyboard
 * navigation follows what is displayed.
 *
 * @param {HTMLElement} imageGalleryEl the `.s_image_gallery` element
 */
export function updateGalleryControllersOrder(imageGalleryEl) {
    const controllersEl = imageGalleryEl.querySelector(".carousel .o_carousel_controllers");
    if (!controllersEl) {
        return;
    }
    const pauseEl = controllersEl.querySelector(":scope > .o_carousel_pause");
    const prevEl = controllersEl.querySelector(":scope > .carousel-control-prev");
    const nextEl = controllersEl.querySelector(":scope > .carousel-control-next");
    const indicatorsEl = controllersEl.querySelector(":scope > .carousel-indicators");

    const classList = imageGalleryEl.classList;
    let orderedEls;
    if (classList.contains("s_image_gallery_controllers_outside_arrows_left")) {
        // Outside, indicators at right.
        orderedEls = [pauseEl, prevEl, nextEl, indicatorsEl];
    } else if (classList.contains("s_image_gallery_controllers_outside_arrows_right")) {
        // Outside, indicators at left.
        orderedEls = [pauseEl, indicatorsEl, prevEl, nextEl];
    } else if (classList.contains("s_image_gallery_controllers_outside")) {
        // Outside, indicators at center.
        orderedEls = [pauseEl, prevEl, indicatorsEl, nextEl];
    } else {
        // Classic / Indicators outside: the arrows are on the sides of the
        // image, the pause button and the indicators are below them.
        orderedEls = [prevEl, nextEl, pauseEl, indicatorsEl];
    }
    orderedEls = orderedEls.filter(Boolean);
    // Only move the elements if needed, to avoid useless DOM mutations.
    const currentEls = [...controllersEl.children].filter((el) => orderedEls.includes(el));
    if (orderedEls.some((el, i) => el !== currentEls[i])) {
        controllersEl.append(...orderedEls);
    }
}

export class UpdateGalleryControllersOrderAction extends BuilderAction {
    static id = "updateGalleryControllersOrder";
    apply({ editingElement }) {
        updateGalleryControllersOrder(editingElement);
    }
}

registry.category("website-plugins").add(ImageGalleryOptionPlugin.id, ImageGalleryOptionPlugin);
// Add it to translation plugins for the thumbnails update.
registry.category("translation-plugins").add(ImageGalleryOptionPlugin.id, ImageGalleryOptionPlugin);
