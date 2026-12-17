import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, usePlugin } from "@odoo/owl";

import { CallSettingsDialog } from "@mail/discuss/call/common/call_settings";
import { DeviceSelect } from "@mail/discuss/call/common/device_select";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import { isMobileOS } from "@web/core/browser/feature_detection";
import { _t } from "@web/core/l10n/translation";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";

export class QuickVoiceSettings extends Component {
    static template = "discuss.QuickVoiceSettings";
    static components = { DeviceSelect };

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = usePlugin(StorePlugin);
        this.dialog = usePlugin(DialogPlugin);
        this.isMobile = isMobileOS;
    }

    onClickVoiceSettings() {
        this.dialog.add(CallSettingsDialog, {});
    }

    get pttKeyDisplayText() {
        return _t("Hold %(shortcut)s to speak", {
            shortcut: this.store.settings.pushToTalkKeyText,
        });
    }
}
