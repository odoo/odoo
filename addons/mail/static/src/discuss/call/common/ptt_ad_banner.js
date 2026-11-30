import { StorePlugin } from "@mail/core/common/store_plugin";
import { PttExtensionPlugin } from "@mail/discuss/call/common/ptt_extension_plugin";

import { Component, signal, usePlugin } from "@odoo/owl";

import { isMobileOS } from "@web/core/browser/feature_detection";

export class PttAdBanner extends Component {
    static template = "discuss.pttAdBanner";
    static LOCAL_STORAGE_KEY = "ptt_ad_banner_discarded";

    setup() {
        super.setup();
        this.pttExtension = usePlugin(PttExtensionPlugin);
        this.store = usePlugin(StorePlugin);
        this.wasDiscarded = signal(window.localStorage.getItem(PttAdBanner.LOCAL_STORAGE_KEY));
    }

    onClickClose() {
        window.localStorage.setItem(PttAdBanner.LOCAL_STORAGE_KEY, true);
        this.wasDiscarded.set(true);
    }

    get isVisible() {
        return (
            !this.pttExtension.isEnabled() &&
            this.store.settings.usePushToTalk &&
            !isMobileOS() &&
            !this.wasDiscarded()
        );
    }
}
