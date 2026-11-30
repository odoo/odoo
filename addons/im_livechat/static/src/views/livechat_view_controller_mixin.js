import { StorePlugin } from "@mail/core/common/store_plugin";
import { usePlugin } from "@odoo/owl";
import { UIPlugin } from "@web/core/ui/ui_plugin";

export const LivechatViewControllerMixin = (ViewController) =>
    class extends ViewController {
        setup() {
            super.setup(...arguments);
            this.store = usePlugin(StorePlugin);
            this.ui = usePlugin(UIPlugin);
        }

        async openRecord(record) {
            if (this.ui.isSmall()) {
                const channel = await this.store["discuss.channel"].getOrFetch(record.resId);
                channel?.open();
            }
            return super.openRecord(record);
        }
    };
