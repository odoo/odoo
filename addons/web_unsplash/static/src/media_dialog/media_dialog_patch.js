import { MediaDialog } from "@html_editor/main/media/media_dialog/media_dialog";
import { TABS } from "@html_editor/main/media/media_dialog/media_dialog_utils"
import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";

patch(MediaDialog.prototype, {
    setup() {
        super.setup();
        this.unsplashService = useService("unsplash");
    },

    async preProcessSave() {
        const selectedImages = this.selectedMedia[TABS.IMAGES.id];
        if (selectedImages) {
            const unsplashRecords = selectedImages.filter(
                (media) => media.mediaType === "unsplashRecord"
            );
            if (unsplashRecords.length) {
                const isUploaded = await this.unsplashService.uploadUnsplashRecords(
                    unsplashRecords,
                    { resModel: this.props.resModel, resId: this.props.resId },
                    (attachments) => {
                        this.selectedMedia[TABS.IMAGES.id] = this.selectedMedia[
                            TABS.IMAGES.id
                        ].filter((media) => media.mediaType !== "unsplashRecord");
                        this.selectedMedia[TABS.IMAGES.id] = this.selectedMedia[
                            TABS.IMAGES.id
                        ].concat(
                            attachments.map((attachment) => ({
                                ...attachment,
                                mediaType: "attachment",
                            }))
                        );
                    }
                );
                if (!isUploaded) {
                    // Keep the dialog open with its selection so the user can retry.
                    return false;
                }
            }
        }
        return super.preProcessSave(...arguments);
    },
});
