import { t } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { MediaDialog, mediaDialogProps } from "@html_editor/main/media/media_dialog/media_dialog";
import { TABS } from "@html_editor/main/media/media_dialog/media_dialog_utils";

// Passed by the builder when replacing a media, read below
Object.assign(mediaDialogProps, {
    closestSnippetEl: t.any().optional(),
});

patch(MediaDialog.prototype, {
    extraClassesToAdd() {
        const classes = super.extraClassesToAdd();
        const closestSnippetEl = this.props.closestSnippetEl;
        if (
            this.activeTab() == TABS.IMAGES.id &&
            closestSnippetEl?.matches(".s_social_media, .s_share")
        ) {
            classes.push("social_media_img");
            for (const element of this.props.media.classList) {
                if (element.match(/fa-\d{1}x/) || element == "small_social_icon") {
                    classes.push(element);
                }
            }
        }
        return classes;
    },
});
