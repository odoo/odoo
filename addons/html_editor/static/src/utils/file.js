import { FileModel } from "@web/core/file_viewer/file_model";

/**
 * Returns the file model used to preview or download the file of a static file
 * box.
 *
 * @param {HTMLElement} fileBoxEl
 * @returns {FileModel}
 */
export function getFileBoxFileModel(fileBoxEl) {
    const fileImageEl = fileBoxEl.querySelector(".o_file_image");
    const fileLinkEl = fileBoxEl.querySelector(".o_file_name_container a");
    return Object.assign(new FileModel(), {
        id: fileBoxEl.dataset.attachmentId,
        // We use the url text content as file name.
        name: fileLinkEl.textContent || fileImageEl.title,
        mimetype: fileImageEl.dataset.mimetype,
        // Non-public attachments can only be served with the link's token.
        access_token: new URLSearchParams(fileLinkEl.search).get("access_token"),
    });
}
