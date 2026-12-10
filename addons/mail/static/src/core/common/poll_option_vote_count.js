import { StorePlugin } from "@mail/core/common/store_plugin";
import { onClickIntent, PEEK_DELAY, useMouseHover } from "@mail/utils/common/hooks";

import { Component, signal, t, useOnChange, usePlugin, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { formatList } from "@web/core/l10n/utils";
import { usePopover } from "@web/core/popover/popover_hook";
import { Tooltip } from "@web/core/tooltip/tooltip";

/** Vote count of a poll option: a link opening its voters, which previews them on hover. */
export class PollOptionVoteCount extends Component {
    static template = "mail.PollOptionVoteCount";

    setup() {
        super.setup(...arguments);
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            onClick: t.function(),
            option: t.instanceOf(this.store["mail.poll.option"]),
        });
        this.linkRef = signal.ref();
        this.preview = usePopover(Tooltip, {
            animation: false,
            popoverClass: "o-mail-PollOptionVoteCount-preview",
            position: "top",
            role: "tooltip",
        });
        /** Whether a mouse (not a tap) hovers the link: the preview goes as soon as it leaves. */
        const isHovered = signal(false);
        const mouseHover = useMouseHover(this.linkRef, {
            delay: PEEK_DELAY,
            onEnter: () => {
                isHovered.set(true);
                // no error dialog for a mere hover: the voters list reports the failure
                this.loadVoters()?.catch(() => {});
            },
            onLeave: () => isHovered.set(false),
        });
        onClickIntent(this.linkRef, () => {
            mouseHover.cancel();
            isHovered.set(false);
            this.loadVoters();
        });
        useOnChange(
            () => [isHovered() && this.previewText()],
            (tooltip) => {
                if (tooltip) {
                    this.preview.open(this.linkRef(), { tooltip });
                } else {
                    this.preview.close();
                }
            }
        );
    }

    loadVoters() {
        if (this.props.option.number_of_votes) {
            return this.props.option.fetchPollVotesCached.fetch();
        }
    }

    /** First voters, empty until they are loaded: the preview never shows a loading state. */
    previewText() {
        const option = this.props.option;
        const message = option.poll_id.start_message_id;
        if (!message) {
            return ""; // the poll was just deleted
        }
        if (!option.number_of_votes || option.fetchPollVotesCached.status !== "fetched") {
            return "";
        }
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
