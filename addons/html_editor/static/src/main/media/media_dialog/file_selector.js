import { useLayoutEffect } from "@web/owl2/utils";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dialog } from "@web/core/dialog/dialog";
import { KeepLast } from "@web/core/utils/concurrency";
import { user } from "@web/core/user";
import { useDebounced } from "@web/core/utils/timing";
import { SearchMedia } from "./search_media";
import {
    Component,
    onWillDestroy,
    onWillStart,
    proxy,
    signal,
    t,
    useListener,
    usePlugin,
    useProps,
    xml,
} from "@odoo/owl";
import { DropzonePlugin } from "@web/core/dropzone/dropzone_plugin";

export const IMAGE_MIMETYPES = [
    "image/jpg",
    "image/jpeg",
    "image/jpe",
    "image/png",
    "image/svg+xml",
    "image/gif",
    "image/webp",
];
export const IMAGE_EXTENSIONS = [".jpg", ".jpeg", ".jpe", ".png", ".svg", ".gif", ".webp"];

export const ATTACHMENT_FIELDS = [
    "id",
    "name",
    "mimetype",
    "description",
    "checksum",
    "url",
    "type",
    "res_id",
    "res_model",
    "public",
    "access_token",
    "image_src",
    "image_width",
    "image_height",
    "original_id",
];

class RemoveButton extends Component {
    static template = xml`<i class="oi oi-filled o_existing_attachment_remove position-absolute top-0 end-0 p-2 bg-white-25 cursor-pointer opacity-0 opacity-100-hover z-1 transition-base" data-icon="delete" t-att-title="this.removeTitle" role="img" t-att-aria-label="this.removeTitle" t-on-click="this.remove"/>`;

    props = useProps({
        model: t.or([t.string(), t.literal(false)]).optional(),
        remove: t.function(),
    });

    setup() {
        this.removeTitle = _t("This file is attached to the current record.");
        if (this.props.model === "ir.ui.view") {
            this.removeTitle = _t("This file is a public view attachment.");
        }
    }

    remove(ev) {
        ev.stopPropagation();
        this.props.remove();
    }
}

export class AttachmentError extends Component {
    static components = { Dialog };
    static template = "html_editor.AttachmentError";

    props = useProps({
        views: t.array(t.object()),
        close: t.function(),
    });

    setup() {
        this.title = _t("Alert");
    }
}

export class Attachment extends Component {
    static template = "";
    static components = {
        RemoveButton,
    };

    props = useProps({
        altDescription: t.or([t.string(), t.literal(false)]).optional(),
        author: t.string().optional(),
        authorLink: t.string().optional(),
        id: t.or([t.number(), t.literal(false)]).optional(),
        isOptimized: t.boolean().optional(),
        isRemovable: t.boolean().optional(),
        minRowHeight: t.number().optional(),
        model: t.or([t.string(), t.literal(false)]).optional(),
        name: t.string().optional(),
        onImageClick: t.function().optional(),
        onLoaded: t.function().optional(),
        onRemoved: t.function().optional(),
        resId: t.or([t.number(), t.literal(false)]).optional(),
        selected: t.boolean().optional(),
        src: t.string().optional(),
        title: t.or([t.string(), t.literal(false)]).optional(),
        unselectable: t.boolean().optional(),
    });

    setup() {
        this.dialogs = useService("dialog");
    }

    remove() {
        this.dialogs.add(ConfirmationDialog, {
            body: _t("Are you sure you want to delete this file?"),
            confirmLabel: _t("Delete"),
            confirmClass: "btn-danger",
            cancel: () => {},
            confirm: async () => {
                const prevented = await rpc("/html_editor/attachment/remove", {
                    ids: [this.props.id],
                });
                if (!Object.keys(prevented).length) {
                    this.props.onRemoved(this.props.id);
                } else {
                    this.dialogs.add(AttachmentError, {
                        views: prevented[this.props.id],
                    });
                }
            },
        });
    }
}

export class FileSelectorControlPanel extends Component {
    static template = "html_editor.FileSelectorControlPanel";
    static components = {
        SearchMedia,
    };

