import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { FileUploadPlugin } from "@web/core/file_upload/file_upload_plugin";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

import { Component, signal, usePlugin, xml } from "@odoo/owl";

export class UploadProgress extends Component {
    // inline: this main component is also loaded by bundles without the view templates (public spreadsheet)
    static template = xml`
        <div t-if="this.uploads.length" class="o_upload_progress position-fixed bottom-0 end-0 d-flex flex-column m-3 rounded border bg-view shadow-lg small overflow-hidden">
            <div t-if="this.uploads.length > 1" class="o_upload_progress_header d-flex align-items-center gap-1 py-2 ps-3 pe-2 fw-bold">
                <span class="flex-grow-1 text-truncate" t-out="this.summary"/>
                <button class="btn btn-link text-reset p-1 oi oi-fw o_upload_progress_toggle"
                    t-att-data-icon="this.collapsed() ? 'expand_less' : 'expand_more'"
                    t-att-title="this.collapsed() ? this.expandLabel : this.collapseLabel"
                    t-on-click="() => this.collapsed.set(!this.collapsed())"/>
                <button class="btn btn-link text-reset p-1 oi oi-fw o_upload_progress_close" data-icon="close"
                    t-att-title="this.closeLabel" t-on-click="this.onClose"/>
            </div>
            <div t-if="!this.collapsed() or this.uploads.length === 1" class="o_upload_progress_list overflow-y-auto">
                <div t-foreach="this.uploads" t-as="upload" t-key="upload.id"
                    class="o_upload_progress_item d-flex align-items-center gap-2 py-2 ps-3 pe-2">
                    <i class="oi oi-fw" t-att-class="{ 'text-success': upload.done() }" t-att-data-icon="upload.done() ? 'check' : 'cloud_upload'"/>
                    <div class="d-flex flex-column flex-grow-1 gap-1 overflow-hidden">
                        <span class="text-truncate" t-out="this.getLabel(upload)"/>
                        <div t-if="!upload.done()" class="progress" role="progressbar" aria-valuemin="0" aria-valuemax="100"
                            t-att-aria-valuenow="Math.round(upload.progress() * 100)" t-att-aria-label="upload.title">
                            <div class="progress-bar" t-att-class="{ 'progress-bar-striped progress-bar-animated': upload.progress() === 1 }"
                                t-att-style="'width: ' + upload.progress() * 100 + '%'"/>
                        </div>
                    </div>
                    <button t-if="upload.done()" class="o_upload_progress_remove btn btn-link text-reset p-1 oi oi-fw" data-icon="close"
                        t-att-title="this.removeLabel" t-on-click="() => this.fileUpload.removeUpload(upload)"/>
                    <button t-elif="upload.progress() &lt; 1" class="o_upload_progress_cancel btn btn-link text-reset p-1 oi oi-fw" data-icon="close"
                        t-att-title="this.cancelLabel" t-on-click="() => this.onCancel(upload)"/>
                </div>
            </div>
        </div>`;
    fileUpload = usePlugin(FileUploadPlugin);
    collapsed = signal(false);
    collapseLabel = _t("Minimize");
    expandLabel = _t("Maximize");
    closeLabel = _t("Close");
    removeLabel = _t("Remove");
    cancelLabel = _t("Cancel Upload");

    setup() {
        this.dialogService = useService("dialog");
    }

    get uploads() {
        return this.fileUpload.uploads();
    }

    get summary() {
        return _t("%(done)s of %(total)s uploaded", {
            done: this.uploads.filter((upload) => upload.done()).length,
            total: this.uploads.length,
        });
    }

    getLabel(upload) {
        if (upload.done()) {
            return _t("Uploaded %s", upload.title);
        }
        return upload.progress() < 1
            ? _t("Uploading %s", upload.title)
            : _t("Processing %s", upload.title);
    }

    onCancel(upload) {
        this.dialogService.add(ConfirmationDialog, {
            body: _t("Do you really want to cancel the upload of %s?", upload.title),
            confirm: () => upload.abort(),
        });
    }

    onClose() {
        const close = () => {
            for (const upload of this.uploads.filter((upload) => upload.progress() < 1)) {
                upload.abort();
            }
            for (const upload of this.uploads.filter((upload) => upload.done())) {
                this.fileUpload.removeUpload(upload);
            }
        };
        if (this.uploads.some((upload) => upload.progress() < 1)) {
            this.dialogService.add(ConfirmationDialog, {
                body: _t("Do you really want to cancel the uploads in progress?"),
                confirm: close,
            });
        } else {
            close();
        }
    }
}

registry.category("main_components").add("UploadProgress", { Component: UploadProgress });
