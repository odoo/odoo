import { CHAT_WINDOW_CSS_WIDTH } from "@mail/core/common/chat_window_model";
import { getViewportSize } from "@mail/core/common/move_resize/move_resize";
import { fields, Record } from "@mail/model/export";
import { subscribeToStorage } from "@mail/utils/common/local_storage";

import { Mutex } from "@web/core/utils/concurrency";

export const CHAT_HUB_DEFAULT_BUBBLE_START = 15;
export const CHAT_HUB_KEY = "mail.ChatHub";

/** @typedef {import("@mail/core/common/move_resize/move_resize").AnchoredPosition} AnchoredPosition */
/** @typedef {import("@mail/core/common/move_resize/move_resize").Size} Size */

/**
 * A chat window as saved in the local storage.
 *
 * @typedef {Object} ChatHubWindowData
 * @property {number} id of the channel
 * @property {Size|null} [size]
 * @property {AnchoredPosition|null} [position]
 * @property {boolean} [resized]
 */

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
    WINDOW = CHAT_WINDOW_CSS_WIDTH;
    /** @type {Size|null} size of the windows opened next, set by resizing one in the row */
    defaultSize = this.localStorage(null);
    /** Window moved out of the row shown in front of the other ones. */
    frontWindow = fields.One("ChatWindow");
    /** @type {Size} */
    viewport = getViewportSize();
    canResetAllPositionsAndSizes = this.computed(
        () =>
            Boolean(this.defaultSize) ||
            [...this.opened, ...this.folded].some(({ position, size }) => position || size)
    );

    /**
     * @param {import("models").ChatWindow[]} chatWindows from left to right
     * @returns {Map<string, number>} distance from the right of the screen of each window in
     *  the row, by local id; the windows sit side by side whatever their width
     */
    rowOffsets(chatWindows) {
        const offsets = new Map();
        let offset = this.BUBBLE_START + this.BUBBLE + this.BUBBLE_OUTER * 2;
        for (const chatWindow of [...chatWindows].reverse()) {
            if (chatWindow.isMovedOutOfRow) {
                continue;
            }
            offsets.set(chatWindow.localId, offset);
            offset += chatWindow.widthInRow + this.WINDOW_INBETWEEN * 2;
        }
        return offsets;
    }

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
    }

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
        this.viewport = getViewportSize();
        const inRow = this.opened.filter((chatWindow) => !chatWindow.isMovedOutOfRow);
        const rowWidth = () =>
            inRow.reduce(
                (width, chatWindow) => width + chatWindow.widthInRow + this.WINDOW_INBETWEEN,
                0
            );
        while (inRow.length > 1 && rowWidth() > this.availableRowWidth()) {
            const chatWindow = inRow.pop();
            this.opened.delete(chatWindow);
            this.folded.unshift(chatWindow);
        }
    }

    /** Puts every window back in the row at the standard size, also the windows opened next. */
    resetAllPositionsAndSizes() {
        for (const chatWindow of [...this.opened, ...this.folded]) {
            chatWindow.position = null;
            chatWindow.size = null;
            chatWindow.resized = false;
        }
        this.defaultSize = null;
        this.onRecompute();
        this.save();
    }

    async load(str = "{}") {
        await this.loadMutex.exec(() => this._load(str));
    }

    async _load(str) {
        /** @type {{ opened: ChatHubWindowData[], folded: ChatHubWindowData[] }} */
        const { opened = [], folded = [] } = JSON.parse(str);
        const getChannel = (data) =>
            this.store["discuss.channel"].getOrFetch(data.id, { with_last_message: true });
        const openPromises = opened.map(getChannel);
        const foldPromises = folded.map(getChannel);
        const foldChannels = await Promise.all(foldPromises);
        const openChannels = await Promise.all(openPromises);
        /**
         * @param {import("models").Channel[]} channels
         * @param {ChatHubWindowData[]} data
         */
        const insertChatWindows = (channels, data) =>
            channels
                .map((channel, index) => [channel, data[index]])
                .filter(([channel]) => channel?.exists() && channel.canRestoreInChatHub)
                .map(([channel, { size = null, position = null, resized = false }]) =>
                    this.store.ChatWindow.insert({ channel, size, position, resized })
                );
        const toFold = insertChatWindows(foldChannels, folded);
        const toOpen = insertChatWindows(openChannels, opened);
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

    availableRowWidth() {
        const chatBubblesWidth = this.BUBBLE_START + this.BUBBLE + this.BUBBLE_OUTER * 2;
        const startGap = this.store.ui.isSmall() ? 0 : this.WINDOW_GAP;
        const endGap = this.store.ui.isSmall() ? 0 : this.WINDOW_GAP;
        return window.innerWidth - startGap - endGap - chatBubblesWidth;
    }

    get maxOpened() {
        const maxAmountWithoutHidden = Math.max(
            1,
            Math.floor(this.availableRowWidth() / (this.WINDOW + this.WINDOW_INBETWEEN))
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
                opened: this.opened.map((chatWindow) => chatWindow.toChatHubData()),
                folded: this.folded.map((chatWindow) => chatWindow.toChatHubData()),
            })
        );
    }

    showConversations = this.computed(
        () => this.canShowOpened.length + this.canShowFolded.length > 0
    );
}

ChatHub.register();
