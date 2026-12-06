import { RecordLinkPlugin } from "@mail/core/common/record_link_plugin";

import { Component, t, usePlugin, useProps } from "@odoo/owl";

import { useService } from "@web/core/utils/hooks";
import { url } from "@web/core/utils/urls";

/** Label of a forwarded message, with a link to its original message for those who can read it. */
export class MessageForwarded extends Component {
    static template = "mail.MessageForwarded";

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.recordLink = usePlugin(RecordLinkPlugin);
        this.props = useProps({ message: t.instanceOf(this.store["mail.message"]) });
        const original = this.props.message.forwarded_from_id;
        // a message received live only comes with the id of its original message
        if (original && !original.thread) {
            this.recordLink.fetchMessages([original.id]);
        }
    }

    originalUrl() {
        return url(`/mail/message/${this.props.message.forwarded_from_id.id}`);
    }
}
