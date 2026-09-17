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
    }

    _hookEndOnWillStart() {
        // To be extended in children classes
    }

    _displayAction(action) {
        const records = this.model.root.selection;
        // field_condition is an array containing [field, value] as a condition: every record.<field> should be equals to <value>
        const actionMap = {
            'action_submit': {'role': true, 'field_condition': ['state', 'draft']},
            'action_approve': {'role': this.userIsExpenseTeamApprover, 'field_condition': ['state', 'submitted']},
            'action_refuse': {'role': this.userIsExpenseTeamApprover, 'field_condition': ['state', 'submitted']},
            'action_pay': {'role': true, 'field_condition': ['can_pay', true]},
        }
        const actionData = actionMap[action];
        const [field, value] = actionData['field_condition'];
        return records.length && actionData?.role && records.every(record => record.data[field] === value);
    }

    get actionAdditionalContext() {
        return {};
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
                additionalContext: this.actionAdditionalContext,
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
        return {
            ...menuItems,
            "submitExpense": this._getMenuItem('action_submit', "Submit", 996),
            "approveExpense": this._getMenuItem('action_approve', "Approve", 997),
            "refuseExpense": this._getMenuItem('action_refuse', "Refuse", 998),
            "payExpense": this._getMenuItem('action_pay', "Pay", 999),
        };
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
