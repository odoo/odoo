import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { usePlugin } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { UserMenu } from "@web/webclient/user_menu/user_menu";

Object.assign(UserMenu.components, { DiscussAvatar });

patch(UserMenu.prototype, {
    setup() {
        super.setup();
        this.store = usePlugin(StorePlugin);
    },
});
