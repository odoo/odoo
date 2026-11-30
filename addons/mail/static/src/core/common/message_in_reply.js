import { StorePlugin } from "@mail/core/common/store_plugin";
import { propComputed, propStatic, usePropsPlus } from "@mail/utils/common/hooks";

import { Component, t, usePlugin } from "@odoo/owl";

import { url } from "@web/core/utils/urls";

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
        this.store = usePlugin(StorePlugin);
        this.props = usePropsPlus({
            class: propComputed(t.string().optional("")),
            message: propComputed(t.instanceOf(this.store["mail.message"])),
            onClick: propStatic(onParentMessageClickType(this.store).optional()),
        });
    }

    get authorAvatarUrl() {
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
    }
}
