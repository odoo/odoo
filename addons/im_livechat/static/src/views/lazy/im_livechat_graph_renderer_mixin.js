import { usePlugin } from "@odoo/owl";

import { GraphRenderer } from "@web/views/graph/graph_renderer";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export const LivechatGraphRendererMixin = (model) =>
    class extends GraphRenderer {
        setup() {
            super.setup();
            this.action = usePlugin(ActionPlugin);
        }

        async onGraphClickedFinal(domain) {
            const action = this.env.services.orm.call(
                model,
                "action_open_discuss_channel_view",
                [],
                { domain }
            );
            this.action.doAction(action);
        }
    };
