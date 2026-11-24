import { registerThreadAction } from "@mail/core/common/thread_actions";
import { _t } from "@web/core/l10n/translation";

registerThreadAction("hr-view-profile", {
    condition: ({ ancestors, channel }) =>
        channel?.channel_type === "chat" &&
        ancestors.inChatWindow &&
        channel.correspondent?.partner_id?.employeeId &&
        !ancestors.inMessagingMenu,
    icon: "badge",
    iconClass: "oi-filled",
    name: _t("View Profile"),
    onSelected: async ({ channel, store }) => {
        const action = await store.orm.call("hr.employee", "get_record_default_action", [
            channel.correspondent.partner_id?.employeeId,
        ]);
        store.env.services.action.doAction(action);
    },
    async setup({ ancestors, channel }) {
        if (!ancestors.inChatWindow || ancestors.inMessagingMenu) {
            return;
        }
        const partner = channel?.correspondent?.partner_id;
        if (partner && !partner.employeeId) {
            const employees = await this.store.orm.silent.searchRead(
                "hr.employee",
                [["user_partner_id", "=", partner.id]],
                ["id"]
            );
            const employeeId = employees[0]?.id;
            if (employeeId) {
                partner.employeeId = employeeId;
            }
        }
    },
    sequence: 16,
});
