import { DiscussApp } from "@mail/core/public_web/discuss_app/discuss_app_model";
import { fields } from "@mail/model/export";

import { patch } from "@web/core/utils/patch";

patch(DiscussApp.prototype, {
    setup(env) {
        super.setup(...arguments);
        this.livechats = fields.Many("discuss.channel", { inverse: "appAsLivechats" });
        this.isLivechatInfoPanelOpenByDefault = this.localStorage(true);
    },
    detailsPanelPreference(channel) {
        return channel.channel_type === "livechat"
            ? "isLivechatInfoPanelOpenByDefault"
            : super.detailsPanelPreference(...arguments);
    },
});
