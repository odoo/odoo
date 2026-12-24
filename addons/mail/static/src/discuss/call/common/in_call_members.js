import { ChannelMember } from "@mail/discuss/core/common/channel_member";

import { Component, t, useProps } from "@odoo/owl";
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
    }

    get title() {
        return `${_t("In this call")} - ${this.props.channel.membersInCall.length}`;
    }
}
