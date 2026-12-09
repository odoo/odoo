import { useSubEnv } from "@web/owl2/utils";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { X2ManyField, x2ManyField, x2ManyFieldProps } from "@web/views/fields/x2many/x2many_field";
import { t, useProps } from "@odoo/owl";
import { CustomMediaDialog } from "./custom_media_dialog";
import { getDataURLFromFile } from "@web/core/utils/urls";
import { saveMultipleAttachments } from "@web/core/utils/image_library";

export class X2ManyMediaViewer extends X2ManyField {
    static template = "html_editor.X2ManyMediaViewer";
    props = useProps({
        ...x2ManyFieldProps,
        convertToWebp: t.boolean().optional(),
        forceCreate: t.boolean().optional(),
        setAttachmentId: t.boolean().optional(),
        onlyImage: t.boolean().optional(),
    });

    setup() {
        super.setup();
        this.dialogs = useService("dialog");
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.supportedFields = ["image_1920", "image_1024", "image_512", "image_256", "image_128"];
        this.pendingAttachmentsService = useService("pending_attachment_service");
        useSubEnv({
            parentField: this.props.name,
            isParentReadonly: () => this.rendererProps.readonly,
        });

        const { model } = this.props.record;
        useBus(model.bus, "WILL_SAVE_URGENTLY", () => {
            // An urgent save doesn't call `onWillSaveRecord`.
            this.pendingAttachmentsService.addAttachmentsIdsToContext(this.props.record);
        });

        const onRecordDiscarded = model.hooks.onRecordDiscarded;
        const onWillSaveRecord = model.hooks.onWillSaveRecord;
        const onRecordSaved = model.hooks.onRecordSaved;
        model.hooks.onRecordDiscarded = (record, ...args) => {
            if (record.isNew) {
                this.pendingAttachmentsService.unlinkPendingAttachments(record.id);
            }
            return onRecordDiscarded(record, ...args);
        };
        model.hooks.onWillSaveRecord = (record, ...args) => {
            if (record.id === this.props.record.id) {
                this.pendingAttachmentsService.addAttachmentsIdsToContext(record);
            }
            return onWillSaveRecord(record, ...args);
        };
        model.hooks.onRecordSaved = (record, ...args) => {
            if (record.id === this.props.record.id) {
                this.pendingAttachmentsService.clearPendingAttachments(record.id);
                this.pendingAttachmentsService.clearAttachmentsIdsFromContext(record);
            }
            return onRecordSaved(record, ...args);
        };
    }

    addMedia() {
        this.dialogs.add(CustomMediaDialog, this.mediaDialogProps);
    }

    get mediaDialogProps() {
        return {
            save: (el) => {}, // Simple rebound to fake its execution
            multiImages: true,
            visibleTabs: this.props.onlyImage ? ["IMAGES"] : ["IMAGES", "VIDEOS"],
            imageSave: this.onImageSave.bind(this),
            videoSave: this.onVideoSave.bind(this),
            document: window.document,
            resModel: this.props.record.model.config.resModel,
            resId: this.props.record.model.config.resId,
            pendingAttachments:
                this.pendingAttachmentsService.pendingAttachmentIds[this.props.record.id] || [],
        };
    }

    async onVideoSave(videosInfo) {
        const videoInfo = videosInfo[0];
        let thumbnailData = null;
        if (videoInfo?.thumbnailUrl) {
            const fetchResult = await fetch(videoInfo.thumbnailUrl);
            const blob = await fetchResult.blob();
            thumbnailData = await getDataURLFromFile(blob);
        }

        const productImageRecords = this.props.record.data[this.props.name];
        productImageRecords.addNewRecord({ position: "bottom" }).then(async (record) => {
            record.update({
                name: videoInfo.platform + " - [Video]",
                video_url: videoInfo.embedUrl,
                image_1920: thumbnailData ? thumbnailData.split(",")[1] : null,
            });
        });
    }

    async onImageSave(attachments) {
        await saveMultipleAttachments(this.env, {
            attachments,
            targetRecord: this.props.record,
            targetFieldName: this.props.name,
            convertToWebp: this.props.convertToWebp,
            forceCreate: this.props.forceCreate,
            setAttachmentId: this.props.setAttachmentId,
        });
        if (this.props.setAttachmentId) {
            this.pendingAttachmentsService.addPendingAttachments(
                this.props.record.id,
                attachments.map((a) => a.id),
                this.props.record.isNew
            );
        }
    }

    async onAdd({ context, editable } = {}) {
        this.addMedia();
    }
}

export const x2ManyMediaViewer = {
    ...x2ManyField,
    component: X2ManyMediaViewer,
    relatedFields: ({ options }) => {
        if (options.set_attachment_id) {
            return [{ name: "name" }, { name: "attachment_id" }];
        }
        return [{ name: "name" }, { name: "image_1920" }, { name: "video_url" }];
    },
    extractProps: (
        { attrs, relatedFields, viewMode, views, widget, options, string },
        dynamicInfo
    ) => {
        const fieldProps = x2ManyField.extractProps(
            { attrs, relatedFields, viewMode, views, widget, options, string },
            dynamicInfo
        );
        return {
            ...fieldProps,
            convertToWebp: options.convert_to_webp,
            forceCreate: options.force_create,
            setAttachmentId: options.set_attachment_id,
            onlyImage: options.only_image,
        };
    },
};

registry.category("fields").add("x2_many_media_viewer", x2ManyMediaViewer);
