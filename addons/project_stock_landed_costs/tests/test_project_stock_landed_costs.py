# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged

from odoo.addons.stock_landed_costs.tests.test_stockvaluationlayer import (
    TestStockValuationLCCommon,
)


@tagged('-at_install', 'post_install')
class TestProjectStockLandedCosts(TestStockValuationLCCommon):

    def test_landed_cost_analytic_distribution_model(self):
        """ Without a project on the receipt, the landed cost journal entry
        should get the analytic distribution of the distribution models. """
        analytic_plan = self.env['account.analytic.plan'].create({'name': 'Plan'})
        analytic_account = self.env['account.analytic.account'].create({
            'name': 'Landed Costs',
            'plan_id': analytic_plan.id,
        })
        expense_account = self.company_data['default_account_expense']
        self.env['account.analytic.distribution.model'].create({
            'account_prefix': expense_account.code,
            'analytic_distribution': {analytic_account.id: 100},
        })
        move = self._make_in_move(self.product1, 10, unit_cost=10, create_picking=True)

        lc = self._make_lc(move, 50)

        expense_line = lc.account_move_id.line_ids.filtered(lambda line: line.account_id == expense_account)
        self.assertEqual(expense_line.analytic_distribution, {str(analytic_account.id): 100})
