import { registry } from "@web/core/registry";
import { ListController } from "@web/views/list/list_controller";
import { listView } from "@web/views/list/list_view";

export class AccountMissingAnalyticListController extends ListController {
    /**
     * After Confirm Entries, remove posted entries from the list. If none
     * remain, go back to the previous view.
     */
    async afterExecuteActionButton(clickParams) {
        await super.afterExecuteActionButton(clickParams);
        if (clickParams.name !== "action_post_from_move_line") return

        const records = this.model.root.records;
        const remainingIds = records
            .filter(r => r.data.parent_state !== "posted")
            .map(r => r.resId);

        if (remainingIds.length === 0) {
            await this.actionService.restore();
        } else if (remainingIds.length < records.length) {
            await this.model.root.load({ domain: [["id", "in", remainingIds]] });
        }
    }
}

export const AccountMissingAnalyticListView = {
    ...listView,
    Controller: AccountMissingAnalyticListController,
};

registry.category("views").add("account_missing_analytic_list", AccountMissingAnalyticListView)
