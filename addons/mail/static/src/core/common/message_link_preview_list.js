import { LinkPreview } from "@mail/core/common/link_preview";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, types, usePlugin, useProps } from "@odoo/owl";

export class MessageLinkPreviewList extends Component {
    static components = { LinkPreview };
    static template = "mail.MessageLinkPreviewList";

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            messageLinkPreviews: types.array(
                types.instanceOf(this.store["mail.message.link.preview"])
            ),
        });
    }
}
