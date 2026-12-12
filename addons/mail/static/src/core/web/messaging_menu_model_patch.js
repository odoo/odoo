import { MessagingMenu } from "@mail/core/public_web/messaging_menu/messaging_menu_model";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").MessagingMenu} */
const messagingMenuPatch = {
    setup() {
        super.setup(...arguments);
        this.onChange(
            () => [this.globalCounter],
            function onChangeGlobalCounter() {
                this.store.updateAppBadge();
            },
            { initialRun: false }
        );
    },
};
patch(MessagingMenu.prototype, messagingMenuPatch);
