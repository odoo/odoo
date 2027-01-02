import {
    anchorRect,
    clampSize,
    isCloseTo,
    placeAnchoredBox,
} from "@mail/core/common/move_resize/move_resize";
import { fields, Record } from "@mail/model/export";

/** @typedef {{ thread?: import("models").Thread }} ChatWindowData */
/** @typedef {import("@mail/core/common/move_resize/move_resize").AnchoredPosition} AnchoredPosition */
/** @typedef {import("@mail/core/common/move_resize/move_resize").BoxLimits} BoxLimits */
/** @typedef {import("@mail/core/common/move_resize/move_resize").Rect} Rect */
/** @typedef {import("@mail/core/common/move_resize/move_resize").Size} Size */

/** Width of a chat window in CSS, `$o-mail-ChatWindow-width` in `primary_variables.scss`. */
export const CHAT_WINDOW_CSS_WIDTH = 380;
/** @type {BoxLimits} */
export const CHAT_WINDOW_LIMITS = { minWidth: 320, maxWidth: 900, minHeight: 300, margin: 8 };
/** Distance from its place in the row, in pixels, within which a dropped window goes back to it. */
export const CHAT_WINDOW_SNAP_DISTANCE = 30;

export class ChatWindow extends Record {
    static id = "channel";

    actionsDisabled = false;
    bypassCompact = false;
    channel = fields.One("discuss.channel", { inverse: "chatWindow" });
    autofocus = 0;
    jumpToNewMessage = 0;
    hidden = false;
    /** Whether the chat window was created from the messaging menu */
    fromMessagingMenu = false;
    highlighted = false;
    hubAsOpened = fields.One("ChatHub", { inverse: "opened" });
    hubAsFolded = fields.One("ChatHub", { inverse: "folded" });
    hubAsCanShowOpened = fields.One("ChatHub", {
        inverse: "canShowOpened",
        /** @this {import("models").ChatWindow} */
        compute() {
            if (this.canShow && this.hubAsOpened) {
                return this.store.chatHub;
            }
        },
    });
    hubAsCanShowFolded = fields.One("ChatHub", {
        inverse: "canShowFolded",
        /** @this {import("models").ChatWindow} */
        compute() {
            if (this.canShow && this.hubAsFolded) {
                return this.store.chatHub;
            }
        },
    });

    get isOpen() {
        return Boolean(this.hubAsOpened);
    }

    /** @type {Size|null} given by the user, kept while folded or reloading, `null` when standard */
    size = null;
    /** @type {AnchoredPosition|null} where the user moved the window, `null` in the row */
    position = null;
    /** @type {boolean} whether the user resized the window */
    resized = false;

    isMovedOutOfRow = this.computed(
        () => Boolean(this.position && this.size) && !this.store.ui.isSmall()
    );
    canResetPositionAndSize = this.computed(() => Boolean(this.position) || this.resized);
    /** @type {Size|null} the size within the screen, `null` for the standard size */
    sizeOnScreen = this.computed(
        () => this.size && clampSize(this.size, this.store.chatHub.viewport, CHAT_WINDOW_LIMITS)
    );
    widthInRow = this.computed(() => this.sizeOnScreen?.width ?? CHAT_WINDOW_CSS_WIDTH);
    /** @type {Rect|null} */
    rectOutOfRow = this.computed(() => {
        if (!this.isMovedOutOfRow) {
            return null;
        }
        const viewport = this.store.chatHub.viewport;
        return placeAnchoredBox(this.position, this.size, viewport, CHAT_WINDOW_LIMITS);
    });

    /**
     * Moves the window out of the row, or back in it when dropped close to its place there.
     *
     * @param {Rect} rect
     */
    moveTo(rect) {
        const rectInRow = this.store.chatHub.rectInRow(this, rect);
        if (rectInRow && isCloseTo(rect, rectInRow, CHAT_WINDOW_SNAP_DISTANCE)) {
            this.position = null;
            this.size = this.resized ? this.size : null;
        } else {
            this.position = anchorRect(rect, this.store.chatHub.viewport);
            this.size = { width: rect.width, height: rect.height };
        }
        this.store.chatHub.frontWindow = this;
        this.store.chatHub.onRecompute();
        this.store.chatHub.save();
    }

    /**
     * A window in the row keeps its place.
     *
     * @param {Rect} rect
     */
    resizeTo(rect) {
        this.size = { width: rect.width, height: rect.height };
        this.resized = true;
        if (this.isMovedOutOfRow) {
            this.position = anchorRect(rect, this.store.chatHub.viewport);
        }
        this.store.chatHub.onRecompute();
        this.store.chatHub.save();
    }