    props = useProps({
        accept: t.string().optional(),
        addText: t.string().optional(),
        changeSearchService: t.function(),
        changeShowOptimized: t.function(),
        multiSelect: t.any().optional(),
        needle: t.string().optional(),
        search: t.function(),
        searchPlaceholder: t.string().optional(),
        searchService: t.string().optional(),
        showOptimized: t.boolean().optional(),
        showOptimizedOption: t.boolean().optional(),
        uploadFiles: t.function(),
        uploadText: t.string().optional(),
        uploadUrl: t.function(),
        urlPlaceholder: t.string().optional(),
        urlWarningTitle: t.string().optional(),
        useMediaLibrary: t.boolean().optional(),
        useUnsplash: t.boolean().optional(),
        validateUrl: t.function(),
    });

    fileInput = signal.ref();
    urlInputRef = signal.ref();

    setup() {
        this.state = proxy({
            showUrlInput: false,
            urlInput: "",
            isValidUrl: false,
            isValidFileFormat: false,
            isValidatingUrl: false,
            isUploadingUrl: false,
        });
        this.debouncedValidateUrl = useDebounced(this.props.validateUrl, 500);

        const urlInputRef = this.urlInputRef;

        useLayoutEffect(
            () => {
                if (this.state.showUrlInput) {
                    urlInputRef().focus();
                }
            },
            () => [this.state.showUrlInput]
        );
    }

    get showSearchServiceSelect() {
        return this.props.searchService && this.props.needle;
    }

    get enableUrlUploadClick() {
        if (this.state.isUploadingUrl) {
            return false;
        }
        return (
            !this.state.showUrlInput ||
            (this.state.urlInput && this.state.isValidUrl && this.state.isValidFileFormat)
        );
    }

    async onUrlUploadClick() {
        if (!this.state.showUrlInput) {
            this.state.showUrlInput = true;
        } else {
            this.state.isUploadingUrl = true;
            await this.props.uploadUrl(this.state.urlInput);
            this.state.urlInput = "";
            this.state.isUploadingUrl = false;
        }
    }

    async onUrlInput(ev) {
        this.state.isValidatingUrl = true;
        const { isValidUrl, isValidFileFormat } = await this.debouncedValidateUrl(ev.target.value);
        this.state.isValidFileFormat = isValidFileFormat;
        this.state.isValidUrl = isValidUrl;
        this.state.isValidatingUrl = false;
    }

    onClickUpload() {
        this.fileInput().click();
    }

    async onChangeFileInput() {
        const inputFiles = this.fileInput().files;
        if (!inputFiles.length) {
            return;
        }
        await this.props.uploadFiles(inputFiles);
        const fileInputEl = this.fileInput();
        if (fileInputEl) {
            fileInputEl.value = "";
        }
    }
}

export class FileSelector extends Component {
    static template = "html_editor.FileSelector";
    static components = {
        FileSelectorControlPanel,
    };

    props = useProps({
        id: t.string(),
        media: t.any().optional(),
        modalRef: t.function(),
        multiSelect: t.boolean().optional(),
        onAttachmentChange: t.function().optional(),
        pendingAttachments: t.array().optional(),
        resId: t.or([t.string(), t.number(), t.literal(false)]).optional(),
        resModel: t.string().optional(),
        save: t.function(),
        selectedMedia: t.object(),
        selectMedia: t.function(),
        useMediaLibrary: t.boolean().optional(),
    });

    loadMoreButtonRef = signal.ref();
    existingAttachmentsRef = signal.ref();
    root = signal.ref();

