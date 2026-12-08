import { Discuss } from "@mail/core/public_web/discuss_app/discuss_app";
import { useOnChange, usePlugin } from "@odoo/owl";
import { TitlePlugin } from "@web/core/browser/title_plugin";
import { patch } from "@web/core/utils/patch";

patch(Discuss.prototype, {
    setup() {
        super.setup();
        this.title = usePlugin(TitlePlugin);
        useOnChange(
            () => [this.thread?.channel?.displayName || this.thread?.displayName],
            (threadName) => {
                if (threadName) {
                    this.title.setParts({ action: threadName });
                }
            }
        );
    },
});
