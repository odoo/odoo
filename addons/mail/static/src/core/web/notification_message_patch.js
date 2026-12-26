import { NotificationMessage } from "@mail/core/common/notification_message";
import { useMentionPreview } from "@mail/core/web/mention_preview_hook";

import { patch } from "@web/core/utils/patch";

/** @type {NotificationMessage} */
const notificationMessagePatch = {
    setup() {
        super.setup(...arguments);
        this.previewMention = useMentionPreview();
    },
    /**
     * @override
     * @param {MouseEvent} ev
     */
    async onClickNotificationMessage(ev) {
        if (this.previewMention(ev)) {
            return;
        }
        await super.onClickNotificationMessage(...arguments);
    },
};
patch(NotificationMessage.prototype, notificationMessagePatch);
