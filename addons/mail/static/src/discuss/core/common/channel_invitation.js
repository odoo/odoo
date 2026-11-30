import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";
import { ChannelActionDialog } from "@mail/discuss/core/common/channel_action_dialog";

import { Component, onWillStart, proxy, signal, t, usePlugin, useProps } from "@odoo/owl";

import { useSequential } from "@mail/utils/common/hooks";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { useAutofocus } from "@web/core/utils/hooks";
import { ORM } from "@web/core/orm_plugin";
import { useDebounced } from "@web/core/utils/timing";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";

/**
 * Open the channel invitation UI as a centered dialog, reusing {@link ChannelInvitation}.
 *
 * @param {import("@web/core/dialog/dialog_plugin").DialogPlugin} dialog
 * @param {import("models").DiscussChannel} [channel] channel to invite people to.
 * @returns {void}
 */
export function openChannelInvitationDialog(dialog, channel) {
    dialog.add(ChannelActionDialog, {
        contentClass: "o-discuss-ChannelInvitation",
        contentComponent: ChannelInvitation,
        contentProps: {
            channel,
            close: () => dialog.closeAll(),
        },
        title: channel?.displayName ?? _t("New Chat"),
    });
}

export class ChannelInvitation extends Component {
    /** @see PanelDefinition: small content, shown in a popover by a place with a large panel */
    static compact = true;
    static components = { ActionPanel, DiscussAvatar };
    static template = "discuss.ChannelInvitation";

