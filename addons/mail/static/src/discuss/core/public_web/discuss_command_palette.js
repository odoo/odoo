import { Component, proxy, t, usePlugin, useProps } from "@odoo/owl";

import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { Dialog } from "@web/core/dialog/dialog";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { _t } from "@web/core/l10n/translation";
import { normalize } from "@web/core/l10n/utils";
import { registry } from "@web/core/registry";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { highlightText } from "@web/core/utils/html";

const commandSetupRegistry = registry.category("command_setup");
const commandProviderRegistry = registry.category("command_provider");

const NEW_CHANNEL = "NEW_CHANNEL";
const VIEW_HIDDEN = "VIEW_HIDDEN";
export const CONVERSATION_SEARCH_DELAY = 200;

class CreateChannelDialog extends Component {
    static components = { Dialog };
    static template = "mail.CreateChannelDialog";

    setup() {
        super.setup();
        this.props = useProps({
            close: t.function([t.instanceOf(MouseEvent)]),
            name: t.string().optional(),
        });
        this.store = usePlugin(StorePlugin);
        this.state = proxy({
            name: this.props.name || "",
            isInvalid: false,
            is_readonly: false,
        });
    }

    /** @param {KeyboardEvent} ev */
    onKeydown(ev) {
        switch (ev.key) {
            case "Enter":
                this.onClickConfirm();
                break;
            default:
                this.state.isInvalid = false;
        }
    }

    async onClickConfirm() {
        const name = this.state.name.trim();
        if (!name) {
            this.state.isInvalid = true;
            return;
        }
        await makeNewChannel(name, this.store, this.state.is_readonly);
        this.props.close();
    }
}

export class DiscussCommand extends Component {
    static components = { DiscussAvatar };
    static template = "mail.DiscussCommand";

    setup() {
        super.setup();
        this.store = usePlugin(StorePlugin);
        this.ui = usePlugin(UIPlugin);
        this.props = useProps({
            action: t
                .object({
                    icon: t.string().optional(),
                    searchValueSuffix: t.boolean().optional(),
                })
                .optional(),
            channel: t.instanceOf(this.store["discuss.channel"]).optional(),
            counter: t.number().optional(),
            executeCommand: t.function([]),
            name: t.string(),
            persona: t
                .or([
                    t.instanceOf(this.store["res.partner"]),
                    t.instanceOf(this.store["mail.guest"]),
                ])
                .optional(),
            searchValue: t.string(),
        });
    }

    get formattedEmail() {
        return highlightText(this.props.searchValue, this.email, "fw-bolder text-primary");
    }

    get email() {
        return this.props.persona?.displayEmail;
    }

    hasNameSideText() {
        return Boolean(this.props.persona?.statusSubtitle?.());
    }
}

// -----------------------------------------------------------------------------
// add @ namespace + provider
// -----------------------------------------------------------------------------
commandSetupRegistry.add("@", {
    debounceDelay: CONVERSATION_SEARCH_DELAY,
    emptyMessage: _t("No conversation found"),
    name: _t("conversations"),
    placeholder: _t("Search conversations"),
});

/**
 * @param {string} name
 * @param {import("models").Store} store
 */
async function makeNewChannel(name, store, is_readonly = false) {
    const { channel } = await store.fetchStoreData(
        "/discuss/create_channel",
        { name, group_id: store.internalUserGroupId, is_readonly },
        { requestData: true }
    );
    channel.open({ focus: true, bypassCompact: true });
}

export class DiscussCommandPalette {
    constructor(options) {
        this.options = options;
        this.dialog = usePlugin(DialogPlugin);
        /** @type {import("models").Store} */
        this.store = usePlugin(StorePlugin);
        this.ui = this.store.ui;
        this.commands = [];
        this.cleanedTerm = normalize(this.options.searchValue);
    }

    async fetch() {
        await this.store.hasHiddenChannelsFetcher.fetch();
        await this.store.searchConversations(this.cleanedTerm);
    }

