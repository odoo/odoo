import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, usePlugin } from "@odoo/owl";

import { useDiscussSystray } from "@mail/utils/common/hooks";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { registry } from "@web/core/registry";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { Domain } from "@web/core/domain";
import { user } from "@web/core/user";
import { useCommand } from "@web/core/commands/command_hook";
import { _t } from "@web/core/l10n/translation";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export class ActivityMenu extends Component {
    static components = { Dropdown };
    static template = "mail.ActivityMenu";

    setup() {
        super.setup();
        this.store = usePlugin(StorePlugin);
        this.action = usePlugin(ActionPlugin);
        this.userId = user.userId;
        this.ui = usePlugin(UIPlugin);
        this.dropdown = useDropdownState();
        this.discussSystray = useDiscussSystray(this.dropdown);
        useCommand(_t("Activity"), () => this.store.scheduleActivity(false, false), {
            category: "activity",
            hotkey: "alt+shift+a",
            global: true,
            hotkeyOptions: { bypassEditableProtection: true },
            isAvailable: () =>
                !this.ui
                    .activeElement()
                    .querySelector("[data-hotkey='shift+a'], .o_mail_activity_schedule_wizard"),
        });
    }

    onBeforeOpen() {
        this.store.fetchStoreData("systray_get_activities");
    }

    openUnassignedRoleActivities(newWindow) {
        this.dropdown.close();
        this.action.doAction("mail.mail_activity_action_to_assign", {
            newWindow,
            clearBreadcrumbs: true,
        });
    }

    availableViews(group) {
        return [
            [false, "kanban"],
            [false, "list"],
            [false, "form"],
            [false, "activity"],
        ];
    }

    openActivityGroup(group, filter = "all", newWindow) {
        this.dropdown.close();
        const context = {
            // Necessary because activity_ids of mail.activity.mixin has auto_join
            // So, duplicates are faking the count and "Load more" doesn't show up
            force_search_count: 1,
            search_default_filter_activities_my: 1,
        };

        if (filter === "all") {
            context["search_default_activities_overdue"] = 1;
            context["search_default_activities_today"] = 1;
        } else if (filter === "overdue") {
            context["search_default_activities_overdue"] = 1;
        } else if (filter === "today") {
            context["search_default_activities_today"] = 1;
        } else if (filter === "upcoming_all") {
            context["search_default_activities_upcoming_all"] = 1;
        }

        if (group.model === "mail.activity") {
            this.action.doAction("mail.mail_activity_without_access_action", {
                newWindow,
                additionalContext: {
                    ...context,
                    active_ids: group.activity_ids,
                    active_model: "mail.activity",
                },
            });
            return;
        }

        // Sets the kanban view as by default on mobile
        if (this.ui.isSmall()) {
            group.view_type = "kanban";
        }

        let domain = [];
        if (group.domain) {
            domain = Domain.and([domain, group.domain]).toList();
        }
        const views = this.availableViews(group);

        this.executeActivityAction(group, domain, views, context, newWindow);
    }

    /**
     * This logic is extracted into a separate method to allow other modules (e.g., documents)
     * to override *how* the action is executed (e.g., loading a specific XML ID)
     * without needing to duplicate the domain and filter preparation logic in `openActivityGroup`.
     */
    executeActivityAction(group, domain, views, context, newWindow) {
        this.action.doAction(
            {
                context,
                domain,
                name: group.name,
                res_model: group.model,
                search_view_id: [false],
                type: "ir.actions.act_window",
                views,
            },
            {
                newWindow,
                clearBreadcrumbs: true,
                viewType: group.view_type,
            }
        );
    }

    openMyActivities(newWindow) {
        this.dropdown.close();
        this.action.doAction("mail.mail_activity_action_my", {
            newWindow,
            clearBreadcrumbs: true,
        });
    }
}

registry
    .category("systray")
    .add("mail.activity_menu", { Component: ActivityMenu }, { sequence: 20 });
