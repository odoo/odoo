import { propComputed, propStatic, usePropsPlus } from "@mail/utils/common/hooks";

import { Component, t } from "@odoo/owl";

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
        this.props = usePropsPlus({
            class: propComputed(t.string().optional("")),
            message: propComputed(t.instanceOf(this.store["mail.message"])),
            onClick: propStatic(onParentMessageClickType(this.store).optional()),
        });
    }

    get authorAvatarUrl() {
<<<<<<< 46d43e68159f5ca17df3b4473f1f1bd763251971
        if (
            this.props.message().message_type &&
            this.props.message().message_type.includes("email") &&
            !this.props.message().author_id &&
            !this.props.message().author_guest_id
        ) {
            return url("/mail/static/src/img/email_icon.png");
        }

        if (this.props.message().parent_id.author) {
            return this.props.message().parent_id.author.avatarUrl;
        }

        return this.store.DEFAULT_AVATAR;
||||||| 4fa188b47142be486fa07131e05be6c25b220afa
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
=======
        return this.message().parent_id.authorAvatarUrl;
>>>>>>> dcd3b7c73af8ced557d36d20429f68b7b366b371
    }
}
