import { expirableStorage } from "@im_livechat/core/common/expirable_storage";
import { makeRoot, makeShadow } from "@im_livechat/embed/common/boot_helpers";
import { AUTO_POPUP_STORAGE_KEY, canLoadLivechat } from "@im_livechat/embed/common/misc";
import { updatePageHistory } from "@im_livechat/embed/common/page_history";
import { loadBundle } from "@web/core/assets";
import { browser, location } from "@web/core/browser/browser";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { utils as uiUtils } from "@web/core/ui/ui_utils";
import { session } from "@web/session";

// Resolved by `im_livechat.boot` once the lazy loaded livechat services are started.
export const livechatStarted = Promise.withResolvers();

// Same key as `CHAT_HUB_KEY` of the chat hub, which is in the livechat bundle.
const CHAT_HUB_STORAGE_KEY = "mail.ChatHub";
// Same values as `BUBBLE_OUTER` and `BUBBLE_START` of the chat hub.
const BUBBLE_OUTER = 10;
const BUBBLE_START = 15;

export async function loadLivechatAssets() {
    await loadBundle("im_livechat.assets_embed_frontend");
    await livechatStarted.promise;
}

function hasChatWindows() {
    try {
        const { opened = [], folded = [] } = JSON.parse(
            browser.localStorage.getItem(CHAT_HUB_STORAGE_KEY) || "{}"
        );
        // Transient chats (not persisted yet, negative id) are not restored.
        return [...opened, ...folded].some(({ id }) => id > 0);
    } catch {
        return true;
    }
}

/**
 * Shows the live chat button without the live chat: same element, style and
 * position as `LivechatButton` in the chat hub, in a shadow root using the
 * same style sheet. The live chat is loaded when the button is about to be
 * used, then replaces it.
 */
export class LivechatButtonPlaceholder {
    /**
     * @param {import("@web/env").OdooEnv} env
     * @param {{ showText: boolean }} params
     */
    constructor(env, { showText }) {
        this.env = env;
        this.showText = showText;
        this.bootPromise = null;
        this.openPromise = null;
        this.onScroll = this.onScroll.bind(this);
    }

    async mount(target = document.body) {
        this.root = makeRoot(target);
        const shadow = await makeShadow(this.root);
        if (!this.root) {
            return; // the live chat was booted meanwhile
        }
        const options = session.livechatData.options;
        const hub = document.createElement("div");
        hub.className = "o-mail-ChatHub d-print-none";
        hub.setAttribute("part", "ChatHub");
        this.bubblesEl = document.createElement("div");
        this.bubblesEl.className =
            "o-mail-ChatHub-bubbles position-fixed d-flex flex-column align-content-start justify-content-end align-items-center";
        this.bubblesEl.classList.toggle("o-mobile", isMobileOS());
        this.bubblesEl.style.top = "unset";
        this.bubblesEl.style.left = "unset";
        this.bubblesEl.style.right = `${BUBBLE_OUTER + BUBBLE_START}px`;
        this.bubblesEl.style.setProperty("--mail-ChatHub-bubbles-bottom", `${BUBBLE_OUTER}px`);
        const actionsEl = document.createElement("div");
        actionsEl.className =
            "d-flex flex-column align-content-start justify-content-end align-items-center o-gap-1_5";
        const button = document.createElement("button");
        button.setAttribute("part", "openChatButton");
        button.className =
            "btn o-livechat-LivechatButton p-3 d-flex justify-content-center align-items-center shadow rounded-circle";
        button.title = _t("Chat with us");
        button.style.color = options.button_text_color;
        button.style.backgroundColor = options.button_background_color;
        const icon = document.createElement("i");
        icon.className = "oi oi-filled";
        icon.dataset.icon = "mode_comment";
        icon.style.fontSize = "22px";
        button.append(icon);
        if (this.showText) {
            const notification = document.createElement("div");
            // Not animated, as the button of the live chat: it is shown after
            // its setup, which sets `animateNotification`.
            notification.className =
                "o-livechat-LivechatButton-notification text-nowrap position-absolute bg-100 py-2 px-3 rounded";
            notification.style.maxWidth = "75vw";
            const text = document.createElement("p");
            text.className = "m-0 text-dark text-truncate";
            text.textContent = options.button_text;
            notification.append(text);
            button.append(notification);
        }
        button.addEventListener("click", () => this.open());
        for (const type of ["pointerenter", "focus", "touchstart"]) {
            button.addEventListener(type, () => this.boot(), { passive: true });
        }
        actionsEl.append(button);
        this.bubblesEl.append(actionsEl);
        hub.append(this.bubblesEl);
        shadow.append(hub);
        this.root.classList.add("o-livechat-LivechatButton-isVisible");
        document.addEventListener("scroll", this.onScroll);
    }

    /** Same as `_onScroll` of the live chat hub. */
    onScroll() {
        const container = document.querySelector("html");
        const bottom =
            container.scrollHeight - container.scrollTop === container.clientHeight
                ? BUBBLE_OUTER * 5
                : BUBBLE_OUTER;
        this.bubblesEl.style.setProperty("--mail-ChatHub-bubbles-bottom", `${bottom}px`);
    }

    boot() {
        this.bootPromise ||= (async () => {
            await loadLivechatAssets();
            const livechat = this.env.services["im_livechat.livechat"];
            await livechat.initializedPromise;
            // let the live chat render its own button before removing this one
            await new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve)));
            this.destroy();
            return livechat;
        })();
        return this.bootPromise;
    }

    open() {
        this.openPromise ||= this.boot().then((livechat) => livechat.open());
        return this.openPromise;
    }

    destroy() {
        document.removeEventListener("scroll", this.onScroll);
        this.root?.remove();
        this.root = null;
    }
}

export const livechatLoaderService = {
    start(env) {
        if (!canLoadLivechat()) {
            return;
        }
        const channelId = session.livechatData.options?.channel_id;
        if (!channelId || hasChatWindows()) {
            // Unknown live chat channel (e.g. chatbot test page), or chat
            // windows to restore: load the live chat at once.
            loadLivechatAssets();
            return;
        }
        updatePageHistory();
        rpc("/im_livechat/visitor_page_info", {
            channel_id: channelId,
            url: location.href,
        }).then((page) => {
            if (page?.has_session) {
                loadLivechatAssets();
                return;
            }
            if (!page?.available) {
                return;
            }
            const placeholder = new LivechatButtonPlaceholder(env, {
                showText: page.action === "display_button_and_text",
            });
            placeholder.mount();
            if (
                page.action === "auto_popup" &&
                !expirableStorage.getItem(AUTO_POPUP_STORAGE_KEY) &&
                !uiUtils.isSmall()
            ) {
                // The chat window opens by itself: load the live chat once the
                // page is loaded and idle.
                // Not supported by Safari.
                const whenIdle =
                    window.requestIdleCallback ?? ((callback) => browser.setTimeout(callback));
                const boot = () => whenIdle(() => placeholder.boot());
                if (document.readyState === "complete") {
                    boot();
                } else {
                    browser.addEventListener("load", boot, { once: true });
                }
            }
        });
    },
};
registry.category("services").add("im_livechat.loader", livechatLoaderService);
