import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { NotificationItem } from "@mail/core/public_web/notification_item";
import { SearchInput } from "@mail/core/common/search_input";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";
import { SubChannelPreview } from "@mail/discuss/core/public_web/sub_channel_preview";
import { useVisible } from "@mail/utils/common/hooks";
import { SearchStatePlugin } from "@mail/utils/common/search_state_plugin";
import {
    Component,
    providePlugins,
    signal,
    types,
    useOnChange,
    usePlugin,
    useProps,
} from "@odoo/owl";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { useService } from "@web/core/utils/hooks";
import { fuzzyLookup } from "@web/core/utils/search";

export class SubChannelList extends Component {
    static template = "mail.SubChannelList";
    static components = { ActionPanel, NotificationItem, SearchInput, SubChannelPreview };

    loadMoreRef = signal.ref();

    setup() {
        this.ancestors = useAncestors();
        this.store = useService("mail.store");
        this.offline = usePlugin(OfflinePlugin);
        // bound once so `onClickSubChannel` is a stable (static prop) handler
        this.onClickSubChannel = this.onClickSubChannel.bind(this);
        this.props = useProps({
            channel: types.instanceOf(this.store["discuss.channel"]),
            close: types.function([types.instanceOf(MouseEvent)]).optional(),
        });
        providePlugins([SearchStatePlugin], {
            initialResults: () => this.props.channel.sortedSubChannels,
            fetch: (term) => this.props.channel.loadMoreSubChannels({ searchTerm: term }),
            filter: (term) =>
                fuzzyLookup(term, this.props.channel.sortedSubChannels, ({ name }) => name),
        });
        this.search = usePlugin(SearchStatePlugin);
        useOnChange(
            () => [this.props.channel],
            () => this.search.reset(),
            { initialRun: false }
        );
        this.loadMoreState = useVisible(this.loadMoreRef, (isVisible) => {
            if (isVisible) {
                this.props.channel.loadMoreSubChannels({
                    searchTerm: this.search.searchTerm() || undefined,
                });
            }
        });
    }

    /**
     * Sub channels to display. In browse mode the full list is read straight
     * from the record: the search's `results` only settles back to it one render
     * after `searchTerm` is cleared (its reset waits for the next animation frame), and
     * that lag would briefly expose the load-more sentinel next to the short
     * filtered list, triggering a spurious extra page load.
     */
    get subChannels() {
        return this.search.searchTerm()
            ? this.search.results()
            : this.props.channel.sortedSubChannels;
    }

    close() {
        if (this.props.close) {
            this.props.close();
        } else if (this.ancestors.inChatWindow) {
            this.ancestors.inActionPanel?.close();
        }
    }

    /**
     * @type {ReturnType<typeof import("@mail/discuss/core/public_web/sub_channel_preview").subChannelPreviewOnClickType>["type"]}
     */
    async onClickSubChannel(ev, { channelAtRender }) {
        channelAtRender.open({ focus: true, asSideChannel: true });
    }

    async onClickCreate() {
        await this.props.channel.createSubChannel({ name: this.search.searchTerm() });
        this.search.run({ skipFetch: true });
        this.close();
    }
}
