import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { onClickIntent, useMouseHover } from "@mail/utils/common/hooks";

import { Component, computed, signal, t, useEffect, usePlugin, useProps } from "@odoo/owl";

import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { _t } from "@web/core/l10n/translation";
import { formatList } from "@web/core/l10n/utils";

/**
 * Vote count of a poll option: a link opening its voters, which previews the first ones on
 * hover, in a card like the one of message reactions. Only the link opens the voters: the
 * preview is not interactive.
 */
export class PollOptionVoteCount extends Component {
    static components = { Dropdown };
    static template = "mail.PollOptionVoteCount";

    setup() {
        super.setup(...arguments);
        this.ancestors = useAncestors();
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            onClick: t.function(),
            option: t.instanceOf(this.store["mail.poll.option"]),
        });
        /** @type {import("@odoo/owl").Signal<Element>} */
        this.linkRef = signal.ref();
        this.preview = useDropdownState();
        this.previewText = computed(() => this._computePreviewText());
        const loadVoters = () => {
            if (this.props.option.number_of_votes) {
                this.props.option.fetchPollVotesCached.fetch();
            }
        };
        /** Whether a mouse (not a tap) hovers the link: the preview goes as soon as it leaves. */
        const isMouseOver = signal(false);
        useMouseHover(this.linkRef, {
            onEnter: () => {
                isMouseOver.set(true);
                loadVoters();
            },
            onLeave: () => isMouseOver.set(false),
        });
        onClickIntent(this.linkRef, () => {
            isMouseOver.set(false);
            loadVoters();
        });
        // Shown once the voters are loaded, so that it never shows a loading state.
        useEffect(() => {
            this.preview.isOpen =
                isMouseOver() &&
                this.props.option.number_of_votes > 0 &&
                this.props.option.fetchPollVotesCached.status === "fetched";
        });
    }

    _computePreviewText() {
        const option = this.props.option;
        const message = option.poll_id.start_message_id;
        const nameParts = option.vote_ids
            .slice(0, 3)
            .map((vote) => message.getPersonaName(vote.persona));
        const remaining = option.vote_ids.length - 3;
        if (remaining > 0) {
            nameParts.push(remaining === 1 ? _t("1 other") : _t("%s others", remaining));
        }
        return formatList(nameParts);
    }
}
