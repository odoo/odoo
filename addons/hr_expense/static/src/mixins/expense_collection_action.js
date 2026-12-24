import { render } from "@web/owl2/utils";
import { user } from "@web/core/user";
import { rpc } from "@web/core/network/rpc";
import { onWillStart } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";

import { ExpenseDocumentUpload } from './document_upload';

export const ExpenseCollectionAction = (T) => class ExpenseCollectionAction extends ExpenseDocumentUpload(T) {
    setup() {
        super.setup();

        onWillStart(async () => {
            [this.userIsExpenseTeamApprover, this.userHasEmployee] =
                await Promise.all([
                    user.hasGroup("hr_expense.group_hr_expense_team_approver"),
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

        this.actionMap = {
            // role: a function to check if user has some roles, returning a boolean. Need to be a function as some used variables are loaded in async onWillStart
            // displayConditions: a function taking a record.data as an arg, and returning a boolean to show the action or not
            'action_submit': {'seq': 996, 'name': 'Submit', 'role': () => true, 'fieldConditions': (record) => record.state === 'draft'},
            'action_approve': {'seq': 997, 'name': 'Approve', 'role': () => this.userIsExpenseTeamApprover, 'fieldConditions': (record) => record.state === 'submitted'},
            'action_refuse': {'seq': 998, 'name': 'Refuse', 'role': () => this.userIsExpenseTeamApprover, 'fieldConditions': (record) => record.state === 'submitted'},
        }
    }

    _hookEndOnWillStart() {
        // To be extended in children classes
    }

    _displayAction(action) {
        const records = this.model.root.selection;
        const actionData = this.actionMap[action] || {role: () => false};
        return records.length && actionData.role() && records.every(record => actionData['fieldConditions'](record.data));
    }

    async onClick(action) {
        const records = this.model.root.selection;
        const recordIds = records.map((a) => a.resId);
        const model = this.model.config.resModel;
        const context = {};
        if (action === 'action_approve') {
            context['validate_analytic'] = true;
        }
        const res = await this.orm.call(model, action, [recordIds], {context: context});
        if (res) {
            await this.actionService.doAction(res, {
                additionalContext: {
                    dont_redirect_to_payments: 1,
                },
                onClose: async (closeParams) => {
                    if (closeParams?.noReload) {
                        return;
                    }
                    await this.model.root.load();
                    render(this, true);
                }
            });
        }
        await this.model.root.load();
    }

    getStaticActionMenuItems() {
        const menuItems = super.getStaticActionMenuItems(...arguments);
        for (const [actionKey, actionData] of Object.entries(this.actionMap)) {
            menuItems[`expense_${actionKey}`] = this._getMenuItem(actionKey, actionData.name, actionData?.seq || 999);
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
