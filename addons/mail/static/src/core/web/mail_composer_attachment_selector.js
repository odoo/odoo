import { dataUrlToBlob } from "@mail/core/common/attachment_uploader_hook";
import { registry } from "@web/core/registry";
import { Record } from "@web/model/relational_model/record";

import { Component, types, useProps } from "@odoo/owl";
import { FileUploader } from "@web/views/fields/file_handler";

import { useMailComposerAttachmentsUploader } from "./mail_composer_attachment_hook";

export class MailComposerAttachmentSelector extends Component {
    static template = "mail.MailComposerAttachmentSelector";
    static components = { FileUploader };

    setup() {
        this.props = useProps({ record: types.instanceOf(Record) });
        this.doUpload = useMailComposerAttachmentsUploader(() => this.props.record);
    }

    /** @param {Object} data */
    async onFileUploaded({ data, name, type }) {
<<<<<<< 31f77844c205873fce4f253f016481af49d74e79
        await this.doUpload([new File([dataUrlToBlob(data, type)], name, { type })]);
||||||| 9b4c03e6e596ba05a1268865dcb68968fa1d170a
        let resIds;
        if (this.props.record.resModel === "mail.scheduled.message") {
            resIds = [this.props.record.data.res_id.resId];
        } else {
            // composer does not store res_ids past a certain limit, assume active_ids is used
            resIds = this.props.record.data.res_ids
                ? JSON.parse(this.props.record.data.res_ids)
                : this.props.record.context.active_ids;
        }

        const uploadFile = async () => {
            const thread = await this.mailStore["mail.thread"].insert({
                model: this.props.record.data.model || this.props.record.context.active_model,
                id: resIds[0],
            });
            const file = new File([dataUrlToBlob(data, type)], name, { type });
            const syncAttachmentsToThreadComposer =
                this.props.record.context.sync_attachments_to_thread_composer;
            let composer = syncAttachmentsToThreadComposer ? thread.composer : undefined;
            // Use an isolated composer object instead of thread.composer to
            // avoid pushing into the main thread's composer.attachments list,
            // which is observed by the chatter.
            if (this.props.record.resModel === "mail.scheduled.message") {
                composer = { attachments: [] };
            }
            const attachment = await this.attachmentUploadService.upload(thread, composer, file);
            if (attachment) {
                await this.operations.saveRecord([attachment.id]);
            }
        };
        await this.doUpload(uploadFile());
=======
        let resIds;
        if (this.props.record.resModel === "mail.scheduled.message") {
            resIds = [this.props.record.data.res_id.resId];
        } else {
            // composer does not store res_ids past a certain limit, assume active_ids is used
            resIds = this.props.record.data.res_ids
                ? JSON.parse(this.props.record.data.res_ids)
                : this.props.record.context.active_ids;
        }

        const uploadFile = async () => {
            const thread = await this.mailStore["mail.thread"].insert({
                model: this.props.record.data.model || this.props.record.context.active_model,
                id: resIds[0],
            });
            const file = new File([dataUrlToBlob(data, type)], name, { type });
            const syncAttachmentsToThreadComposer =
                this.props.record.context.sync_attachments_to_thread_composer;
            let composer = syncAttachmentsToThreadComposer ? thread.composer : undefined;
            // Use an isolated composer object instead of thread.composer to
            // avoid pushing into the main thread's composer.attachments list,
            // which is observed by the chatter. Same when editing a message:
            // the files belong to that message, not to the next one posted.
            if (
                this.props.record.resModel === "mail.scheduled.message" ||
                this.props.record.context.default_message_id
            ) {
                composer = { attachments: [] };
            }
            const attachment = await this.attachmentUploadService.upload(thread, composer, file);
            if (attachment) {
                await this.operations.saveRecord([attachment.id]);
            }
        };
        await this.doUpload(uploadFile());
>>>>>>> 2b7354d661b5bb56ca73ec2a96b2127d14e02c1a
    }
}

export const mailComposerAttachmentSelector = {
    component: MailComposerAttachmentSelector,
};

registry
    .category("fields")
    .add("mail_composer_attachment_selector", mailComposerAttachmentSelector);
