declare module "models" {
    export interface DiscussChannel {
        _computeMessagingMenuTabsWithCounter: () => unknown[];
        autoOpenChatWindowOnNewMessage: Readonly<boolean>;
        createSubChannel: (param0: { initialMessage: Message, name: string }) => Promise<void>;
        discussAppAsSideChannel: DiscussApp;
        hasSubChannelFeature: Readonly<boolean>;
        inChathubOnNewMessage: Readonly<boolean>;
        lastSubChannelLoaded: DiscussChannel;
        loadMoreSubChannels: (param0: { searchTerm: string }) => Promise<void>;
        loadSubChannelsDone: boolean;
        messagingMenuTabs: MessagingMenuTab[];
        messagingMenuTabsWithCounter: MessagingMenuTab[];
        notifyDescriptionToServer: (description: string) => Promise<unknown>;
        primaryMessagingMenuTab: MessagingMenuTab;
    }
    export interface DiscussApp {
        expandSideChannel: (panelAction?: import("@mail/core/common/thread_actions").ThreadAction) => void;
        panelActionIdOnExpand: string|undefined;
        sideChannel: DiscussChannel;
    }
    export interface MessagingMenu {
        allTab: MessagingMenuTab;
        allTabChannelTypes: Readonly<{ id: DiscussChannel["channel_type"], label: string, icon: string, iconClass?: string }[]>;
        allTabHiddenChannelTypes: DiscussChannel["channel_type"][];
        allTabIncludesChannel: (channel: DiscussChannel) => boolean;
        allTabShowsChannel: (channel?: DiscussChannel) => boolean;
        allTabTypesFilter: MessagingMenuTabFilter | undefined;
        channelTab: MessagingMenuTab;
        chatTab: MessagingMenuTab;
        meetingTab: MessagingMenuTab;
        toggleAllTabChannelType: (type: DiscussChannel["channel_type"]) => void;
    }
    export interface MessagingMenuTab {
        channels: DiscussChannel[];
        channelsWithCounter: DiscussChannel[];
        compareChannels: (c1: DiscussChannel, c2: DiscussChannel) => number;
        foldedChannelSectionIds: string[];
        getChannelSection: ((channel: DiscussChannel) => { id: string, title: string, isFoldable?: boolean, limit?: number }) | undefined;
        getSortedChannels: (filter: MessagingMenuTabFilter, channels: DiscussChannel[]) => DiscussChannel[];
        includesChannel: (channel: DiscussChannel) => boolean;
        lastDiscussThread: Thread;
    }
    export interface Store {
        channels: ReturnType<Store['makeCachedFetchData']>;
        fetchMostPopularChannelsFetcher: ReturnType<Store['makeCachedFetchData']>;
        fetchSsearchConversationsSequential: () => Promise<any>;
        hasHiddenChannelsFetcher: ReturnType<Store['makeCachedFetchData']>;
        most_popular_channels: DiscussChannel[];
        searchConversations: (searchValue: string) => Promise<void>;
    }
    export interface ThreadOpenOptions {
        /** In the Discuss app, open a sub-channel beside its parent when the parent is displayed. */
        asSideChannel?: boolean;
    }
}
