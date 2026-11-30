import { Gif } from "@mail/core/common/gif";
import { LinkPreviewConfirmDelete } from "@mail/core/common/link_preview_confirm_delete";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, proxy, signal, types, useOnChange, usePlugin, useProps } from "@odoo/owl";

import { UIPlugin } from "@web/core/ui/ui_plugin";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";

export class LinkPreview extends Component {
    static components = { Gif };
    static template = "mail.LinkPreview";

    videoRef = signal.ref();
    imageRef = signal.ref();

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            messageLinkPreview: types.instanceOf(this.store["mail.message.link.preview"]),
        });
        this.dialog = usePlugin(DialogPlugin);
        this.ui = usePlugin(UIPlugin);
        this.state = proxy({ startVideo: false, videoLoaded: false });
        useOnChange(
            () => [this.videoRef()],
            (el) => {
                if (el) {
                    el.onload = () => (this.state.videoLoaded = true);
                }
            }
        );
    }

    get linkPreview() {
        return this.props.messageLinkPreview.link_preview_id;
    }

    onClick() {
        this.dialog.add(LinkPreviewConfirmDelete, {
            LinkPreview,
            messageLinkPreview: this.props.messageLinkPreview,
        });
    }

    onImageLoaded() {
        const img = this.imageRef();
        if (!img || !img.naturalWidth || !img.naturalHeight) {
            return;
        }
        const aspectRatio = img.naturalWidth / img.naturalHeight;
        // Determine if image is squarish (aspect ratio between 2:3 and 3:2)
        this.linkPreview.hasSquarishCardImage = aspectRatio >= 0.67 && aspectRatio <= 1.5;
        this.ancestors.inThread?.onImageLoaded();
    }
}
