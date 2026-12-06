import { fields, Record } from "@mail/model/export";
import { subscribeToStorage } from "@mail/utils/common/local_storage";

import { Mutex } from "@web/core/utils/concurrency";

export const CHAT_HUB_DEFAULT_BUBBLE_START = 15;
export const CHAT_HUB_KEY = "mail.ChatHub";

/**
 * @typedef AwaitChatHubInit
 * ⚠️ Always wait for `store.chatHub.initPromise` before reading or writing this field inside methods
 * to avoid race conditions with ChatHub initialization. Using it directly inside a template (or
 * other reactive callback) is fine as reactivity will re-render (or re-compute) when needed.
 */

export class ChatHub extends Record {
    static singleton = true;

    BUBBLE = 56; // same value as $o-mail-ChatHub-bubblesWidth
    recomputeBubbleStart = 0;
    BUBBLE_START = this.computed(() => {
        void this.recomputeBubbleStart;
        return this.computeBubbleStart();
    });
    computeBubbleStart() {
        return CHAT_HUB_DEFAULT_BUBBLE_START;
    }
    BUBBLE_LIMIT = 7;
    BUBBLE_OUTER = 10; // same value as $o-mail-ChatHub-bubblesMargin
    WINDOW_GAP = 10; // for a single end, multiply by 2 for left and right together.
    WINDOW_INBETWEEN = 5;
    WINDOW = 380; // same value as $o-mail-ChatWindow-width

    /** @returns {import("models").ChatHub} */
    setup() {
        super.setup(...arguments);
        this.onEnter(
            () => this.opened,
            () => this.onRecompute()
        );
        this.onChange(
            () => [],
            () => {
                const stopStorage = subscribeToStorage(CHAT_HUB_KEY, (ev) => {
                    if (ev.key === CHAT_HUB_KEY) {
                        this.load(ev.newValue);
                    } else {
                        this.load();
                    }
                });
                this.load(window.localStorage.getItem(CHAT_HUB_KEY) ?? undefined).then(() =>
                    this._resolveInit()
                );
                return stopStorage;
            }
        );
        this.onChange(
            () => [],
            () => {
                const stacking = this.store.overlay.addLayer({ rootId: this.store.env.rootId });
                this.bubblesStacking = stacking;
                return () => stacking.remove();
            },
            { immediate: true }
        );
    }

    /**
     * Place of the bubbles among the overlays: folding a chat window that shows above overlays
     * keeps the bubbles above them, see {@link ChatWindow.raise}.
     *
     * @type {import("@web/core/overlay/overlay_plugin").OverlayLayer}
     */
    bubblesStacking;

    compact = this.localStorage(false);
    canShowOpened = fields.Many("ChatWindow");
    canShowFolded = fields.Many("ChatWindow");
    /** From left to right. Right-most will actually be folded */
    opened = fields.Many("ChatWindow", { inverse: "hubAsOpened" });
    /** From top to bottom. Bottom-most will actually be hidden */
    folded = fields.Many("ChatWindow", { inverse: "hubAsFolded" });
    initPromise = new Promise((resolve) => (this._resolveInit = resolve));
    loadMutex = new Mutex();

    async closeAll() {
        await this.initPromise;
        const promises = [];
        for (const chatWindow of [...this.opened, ...this.folded]) {
            promises.push(chatWindow.requestClose({ notifyState: false }));
        }
        await Promise.all(promises);
        this.save(); // sync only once at the end
    }

    hideAll() {
        for (const chatWindow of this.opened) {
            chatWindow.bypassCompact = false;
        }
        this.compact = true;
    }

    onRecompute() {
        while (this.opened.length > this.maxOpened) {
            const chatWindow = this.opened.pop();
            this.folded.unshift(chatWindow);
        }
    }

    async load(str = "{}") {
        await this.loadMutex.exec(() => this._load(str));
    }

    async _load(str) {
        /** @type {{ opened: Object[], folded: Object[] }} */
        const { opened = [], folded = [] } = JSON.parse(str);
        const getChannel = (data) =>
            this.store["discuss.channel"].getOrFetch(data.id, { with_last_message: true });
        const openPromises = opened.map(getChannel);
        const foldPromises = folded.map(getChannel);
        const foldChannels = await Promise.all(foldPromises);
        const openChannels = await Promise.all(openPromises);
        /** @param {import("models").Channel[]} channels */
        const insertChatWindows = (channels) =>
            channels
                .filter((channel) => channel?.exists() && channel.canRestoreInChatHub)
                .map((channel) => this.store.ChatWindow.insert({ channel }));
        const toFold = insertChatWindows(foldChannels);
        const toOpen = insertChatWindows(openChannels);
        // close first to make room for others
        for (const chatWindow of [...this.opened, ...this.folded]) {
            if (chatWindow.notIn(toOpen) && chatWindow.notIn(toFold)) {
                chatWindow.close({ notifyState: false });
            }
        }
        // folded before opened because if there are too many opened they will be added to folded
        this.folded = toFold;
        this.opened = toOpen;
    }

    get maxOpened() {
        const chatBubblesWidth = this.BUBBLE_START + this.BUBBLE + this.BUBBLE_OUTER * 2;
        const startGap = this.store.ui.isSmall() ? 0 : this.WINDOW_GAP;
        const endGap = this.store.ui.isSmall() ? 0 : this.WINDOW_GAP;
        const available = window.innerWidth - startGap - endGap - chatBubblesWidth;
        const maxAmountWithoutHidden = Math.max(
            1,
            Math.floor(available / (this.WINDOW + this.WINDOW_INBETWEEN))
        );
        return maxAmountWithoutHidden;
    }

    get maxFolded() {
        const chatBubbleSpace = this.BUBBLE_START + this.BUBBLE + this.BUBBLE_OUTER * 2;
        return Math.min(this.BUBBLE_LIMIT, Math.floor(window.innerHeight / chatBubbleSpace));
    }

    save() {
        window.localStorage.setItem(
            CHAT_HUB_KEY,
            JSON.stringify({
                opened: this.opened.map((chatWindow) => ({ id: chatWindow.channel.id })),
                folded: this.folded.map((chatWindow) => ({ id: chatWindow.channel.id })),
            })
        );
    }

    showConversations = this.computed(
        () => this.canShowOpened.length + this.canShowFolded.length > 0
    );
}

ChatHub.register();
