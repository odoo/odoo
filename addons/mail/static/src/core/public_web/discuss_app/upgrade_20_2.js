import { addUpgrade } from "@mail/core/common/upgrade/upgrade_helpers";

// The member list, once a panel of its own, is now in the details. Only "off" is ever stored.
addUpgrade({
    key: "DiscussApp:isMemberPanelOpenByDefault",
    version: "20.2",
    upgrade: { key: "DiscussApp:isDetailsPanelOpenByDefault", value: false },
});
