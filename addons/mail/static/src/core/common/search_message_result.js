import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, t, usePlugin, useProps } from "@odoo/owl";
import { MessageCardList } from "./message_card_list";
import { MessageSearchPlugin } from "@mail/core/common/message_search_plugin";
import { _t } from "@web/core/l10n/translation";

export class SearchMessageResult extends Component {
    static template = "mail.SearchMessageResult";
    static components = { MessageCardList };

    setup() {
        super.setup(...arguments);
        this.store = usePlugin(StorePlugin);
        this.messageSearch = usePlugin(MessageSearchPlugin);
        this.props = useProps({
            onClickJump: t.function([]).optional(),
            thread: t.instanceOf(this.store["mail.thread"]),
        });
    }

    get MESSAGE_FOUND() {
        const count = this.messageSearch.messages().length;
        if (count === 0) {
            return false;
        }
        if (count === 1) {
            return _t("1 message found");
        }
        if (this.messageSearch.hasMore()) {
            return _t(
                "Showing the first %(count)s messages found. Narrow your search or scroll to see more.",
                { count }
            );
        }
        return _t("%s messages found", count);
    }

    onLoadMoreVisible() {
        const msgs = this.messageSearch.messages();
        if (!msgs?.length) {
            return;
        }
        this.messageSearch.loadMore(Math.min(...msgs.map((m) => m.id)));
    }
}
