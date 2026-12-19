import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { useSequential } from "@mail/utils/common/hooks";
import { compareDatetime } from "@mail/utils/common/misc";

import { Component, computed, proxy, signal, t, useProps } from "@odoo/owl";

import { Dialog } from "@web/core/dialog/dialog";
import { useEmojiPicker } from "@web/core/emoji_picker/emoji_picker";
import { _t } from "@web/core/l10n/translation";
import { formatList, normalize } from "@web/core/l10n/utils";
import { useAutofocus, useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";

/** As checked by the server: internal conversations, at most 5 at once. */
const FORWARD_CHANNEL_TYPES = ["channel", "group", "chat"];
export const FORWARD_LIMIT = 5;
/** Conversations listed without a search term. */
const RECENT_LIMIT = 8;
/** Conversations listed for a search term, besides the selected ones. */
const SEARCH_LIMIT = 10;

/**
 * Forwards a message to conversations of the current user: their channels and the chats with the
 * people they pick, created when needed.
 */
export class MessageForwardDialog extends Component {
    static components = { Dialog, DiscussAvatar };
    static template = "mail.MessageForwardDialog";

    bodyInputRef = signal.ref();
    emojiButtonRef = signal.ref();
    limit = FORWARD_LIMIT;
    limitReachedText = _t("Maximum %(limit)s conversations at a time.", { limit: FORWARD_LIMIT });
    searchInputRef = signal.ref();

    setup() {
        super.setup();
        this.notification = useService("notification");
        this.store = useService("mail.store");
        this.props = useProps({
            close: t.function([]),
            message: t.instanceOf(this.store["mail.message"]),
        });
        this.state = proxy({
            body: "",
            isSending: false,
            /** @type {import("models").DiscussChannel[]} not all loaded by Discuss yet */
            recentChannels: [],
            searchResults: [],
            searchTerm: "",
            /** @type {Array<import("models").DiscussChannel|import("models").ResPartner>} */
            selected: [],
        });
        this.sequential = useSequential();
        this.debouncedSearch = useDebounced(() => this.search(), 250);
        this.emojiPicker = useEmojiPicker(undefined, {
            onSelect: (emoji) => this.insertInBody(emoji),
        });
        useAutofocus({ ref: this.searchInputRef });
        this.store
            .fetchStoreData(
                "/discuss/message/forward/recent_conversations",
                { limit: RECENT_LIMIT },
                { requestData: true }
            )
            .then(({ channels }) => (this.state.recentChannels = channels));
    }

    cleanedSearchTerm = computed(() => normalize(this.state.searchTerm.trim()));

    /**
     * Conversations of the current user they can post in, the most recent first. A chat is the
     * person it is with, so that it is listed once with the people found by the search.
     */
    recentTargets = computed(() => {
        const targets = [
            ...new Set([...this.state.recentChannels, ...this.store.getSelfRecentChannels()]),
        ]
            .filter(
                (channel) =>
                    FORWARD_CHANNEL_TYPES.includes(channel.channel_type) &&
                    channel.self_member_id &&
                    !channel.isReadonlyForSelf
            )
            .sort(
                (c1, c2) => compareDatetime(c2.lastInterestDt, c1.lastInterestDt) || c2.id - c1.id
            )
            .map((channel) =>
                channel.channel_type === "chat" && channel.correspondentPartner
                    ? channel.correspondentPartner
                    : channel
            );
        return [...new Set(targets)];
    });

    /** The selected conversations first, then the recent ones or those found by the search. */
    targets = computed(() => {
        const term = this.cleanedSearchTerm();
        const selected = this.state.selected;
        let others;
        if (term) {
            const recentTargets = this.recentTargets();
            others = [
                ...recentTargets,
                ...this.state.searchResults.filter((target) => !target.in(recentTargets)),
            ]
                .filter((target) => this.matchesSearch(target, term))
                .slice(0, SEARCH_LIMIT + selected.length);
        } else {
            others = this.recentTargets().slice(0, RECENT_LIMIT + selected.length);
        }
        return [...selected, ...others.filter((target) => !target.in(selected))];
    });

    /**
     * @param {import("models").DiscussChannel|import("models").ResPartner} target
     * @param {string} term normalized search term
     */
    matchesSearch(target, term) {
        return (
            normalize(target.displayName || "").includes(term) ||
            (this.isPartner(target) && normalize(target.displayEmail || "").includes(term))
        );
    }

    /** @param {import("models").DiscussChannel|import("models").ResPartner} target */
    isPartner(target) {
        return target.Model.getName() === "res.partner";
    }

    /** @param {import("models").DiscussChannel|import("models").ResPartner} target */
    isSelected(target) {
        return target.in(this.state.selected);
    }

    /** @param {import("models").DiscussChannel|import("models").ResPartner} target */
    isDisabled(target) {
        return !this.isSelected(target) && this.state.selected.length >= this.limit;
    }

    /** @param {string} text */
    insertInBody(text) {
        const input = this.bodyInputRef();
        const start = input?.selectionStart ?? this.state.body.length;
        const end = input?.selectionEnd ?? this.state.body.length;
        this.state.body = this.state.body.slice(0, start) + text + this.state.body.slice(end);
        if (input) {
            input.focus();
            input.setSelectionRange(start + text.length, start + text.length);
        }
    }

    async search() {
        const term = this.cleanedSearchTerm();
        if (!term) {
            this.state.searchResults = [];
            return;
        }
        await this.sequential(() => this.store.searchConversations(term));
        if (term !== this.cleanedSearchTerm()) {
            return;
        }
        const partners = [...this.store["res.partner"].records.values()].filter(
            (partner) => partner.main_user_id?.share === false && this.matchesSearch(partner, term)
        );
        const channels = [...this.store["discuss.channel"].records.values()].filter(
            (channel) =>
                ["channel", "group"].includes(channel.channel_type) &&
                channel.self_member_id &&
                !channel.isReadonlyForSelf &&
                this.matchesSearch(channel, term)
        );
        this.state.searchResults = [
            ...this.store.sortPartnerSuggestions(partners, term),
            ...channels,
        ];
    }

    onInputSearch(ev) {
        this.state.searchTerm = ev.target.value;
        this.debouncedSearch();
    }

    /** @param {KeyboardEvent} ev */
    onKeydownBody(ev) {
        if (ev.key === "Enter" && !ev.isComposing) {
            ev.preventDefault();
            this.onClickSend();
        }
    }

    onClickEmoji() {
        this.emojiPicker.toggle(this.emojiButtonRef);
    }

    /** @param {import("models").DiscussChannel|import("models").ResPartner} target */
    onClickTarget(target) {
        if (this.isSelected(target)) {
            this.state.selected = this.state.selected.filter((record) => record.notEq(target));
        } else if (!this.isDisabled(target)) {
            this.state.selected.push(target);
        }
    }

    async onClickSend() {
        const selected = this.state.selected;
        if (!selected.length || this.state.isSending) {
            return;
        }
        const body = this.state.body.trim();
        this.state.isSending = true;
        try {
            await this.store.fetchStoreData("/discuss/message/forward", {
                message_id: this.props.message.id,
                channel_ids: selected
                    .filter((target) => !this.isPartner(target))
                    .map((channel) => channel.id),
                partner_ids: selected
                    .filter((target) => this.isPartner(target))
                    .map((partner) => partner.id),
                body: body || undefined,
            });
        } finally {
            this.state.isSending = false;
        }
        this.notification.add(
            _t("Message forwarded to %(conversations)s", {
                conversations: formatList(selected.map((target) => target.displayName)),
            }),
            { type: "success" }
        );
        this.props.close();
    }
}
