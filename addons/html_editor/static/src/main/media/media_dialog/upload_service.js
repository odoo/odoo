import { usePlugin } from "@odoo/owl";
import { FileUploadPlugin } from "@web/core/file_upload/file_upload_plugin";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { checkFileSize, getMaxUploadFileSize } from "@web/core/utils/files";
import { getDataURLFromFile } from "@web/core/utils/urls";

export const uploadService = {
    dependencies: ["notification"],
    start(env, { notification }) {
        const fileUpload = usePlugin(FileUploadPlugin);

        const convertWebpToJpeg = async (dataURL, name, attachmentId) => {
            const image = document.createElement("img");
            image.src = `data:image/webp;base64,${dataURL.split(",")[1]}`;
            await new Promise((res, rej) => {
                image.onload = res;
                image.onerror = rej;
            });

            const canvas = document.createElement("canvas");
            canvas.width = image.width;
            canvas.height = image.height;

            const ctx = canvas.getContext("2d");
            ctx.fillStyle = "white";
            ctx.fillRect(0, 0, canvas.width, canvas.height);
            ctx.drawImage(image, 0, 0);

            const altDataURL = canvas.toDataURL("image/jpeg", 0.75);

            await rpc("/web_editor/attachment/add_data", {
                name: name.replace(/\.webp$/, ".jpg"),
                data: altDataURL.split(",")[1],
                res_id: attachmentId,
                res_model: "ir.attachment",
                is_image: true,
                width: 0,
                quality: 0,
            });
        };

        return {
            uploadUrl: async (url, { resModel, resId }, onUploaded) => {
                const attachment = await rpc("/html_editor/attachment/add_url", {
                    url,
                    res_model: resModel,
                    res_id: resId,
                });
                await onUploaded(attachment);
            },
            /**
             * Uploads the files one after the other, each one shown in a
             * progress card from the start, where it can be cancelled.
             *
             * @param {Array<File>} files
             * @param {Object} options
             * @param {Function} onUploaded
             * @param {Function} setAbortCallback // Optional - To abort uploads
             */
            uploadFiles: async (
                files,
                { resModel, resId, isImage },
                onUploaded,
                setAbortCallback
            ) => {
                // Upload the smallest file first to block the user the least possible.
                const sortedFiles = Array.from(files).sort((a, b) => a.size - b.size);
                // Files are sent in base64, which is 4/3 of their size.
                const maxUploadSize = getMaxUploadFileSize() * 0.75;
                if (
                    !sortedFiles.every((file) =>
                        checkFileSize(file.size, notification, maxUploadSize)
                    )
                ) {
                    return null;
                }
                let current = null;
                const uploads = sortedFiles.map((file) => {
                    const upload = fileUpload.addUpload(file.name, () => {
                        upload.cancelled = true;
                        if (upload === current) {
                            current.request.abort();
                        } else {
                            upload.end(false);
                        }
                    });
                    return upload;
                });
                let aborted = false;
                setAbortCallback?.(() => {
                    aborted = true;
                    current?.request.abort();
                });
                try {
                    // Upload one file at a time: no need to parallel as upload is
                    // limited by bandwidth.
                    for (const [index, file] of sortedFiles.entries()) {
                        const upload = uploads[index];
                        if (aborted) {
                            break;
                        }
                        if (upload.cancelled) {
                            continue;
                        }
                        let dataURL;
                        try {
                            dataURL = await getDataURLFromFile(file);
                        } catch {
                            upload.end(false);
                            notification.add(_t('Could not load the file "%s".', file.name), {
                                type: "danger",
                            });
                            continue;
                        }
                        if (aborted || upload.cancelled) {
                            continue;
                        }
                        const xhr = new XMLHttpRequest();
                        xhr.upload.addEventListener("progress", (ev) => {
                            if (ev.lengthComputable) {
                                upload.progress.set(ev.loaded / ev.total);
                            }
                        });
                        upload.request = rpc(
                            "/html_editor/attachment/add_data",
                            {
                                name: file.name,
                                data: dataURL.split(",")[1],
                                res_id: resId,
                                res_model: resModel,
                                is_image: !!isImage,
                                width: 0,
                                quality: 0,
                            },
                            { xhr }
                        );
                        current = upload;
                        let attachment;
                        try {
                            attachment = await upload.request;
                        } catch (error) {
                            upload.end(false);
                            if (aborted || upload.cancelled) {
                                continue;
                            }
                            throw error;
                        } finally {
                            current = null;
                        }
                        if (attachment.error) {
                            upload.end(false);
                            notification.add(attachment.error, {
                                title: file.name,
                                type: "danger",
                            });
                            continue;
                        }
                        if (attachment.mimetype === "image/webp") {
                            try {
                                // Generate alternate format for reports.
                                await convertWebpToJpeg(dataURL, file.name, attachment.id);
                            } catch (convErr) {
                                console.warn("[uploadService] webp conversion failed:", convErr);
                            }
                        }
                        await onUploaded(attachment);
                        upload.end(true);
                    }
                } finally {
                    for (const upload of uploads) {
                        upload.end(false);
                    }
                }
            },
        };
    },
};

registry.category("services").add("upload", uploadService);
