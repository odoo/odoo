import { t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { Attachment, FileSelector, IMAGE_MIMETYPES } from "./file_selector";
import { renderToElement } from "@web/core/utils/render";

export class DocumentAttachment extends Attachment {
    static template = "html_editor.DocumentAttachment";

    documentAttachmentProps = useProps({
        selectAttachment: t.function(),
    });
}

export class DocumentSelector extends FileSelector {
    static mediaSpecificClasses = ["o_file_box"];
    static mediaSpecificStyles = [];
    static mediaExtraClasses = [];
    static tagNames = ["SPAN"];
    static attachmentsListTemplate = "html_editor.DocumentsListTemplate";
    static components = {
        ...FileSelector.components,
        DocumentAttachment,
    };

    setup() {
        super.setup();

        this.uploadText = _t("Upload a document");
        this.urlPlaceholder = "https://www.odoo.com/mydocument";
        this.addText = _t("Add URL");
        this.searchPlaceholder = _t("Search a document");
        this.allLoadedText = _t("All documents have been loaded");
    }

    get attachmentsDomain() {
        const domain = super.attachmentsDomain;
        domain.push(["mimetype", "not in", IMAGE_MIMETYPES], ["url", "not =like", "/web/font/%"]);
        // The assets should not be part of the documents.
        // All assets begin with '/web/assets/', see _get_asset_template_url().
        domain.unshift("&", "|", ["url", "=", null], "!", ["url", "=like", "/web/assets/%"]);
        return domain;
    }

    async onClickDocument(document) {
        this.selectAttachment(document);
        await this.props.save();
    }

    selectInitialMedia() {
        return super.selectInitialMedia() && this.props.media.classList.contains("o_file_box");
    }

    async fetchAttachments(...args) {
        const attachments = await super.fetchAttachments(...args);

        if (this.selectInitialMedia()) {
            for (const attachment of attachments) {
                if (
                    `/web/content/${attachment.id}` ===
                    this.props.media.querySelector("a")?.getAttribute("href")?.replace(/[?].*/, "")
                ) {
                    this.selectAttachment(attachment);
                }
            }
        }
        return attachments;
    }

    /**
     * Utility method used by the MediaDialog component.
     */
    static async createElements(selectedMedia, { orm, document = window.document } = {}) {
        return Promise.all(
            selectedMedia.map(async (attachment) => {
                let url = `/web/content/${encodeURIComponent(
                    attachment.id
                )}?unique=${encodeURIComponent(attachment.checksum)}&download=true`;
                if (!attachment.public) {
                    let accessToken = attachment.access_token;
                    if (!accessToken) {
                        [accessToken] = await orm.call("ir.attachment", "generate_access_token", [
                            attachment.id,
                        ]);
                    }
                    url += `&access_token=${encodeURIComponent(accessToken)}`;
                }
                return this.renderFileElement(attachment, url, document);
            })
        );
    }

    static renderFileElement(attachment, downloadUrl, document) {
        return renderStaticFileBox(
            attachment.name,
            attachment.mimetype,
            downloadUrl,
            attachment.id,
            document,
            attachment.type === "url" ? attachment.url : undefined
        );
    }
}

export function renderStaticFileBox(
    filename,
    mimetype,
    downloadUrl,
    id,
    document = window.document,
    url
) {
    const rootSpan = document.createElement("span");
    rootSpan.classList.add("o_file_box", "o-contenteditable-false");
    rootSpan.contentEditable = false;
    rootSpan.dataset.attachmentId = id;
    if (url) {
        rootSpan.dataset.url = url;
    }
    const parts = filename.split(".");
    rootSpan.dataset.extension = parts.length > 1 ? parts.pop() : "";
    const bannerElement = renderToElement("html_editor.StaticFileBox", {
        fileModel: { filename, mimetype, downloadUrl },
    });
    rootSpan.append(document.importNode(bannerElement, true));
    return rootSpan;
}
