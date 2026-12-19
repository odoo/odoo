import { markup } from "@odoo/owl";
import { HistoryDialog } from "@html_editor/components/history_dialog/history_dialog";
import { getHtmlFieldMetadata, setHtmlFieldMetadata } from "@html_editor/fields/html_field";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";

/**
 * Open the version history of a versioned html field (see `html.field.history.mixin`)
 * and let the user restore one of its previous versions.
 *
 *
 * @param {Object} params
 * @param {import("@web/model/relational_model/record").Record} params.record
 * @param {Object} params.dialog
 * @param {Object} params.notification
 * @param {string} params.title
 * @param {string} params.noHistoryMessage
 * @param {string} params.emptyContentMessage
 * @param {string} [params.fieldName="description"]
 */
export function openVersionHistoryDialog({
    record,
    dialog,
    notification,
    title,
    noHistoryMessage,
    emptyContentMessage,
    fieldName = "description",
}) {
    const historyMetadata = record.data["html_field_history_metadata"]?.[fieldName];
    if (!historyMetadata) {
        notification.add(noHistoryMessage);
        return;
    }

    dialog.add(HistoryDialog, {
        title,
        noContentHelper: markup`
            <span class='text-muted fst-italic'>${emptyContentMessage}</span>`,
        recordId: record.resId,
        recordModel: record.resModel,
        versionedFieldName: fieldName,
        historyMetadata,
        restoreRequested: (html, close) => {
            dialog.add(ConfirmationDialog, {
                title: _t("Are you sure you want to restore this version ?"),
                body: _t(
                    "Restoring will replace the current content with the selected version. Any unsaved changes will be lost."
                ),
                confirm: () => {
                    // keep the editor's history metadata, otherwise saving after a restore fails
                    const contentMetadata = getHtmlFieldMetadata(record.data[fieldName]);
                    record.update({ [fieldName]: setHtmlFieldMetadata(html, contentMetadata) });
                    close();
                },
                confirmLabel: _t("Restore"),
            });
        },
    });
}
