import { onWillStart, usePlugin } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { ORM } from "@web/core/orm_plugin";
import { user } from "@web/core/user";

export const ExpenseCollectionAction = (T) => class ExpenseCollectionAction extends T {
    // Not `this.orm`: the kanban controller does not have one, and the list controller's is its own.
    #orm = usePlugin(ORM);

    setup() {
        super.setup();

        onWillStart(async () => {
            [this.userIsExpenseTeamApprover, this.userIsExpenseApprover, this.userHasEmployee] =
                await Promise.all([
                    user.hasGroup("hr_expense.group_hr_expense_team_approver"),
                    user.hasGroup("hr_expense.group_hr_expense_approver"),
                    rpc(
                        "/web/dataset/call_kw/res.users/read",
                        {
                            model: "res.users",
                            method: "read",
                            args: [[user.userId], ["employee_id"]],
                            kwargs: { context: user.context },
                        },
                        { cache: { type: "disk" } }
                    ).then((r) => !!r?.[0]?.employee_id),
                ]);
            this._hookEndOnWillStart();
        });

        // role: a function to check if user has some roles, returning a boolean. Need to be a function as some used variables are loaded in async onWillStart
        // fieldCondition is an array containing [field, value] as a condition: every record.<field> should be equals to <value>
        this.actionMap = {
            'action_submit': {'seq': 995, 'name': 'Submit', 'role': () => true, 'fieldCondition': ['state', 'draft']},
            'action_approve': {'seq': 996, 'name': 'Approve', 'role': () => this.userIsExpenseApprover, 'fieldCondition': ['state', 'submitted']},
            'action_refuse': {'seq': 997, 'name': 'Refuse', 'role': () => this.userIsExpenseApprover, 'fieldCondition': ['state', 'submitted']},
            'action_pay': {'seq': 998, 'name': 'Pay', 'role': () => true, 'fieldCondition': ['can_pay', true]},
        };
    }

    _hookEndOnWillStart() {
        // To be extended in children classes
    }

    _displayAction(action) {
        const records = this.model.root.selection;
        const actionData = this.actionMap[action] || {role: () => false};
        const [field, expectedValue] = actionData['fieldCondition'];
        return records.length && actionData.role() && records.every(record => record.data[field] === expectedValue);
    }

    _actionAdditionalContext(_action) {
        return {};
    }

    async onClick(action) {
        const records = this.model.root.selection;
        const recordIds = records.map((a) => a.resId);
        const model = this.model.config.resModel;
        const res = await this.#orm.call(model, action, [recordIds], {});
        if (res) {
            await this.actionService.doAction(res, {
                additionalContext: this._actionAdditionalContext(action),
                onClose: async (closeParams) => {
                    if (closeParams?.noReload) {
                        return;
                    }
                    await this.model.root.load();
                }
            });
        }
        await this.model.root.load();
    }

    getStaticActionMenuItems() {
        const menuItems = super.getStaticActionMenuItems(...arguments);
        for (const [actionKey, actionData] of Object.entries(this.actionMap)) {
            menuItems[`expense_${actionKey}`] = this._getMenuItem(actionKey, actionData.name, actionData.seq || 999);
        }
        return menuItems;
    }

    _getMenuItem(action, title, seq) {
        return {
            isAvailable: () => this.props.resModel === 'hr.expense' && this.uiService.isSmall && this._displayAction(action),
            sequence: seq,
            description: _t(title),
            callback: () => this.onClick(action),
        };
    }
};
