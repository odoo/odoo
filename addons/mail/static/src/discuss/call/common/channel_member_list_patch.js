import { MEMBER_CATEGORIES } from "@mail/discuss/core/common/channel_member_list";

import { _t } from "@web/core/l10n/translation";

MEMBER_CATEGORIES.push(
    {
        sequence: 5,
        label: _t("In this call"),
        sequenceGroup: 10,
        icon: "volume_up_f",
        headerClass: "text-success pt-0 o-discuss-ChannelMemberList-groupInCallHeader",
        groupClass: "o-mail-callBordered",
        // The details already show them above their tabs, @see InCallMembers
        condition: (ancestors) => !ancestors.inInlineActionPanel,
        /** @param {import("models").DiscussChannel} channel */
        getMembers: (channel) => channel.membersInCall,
    },
    {
        sequence: 8,
        label: _t("Also invited"),
        sequenceGroup: 10,
        icon: "schedule",
        headerClass: "text-warning pt-3",
        /** @param {import("models").DiscussChannel} channel */
        getMembers: (channel) =>
            [...channel.invited_member_ids].sort((m1, m2) => channel.store.sortMembers(m1, m2)),
    }
);
