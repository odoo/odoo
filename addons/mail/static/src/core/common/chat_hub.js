import { BusMonitoringPlugin } from "@bus/services/bus_monitoring_plugin";
import { ActionList } from "@mail/core/common/action_list";
import { ChatWindow } from "@mail/core/common/chat_window";
import { useHover, useMovable } from "@mail/utils/common/hooks";
import { Component, computed, proxy, signal, useListener, usePlugin } from "@odoo/owl";

import { Action } from "@mail/core/common/action";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { ChatBubble } from "./chat_bubble";

export class ChatHub extends Component {
    static components = { ActionList, ChatBubble, ChatWindow, Dropdown };
    static template = "mail.ChatHub";

    bubblesRef = signal.ref();
    hiddenMenuRef = signal.ref();
    root = signal.ref();
    moreButtonRef = signal.ref();

    get chatHub() {
        return this.store.chatHub;
    }

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = useService("mail.store");
        this.busMonitoring = usePlugin(BusMonitoringPlugin);
        this.bubblesHover = useHover(this.bubblesRef);
        this.moreHover = useHover([this.moreButtonRef, this.hiddenMenuRef], {
            onHover: () => (this.more.isOpen = true),
            onAway: () => (this.more.isOpen = false),
        });
        this.options = useDropdownState();
        this.more = useDropdownState();
        this.position = proxy({
            dragged: false,
            isDragging: false,
            top: "unset",
            left: "unset",
            bottom: `${this.chatHub.BUBBLE_OUTER}px;`,
            right: `${this.chatHub.BUBBLE_OUTER + this.chatHub.BUBBLE_START}px;`,
        });
        this.onResize();
        useListener(window, "resize", () => this.onResize());
        useMovable({
            enable: () => this.chatHub.compact || !this.chatHub.opened.length,
            cursor: "grabbing",
            ref: this.bubblesRef,
            elements: ".o-mail-ChatHub-bubbles",
            onDragStart: () => {
                this.more.close();
                this.options.close();
                this.position.isDragging = true;
                this.position.dragged = true;
            },
            onDragEnd: () => (this.position.isDragging = false),
            onDrop: this.onDrop.bind(this),
        });
        useListener(this.env.bus, "ChatWindow:will-open", () => {
            this.resetPosition();
        });
    }

    optionActions = computed(() => {
        const actions = [];
        if (this.chatHub.showConversations && !this.chatHub.compact) {
            if (this.store.self_user?.share === false) {
                actions.push(
                    new Action({
                        owner: this,
                        id: "hide-all",
                        definition: {
                            name: _t("Hide all conversations"),
                            icon: "visibility_off",
                            onSelected: () => this.chatHub.hideAll(),
                        },
                        store: this.store,
                    }),
                    new Action({
                        owner: this,
                        id: "close-all",
                        definition: {
                            name: _t("Close all conversations"),
                            icon: "close_small",
                            onSelected: () => this.chatHub.closeAll(),
                        },
                        store: this.store,
                    })
                );
            }
        }
        if (this.chatHub.canResetAllPositionsAndSizes) {
            actions.push(
                new Action({
                    owner: this,
                    id: "reset-all-positions-and-sizes",
                    definition: {
                        name: _t("Reset chat window positions and sizes"),
                        icon: "undo",
                        onSelected: () => {
                            this.chatHub.resetAllPositionsAndSizes();
                            this.options.close();
                        },
                    },
                    store: this.store,
                })
            );
        }
        if (this.position.dragged) {
            actions.push(
                new Action({
                    owner: this,
                    id: "reset-position",
                    definition: {
                        name: _t("Reset initial position"),
                        icon: "undo",
                        onSelected: () => this.resetPosition(),
                    },
                    store: this.store,
                })
            );
        }
        return actions;
    });

    get isMobileOS() {
        return isMobileOS();
    }

    onDrop({ top, left }) {
        this.position.bottom = "unset";
        this.position.right = "unset";
        this.position.top = `${top}px`;
        this.position.left = `${left}px`;
    }

    onResize() {
        this.chatHub.onRecompute();
    }

    resetPosition() {
        this.position.top = "unset";
        this.position.left = "unset";
        this.position.bottom = `${this.chatHub.BUBBLE_OUTER}px;`;
        this.position.right = `${this.chatHub.BUBBLE_OUTER + this.chatHub.BUBBLE_START}px;`;
        this.position.dragged = false;
        this.options.close();
    }

    get compactCounter() {
        let counter = 0;
        const cws = this.chatHub.opened.concat(this.chatHub.folded);
        for (const chatWindow of cws) {
            counter += chatWindow.channel.importantCounter > 0 ? 1 : 0;
        }
        return counter;
    }

    get hiddenCounter() {
        let counter = 0;
        for (const chatWindow of this.chatHub.folded.slice(this.chatHub.maxFolded)) {
            counter += chatWindow.channel.importantCounter > 0 ? 1 : 0;
        }
        return counter;
    }

    expand() {
        this.chatHub.compact = false;
        this.more.isOpen = this.chatHub.folded.length > this.chatHub.maxFolded;
        if (this.chatHub.opened.length > 0) {
            this.resetPosition();
        }
    }

    get bubblesAttClass() {
        return {
            "o-liftUp": this.busMonitoring.isConnectionLost(),
            "o-mobile": this.isMobileOS,
        };
    }
}

export const chatHubService = {
    dependencies: ["mail.store"],
    start() {
        registry.category("main_components").add("mail.ChatHub", { Component: ChatHub });
    },
};
registry.category("services").add("mail.chat_hub", chatHubService);
