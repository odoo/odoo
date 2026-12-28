import { onWillStart } from "@odoo/owl";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { GroupConfigMenu } from "@web/views/view_components/group_config_menu";

export class ProjectTaskGroupConfigMenu extends GroupConfigMenu {
    setup() {
        super.setup();
        this.action = useService("action");
        this.orm = useService("orm");
        this.isProjectManager = false;
        this.canEditStage = false;
        onWillStart(async () => {
            if (!this.props.list.isGroupedByStage || !this.group.value) {
                return;
            }
            const [isProjectManager, [stage]] = await Promise.all([
                user.hasGroup("project.group_project_manager"),
                this.orm.read("project.task.type", [this.group.value], ["user_can_edit"]),
            ]);
            this.isProjectManager = isProjectManager;
            this.canEditStage = stage.user_can_edit;
        });

    }

    async deleteGroup() {
        return this.props.deleteGroup(this.group);
    }

    canEditGroup() {
        return super.canEditGroup() && (!this.props.list.isGroupedByStage || this.canEditStage);
    }

    canDeleteGroup() {
        return (
            super.canDeleteGroup() && (!this.props.list.isGroupedByStage || this.isProjectManager)
        );
    }
}
