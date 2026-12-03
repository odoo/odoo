import { registerMessageAction } from "@mail/core/common/message_actions";
import { MessageForwardDialog } from "@mail/discuss/core/web/message_forward_dialog";

import { _t } from "@web/core/l10n/translation";

registerMessageAction("forward-to-conversations", {
    condition: ({ ancestors, message, store }) =>
        !ancestors.inMessagingMenu &&
        store.self_user?.share === false &&
        message.canForwardToConversations,
    icon: "forward",
    name: _t("Forward"),
    onSelected: ({ message, store }) =>
        store.env.services.dialog.add(MessageForwardDialog, { message }),
    sequence: 30,
});
