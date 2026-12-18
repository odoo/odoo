import {
    DocumentSelector,
    renderStaticFileBox,
} from "@html_editor/main/media/media_dialog/document_selector";
import { Plugin } from "@html_editor/plugin";
import { isEmpty } from "@html_editor/utils/dom_info";
import { closestElement, firstLeaf, lastLeaf } from "@html_editor/utils/dom_traversal";
import { nodeSize } from "@html_editor/utils/position";
import { withSequence } from "@html_editor/utils/resource";
import { _t } from "@web/core/l10n/translation";
import { isHtmlContentSupported } from "@html_editor/core/selection_plugin";
import { DISABLED_NAMESPACE } from "../toolbar/toolbar_plugin";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { FileModel } from "@web/core/file_viewer/file_model";
import { downloadFile } from "@web/core/network/download";

export class FilePlugin extends Plugin {
    static id = "file";
    static dependencies = ["clipboard", "dom", "history", "selection"];
    static defaultConfig = {
        allowFile: true,
    };
    /** @type {import("plugins").EditorResources} */
    resources = {
        user_commands: {
            id: "uploadFile",
            title: _t("Upload a file"),
            description: _t("Add a download box"),
            icon: "fa-upload",
            run: this.uploadAndInsertFiles.bind(this),
            isAvailable: (selection) =>
                this.isUploadCommandAvailable(selection) && isHtmlContentSupported(selection),
        },
        powerbox_items: {
            categoryId: "media",
            commandId: "uploadFile",
            keywords: [_t("file"), _t("document")],
        },
        power_buttons: withSequence(5, {
            commandId: "uploadFile",
            description: _t("Upload a file"),
        }),
        is_node_splittable_predicates: (node) => {
            if (node.classList?.contains("o_file_box")) {
                return false;
            }
        },
        ...(this.config.allowFile &&
            this.config.allowMediaDocuments && {
                media_dialog_extra_tabs: {
                    id: "DOCUMENTS",
                    title: _t("Documents"),
                    Component: this.componentForMediaDialog,
                    sequence: 15,
                },
            }),
        selectors_for_feff_providers: () => ".o_file_box",
        toolbar_namespace_providers: withSequence(
            80,
            (targetedNodes, editableSelection) =>
                closestElement(editableSelection.anchorNode, ".o_file_box") && DISABLED_NAMESPACE
        ),
        is_functional_empty_node_predicates: (node) => {
            if (node?.nodeName === "SPAN" && node.classList.contains("o_file_box")) {
                return true;
            }
        },
        is_node_editable_predicates: (node) => {
            if (node?.nodeName === "SPAN" && node.classList.contains("o_file_box")) {
                return false;
            }
        },
        is_powerbox_available_predicates: (node) => {
            if (closestElement(node, ".o_file_box")) {
                return false;
            }
        },
        are_shorthands_available_predicates: (node) => {
            if (closestElement(node, ".o_file_box")) {
                return false;
            }
        },

        /** Overrides */
        paste_overrides: (selection, clipboardData) => {
            if (closestElement(selection.anchorNode, ".o_file_box")) {
                this.dependencies.clipboard.pasteText(
                    clipboardData.getData("text/plain")
                );
                return true;
            }
        },
    };

    setup() {
        this.attachmentViewer = this.services.fileViewer();
        this.addDomListener(this.editable, "click", this.onClick);
        this.addDomListener(this.editable, "keydown", this.onKeyDown);
        this.addDomListener(this.document, "pointerdown", this.onPointerDown);
    }