    resetPositionAndSize() {
        this.position = null;
        this.size = null;
        this.resized = false;
        this.store.chatHub.onRecompute();
        this.store.chatHub.save();
    }

    /** @returns {import("@mail/core/common/chat_hub_model").ChatHubWindowData} */
    toChatHubData() {
        return {
            id: this.channel.id,
            ...(this.size && { size: this.size }),
            ...(this.position && { position: this.position }),
            ...(this.resized && { resized: true }),
        };
    }

    canShow = this.computed(() => this.computeCanShow());

    computeCanShow() {
        if (this.store.ui.isSmall()) {
            return !this.hubAsFolded || !this.store.discuss?.isActive;
        }
        return !this.store.discuss?.isActive;
    }

    /**
     * Determine whether this chat window can be closed. May involve
     * user interaction, such as showing a confirmation dialog. This
     * method is only called as a part of {@link requestClose}.
     */
    async _canClose() {
        return true;
    }

    /**
     * Optional tasks to run right before the chat window is closed,
     * and confirm the windw can be closed after those tasks.
     * This method is only called as a part of {@link requestClose}.
     */
    async _onBeforeClose() {
        return true;
    }

    /**
     * Attempt to close this chat window:
     * - First, asks if the window is allowed to close ({@link _canClose}).
     * - Then runs any pre-close tasks ({@link _onBeforeClose}).
     * - Finally, performs the technical close.
     *
     * @param {object} [options={}] Forwarded to {@link ChatWindow.close}
     */
    async requestClose(options) {
        await this.store.chatHub.initPromise;
        this.actionsDisabled = true;
        let canClose = await this._canClose();
        if (!this.exists()) {
            return;
        }
        if (!canClose) {
            this.autofocus++;
            this.actionsDisabled = false;
            return;
        }
        canClose = await this._onBeforeClose();
        if (this.exists() && canClose) {
            this.close(options);
        }
    }

    /**
     * Perform the technical close of the chat window. This method
     * should __never__ be overridden. To execute code before the chat
     * window is closed, override `_onBeforeClose`. To determine if
     * the chat window should be closed, override `_canClose`.
     *
     * @param {object} [options={}]
     * @param {boolean} [options.notifyState=true] Whether to save the
     * chat hub state after closing.
     * @param {boolean} [options.escape=false] Whether the close was
     * triggered by an escape action.
     */
    close(options = {}) {
        const { escape = false } = options;
        options.notifyState ??= true;
        const chatHub = this.store.chatHub;
        const indexAsOpened = chatHub.opened.findIndex((w) => w.eq(this));
        this.store.chatHub.opened.delete(this);
        this.store.chatHub.folded.delete(this);
        if (options.notifyState) {
            this.store.chatHub.save();
        }
        if (escape && indexAsOpened !== -1 && chatHub.opened.length > 0) {
            chatHub.opened[indexAsOpened === 0 ? 0 : indexAsOpened - 1].focus();
        }
        this._onClose(options);
        this.delete();
    }

    focus({ jumpToNewMessage = false } = {}) {
        this.autofocus++;
        if (jumpToNewMessage) {
            this.jumpToNewMessage++;
        }
    }

    async fold() {
        await this.store.chatHub.initPromise;
        this.store.chatHub.opened.delete(this);
        this.store.chatHub.folded.delete(this);
        this.store.chatHub.folded.unshift(this);
        this.store.chatHub.save();
        this.bypassCompact = false;
    }

    async highlight() {
        this.highlighted = true;
        await new Promise((resolve) => window.setTimeout(resolve, 2000));
        if (this.exists()) {
            this.highlighted = false;
        }
    }

    async open({
        focus = false,
        notifyState = true,
        jumpToNewMessage = false,
        swapOpened = true,
        highlight = false,
    } = {}) {
        await this.store.chatHub.initPromise;
        this.store.env.bus.trigger("ChatWindow:will-open");
        this.store.chatHub.folded.delete(this);
        if (swapOpened || !this.store.chatHub.opened.includes(this)) {
            this.store.chatHub.opened.delete(this);
            this.store.chatHub.opened.unshift(this);
        }
        if (notifyState) {
            this.store.chatHub.save();
        }
        if (focus) {
            this.store.chatHub.frontWindow = this;
            this.focus({ jumpToNewMessage });
        }
        if (highlight) {
            this.highlight();
        }
    }

    _onClose(options) {}
}

ChatWindow.register();
