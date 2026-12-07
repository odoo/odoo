import { Component, props, t } from "@odoo/owl";

import { useService } from "@web/core/utils/hooks";

export class MessageInReply extends Component {
    static template = "mail.MessageInReply";

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.props = props({
            class: t.string().optional(""),
            message: t.instanceOf(this.store["mail.message"].Class),
            onClick: t.function([]).optional(),
        });
    }

    get authorAvatarUrl() {
        return this.props.message.parent_id.avatarUrl;
    }
}
