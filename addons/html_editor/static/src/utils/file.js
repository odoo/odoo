import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { FileModel } from "@web/core/file_viewer/file_model";
import { _t } from "@web/core/l10n/translation";
import { downloadFile } from "@web/core/network/download";

/**
 * Returns the file model used to preview the file of a static file box.
 *
 * @param {HTMLElement} fileImage
 */
export function getFileBoxFileModel(fileImage) {
    const fileBox = fileImage.closest(".o_file_box");
    // We use the url text content as file name.
    const fileName =
        fileBox.querySelector(".o_file_name_container")?.textContent || fileImage.title;
    // The download link carries the access token that lets portal users load the file.
    const link = fileBox.querySelector(".o_file_name_container .o_link_readonly");
    return Object.assign(new FileModel(), {
        id: fileBox.dataset.attachmentId,
        name: fileName,
        mimetype: fileImage.dataset.mimetype,
        access_token: link && new URL(link.href).searchParams.get("access_token"),
    });
}

/**
 * Downloads the attachment, or shows the "Missing File" alert when it cannot be found.
 *
 * @param {FileModel} fileModel
 * @param {Object} dialogService
 */
export async function downloadAttachment(fileModel, dialogService) {
    try {
        await downloadFile(fileModel.downloadUrl);
    } catch {
        dialogService.add(AlertDialog, {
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
