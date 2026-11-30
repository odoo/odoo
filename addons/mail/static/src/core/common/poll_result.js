import { MessageHighlightPlugin } from "@mail/core/common/message_highlight_plugin";
import { useSearchHighlight } from "@mail/core/common/message_search_plugin";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { useMaybePlugin } from "@mail/utils/common/hooks";

import { Component, types, usePlugin, useProps } from "@odoo/owl";

export class PollResult extends Component {
    static template = "mail.PollResult";

    setup() {
        super.setup(...arguments);
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            poll: types.instanceOf(this.store["mail.poll"]),
        });
        this.messageHighlight = useMaybePlugin(MessageHighlightPlugin);
        this.maybeHighlight = useSearchHighlight();
    }

    onClickViewPoll() {
        this.messageHighlight?.highlightMessage(this.props.poll.start_message_id);
    }
}
