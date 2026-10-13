import { fields, Record } from "@mail/model/export";
import { assignDefined } from "@mail/utils/common/misc";
import { generatePdfThumbnail } from "@web/core/utils/pdfjs";

import { FileModelMixin } from "@web/core/file_viewer/file_model";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { imageUrl, url } from "@web/core/utils/urls";

/** Why the upload of an attachment of a pending message failed */
export const UPLOAD_ERROR = Object.freeze({
    FAILED: "FAILED",
    TOO_LARGE: "TOO_LARGE",
});

export class Attachment extends FileModelMixin(Record) {
    static _name = "ir.attachment";
    setup() {
        super.setup(...arguments);
        this.onChange(
            () => [this.extension, this.name],
            function onChangeName(extension, name) {
                if (!extension && name) {
                    this.extension = name.split(".").pop();
                }
            },
            { immediate: true }
        );
        this.onChange(
            () => [this.has_thumbnail],
            function onChangeHasThumbnail(hasThumbnail) {
                if (
                    (this.isPdf || this.isVideo) &&
                    !hasThumbnail &&
                    (this.ownership_token ||
                        // If related to a record, must have write access to it
                        ((!this.thread || this.thread.hasWriteAccess) &&
                            this.store.self_user?.share === false))
                ) {
                    this.setThumbnail();
                }
            },
            // Only when has_thumbnail is written: attachments inserted without it,
            // such as uploads in progress, have no thumbnail state to act on.
            { immediate: true, initialRun: false }
        );
    }

    composer = fields.One("Composer", { inverse: "attachments" });
    thread = fields.One("mail.thread", { inverse: "attachments" });
    /** @type {number} */
    file_size;
    /** @type {number} upload progress (between 0 and 1) while uploading */
    uploadProgress;
    /** @type {keyof typeof UPLOAD_ERROR|undefined} */
    uploadError;
    /** @type {string} */
    raw_access_token;
    res_name;
    /** @type {string} */
    res_model;
    /** @type {string} */
    thumbnail_access_token;
    message_ids = fields.Many("mail.message", { inverse: "attachment_ids" });
    /** @type {string} */
    ownership_token;
    create_date = fields.Datetime();
    /** @type {boolean} */
    has_thumbnail;
    get thumbnailUrl() {
        const params = assignDefined(
            {},
            {
                access_token: this.thumbnail_access_token,
                crop: "top",
                unique: this.checksum,
            }
        );
        // We don't force the size for video thumbnail to not alter the aspect
        // ratio
        if (this.isPdf) {
            params.width = 180;
            params.height = 110;
        }
        return imageUrl("ir.attachment", this.id, "thumbnail", params);
    }
    generateVideoThumbnail() {
        return new Promise((resolve) => {
            const video = document.createElement("video");
            video.preload = "metadata";
            video.src = this.defaultSource;
            video.addEventListener("error", () => resolve(), { once: true });
            video.addEventListener(
                "loadedmetadata",
                () => {
                    if (video.videoWidth === 0 || video.videoHeight === 0) {
                        // No video track or browser can't decode the video: avoid drawing empty canvas
                        resolve(null);
                        return;
                    }
                    const thumbnailCanvas = document.createElement("canvas");
                    const ratio = Math.min(320 / video.videoWidth, 196 / video.videoHeight);
                    const width = video.videoWidth * ratio;
                    const height = video.videoHeight * ratio;
                    thumbnailCanvas.width = width;
                    thumbnailCanvas.height = height;
                    video.currentTime = (Number.isFinite(video.duration) ? video.duration : 0) / 2;
                    video.addEventListener(
                        "seeked",
                        () => {
                            thumbnailCanvas
                                .getContext("2d")
                                .drawImage(
                                    video,
                                    0,
                                    0,
                                    video.videoWidth,
                                    video.videoHeight,
                                    0,
                                    0,
                                    width,
                                    height
                                );
                            const thumbnail = thumbnailCanvas
                                .toDataURL("image/jpeg")
                                .replace("data:image/jpeg;base64,", "");
                            resolve(thumbnail);
                        },
                        { once: true }
                    );
                },
                { once: true }
            );
        });
    }

    get gifPaused() {
        return this.thread ? !this.thread.isFocused : !this.composer?.isFocused;
    }

    get isDeletable() {
        const pendingMessage = this.message_ids.find((m) => m.isPending);
        if (pendingMessage) {
            // cancel the upload or remove the failed one, without posting the message
            return (this.uploading || Boolean(this.uploadError)) && pendingMessage.allowsEdition;
        }
        if (this.message_ids.length && this.store.self_user?.share !== false) {
            return this.message_ids.some((m) => m.editable);
        }
        if (this.thread?.hasWriteAccess === false) {
            return Boolean(this.ownership_token);
        }
        return true;
    }

    get monthYear() {
        if (!this.create_date) {
            return undefined;
        }
        return `${this.create_date.monthLong}, ${this.create_date.year}`;
    }

    get uploading() {
        return this.id < 0;
    }

    get isViewable() {
        return !this.uploadError && super.isViewable;
    }

    get urlQueryParams() {
        return this.uploadError ? {} : super.urlQueryParams;
    }

    get urlRoute() {
        return this.uploadError ? this.tmpUrl : super.urlRoute;
    }

    /** Remove the given attachment globally. */
    delete() {
        if (this.tmpUrl) {
            URL.revokeObjectURL(this.tmpUrl);
        }
        super.delete();
    }

    /**
     * Delete the given attachment on the server as well as removing it
     * globally.
     */
    async remove() {
        await this.store.removeAttachments([this]);
    }

    get previewName() {
        return this.voice ? _t("Voice Message") : this.name || "";
    }

    async setThumbnail() {
        let thumbnail;
        if (this.isPdf) {
            const pdfThumbnail = await generatePdfThumbnail(
                url(
                    `/mail/attachment/pdf_first_page/${this.id}`,
                    assignDefined({}, { access_token: this.ownership_token })
                )
            );
            thumbnail = pdfThumbnail.thumbnail;
        }
        if (this.isVideo) {
            thumbnail = await this.generateVideoThumbnail();
        }
        // null: no video track or the browser couldn't decode the video, let the server set the fallback thumbnail
        if (thumbnail !== undefined) {
            rpc(
                `/mail/attachment/update_thumbnail`,
                assignDefined(
                    { attachment_id: this.id, thumbnail: thumbnail ?? "" },
                    { access_token: this.ownership_token }
                )
            );
        }
    }

    get textThumbnailUrl() {
        if (this.id < 0) {
            return "";
        }
        return url(`/mail/attachment/render_text/${encodeURIComponent(this.id)}`, {
            ...this.urlQueryParams,
            head: "1",
        });
    }

    get defaultSource() {
        if (this.isText) {
            return url(
                `/mail/attachment/render_text/${encodeURIComponent(this.id)}`,
                this.urlQueryParams
            );
        }
        return super.defaultSource;
    }
}

Attachment.register();
