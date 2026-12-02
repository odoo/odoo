import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { DropzonePlugin } from "@web/core/dropzone/dropzone_plugin";
import { checkFileSize } from "@web/core/utils/files";
import { FileUploadPlugin } from "@web/core/file_upload/file_upload_plugin";
import { download } from "@web/core/network/download";
import { standardFieldProps } from "../standard_field_props";
import { FileUploader } from "../file_handler";
import { _t } from "@web/core/l10n/translation";

import { Component, onWillDestroy, signal, t, useProps, usePlugin } from "@odoo/owl";

export const MAX_FILENAME_SIZE_BYTES = 0xff; // filenames do not exceed 255 bytes on Linux/Windows/MacOS

export const binaryFieldProps = {
    ...standardFieldProps,
    acceptedFileExtensions: t.string().optional("*"),
    // See https://www.iana.org/assignments/media-types/media-t.xhtml
    allowedMIMETypes: t.string().optional(),
    fileNameField: t.string().optional(),
    // Show a button instead of file size when there is no file name
    useReplaceButton: t.boolean().optional(),
    dropzone: t.boolean().optional(),
};

export class BinaryField extends Component {
    static template = "web.BinaryField";
    static components = {
        FileUploader,
    };
    props = useProps(binaryFieldProps);

    root = signal.ref();
    fileUpload = usePlugin(FileUploadPlugin);

    setup() {
        this.notification = useService("notification");
        if (this.props.dropzone) {
            const removeDropzone = usePlugin(DropzonePlugin).add(this.root, {
                onDrop: (files) => this.onDrop(files),
                isEnabled: () => !this.props.readonly,
            });
            onWillDestroy(removeDropzone);
        }
    }

    async onDrop([file]) {
        if (!file || !checkFileSize(file.size, this.notification)) {
            return;
        }
        if (this.props.allowedMIMETypes && !this.props.allowedMIMETypes.includes(file.type)) {
            this.notification.add(
                _t("Oops! '%(fileName)s' didn’t upload since its format isn’t allowed.", {
                    fileName: file.name,
                }),
                { type: "danger" }
            );
            return;
        }
        await this.fileUpload.readFile(file, (data) =>
            this.update({ name: file.name, data: data.split(",")[1] })
        );
    }

    get fileName() {
        let fileName = this.props.record.data[this.props.fileNameField] || "";
        const value = this.props.record.data[this.props.name];
        if (!fileName && value && typeof value === "object" && "filename" in value) {
            fileName = value.filename || "";
        }
        if (!fileName && !(value && !this.props.useReplaceButton)) {
            return false;
        }
        return fileName.slice(0, MAX_FILENAME_SIZE_BYTES);
    }

    update({ data, name }) {
        const { fileNameField, record } = this.props;
        const payload = data
            ? {
                  filename: name,
                  content: data,
              }
            : false;
        const changes = { [this.props.name]: payload };

        if (fileNameField in record.fields && record.data[fileNameField] !== name) {
            changes[fileNameField] = name || "";
        }

        return this.props.record.update(changes);
    }

    getDownloadData() {
        return {
            model: this.props.record.resModel,
            id: this.props.record.resId,
            field: this.props.name,
            filename_field: this.props.fileNameField || "",
            filename: this.fileName || "",
            download: true,
        };
    }

    async onFileDownload() {
        await download({
            data: this.getDownloadData(),
            url: "/web/content",
        });
    }
}

export class ListBinaryField extends BinaryField {
    static template = "web.ListBinaryField";
}

export const binaryField = {
    component: BinaryField,
    displayName: _t("File"),
    supportedOptions: [
        {
            label: _t("Accepted file extensions"),
            name: "accepted_file_extensions",
            type: "string",
        },
        {
            label: _t("Allowed file mimetype"),
            name: "allowed_mime_type",
            type: "string",
        },
        {
            label: _t("Drop a file on the field"),
            name: "dropzone",
            type: "boolean",
        },
    ],
    supportedTypes: ["binary"],
    extractProps: ({ attrs, options }) => ({
        acceptedFileExtensions: options.accepted_file_extensions,
        allowedMIMETypes: options.allowed_mime_type,
        fileNameField: attrs.filename,
        useReplaceButton: options.use_replace_button,
        dropzone: options.dropzone,
    }),
};

export const listBinaryField = {
    ...binaryField,
    component: ListBinaryField,
};

registry.category("fields").add("binary", binaryField);
registry.category("fields").add("list.binary", listBinaryField);
