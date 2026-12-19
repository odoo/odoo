import { RecipientTag } from "@mail/core/web/recipient_tag";

import { patch } from "@web/core/utils/patch";

patch(RecipientTag.prototype, {
    get hasAvatarCard() {
        // The card reads the partner and links to its backend form, both unavailable to portal users.
        return false;
    },
});
