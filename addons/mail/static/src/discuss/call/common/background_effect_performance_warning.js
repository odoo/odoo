import { CallDropdown } from "@mail/discuss/call/common/call_dropdown";

import { Component } from "@odoo/owl";

import { useService } from "@web/core/utils/hooks";

export class BackgroundEffectPerformanceWarning extends Component {
    static template = "discuss.BackgroundEffectPerformanceWarning";
    static components = { CallDropdown };

    setup() {
        this.store = useService("mail.store");
    }

    onClickClose() {
        this.store.settings.backgroundEffectPerformanceWarningDismissed = true;
    }
}
