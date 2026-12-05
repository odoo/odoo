import { DiscussContent } from "@mail/core/public_web/discuss_content";
import { patch } from "@web/core/utils/patch";

patch(DiscussContent.prototype, {
    autoOpenPanel() {
        const livechatInfoAction = this.threadActions.get("livechat-info");
        if (livechatInfoAction && this.store.discuss.isLivechatInfoPanelOpenByDefault) {
            // From the details, so that going back from the information lands on them.
            this.threadActions.get("conversation-details")?.openPanel();
            livechatInfoAction.openPanel({ keepPrevious: true });
        } else {
            super.autoOpenPanel();
        }
    },
});