    inputRef = signal.ref();

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.orm = usePlugin(ORM);
        this.store = usePlugin(StorePlugin);
        this.rtc = this.store.rtc;
        this.dialog = usePlugin(DialogPlugin);
        this.props = useProps({
            channel: t.instanceOf(this.store["discuss.channel"]).optional(),
            className: t.string().optional(),
            close: t.function([]).optional(),
            state: t
                .object({
                    searchStr: t.string().optional(),
                    selectablePartners: t.array(t.instanceOf(this.store["res.partner"])).optional(),
                    selectedPartners: t.array(t.instanceOf(this.store["res.partner"])).optional(),
                })
                .optional(),
        });
        this.sequential = useSequential();
        this.state = proxy({
            hasPendingRequest: false,
            searchResultCount: 0,
            searchStr: "",
            selectableEmails: [],
            selectablePartners: [],
            selectedEmails: [],
            selectedPartners: [],
            sentEmails: new Set(),
            showingPartialResults: false,
        });
        this.debouncedFetchPartnersToInvite = useDebounced(
            this.fetchPartnersToInvite.bind(this),
            250
        );
        useAutofocus({ ref: this.inputRef });
        onWillStart(() => {
            if (this.store.self_user) {
                this.fetchPartnersToInvite();
            }
        });
    }

    get searchLimit() {
        return 15;
    }

    get selectablePartners() {
        return this.props.state?.selectablePartners ?? this.state.selectablePartners;
    }

    set selectablePartners(partners) {
        if (this.props.state?.selectablePartners) {
            this.props.state.selectablePartners = partners;
        } else {
            this.state.selectablePartners = partners;
        }
    }

    get selectedPartners() {
        return this.props.state?.selectedPartners ?? this.state.selectedPartners;
    }

    set selectedPartners(partners) {
        if (this.props.state?.selectedPartners) {
            this.props.state.selectedPartners = partners;
        } else {
            this.state.selectedPartners = partners;
        }
    }

    get searchStr() {
        return this.props.state?.searchStr ?? this.state.searchStr;
    }

    set searchStr(newSearchStr) {
        if (this.props.state?.searchStr !== undefined) {
            this.props.state.searchStr = newSearchStr;
        } else {
            this.state.searchStr = newSearchStr;
        }
    }

    get showingResultNarrowText() {
        return _t(
            "Showing the first %(search_limit)s results. Narrow your search to see more choices.",
            { search_limit: this.searchLimit }
        );
    }

    get searchPlaceholder() {
        if (this.props.channel?.allow_invite_by_email) {
            return _t("Enter name or email");
        }
        return _t("Search people to invite");
    }

    async fetchPartnersToInvite() {
        const results = await this.sequential(async () => {
            this.state.hasPendingRequest = true;
            const res = await this.orm.call("res.partner", "search_for_channel_invite", [], {
                search_term: this.searchStr,
                channel_id: this.props.channel?.id ?? false,
                limit: this.searchLimit,
                with_portal_users:
                    this.props.channel &&
                    (this.props.channel.channel_type === "group" ||
                        !this.props.channel.group_public_id),
            });
            this.state.hasPendingRequest = false;
            return res;
        });
        if (!results) {
            return;
        }
        this.store.insert(results.store_data);
        const selectablePartners = results.partner_ids.map((id) =>
            this.store["res.partner"].get(id)
        );
        this.selectablePartners = this.store.sortPartnerSuggestions(
            selectablePartners,
            this.searchStr,
            this.props.channel?.thread
        );
        this.state.showingPartialResults = results.partner_ids.length > this.searchLimit;
        const selectableEmails = this.state.selectedEmails.filter((addr) =>
            addr.includes(this.searchStr)
        );
        if (results.selectable_email) {
            selectableEmails.push(results.selectable_email);
        }
        if (results.email_already_sent) {
            this.state.sentEmails.add(results.selectable_email);
        }
        this.state.selectableEmails = [...new Set(selectableEmails)];
    }

    onInput() {
        this.searchStr = this.inputRef()?.value;
        this.debouncedFetchPartnersToInvite();
    }

    onClickGenerateNewLink() {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Warning"),
            body: _t(
                "You're about to create a new invite link. The current link will no longer grant guests access to the channel. Do you want to proceed?"
            ),
            cancel: () => {},
            confirmLabel: _t("Generate"),
            confirm: () =>
                this.orm.call("discuss.channel", "action_reset_invitation_uuid", [
                    [this.props.channel.id],
                ]),
        });
    }

    onClickSelectablePartner(partner) {
        if (partner.in(this.selectedPartners)) {
            const index = this.selectedPartners.indexOf(partner);
            if (index !== -1) {
                this.selectedPartners.splice(index, 1);
            }
            return;
        }
        this.selectedPartners.push(partner);
    }

    onClickSelectableEmail(email) {
        const index = this.state.selectedEmails.indexOf(email);
        if (index !== -1) {
            this.state.selectedEmails.splice(index, 1);
            return;
        }
        this.state.selectedEmails.push(email);
    }

    onClickSelectedPartner(partner) {
        const index = this.selectedPartners.indexOf(partner);
        this.selectedPartners.splice(index, 1);
    }

    onClickSelectedEmail(email) {
        const index = this.state.selectedEmails.indexOf(email);
        this.state.selectedEmails.splice(index, 1);
    }

    onFocusInvitationLinkInput(ev) {
        ev.target.select();
    }

    async onClickInvite() {
        if (!this.props.channel) {
            const partnerIds = this.selectedPartners.map((partner) => partner.id);
            await this.store.startChat(partnerIds);
            this.props.close?.();
            return;
        }
        if (this.props.channel?.channel_type === "chat") {
            const hadActiveCall = this.rtc.channel
                ? this.rtc.channel.eq(this.props.channel)
                : this.props.channel.rtc_session_ids.length > 0;
            const wasFullscreen = this.rtc.isFullscreen;
            const partnerIds = this.selectedPartners.map((partner) => partner.id);
            if (this.props.channel.correspondent?.partner_id) {
                partnerIds.unshift(this.props.channel.correspondent.partner_id.id);
            }
            let channel = null;
            if (this.state.selectedEmails.length) {
                const users_to = [
                    ...new Set([
                        ...partnerIds
                            .map(
                                (partnerId) =>
                                    this.store["res.partner"].get(partnerId)?.main_user_id?.id
                            )
                            .filter(Boolean),
                    ]),
                ];
                channel = await this.store.createGroupChat({ users_to });
                await this.store.fetchStoreData("/discuss/channel/add_members", {
                    channel_id: channel.id,
                    emails: this.state.selectedEmails,
                });
            } else {
                channel = await this.store.startChat(partnerIds);
            }
            if (hadActiveCall) {
                const wasDeaf = this.rtc.selfSession?.is_deaf;
                this.rtc
                    .toggleCall(channel, {
                        camera: this.rtc.selfSession?.is_camera_on,
                        audio: !this.rtc.selfSession?.is_muted,
                        fullscreen: wasFullscreen,
                    })
                    .then(() => {
                        if (wasDeaf) {
                            this.rtc.deafen();
                        }
                    });
            }
        } else if (this.selectedPartners.length || this.state.selectedEmails.length) {
            await this.store.fetchStoreData("/discuss/channel/add_members", {
                channel_id: this.props.channel.id,
                partner_ids: this.selectedPartners.map((partner) => partner.id),
                emails: this.state.selectedEmails,
                invite_to_rtc_call: this.rtc.localChannel?.eq(this.props.channel),
            });
        }
        this.state.selectedEmails = [];
        this.state.selectedPartners = [];
        this.props.close?.();
    }

    get inviteTitle() {
        const name = this.props.channel?.displayName;
        if (this.props.channel?.default_display_mode === "video_full_screen") {
            return _t('Invite people to "%(name)s"', { name });
        }
        if (this.props.channel?.channel_type === "channel" && !this.ancestors.inChatWindow) {
            return _t('Invite people to the channel "%(name)s"', { name });
        }
        return _t("Invite people");
    }

    get invitationButtonText() {
        if (!this.props.channel) {
            return _t("Create Chat");
        }
        if (this.props.channel.default_display_mode === "video_full_screen") {
            return _t("Invite to Meeting");
        }
        if (this.props.channel.channel_type === "channel") {
            return _t("Invite");
        } else if (this.props.channel.channel_type === "group") {
            return _t("Invite to Group Chat");
        } else if (this.props.channel.channel_type === "chat") {
            if (this.props.channel.correspondent?.persona.eq(this.store.self)) {
                if (this.selectedPartners.length === 0) {
                    return _t("Invite");
                }
                if (this.selectedPartners.length === 1) {
                    const alreadyChat = this.store["discuss.channel"].records
                        .values()
                        .some(
                            (channel) =>
                                channel.channel_type === "chat" &&
                                channel.correspondent?.partner_id?.eq(this.selectedPartners[0])
                        );
                    if (alreadyChat) {
                        return _t("Go to conversation");
                    }
                    return _t("Start a Conversation");
                }
            }
            return _t("Create Group Chat");
        }
        return _t("Invite");
    }
}
