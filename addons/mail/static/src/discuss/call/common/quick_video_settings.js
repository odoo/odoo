import { Component, usePlugin } from "@odoo/owl";

import { BackgroundEffects } from "@mail/discuss/call/common/background_effects";
import { CallSettingsDialog } from "@mail/discuss/call/common/call_settings";
import { DeviceSelect } from "@mail/discuss/call/common/device_select";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import { useService } from "@web/core/utils/hooks";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { Dropdown } from "@web/core/dropdown/dropdown";

export class QuickVideoSettings extends Component {
    static template = "discuss.QuickVideoSettings";
    static components = { BackgroundEffects, DeviceSelect, Dropdown };

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = useService("mail.store");
        this.rtc = useService("discuss.rtc");
        this.dialog = usePlugin(DialogPlugin);
    }

    get canSwitchCamera() {
        return isMobileOS() && Boolean(this.rtc.selfSession?.is_camera_on);
    }

    onClickVideoSettings() {
        this.dialog.add(CallSettingsDialog, { initialTab: "video" });
    }
}
