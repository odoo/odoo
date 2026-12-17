import { DiscussContent } from "@mail/core/public_web/discuss_content";
import { patch } from "@web/core/utils/patch";

patch(DiscussContent.prototype, {
    autoOpenPanel() {
        const livechatInfoAction = this.threadActions.get("livechat-info");
        if (
            livechatInfoAction &&
            this.store.discuss.isLivechatInfoPanelOpenByDefault &&
            !this.ui.isSmall()
        ) {
            this.threadActions.resetPanels();
            livechatInfoAction.openPanel();
            return;
        }
        super.autoOpenPanel();
    },
});
