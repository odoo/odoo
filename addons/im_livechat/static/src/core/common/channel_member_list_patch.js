import { ChannelMemberList } from "@mail/discuss/core/common/channel_member_list";
import { patch } from "@web/core/utils/patch";

patch(ChannelMemberList.prototype, {
    canInvite() {
        return super.canInvite() && !this.props.thread.livechat_end_dt;
    },
});
