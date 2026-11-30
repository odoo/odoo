import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, types as t, usePlugin } from "@odoo/owl";

export class FullscreenHint extends Component {
    static template = "discuss.FullscreenHint";

    setup() {
        super.setup();
        this.props = usePropsPlus({ close: propStatic(t.function()) });
        this.rtc = usePlugin(StorePlugin).rtc;
    }

    onClickClose() {
        this.rtc.isFullscreenHintDismissed = true;
        this.props.close();
    }
}
