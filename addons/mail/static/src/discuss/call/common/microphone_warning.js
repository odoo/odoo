import { Component } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

export class MicrophoneWarning extends Component {
    static template = "discuss.MicrophoneWarning";
    static components = {};

    setup() {
        super.setup();
        this.rtc = useService("discuss.rtc");
    }

    onClickClose() {
        if (this.rtc.showMicrophonePermissionWarning) {
            this.rtc.isMicrophonePermissionWarningDismissed = true;
        } else if (this.rtc.showPttMutedWarning) {
            this.rtc.isPttMutedWarningDismissed = true;
            this.rtc.showPttMutedWarning = false;
        } else if (this.rtc.showMicrophoneSilentWarning) {
            this.rtc.isMicrophoneSilentWarningDismissed = true;
        }
    }
}
