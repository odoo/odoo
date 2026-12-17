import { EffectPlugin } from "@web/core/effects/effect_plugin";
import { MessageHighlightPlugin } from "@mail/core/common/message_highlight_plugin";
import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";

import {
    Component,
    computed,
    onMounted,
    onWillUnmount,
    providePlugins,
    signal,
    t,
    untrack,
    useListener,
    useOnChange,
    usePlugin,
} from "@odoo/owl";
import { getActiveHotkey } from "@web/core/hotkeys/hotkey_utils";

import { DiscussContent } from "@mail/core/public_web/discuss_content";
import { MessagingMenu } from "@mail/core/public_web/messaging_menu/messaging_menu";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { ResizablePanel } from "@web/core/resizable_panel/resizable_panel";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useService } from "@web/core/utils/hooks";

export class Discuss extends Component {
    static components = {
        DiscussContent,
        MessagingMenu,
        ResizablePanel,
    };
    static template = "mail.Discuss";

    root = signal.ref();

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.props = usePropsPlus({
            channel: propStatic(
                t.signal(t.instanceOf(this.store["discuss.channel"])).optional(() => signal(null))
            ),
            hasSidebar: t.boolean().optional(true),
        });
        this.menuState = computed(() => this.store.discuss.sidebarState);
        providePlugins([MessageHighlightPlugin], { thread: () => this.thread });
        this.effect = usePlugin(EffectPlugin);
        this.ui = usePlugin(UIPlugin);
        this.isNotificationCards = computed(
            () =>
                !this.ui.isSmall() &&
                this.props.hasSidebar &&
                this.store.discuss.hasRestoredThread &&
                Boolean(this.store.messagingMenu.notificationTab?.eq(this.menuState().activeTab))
        );
        useAncestors({ inDiscussApp: true });
        useListener(
            window,
            "keydown",
            (ev) => {
                // In a panel, Escape goes back or closes it, @see ActionPanel.onKeydown
                if (
                    getActiveHotkey(ev) === "escape" &&
                    !this.thread?.composer?.isFocused &&
                    !ev.target.closest?.(".o-mail-ActionPanel")
                ) {
                    if (this.thread?.composer) {
                        this.thread.composer.autofocus++;
                    }
                }
                if (getActiveHotkey(ev) === "control+k") {
                    this.store.env.services.command.openMainPalette({ searchValue: "@" });
                    ev.preventDefault();
                    ev.stopPropagation();
                }
            },
            { capture: true }
        );
        if (this.store.inPublicPage) {
            useOnChange(
                () => [this.thread, this.ui.isSmall()],
                (thread, isSmall) => {
                    if (!thread) {
                        return;
                    }
                    if (isSmall) {
                        this.thread
                            .openChatWindow({ focus: true })
                            .then((chatWindow) => (this.chatWindow = chatWindow));
                    } else {
                        this.chatWindow?.close();
                    }
                }
            );
        }
        onMounted(() => {
            document.body.classList.add("o_mail_discuss");
        });

        onWillUnmount(() => {
            document.body.classList.remove("o_mail_discuss");
        });
    }

    get thread() {
        return this.props.channel()?.thread || this.store.discuss.thread;
    }

    /** Untracked: the panel only reads it when mounted, resizing must not render discuss. */
    getSidebarInitialWidth() {
        return untrack(() => this.store.discuss.sidebarWidth);
    }

    /** Untracked: the panel only reads it when mounted, folding must not render discuss. */
    getSidebarInitialFolded() {
        return untrack(() => this.store.discuss.isSidebarCollapseEnabled);
    }
}