    /** @param {Record[]} [filtered] persona or thread to filters, e.g. being build already in a category in a patch such as MENTIONS or RECENT */
    buildResults(filtered) {
        const TOTAL_LIMIT = this.ui.isSmall() ? 7 : 10;
        const remaining = TOTAL_LIMIT - (filtered ? filtered.size : 0);
        let partners = [];
        if (this.store.self_user?.share === false) {
            partners = [...this.store["res.partner"].records.values()].filter(
                (partner) =>
                    partner.main_user_id?.share === false &&
                    (normalize(partner.displayName || "").includes(this.cleanedTerm) ||
                        normalize(partner.displayEmail || "").includes(this.cleanedTerm)) &&
                    (!filtered || !filtered.has(partner))
            );
            partners = this.store
                .sortPartnerSuggestions(partners, this.cleanedTerm)
                .slice(0, TOTAL_LIMIT);
        }
        const selfPartner = this.store.self_user?.partner_id?.in(partners)
            ? this.store.self_user.partner_id
            : undefined;
        if (selfPartner) {
            // selfPersona filtered here to put at the bottom as lowest priority
            partners = partners.filter((p) => p.notEq(selfPartner));
        }
        const channels = [...this.store["discuss.channel"].records.values()]
            .filter(
                (channel) =>
                    !channel.isTransient &&
                    channel.channel_type &&
                    channel.channel_type !== "chat" &&
                    channel.displayName &&
                    normalize(channel.displayName).includes(this.cleanedTerm) &&
                    (!filtered || !filtered.has(channel))
            )
            .sort((c1, c2) => {
                if (c1.self_member_id && !c2.self_member_id) {
                    return -1;
                } else if (!c1.self_member_id && c2.self_member_id) {
                    return 1;
                }
                return c1.id - c2.id;
            })
            .slice(0, TOTAL_LIMIT);
        // balance remaining: half personas, half channels
        const numberOfChannels = Math.floor(remaining / 2);
        const numberOfPersonas = numberOfChannels + (remaining % 2);
        const elligiblePersonas = partners.slice(0, numberOfPersonas);
        const elligibleChannels = channels.slice(0, numberOfChannels);
        elligiblePersonas.push(
            ...partners.slice(
                numberOfPersonas,
                numberOfPersonas + elligibleChannels.length - numberOfChannels
            )
        );
        elligibleChannels.push(
            ...channels.slice(
                numberOfChannels,
                numberOfChannels + elligiblePersonas.length - numberOfPersonas
            )
        );
        const records = [...elligiblePersonas, ...elligibleChannels];
        if (selfPartner && elligiblePersonas.length + elligibleChannels.length < remaining) {
            records.push(selfPartner);
        }
        for (const record of records) {
            this.commands.push(this.makeDiscussCommand(record));
        }
    }

    makeDiscussCommand(channelOrPersona, category) {
        if (channelOrPersona?.Model?.getName() === "discuss.channel") {
            /** @type {import("models").DiscussChannel} */
            const channel = channelOrPersona;
            return {
                Component: DiscussCommand,
                action: async () => {
                    const channelToOpen = await this.store["discuss.channel"].getOrFetch(
                        channel.id
                    );
                    channelToOpen.open({ focus: true, bypassCompact: true });
                },
                name: channel.displayName,
                category,
                props: {
                    imgUrl: channel.parent_channel_id?.avatarUrl ?? channel.avatarUrl,
                    channel: channel.channel_type !== "chat" ? channel : undefined,
                    persona:
                        channel.channel_type === "chat"
                            ? channel.correspondent?.persona
                            : undefined,
                    counter: channel.importantCounter,
                },
            };
        }
        if (channelOrPersona?.Model?.getName() === "res.partner") {
            /** @type {import("models").Persona} */
            const persona = channelOrPersona;
            const chat = persona.searchChat();
            return {
                Component: DiscussCommand,
                action: () => {
                    this.store.openChat({ partnerId: persona.id });
                },
                name: persona.displayName,
                category,
                props: {
                    imgUrl: persona.avatarUrl,
                    persona,
                    counter: chat ? chat.importantCounter : undefined,
                },
            };
        }
        if (channelOrPersona === NEW_CHANNEL) {
            return {
                Component: DiscussCommand,
                action: () => {
                    this.dialog.add(CreateChannelDialog, {
                        name: this.options.searchValue?.trim(),
                    });
                },
                name: _t("Create Channel"),
                className: "o-mail-DiscussCommand-createChannel d-flex",
                props: { action: { icon: "tag", searchValueSuffix: true } },
            };
        }
        if (channelOrPersona === VIEW_HIDDEN) {
            return {
                Component: DiscussCommand,
                name: _t("View hidden conversations"),
                props: { action: {} },
                action: () => {
                    this.store.action.doAction("mail.discuss_my_conversations_action");
                },
            };
        }
        throw new Error(`Unsupported use of makeDiscussCommand("${channelOrPersona}")`);
    }
}

commandProviderRegistry.add("find_or_start_conversation", {
    namespace: "@",
    async provide(options) {
        const palette = new DiscussCommandPalette(options);
        await palette.fetch();
        palette.buildResults();
        if (!palette.store.inPublicPage) {
            if (palette.cleanedTerm) {
                palette.commands.push(palette.makeDiscussCommand(NEW_CHANNEL));
            }
            if (palette.store.has_hidden_channels) {
                palette.commands.push(palette.makeDiscussCommand(VIEW_HIDDEN));
            }
        }
        return palette.commands;
    },
    providePreview(options) {
        const palette = new DiscussCommandPalette(options);
        palette.buildResults();
        // The store can hold a conversation before its name, which the search loads.
        return palette.commands.filter((command) => command.name);
    },
});
