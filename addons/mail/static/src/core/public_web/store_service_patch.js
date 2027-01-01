import { Store, storeService } from "@mail/core/common/store_service";
import { fields } from "@mail/model/export";
import { router } from "@web/core/browser/router";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

patch(Store.prototype, {
    setup() {
        super.setup(...arguments);
        this.discuss = fields.One("DiscussApp");
        this.messagingMenu = this.computed(() => this.MessagingMenu.insert({}));
        this.showPushPermissionRequest = this.computed(
            () =>
                this.env.services["mail.notification.permission"]?.permission === "prompt" &&
                !this.isNotificationPermissionDismissed
        );
    },
    onStarted() {
        super.onStarted(...arguments);
        this.discuss = {};
    },
    async removeAllBookmarks() {
        for (const message of this.store.messagingMenu.bookmarkTab.messages) {
            message.is_bookmarked = false;
        }
        await this.store.fetchStoreData("remove_all_bookmarks");
    },
    async markNeedactionMessagesAsRead() {
        const { orm, notification } = this.env.services;
        const readMessageIds = await orm.silent.call("mail.message", "mark_all_as_read");
        // Everything was read: any filter combination including "notification_unread" is
        // now empty and fully loaded.
        const notificationTab = this.store.messagingMenu.notificationTab;
        for (const key of Object.keys(notificationTab.loadStatusByFilterId)) {
            if (key.split("__").includes("notification_unread")) {
                notificationTab.loadStatusByFilterId[key] = "loaded";
            }
        }
        notificationTab.loadStatusByFilterId.notification_unread = "loaded";
        const close = notification.add(
            readMessageIds.length === 1
                ? _t("1 item marked as read")
                : _t("%(amount)s items marked as read", { amount: readMessageIds.length }),
            {
                type: "success",
                buttons: [
                    {
                        name: _t("Undo"),
                        icon: "undo",
                        onClick: () => {
                            orm.silent.call("mail.message", "mark_as_unread", [readMessageIds]);
                            close();
                        },
                    },
                ],
            }
        );
    },
});

patch(storeService, {
    start(env, services) {
        const store = super.start(...arguments);
        const discussActionIds = ["mail.action_discuss", "discuss"];
        if (store.action_discuss_id) {
            discussActionIds.push(store.action_discuss_id);
        }
        store.discuss.isActive ||= discussActionIds.includes(router.current.action);
        return store;
    },
});
