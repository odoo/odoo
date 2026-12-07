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
        return this.message().parent_id.authorAvatarUrl;
    }
}
