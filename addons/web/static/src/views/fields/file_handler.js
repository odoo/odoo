import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { checkFileSize } from "@web/core/utils/files";

import { Component, signal, t, usePlugin, useProps } from "@odoo/owl";
import { FileUploadPlugin } from "@web/core/file_upload/file_upload_plugin";

export class FileUploader extends Component {
    static template = "web.FileUploader";
    props = useProps({
        onClick: t.function().optional(),
        // given the read file, shown in the progress card until it is done
        onUploaded: t.function().optional(),
        // given the picked files, not read, e.g. to send them to the server
        onPicked: t.function().optional(),
        multiUpload: t.boolean().optional(),
        checkSize: t.boolean().optional(true),
        inputName: t.string().optional(),
        fileUploadClass: t.string().optional(),
        acceptedFileExtensions: t.string().optional(),
        // See https://www.iana.org/assignments/media-types/media-t.xhtml
        allowedMIMETypes: t.string().optional(),
    });

    fileInputRef = signal.ref();
    fileUpload = usePlugin(FileUploadPlugin);

    setup() {
        this.notification = useService("notification");
    }

    /**
     * @param {Event} ev
     */
    async onFileChange(ev) {
        const files = [...ev.target.files].filter((file) => this.validFileType(file));
        if (!files.length) {
            return;
        }
        const { target } = ev;
        if (
            this.props.checkSize &&
            !files.every((file) => checkFileSize(file.size, this.notification))
        ) {
            return;
        }
        target.value = null;
        if (this.props.onPicked) {
            await this.props.onPicked(files);
            return;
        }
        for (const file of files) {
            await this.fileUpload.readFile(file, (data) => this.onRead(file, data));
        }
    }

    /**
     * @param {File} file
     * @param {string} data the data URL of the file
     */
    async onRead(file, data) {
        if (!file.size) {
            console.warn(`Error while uploading file : ${file.name}`);
            this.notification.add(_t("There was a problem while uploading your file."), {
                type: "danger",
            });
        }
        await this.props.onUploaded({
            name: file.name,
            size: file.size,
            type: file.type,
            data: data.split(",")[1],
            objectUrl: file.type === "application/pdf" ? URL.createObjectURL(file) : null,
        });
    }

    /**
     * The `allowedMIMETypes` props can restrict the file types users are guided to select.
     * However, the `acceptedFileExtensions` attribute doesn't enforce strict validation;
     * it only suggests file types for browsers.
     *
     * @param {File} file
     * @returns Whether the upload file's type is in the whitelist (`allowedMIMETypes`).
     */
    validFileType(file) {
        if (this.props.allowedMIMETypes && !this.props.allowedMIMETypes.includes(file.type)) {
            this.notification.add(
                _t(`Oops! '%(fileName)s' didn’t upload since its format isn’t allowed.`, {
                    fileName: file.name,
                }),
                {
                    type: "danger",
                }
            );
            return false;
        }
        return true;
    }

    async onSelectFileButtonClick(ev) {
        if (this.props.onClick) {
            const ok = await this.props.onClick(ev);
            if (ok !== undefined && !ok) {
                return;
            }
        }
        this.fileInputRef()?.click();
    }
}
