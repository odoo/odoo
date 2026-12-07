import { Component } from "@odoo/owl";

export class MessageInReply extends Component {
    static props = ["class?", "message", "onClick?"];
    static defaultProps = { class: "" };
    static template = "mail.MessageInReply";

    get authorAvatarUrl() {
        return this.props.message.parent_id.avatarUrl;
    }
}
