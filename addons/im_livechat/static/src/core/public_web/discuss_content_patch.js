import { FeedbackPanel } from "@im_livechat/core/common/feedback_panel";

import { DiscussContent } from "@mail/core/public_web/discuss_content";

import { url } from "@web/core/utils/urls";

Object.assign(DiscussContent.components, { FeedbackPanel });
Object.assign(DiscussContent.prototype, {
    /** @param {import("models").DiscussChannel} channel */
    livechatWebsiteUrl(channel) {
        return url("/", { livechat_channel_id: channel.id });
    },
});
