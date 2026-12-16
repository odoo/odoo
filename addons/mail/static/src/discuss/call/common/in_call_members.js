import { ChannelMember } from "@mail/discuss/core/common/channel_member";

import { Component, computed, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

/** The members in the call of a channel, in a card of their own, @see ConversationDetails */
export class InCallMembers extends Component {
    static components = { ChannelMember };
    static template = "discuss.InCallMembers";

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.props = useProps({ channel: t.instanceOf(this.store["discuss.channel"]) });
        // The invited ones have not joined yet, they are listed apart, @see ChannelMemberList
        this.members = computed(() => {
            const channel = this.props.channel;
            return channel.rtc_session_ids
                .map((session) => session.channel_member_id)
                .filter((member) => member && !member.in(channel.invited_member_ids))
                .sort((m1, m2) => this.store.sortMembers(m1, m2));
        });
    }

    get title() {
        return `${_t("In this call")} - ${this.members().length}`;
    }
}
