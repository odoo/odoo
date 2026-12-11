import { StorePlugin } from "@mail/core/common/store_plugin";

import { EventBus, Plugin, usePlugin } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { services } from "@web/core/services";
import { useEnv } from "@web/owl2/utils";

/** Records reach this plugin as `store.attachmentUpload`. */
export class AttachmentUploadPlugin extends Plugin {
    /**
     * Started with the store it uses (see `StorePlugin`), after the legacy `file_upload`
     * service it reads from `env.services`.
     */
    static sequence = 110;

    #fileUploadService;
    #nextId = -1;
    /** @type {Map<number, (value?: void) => void} */
    #resolveUploadByAttachmentId = new Map();
    #deletingAttachmentIds = new Set();
    #fileUploadBus = new EventBus();
    /** @type {Map<number, {composer: import("models").Composer, thread: import("models").Thread}>} */
    #targetsByTmpId = new Map();

    setup() {
        this.env = useEnv();
        this.#fileUploadService = this.env.services["file_upload"];
        /** @type {import("@mail/core/common/store_plugin").Store} */
        this.store = usePlugin(StorePlugin);
        this.store.attachmentUpload = this;
        this.notification = usePlugin(NotificationPlugin);
        this.abortByAttachmentId = new Map();
        this.uploadingAttachmentIds = new Set();
        this.#fileUploadService.bus.addEventListener(
            "FILE_UPLOAD_ADDED",
            ({ detail: { upload } }) => {
                const tmpId = parseInt(upload.data.get("temporary_id"));
                if (!this.uploadingAttachmentIds.has(tmpId)) {
                    return;
                }
                const { thread, composer } = this.#targetsByTmpId.get(tmpId);
                const tmpUrl = upload.data.get("tmp_url");
                this.abortByAttachmentId.set(tmpId, upload.xhr.abort.bind(upload.xhr));
                const attachment = this.store["ir.attachment"].insert(
                    this._makeAttachmentData(upload, tmpId, composer ? undefined : thread, tmpUrl)
                );
                composer?.attachments.push(attachment);
            }
        );
        this.#fileUploadService.bus.addEventListener(
            "FILE_UPLOAD_LOADED",
            ({ detail: { upload } }) => {
                const tmpId = parseInt(upload.data.get("temporary_id"));
                if (!this.uploadingAttachmentIds.has(tmpId)) {
                    return;
                }
                const resolveUpload = this.#resolveUploadByAttachmentId.get(tmpId);
                if (upload.xhr.status === 413) {
                    this.notification.add(_t("File too large"), { type: "danger" });
                    resolveUpload();
                    this._cleanupUploading(tmpId);
                    return;
                }
                if (upload.xhr.status !== 200) {
                    this.notification.add(_t("Server error"), { type: "danger" });
                    resolveUpload();
                    this._cleanupUploading(tmpId);
                    return;
                }
                const response = JSON.parse(upload.xhr.response);
                if (response.error) {
                    this.notification.add(response.error, { type: "danger" });
                    resolveUpload();
                    this._cleanupUploading(tmpId);
                    return;
                }
                const { thread, composer } = this.#targetsByTmpId.get(tmpId);
                this._processLoaded(thread, composer, response, tmpId, resolveUpload);
            }
        );
        this.#fileUploadService.bus.addEventListener(
            "FILE_UPLOAD_ERROR",
            ({ detail: { upload } }) => {
                const tmpId = parseInt(upload.data.get("temporary_id"));
                if (!this.uploadingAttachmentIds.has(tmpId)) {
                    return;
                }
                const resolveUpload = this.#resolveUploadByAttachmentId.get(tmpId);
                resolveUpload();
                this._cleanupUploading(tmpId);
            }
        );
    }

    _processLoaded(thread, composer, { data }, tmpId, resolveUpload) {
        const { store_data, attachment_id } = data;
        this.store.insert(store_data);
        /** @type {import("models").Attachment} */
        const attachment = this.store["ir.attachment"].get(attachment_id);
        if (composer) {
            const index = composer.attachments.findIndex(({ id }) => id === tmpId);
            if (index >= 0) {
                composer.attachments[index] = attachment;
            } else {
                composer.attachments.push(attachment);
            }
        }
        resolveUpload(attachment);
        this.#fileUploadBus.trigger("UPLOAD", thread);
        this._cleanupUploading(tmpId);
    }

    _cleanupUploading(tmpId) {
        this.abortByAttachmentId.delete(tmpId);
        this.#resolveUploadByAttachmentId.delete(tmpId);
        this.uploadingAttachmentIds.delete(tmpId);
        this.#targetsByTmpId.delete(tmpId);
        this.store["ir.attachment"].get(tmpId)?.delete();
    }

    getUploadURL(_thread) {
        return "/mail/attachment/upload";
    }

    /**
     * Cancel multiple uploads given a list of attachment records.
     * @param {import("models").Attachment[]} attachments
     */
    cancelUploads(attachments) {
        for (const att of attachments) {
            const tmpId = att.id;
            const resolveUpload = this.#resolveUploadByAttachmentId.get(tmpId);
            const abort = this.abortByAttachmentId.get(tmpId);
            this._cleanupUploading(tmpId);
            resolveUpload();
            abort();
        }
    }

    /**
     * Remove the given attachments, cancelling the uploads in progress and
     * deleting the others on the server, all at once.
     * @param {import("models").Attachment[]} attachments
     * @param {Object} [options] see `removeAttachments`
     */
    async unlink(attachments, options) {
        const attachmentsToUnlink = attachments.filter((attachment) => {
            if (this.#deletingAttachmentIds.has(attachment.id)) {
                return false;
            }
            this.#deletingAttachmentIds.add(attachment.id);
            return true;
        });

        try {
            await this.store.removeAttachments(attachmentsToUnlink, options);
        } finally {
            for (const attachment of attachmentsToUnlink) {
                this.#deletingAttachmentIds.delete(attachment.id);
            }
        }
    }

    async upload(thread, composer, file, options) {
        const tmpId = this.#nextId--;
        const tmpURL = URL.createObjectURL(file);
        return this._upload(thread, composer, file, options, tmpId, tmpURL);
    }

    async _upload(thread, composer, file, options, tmpId, tmpURL) {
        this.#targetsByTmpId.set(tmpId, { composer, thread });
        this.uploadingAttachmentIds.add(tmpId);
        await this.#fileUploadService
            .upload(this.getUploadURL(thread), [file], {
                buildFormData: (formData) => {
                    this._buildFormData(formData, tmpURL, thread, composer, tmpId, options);
                },
            })
            .catch((e) => {
                if (e.name !== "AbortError") {
                    throw e;
                }
            });
        const { promise: uploadPromise, resolve: resolveUpload } = Promise.withResolvers();
        this.#resolveUploadByAttachmentId.set(tmpId, resolveUpload);
        return uploadPromise;
    }

    /**
     * @param {import("@odoo/owl").Signal<import("models").Thread>} thread
     * @param {(thread: import("models").Thread) => void} onFileUploaded
     * @returns {() => void} function to remove the listener
     */
    onFileUploaded(thread, onFileUploaded) {
        const listener = ({ detail }) => {
            if (thread()?.eq(detail)) {
                onFileUploaded(detail);
            }
        };
        this.#fileUploadBus.addEventListener("UPLOAD", listener);
        return () => this.#fileUploadBus.removeEventListener("UPLOAD", listener);
    }

    _buildFormData(formData, tmpURL, thread, composer, tmpId, options) {
        formData.append("thread_id", thread.id);
        formData.append("tmp_url", tmpURL);
        formData.append("thread_model", thread.model);
        formData.append("is_pending", Boolean(composer));
        formData.append("temporary_id", tmpId);
        if (options?.activity) {
            formData.append("activity_id", options.activity.id);
        }
        return formData;
    }

    _makeAttachmentData(upload, tmpId, thread, tmpUrl) {
        const attachmentData = {
            id: tmpId,
            mimetype: upload.type,
            name: upload.title,
            thread,
            extension: upload.title.split(".").pop(),
            uploading: true,
            tmpUrl,
        };
        return attachmentData;
    }
}

services.add(AttachmentUploadPlugin);
