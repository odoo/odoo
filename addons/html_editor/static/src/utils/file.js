import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { FileModel } from "@web/core/file_viewer/file_model";
import { _t } from "@web/core/l10n/translation";

export function getFileBoxFileModel(fileBoxEl) {
    const fileImageEl = fileBoxEl.querySelector(".o_file_image");
    const fileLinkEl = fileBoxEl.querySelector(".o_file_name_container a");
    return Object.assign(new FileModel(), {
        // Older file boxes only have the id in their link.
        id: fileLinkEl.pathname.match(/\/web\/content\/(\d+)/)[1],
        name: fileLinkEl.textContent || fileImageEl.title,
        mimetype: fileImageEl.dataset.mimetype,
        // Visitors need the token to read a non-public attachment.
        access_token: new URLSearchParams(fileLinkEl.search).get("access_token"),
    });
}

export async function isFileMissing(fileModel) {
    const { status } = await fetch(fileModel.downloadUrl, { method: "HEAD", redirect: "manual" });
    return status === 404;
}

export function showMissingFileDialog(dialogService, { title, body }) {
    dialogService.add(AlertDialog, { title, body, confirmLabel: _t("Close") });
}
