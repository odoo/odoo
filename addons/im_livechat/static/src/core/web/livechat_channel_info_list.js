import { TranscriptSender } from "@im_livechat/core/common/transcript_sender";
import { ExpertiseTagsAutocomplete } from "@im_livechat/core/web/expertise_tags_autocomplete";
import { LivechatBrowsingHistory } from "@im_livechat/core/web/livechat_browsing_history";

import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";
import { prettifyMessageContent } from "@mail/utils/common/format";
import { compareDatetime } from "@mail/utils/common/misc";
import { computedShallowEqual } from "@mail/utils/common/signal";

import { Component, signal, t, useOnChange, usePlugin, useProps } from "@odoo/owl";

import { startUrl } from "@web/core/browser/router";
import { toLocaleDateTimeString } from "@web/core/l10n/dates";
import { rpc } from "@web/core/network/rpc";
import { ORM } from "@web/core/orm_plugin";
import { SelectMenu } from "@web/core/select_menu/select_menu";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useService } from "@web/core/utils/hooks";
import { url } from "@web/core/utils/urls";

export class LivechatChannelInfoList extends Component {
    static components = {
        ActionPanel,
        ExpertiseTagsAutocomplete,
        LivechatBrowsingHistory,
        SelectMenu,
        TranscriptSender,
    };
    static template = "im_livechat.LivechatChannelInfoList";
    languages = signal([]);

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.actionService = useService("action");
        this.orm = usePlugin(ORM);
        this.store = useService("mail.store");
        this.ui = usePlugin(UIPlugin);
        if (this.store.has_access_livechat) {
            this.orm
                .cache()
                .searchRead("res.lang", [], ["code", "name"], {
                    context: { active_test: false },
                    order: "name",
                })
                .then((languages) =>
                    this.languages.set(
                        languages.map(({ code, name }) => ({ value: code, label: name }))
                    )
                );
        }
        this.props = useProps({
            close: t.function().optional(),
            thread: t.instanceOf(this.store["mail.thread"]),
        });
        this.recentChannels = computedShallowEqual(() =>
            [...this.props.thread.channel.recent_channel_ids].sort(
                (c1, c2) =>
                    !c2.livechat_end_dt - !c1.livechat_end_dt ||
                    compareDatetime(c2.livechat_end_dt, c1.livechat_end_dt) ||
                    compareDatetime(c2.last_interest_dt, c1.last_interest_dt) ||
                    c2.id - c1.id
            )
        );
        this.toLocaleDateTimeString = toLocaleDateTimeString;
        useOnChange(
            () => [this.props.thread.channel],
            (channel) => {
                channel.livechatSessionDataFetcher.fetch();
                channel.livechatRecentChannelsFetcher.fetch();
            }
        );
    }

    get answeredChatbotMessages() {
        return this.props.thread.channel.sortedChatbotMessages.filter(
            (m) => m.expectAnswer && m.answer
        );
    }

    onBlurNote() {
        prettifyMessageContent(this.props.thread.channel.livechatNoteText).then((note) => {
            rpc("/im_livechat/session/update_note", {
                channel_id: this.props.thread.channel.id,
                note,
            });
        });
    }

    /** @param {string} langCode */
    onSelectLang(langCode) {
        rpc("/im_livechat/session/update_lang", {
            channel_id: this.props.thread.channel.id,
            lang_code: langCode,
        });
    }

    async openVisitorProfile() {
        await this.store.chatHub.initPromise;
        if (this.ui.isSmall()) {
            this.props.thread.channel.chatWindow?.fold();
        } else {
            this.props.thread.channel.openChatWindow({ focus: true });
        }
        this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "res.partner",
            res_id: this.props.thread.channel.livechatVisitorMember.partner_id.id,
            views: [[false, "form"]],
            target: "current",
        });
    }

    get visitorProfileURL() {
        const visitorMember = this.props.thread?.channel?.livechatVisitorMember;
        if (visitorMember?.partner_id) {
            return url(`/${startUrl()}/res.partner/${visitorMember.partner_id.id}`);
        }
        return undefined;
    }

    async openRecentChannels() {
        const action = await this.orm.call("discuss.channel", "action_recent_channels", [
            this.props.thread.channel.id,
        ]);
        this.actionService.doAction(action, { newWindow: true });
    }
}
