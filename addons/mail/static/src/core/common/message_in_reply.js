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
        return this.props.message().parent_id.authorAvatarUrl;
    }
}
