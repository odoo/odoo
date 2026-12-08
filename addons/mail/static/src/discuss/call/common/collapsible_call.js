import { StorePlugin } from "@mail/core/common/store_plugin";
import { Call } from "@mail/discuss/call/common/call";

import { Component, computed, t, usePlugin, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { Transition } from "@web/core/transition";

export class CollapsibleCall extends Component {
    static components = { Call, Transition };
    static template = "discuss.CollapsibleCall";

    setup() {
        super.setup();
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            channel: t.instanceOf(this.store["discuss.channel"]),
            compact: t.boolean().optional(),
        });
        this.title = computed(() =>
            this.props.channel.isCallCollapsed ? _t("Show call") : _t("Hide call")
        );
    }
}
