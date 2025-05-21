import { messageActionsRegistry } from "@mail/core/common/message_actions";
import { patch } from "@web/core/utils/patch";

/**
 * Editing the user's review of a course opens the rating popup, to change the rating too:
 * the course header composer handles "edit_rating_message" (see portal_rating_composer.js).
 * Other messages keep the inline edition.
 */
patch(messageActionsRegistry.get("edit"), {
    onSelected(params) {
        const { closeMenu, message } = params;
        const detail = { message, handled: false };
        message.store.env.bus.trigger("edit_rating_message", detail);
        if (!detail.handled) {
            return super.onSelected(params);
        }
        closeMenu?.();
    },
});
