import { DiscussContent } from "@mail/core/public_web/discuss_content";
import { patch } from "@web/core/utils/patch";

patch(DiscussContent.prototype, {
    getDefaultPanelAction() {
        const livechatInfoAction = this.threadActions.get("livechat-info");
        if (livechatInfoAction && this.store.discuss.isLivechatInfoPanelOpenByDefault) {
            return livechatInfoAction;
        }
        return super.getDefaultPanelAction();
    },
});