    setup() {
        this.notificationService = useService("notification");
        this.orm = useService("orm");
        this.uploadService = useService("upload");
        const removeDropzone = usePlugin(DropzonePlugin).add(this.root, {
            onDrop: (files) => this.uploadFiles(this.props.multiSelect ? files : files.slice(0, 1)),
        });
        onWillDestroy(removeDropzone);
        this.keepLast = new KeepLast();

        this.state = proxy({
            attachments: [],
            canScrollAttachments: false,
            canLoadMoreAttachments: false,
            isFetchingAttachments: false,
            needle: "",
        });

        this.NUMBER_OF_ATTACHMENTS_TO_DISPLAY = 30;

        onWillStart(async () => {
            this.state.attachments = await this.fetchAttachments(
                this.NUMBER_OF_ATTACHMENTS_TO_DISPLAY,
                0
            );
        });

        this.debouncedOnScroll = useDebounced(this.updateScroll.bind(this), 15);
        this.debouncedScrollUpdate = useDebounced(this.updateScroll.bind(this), 500);

        // The modal body is a structural part of the dialog, it is therefore
        // only rendered along with the modal itself.
        useListener(
            () => this.props.modalRef()?.querySelector("main.modal-body"),
            "scroll",
            this.debouncedOnScroll,
            { passive: true }
        );

        useLayoutEffect(
            () => {
                // Updating the scroll button each time the attachments change.
                // Hiding the "Load more" button to prevent it from flickering.
                this.loadMoreButtonRef().classList.add("o_hide_loading");
                this.state.canScrollAttachments = false;
                this.debouncedScrollUpdate();
            },
            () => [this.allAttachments.length]
        );
    }

    get canLoadMore() {
        return this.state.canLoadMoreAttachments;
    }

    get hasContent() {
        return this.state.attachments.length;
    }

    get isFetching() {
        return this.state.isFetchingAttachments;
    }

    get selectedAttachmentIds() {
        return this.props.selectedMedia[this.props.id]
            .filter((media) => media.mediaType === "attachment")
            .map(({ id }) => id);
    }

    get attachmentsDomain() {
        let domain;
        if (this.props.resId) {
            domain = [
                "&",
                ["res_model", "=", this.props.resModel],
                ["res_id", "=", this.props.resId],
            ];
        } else {
            domain = [["id", "in", this.props.pendingAttachments]];
        }
        domain.unshift("|", ["public", "=", true]);
        domain.push(["name", "ilike", this.state.needle]);
        return domain;
    }

    get allAttachments() {
        return this.state.attachments;
    }

    validateUrl(url) {
        const path = url.split("?")[0];
        const isValidUrl = /^.+\..+$/.test(path); // TODO improve
        const isValidFileFormat = true;
        return { isValidUrl, isValidFileFormat, path };
    }

    async fetchAttachments(limit, offset) {
        if (!user.isInternalUser) {
            // Reading attachments as a portal user is not permitted and will raise
            // an access error so we don't return any attachment
            return [];
        }
        this.state.isFetchingAttachments = true;
        const attachments = await this.orm.call("ir.attachment", "search_read", [], {
            domain: this.attachmentsDomain,
            fields: ATTACHMENT_FIELDS,
            order: "id desc",
            // Try to fetch first record of next page just to know whether there is a next page.
            limit,
            offset,
        });
        attachments.forEach((attachment) => (attachment.mediaType = "attachment"));
        this.state.canLoadMoreAttachments =
            attachments.length >= this.NUMBER_OF_ATTACHMENTS_TO_DISPLAY;
        this.state.isFetchingAttachments = false;
        return attachments;
    }

    async handleLoadMore() {
        await this.loadMore();
    }

    async loadMore() {
        return this.keepLast
            .add(
                this.fetchAttachments(
                    this.NUMBER_OF_ATTACHMENTS_TO_DISPLAY,
                    this.state.attachments.length
                )
            )
            .then((newAttachments) => {
                // This is never reached if another search or loadMore occurred.
                this.state.attachments.push(...newAttachments);
            });
    }

    async handleSearch(needle) {
        await this.search(needle);
    }

    async search(needle) {
        // Prepare in case loadMore results are obtained instead.
        this.state.attachments = [];
        // Fetch attachments relies on the state's needle.
        this.state.needle = needle;
        return this.keepLast
            .add(this.fetchAttachments(this.NUMBER_OF_ATTACHMENTS_TO_DISPLAY, 0))
            .then((attachments) => {
                // This is never reached if a new search occurred.
                this.state.attachments = attachments;
            });
    }

    async uploadFiles(files) {
        await this.uploadService.uploadFiles(
            files,
            { resModel: this.props.resModel, resId: this.props.resId },
            (attachment) => this.onUploaded(attachment)
        );
    }

