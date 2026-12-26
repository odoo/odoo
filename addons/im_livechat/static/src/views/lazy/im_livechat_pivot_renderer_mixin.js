import { usePlugin } from "@odoo/owl";

import { PivotRenderer } from "@web/views/pivot/pivot_renderer";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export const LivechatPivotRendererMixin = (model) =>
    class extends PivotRenderer {
        setup() {
            super.setup();
            this.action = usePlugin(ActionPlugin);
        }

        async openView(domain) {
            const action = this.env.services.orm.call(
                model,
                "action_open_discuss_channel_view",
                [],
                { domain }
            );
            this.action.doAction(action);
        }
    };
