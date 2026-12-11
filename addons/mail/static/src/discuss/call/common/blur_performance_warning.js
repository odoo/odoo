import { StorePlugin } from "@mail/core/common/store_plugin";
import { CallDropdown } from "@mail/discuss/call/common/call_dropdown";

import { Component, usePlugin } from "@odoo/owl";

export class BlurPerformanceWarning extends Component {
    static template = "discuss.BlurPerformanceWarning";
    static components = { CallDropdown };

    setup() {
        this.store = usePlugin(StorePlugin);
    }

    onClickClose() {
        this.store.settings.blurPerformanceWarningDismissed = true;
    }
}
