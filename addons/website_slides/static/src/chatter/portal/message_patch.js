import { Message } from "@mail/core/common/message";
import { patch } from "@web/core/utils/patch";

patch(Message.prototype, {
    /**
     * Keep the rating popup in sync when an attachment of the user's review is removed from the
     * chatter, so that it doesn't post it again (see portal_rating_composer.js).
     */
    async onClickAttachmentUnlink(attachments) {
        await super.onClickAttachmentUnlink(...arguments);
        this.store.env.bus.trigger("rating_popup_composer_attachments_removed", {
            removedAttachmentIds: attachments
                .filter((attachment) => attachment.notIn(this.message.attachment_ids))
                .map(({ id }) => id),
        });
    },
});
