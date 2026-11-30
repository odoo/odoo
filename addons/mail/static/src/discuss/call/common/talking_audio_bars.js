import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, usePlugin, useProps, t } from "@odoo/owl";

export class TalkingAudioBars extends Component {
    static template = "discuss.TalkingAudioBars";

    setup() {
        super.setup();
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            asPill: t.boolean().optional(false),
            session: t.instanceOf(this.store["discuss.channel.rtc.session"]).optional(),
        });
    }
}