    async uploadUrl(url) {
        await fetch(url)
            .then(async (result) => {
                const blob = await result.blob();
                blob.id = new Date().getTime();
                blob.name = new URL(url, window.location.href).pathname
                    .split("/")
                    .findLast((s) => s);
                await this.uploadFiles([blob]);
            })
            .catch(async () => {
                await new Promise((resolve) => {
                    // If it works from an image, use URL.
                    const imageEl = document.createElement("img");
                    imageEl.onerror = () => {
                        // This message is about the blob fetch failure.
                        // It is only displayed if the fallback did not work.
                        this.notificationService.add(
                            _t("An error occurred while fetching the entered URL."),
                            {
                                type: "danger",
                                sticky: true,
                            }
                        );
                        resolve();
                    };
                    imageEl.onload = () => {
                        this.onLoadUploadedUrl(url, resolve);
                    };
                    imageEl.src = url;
                });
            });
    }

    async onLoadUploadedUrl(url, resolve) {
        await this.uploadService.uploadUrl(
            url,
            {
                resModel: this.props.resModel,
                resId: this.props.resId,
            },
            (attachment) => this.onUploaded(attachment)
        );
        resolve();
    }

    async onUploaded(attachment) {
        this.state.attachments = [
            attachment,
            ...this.state.attachments.filter((attach) => attach.id !== attachment.id),
        ];
        this.selectAttachment(attachment);
        if (!this.props.multiSelect) {
            await this.props.save();
        }
        if (this.props.onAttachmentChange) {
            this.props.onAttachmentChange(attachment);
        }
    }

    onRemoved(attachmentId) {
        this.state.attachments = this.state.attachments.filter(
            (attachment) => attachment.id !== attachmentId
        );
    }

    selectAttachment(attachment) {
        this.props.selectMedia({ ...attachment, mediaType: "attachment" });
    }

    selectInitialMedia() {
        return (
            this.props.media &&
            this.constructor.tagNames.includes(this.props.media.tagName) &&
            !this.selectedAttachmentIds.length
        );
    }

    /**
     * Updates the scroll button, depending on whether the "Load more" button is
     * fully visible or not.
     */
    updateScroll() {
        const loadMoreTop = this.loadMoreButtonRef().getBoundingClientRect().top;
        const modalEl = this.props.modalRef().querySelector("main.modal-body");
        const modalBottom = modalEl.getBoundingClientRect().bottom;
        this.state.canScrollAttachments = loadMoreTop >= modalBottom;
        this.loadMoreButtonRef().classList.remove("o_hide_loading");
    }

    /**
     * Checks if the attachment is (partially) hidden.
     *
     * @param {Element} attachmentEl the attachment "container"
     * @returns {Boolean} true if the attachment is hidden, false otherwise.
     */
    isAttachmentHidden(attachmentEl) {
        const attachmentBottom = Math.round(attachmentEl.getBoundingClientRect().bottom);
        const modalEl = this.props.modalRef().querySelector("main.modal-body");
        const modalBottom = modalEl.getBoundingClientRect().bottom;
        return attachmentBottom > modalBottom;
    }

    /**
     * Scrolls two attachments rows at a time. If there are not enough rows,
     * scrolls to the "Load more" button.
     */
    handleScrollAttachments() {
        let scrollToEl = this.loadMoreButtonRef();
        const attachmentEls = [
            ...this.existingAttachmentsRef().querySelectorAll(".o_existing_attachment_cell"),
        ];
        const firstHiddenAttachmentEl = attachmentEls.find((el) => this.isAttachmentHidden(el));
        if (firstHiddenAttachmentEl) {
            const attachmentBottom = firstHiddenAttachmentEl.getBoundingClientRect().bottom;
            const attachmentIndex = attachmentEls.indexOf(firstHiddenAttachmentEl);
            const firstNextRowAttachmentEl = attachmentEls
                .slice(attachmentIndex)
                .find((el) => el.getBoundingClientRect().bottom > attachmentBottom);
            scrollToEl = firstNextRowAttachmentEl || scrollToEl;
        }
        scrollToEl.scrollIntoView({ block: "end", inline: "nearest", behavior: "smooth" });
    }
}
