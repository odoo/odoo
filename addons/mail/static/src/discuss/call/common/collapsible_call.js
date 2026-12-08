import { StorePlugin } from "@mail/core/common/store_plugin";
import { Call } from "@mail/discuss/call/common/call";

import { Component, computed, t, usePlugin, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";

export class CollapsibleCall extends Component {
    static components = { Call };
    static template = "discuss.CollapsibleCall";

    setup() {
        super.setup();
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            channel: t.instanceOf(this.store["discuss.channel"]),
            compact: t.boolean().optional(),
        });
        this.label = computed(() =>
            _t("Call in progress · %(count)s", {
                count: this.props.channel.rtc_session_ids.length,
            })
        );
        this.title = computed(() =>
            this.props.channel.isCallCollapsed ? _t("Show call") : _t("Hide call")
        );
    }
}
