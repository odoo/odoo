import { dataUrlToBlob } from "@mail/core/common/attachment_uploader_hook";
import { AttachmentUploadPlugin } from "@mail/core/common/attachment_upload_plugin";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { onWillStart, Component, signal, usePlugin, useProps } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { FileUploader } from "@web/views/fields/file_handler";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/**
 * Component used to select attachments from account.move.send.wizard
 * it allows selecting from the account.move attachments
 * and adding other attachments from the user computer
 */
export class AccountMoveSendAttachmentsSelector extends Component {
    static template = "account.AccountMoveSendAttachmentsSelector";
    static components = { Dropdown, DropdownItem, FileUploader };
    props = useProps(standardFieldProps);

    fileUploadTriggerRef = signal.ref();

    setup() {
        this.orm = useService("orm");
        this.mailStore = usePlugin(StorePlugin);
        this.attachmentUpload = usePlugin(AttachmentUploadPlugin);

        onWillStart(async () => {
            const moveAttachments = await this.orm.searchRead(
                "ir.attachment",
                [
                    ["res_id", "=", this.props.record.data.move_id.id],
                    ["res_model", "=", this.props.record.data.model],
                ],
                ["id", "name", "mimetype"]
            );

            const existingIds = new Set(this.attachments.map((a) => a.id));
            this.props.record.update({
                [this.props.name]: this.attachments.concat(
                    moveAttachments
                        .filter((a) => !existingIds.has(a.id))
                        .map((attachment) => ({
                            id: attachment.id,
                            name: attachment.name,
                            mimetype: attachment.mimetype,
                            placeholder: false,
                            manual: false,
                            protect_from_deletion: true,
                            skip: true,
                        }))
                ),
            });
        });
    }

    get attachments() {
        return this.props.record.data[this.props.name] || [];
    }

    get dropdownAttachments() {
        return this.attachments.filter((a) => a.skip);
    }

    get availableAttachmentsCount() {
        return this.dropdownAttachments.length;
    }

    async onFileUploaded({ name, data, type }) {
        const thread = await this.mailStore["mail.thread"].insert({
            id: this.props.record.data.move_id.id,
            model: this.props.record.data.model,
        });

        const file = new File([dataUrlToBlob(data, type)], name, { type });
        const attachment = await this.attachmentUpload.upload(thread, thread.composer, file);

        const fileDict = {
            id: attachment.id,
            name: attachment.name,
            mimetype: attachment.mimetype,
            placeholder: false,
            manual: true,
        };
        this.props.record.update({ [this.props.name]: this.attachments.concat([fileDict]) });
    }

    deleteSkip(attachment) {
        delete attachment["skip"];
    }

    triggerFileUpload(condition = true) {
        if (condition) {
            this.fileUploadTriggerRef()?.click();
        }
    }
}

export const accountMoveSendAttachmentsSelector = {
    component: AccountMoveSendAttachmentsSelector,
};

registry
    .category("fields")
    .add("account_move_send_attachments_selector", accountMoveSendAttachmentsSelector);
