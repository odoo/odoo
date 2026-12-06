import { fields, Record } from "@mail/model/export";
import { assignDefined } from "@mail/utils/common/misc";
import { generatePdfThumbnail } from "@web/core/utils/pdfjs";

import { FileModelMixin } from "@web/core/file_viewer/file_model";
import { _t } from "@web/core/l10n/translation";
import { rpc, RPCError } from "@web/core/network/rpc";
import { imageUrl, url } from "@web/core/utils/urls";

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
            { immediate: true }
        );
    }

    composer = fields.One("Composer", { inverse: "attachments" });
    thread = fields.One("mail.thread", { inverse: "attachments" });
    /** @type {number} */
    file_size;
    /** @type {string} */
    raw_access_token;
    res_name;
    /** @type {string} */
    res_model;
    /** @type {string} */
    thumbnail_access_token;
    message = fields.One("mail.message", { inverse: "attachment_ids" });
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
            video.addEventListener(
                "loadedmetadata",
                () => {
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
        if (this.message && this.store.self_user?.share !== false) {
            return this.message.editable;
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
<<<<<<< 0fc5ddb5f1fa39a067408d7db01376098d45c3a0
        await this.store.removeAttachments([this]);
||||||| c561eefe9076642fd5b201cc7924c204f04a0682
        if (this.id > 0) {
            await rpc(
                "/mail/attachment/delete",
                assignDefined({ attachment_id: this.id }, { access_token: this.ownership_token })
            );
        }
        this.delete();
=======
        if (this.id > 0) {
            try {
                await rpc(
                    "/mail/attachment/delete",
                    assignDefined(
                        { attachment_id: this.id },
                        { access_token: this.ownership_token }
                    )
                );
            } catch (error) {
                if (
                    error instanceof RPCError &&
                    error.exceptionName === "werkzeug.exceptions.NotFound"
                ) {
                    this.store.env.services.notification.add(_t("Attachment not found"), {
                        type: "danger",
                    });
                } else {
                    throw error;
                }
            }
        }
        this.delete();
>>>>>>> 211c2c3fbf0d7e373a47d54654bba7e967931219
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
        if (thumbnail) {
            rpc(
                `/mail/attachment/update_thumbnail`,
                assignDefined(
                    { attachment_id: this.id, thumbnail },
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
