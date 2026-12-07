import { propComputed } from "@mail/utils/common/hooks";

import { Component, t, useProps } from "@odoo/owl";

import { useService } from "@web/core/utils/hooks";

/** @param {import("models").Store} store */
export const onParentMessageClickType = (store) =>
    t.function([
        t.instanceOf(MouseEvent),
        t.object({ parentAtRender: t.instanceOf(store["mail.message"]) }),
    ]);

export class MessageInReply extends Component {
    static template = "mail.MessageInReply";

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.class = propComputed("class", t.string().optional(""));
        this.message = propComputed("message", t.instanceOf(this.store["mail.message"]));
        this.onClick = useProps.static("onClick", onParentMessageClickType(this.store).optional());
    }

    get authorAvatarUrl() {
<<<<<<< 4fa188b47142be486fa07131e05be6c25b220afa
        if (
            this.message().message_type &&
            this.message().message_type.includes("email") &&
            !this.message().author_id &&
            !this.message().author_guest_id
        ) {
            return url("/mail/static/src/img/email_icon.png");
        }

        if (this.message().parent_id.author) {
            return this.message().parent_id.author.avatarUrl;
        }

        return this.store.DEFAULT_AVATAR;
||||||| 22aa8ef7cf6051d2a826e24b9510623b37e40547
        if (
            this.props.message.message_type &&
            this.props.message.message_type.includes("email") &&
            !this.props.message.author_id &&
            !this.props.message.author_guest_id
        ) {
            return url("/mail/static/src/img/email_icon.png");
        }

        if (this.props.message.parent_id.author) {
            return this.props.message.parent_id.author.avatarUrl;
        }

        return this.store.DEFAULT_AVATAR;
=======
        return this.props.message.parent_id.avatarUrl;
>>>>>>> aaffc5b7051b1b2ad6b9f2867107d9223110553d
    }
}
