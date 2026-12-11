import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, types, usePlugin, useProps } from "@odoo/owl";

import { Dialog } from "@web/core/dialog/dialog";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

export class LinkPreviewConfirmDelete extends Component {
    static components = { Dialog };
    static template = "mail.LinkPreviewConfirmDelete";

    setup() {
        super.setup();
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            close: types.function([]),
            LinkPreview: types.component(), // cannot import LinkPreview due to circular dependency
            messageLinkPreview: types.instanceOf(this.store["mail.message.link.preview"]),
        });
        useAncestors({ inLinkPreviewConfirmDelete: true });
    }

    onClickOk() {
        this.props.messageLinkPreview.hide();
        this.props.close();
    }

    onClickDeleteAll() {
        this.props.messageLinkPreview.message_id.hideAllLinkPreviews();
        this.props.close();
    }

    onClickCancel() {
        this.props.close();
    }
}
