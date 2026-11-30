import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { usePlugin } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { BurgerMenu } from "@web/webclient/burger_menu/burger_menu";

Object.assign(BurgerMenu.components, { DiscussAvatar });

patch(BurgerMenu.prototype, {
    setup() {
        super.setup();
        this.store = usePlugin(StorePlugin);
    },
});