    onClick(ev) {
        // Handles file preview/download from file icon click
        const fileImage = closestElement(ev.target, ".o_file_image");
        if (fileImage) {
            this.onClickFileImage(fileImage);
            return;
        }

        // Handles filename editing and cursor placement
        const fileNameEl = closestElement(ev.target, ".o_file_name_container .o_link_readonly");
        if (!fileNameEl || fileNameEl.isContentEditable) {
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        fileNameEl.setAttribute("contenteditable", "true");

        let anchorNode, anchorOffset;
        if (this.document.caretPositionFromPoint) {
            // Firefox API
            const pos = this.document.caretPositionFromPoint(ev.clientX, ev.clientY);
            anchorNode = pos?.offsetNode;
            anchorOffset = pos?.offset;
        } else if (this.document.caretRangeFromPoint) {
            // Chrome / Safari API
            const range = document.caretRangeFromPoint(ev.clientX, ev.clientY);
            anchorNode = range?.startContainer;
            anchorOffset = range?.startOffset;
        }

        // Place the cursor at the click position if it is inside filename,
        // otherwise fall back to placing it at the start.
        if (anchorNode && fileNameEl.contains(anchorNode)) {
            this.dependencies.selection.setSelection({ anchorNode, anchorOffset });
        } else {
            this.dependencies.selection.setCursorStart(fileNameEl);
        }
    }

    onKeyDown(ev) {
        const fileNameEl = closestElement(ev.target, ".o_file_name_container .o_link_readonly");
        if (!fileNameEl) {
            return;
        }
        const selection = this.dependencies.selection.getEditableSelection();
        const firstLeafNode = firstLeaf(fileNameEl);
        const lastLeafNode = lastLeaf(fileNameEl);
        switch (ev.key) {
            case "ArrowLeft":
                if (
                    selection.isCollapsed &&
                    (isEmpty(fileNameEl) ||
                        (selection.anchorNode === firstLeafNode && selection.anchorOffset === 0))
                ) {
                    ev.preventDefault();
                }
                break;
            case "ArrowRight":
                if (
                    selection.isCollapsed &&
                    (isEmpty(fileNameEl) ||
                        (selection.anchorNode === lastLeafNode &&
                            selection.anchorOffset === nodeSize(lastLeafNode)))
                ) {
                    ev.preventDefault();
                }
                break;
            case "ArrowUp":
                ev.preventDefault();
                this.dependencies.selection.setCursorStart(fileNameEl);
                break;
            case "ArrowDown":
                ev.preventDefault();
                this.dependencies.selection.setCursorEnd(fileNameEl);
                break;
            case "Enter":
                ev.preventDefault();
                break;
        }
    }

    onPointerDown(ev) {
        const activeElement = this.document.activeElement;
        const fileNameEl = closestElement(activeElement, ".o_file_name_container .o_link_readonly");
        if (!fileNameEl || fileNameEl.contains(ev.target)) {
            return;
        }
        activeElement.setAttribute("contenteditable", "false");
    }

    get recordInfo() {
        return this.config.getRecordInfo?.() || {};
    }

    isUploadCommandAvailable() {
        return this.config.allowFile;
    }

    get componentForMediaDialog() {
        return DocumentSelector;
    }

    async uploadAndInsertFiles() {
        // Upload
        const uploadParams = this.config.publicAttachments ? {} : { ...this.recordInfo };
        const attachments = await this.services.uploadLocalFiles.upload(uploadParams, {
            multiple: true,
            accessToken: true,
        });
        if (!attachments.length) {
            // No files selected or error during upload
            this.editable.focus();
            return;
        }
        if (!this.config.publicAttachments) {
            const { id, resId, fieldName } = this.recordInfo;
            this.services["pending_attachment_service"]?.addPendingAttachments(
                id,
                attachments.map((attachment) => attachment.id),
                !resId,
                fieldName
            );
        }
        if (this.config.onAttachmentChange) {
            attachments.forEach(this.config.onAttachmentChange);
        }
        // Render
        const fileCards = attachments.map(this.renderDownloadBox.bind(this));
        // Insert
        fileCards.forEach(this.dependencies.dom.insert);
        this.dependencies.history.commit();
    }

    renderDownloadBox(attachment) {
        const url = this.services.uploadLocalFiles.getURL(attachment, {
            download: true,
            unique: true,
            accessToken: true,
        });
        const { name: filename, mimetype, id } = attachment;
        return renderStaticFileBox(filename, mimetype, url, id, this.document);
    }

    onClickFileImage(fileImage) {
        const fileBox = closestElement(fileImage, ".o_file_box");
        let attachmentId = fileBox.dataset.attachmentId;
        if (!/^\d+$/.test(attachmentId || "")) {
            const link = fileBox.querySelector(".o_link_readonly");
            if (link) {
                const url = new URL(link.href);
                const matches = url.pathname.match(/^\/web\/content\/(\d+)$/);
                if (matches) {
                    attachmentId = matches[1];
                }
            }
        }
        if (!attachmentId) {
            return;
        }
        const fileModel = Object.assign(new FileModel(), {
            id: attachmentId,
            name: fileImage.title,
            mimetype: fileImage.dataset.mimetype,
        });
        if (fileModel.isViewable) {
            this.attachmentViewer.open(fileModel);
        } else {
            // If not viewable, download it
            try {
                downloadFile(fileModel.downloadUrl);
            } catch {
                this.services.dialog.add(AlertDialog, {
                    body: _t(
                        "Oops, the file %s could not be found. Please replace this file box by a new one to re-upload the file.",
                        fileModel.name
                    ),
                    title: _t("Missing File"),
                    confirm: () => {},
                    confirmLabel: _t("Close"),
                });
            }
        }
    }
}
