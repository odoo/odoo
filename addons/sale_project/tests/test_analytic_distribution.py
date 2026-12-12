# Part of Odoo. See LICENSE file for full copyright and licensing details.

from .common import TestSaleProjectCommon
from odoo.fields import Command, Domain
from odoo.tests import HttpCase
from odoo.tests.common import tagged


@tagged('post_install', '-at_install')
class TestAnalyticDistribution(HttpCase, TestSaleProjectCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # Creating analytic plans within tests could cause some registry issues
        # hence we are creating them in the setupClass instead.
        # This is because creating a plan creates fields and columns on models inheriting
        # from the mixin.
        # The registry is reset on class cleanup.
        cls.plan_b = cls.env['account.analytic.plan'].create({'name': 'Q'})
        cls.plan_c = cls.env['account.analytic.plan'].create({'name': 'R'})

    def test_project_transmits_analytic_plans_to_sol_distribution(self):
        plan_a = self.analytic_plan
        plan_b = self.plan_b
        account_a, account_b = self.env['account.analytic.account'].create([{
            'name': 'account',
            'plan_id': plan.id,
        } for plan in (plan_a, plan_b)])
        project = self.env['project.project'].create({
            'name': 'X',
            plan_a._column_name(): account_a.id,
            plan_b._column_name(): account_b.id,
        })

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'project_id': project.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product.id,
        })
        self.assertEqual(
            sale_order_line.analytic_distribution,
            {f'{account_a.id},{account_b.id}': 100},
            "The sale order line's analytic distribution should have one line containing all the accounts of the project's plans"
        )

    def test_project_creation_propagates_sol_analytic_accounts(self):
        """SOL->Project propagation: the project generated on order confirmation should get the account of the
        non-project plan found in the SOL's analytic distribution.

        Scenario:
        - One account of plan_b in the SOL's analytic distribution
        - Confirm the sale order
        - The project's plan_b field should hold that account
        - The SOL's analytic distribution should hold that account together with the project's account
        """
        account_b = self.env['account.analytic.account'].create({
            'name': 'Account B', 'plan_id': self.plan_b.id,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_delivery_manual4.id,
            'analytic_distribution': {f'{account_b.id}': 100},
        })
        sale_order.action_confirm()
        project = sale_order_line.project_id

        self.assertTrue(project, "A project should be generated when confirming an order.")
        self.assertEqual(
            project[self.plan_b._column_name()], account_b,
            "The generated project should get the account of plan_b found in the SOL's analytic distribution.",
        )
        self.assertEqual(
            sale_order_line.analytic_distribution,
            {f'{account_b.id},{project.account_id.id}': 100},
            "The SOL's analytic distribution should hold its account together with the generated project's account.",
        )

    def test_project_creation_multiple_accounts_same_plan(self):
        """SOL->Project propagation: when the analytic distribution of the SOL contains several accounts
        of the same plan, the generated project should get the first one.

        Scenario:
        - Two accounts of plan_b, each in its own distribution key (50/50)
        - Confirm the sale order
        - The project's plan_b field should hold the account of the first key
        """
        account_b1, account_b2 = self.env['account.analytic.account'].create([{
            'name': name, 'plan_id': self.plan_b.id,
        } for name in ('Account B1', 'Account B2')])
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_delivery_manual4.id,
            'analytic_distribution': {f'{account_b1.id}': 50, f'{account_b2.id}': 50},
        })
        sale_order.action_confirm()
        project = sale_order_line.project_id

        self.assertTrue(project, "A project should be generated when confirming an order.")
        self.assertEqual(
            project[self.plan_b._column_name()],
            account_b1,
            "When several accounts of the same plan are in the SOL's analytic distribution, "
            "the generated project should get the first one.",
        )

    def test_project_creation_multiple_plans_on_same_distribution_key(self):
        """SOL->Project propagation: when a single distribution key contains accounts of several plans,
        the generated project should get one account per plan.

        Scenario:
        - One account of plan_b and one account of plan_c
        - Both accounts in the same distribution key (100%)
        - Confirm the sale order
        - The project's plan_b and plan_c fields should both be set
        """
        account_b, account_c = self.env['account.analytic.account'].create([
            {'name': 'Account B', 'plan_id': self.plan_b.id},
            {'name': 'Account C', 'plan_id': self.plan_c.id},
        ])
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_delivery_manual4.id,
            'analytic_distribution': {f'{account_b.id},{account_c.id}': 100},
        })
        sale_order.action_confirm()
        project = sale_order_line.project_id

        self.assertTrue(project, "A project should be generated when confirming an order.")
        self.assertEqual(
            project[self.plan_b._column_name()], account_b,
            "The generated project should get the account of plan_b found in the distribution key.",
        )
        self.assertEqual(
            project[self.plan_c._column_name()], account_c,
            "The generated project should get the account of plan_c found in the distribution key.",
        )

    def test_project_creation_from_template_propagates_sol_analytic_accounts(self):
        """SOL->Project propagation: the project generated from a project template should also get the
        accounts of the non-project plans found in the SOL's analytic distribution.

        Scenario:
        - SOL with a product creating a project from a template
        - One account of plan_b in the SOL's analytic distribution
        - Confirm the sale order
        - The project's plan_b field should hold that account
        - The project should be created from the product's template
        """
        account_b = self.env['account.analytic.account'].create({
            'name': 'Account B', 'plan_id': self.plan_b.id,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_delivery_manual5.id,
            'analytic_distribution': {f'{account_b.id}': 100},
        })
        sale_order.action_confirm()
        project = sale_order_line.project_id

        self.assertTrue(project, "A project should be generated when confirming an order.")
        self.assertEqual(
            project[self.plan_b._column_name()], account_b,
            "The generated project should get the account of plan_b found in the distribution key.",
        )
        self.assertIn(
            self.project_template_state.name, project.type_ids.mapped('name'),
            "The project should be generated from the template set on the product.",
        )

    def test_project_creation_ignores_analytic_account_of_other_company(self):
        """SOL->Project propagation: an account belonging to another company than the SOL's should not be
        propagated to the generated project.

        Scenario:
        - A second company with an account of plan_b
        - SOL of the main company using that account in its analytic distribution
        - Confirm the sale order
        - No error is raised and the project's plan_b field stays empty
        """
        company_b = self.add_company('base.test_company_template2', {'name': 'Company B'})
        self.assertNotEqual(self.env.company, company_b)

        account_b = self.env['account.analytic.account'].create({
            'name': 'Account B', 'plan_id': self.plan_b.id, 'company_id': company_b.id,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_delivery_manual4.id,
            'analytic_distribution': {f'{account_b.id}': 100},
        })
        sale_order.action_confirm()
        project = sale_order_line.project_id

        self.assertTrue(project, "A project should be generated when confirming an order.")
        self.assertFalse(
            project[self.plan_b._column_name()],
            "The generated project should not get an account belonging to another company.",
        )

    def test_project_creation_uses_first_line_analytic_accounts(self):
        """SOL->Project propagation: when several SOLs share the same generated project,
        the project should get the analytic accounts of the first line.

        Scenario:
        - Two SOLs in the same order, each with a different account of plan_b
        - Confirm the sale order
        - Both SOLs should be linked to the same project
        - The project's plan_b field should hold the account of the first SOL
        """
        account_b1, account_b2 = self.env['account.analytic.account'].create([{
            'name': name, 'plan_id': self.plan_b.id,
        } for name in ('Account B1', 'Account B2')])
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
        })
        sale_order_line_1, sale_order_line_2 = self.env['sale.order.line'].create([{
            'order_id': sale_order.id,
            'product_id': self.product_delivery_manual4.id,
            'analytic_distribution': {f'{account.id}': 100},
        } for account in (account_b1, account_b2)])
        sale_order.action_confirm()
        project = sale_order_line_1.project_id

        self.assertTrue(project, "A project should be generated when confirming an order.")
        self.assertEqual(
            sale_order_line_2.project_id, project,
            "Both SOLs should be linked to the same generated project.",
        )
        self.assertEqual(
            project[self.plan_b._column_name()], account_b1,
            "The generated project should get the account of plan_b found in the first SOL's analytic distribution.",
        )

    def test_project_creation_ignores_project_plan_accounts(self):
        """SOL->Project propagation: accounts of the project plan are handled by the existing
        logic and should not be propagated through the other plans' fields.

        Scenario:
        - Only an account of the project plan in the SOL's analytic distribution
        - Confirm the sale order
        - The project's plan_b field should stay empty
        """
        project_plan_account = self.env['account.analytic.account'].create({
            'name': 'Project Plan Account', 'plan_id': self.analytic_plan.id,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_delivery_manual4.id,
            'analytic_distribution': {f'{project_plan_account.id}': 100},
        })
        sale_order.action_confirm()
        project = sale_order_line.project_id

        self.assertTrue(project, "A project should be generated when confirming an order.")
        self.assertFalse(
            project[self.plan_b._column_name()],
            "The generated project should not get any account of plan_b from a project plan account.",
        )

    def test_project_creation_sol_distribution_takes_precedence_over_order_project(self):
        """SOL->Project propagation: the SOL's analytic distribution should take precedence
        over the analytic accounts of the project set on the order.

        Scenario:
        - The order has a project with an account of plan_b and an account of plan_c
        - SOL with a different account of plan_b in its analytic distribution
        - Confirm the sale order
        - The project's plan_b field should hold the SOL's account
        - The project's plan_c field should hold the order project's account
        """
        order_account_b, order_account_c, sol_account_b = self.env['account.analytic.account'].create([
            {'name': 'Order Account B', 'plan_id': self.plan_b.id},
            {'name': 'Order Account C', 'plan_id': self.plan_c.id},
            {'name': 'SOL Account B', 'plan_id': self.plan_b.id},
        ])
        order_project = self.env['project.project'].create({
            'name': 'Order Project',
            self.plan_b._column_name(): order_account_b.id,
            self.plan_c._column_name(): order_account_c.id,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'project_id': order_project.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_delivery_manual4.id,
            'analytic_distribution': {f'{sol_account_b.id}': 100},
        })
        sale_order.action_confirm()
        project = sale_order_line.project_id

        self.assertTrue(project, "A project should be generated when confirming an order.")
        self.assertNotEqual(project, order_project, "A new project should be generated from the SOL.")
        self.assertEqual(
            project[self.plan_b._column_name()], sol_account_b,
            "The SOL's account of plan_b should take precedence over the order project's one.",
        )
        self.assertEqual(
            project[self.plan_c._column_name()], order_account_c,
            "The order project's account of plan_c should be kept, as plan_c is not in the SOL's analytic distribution.",
        )

    def test_project_creation_from_template_sol_distribution_takes_precedence_over_order_project(self):
        """SOL->Project propagation: the SOL's analytic distribution should also take precedence
        over the order's project when the project is generated from a template.

        Scenario:
        - The order has a project with an account of plan_b
        - SOL with a product creating a project from a template, and a different account
          of plan_b in its analytic distribution
        - Confirm the sale order
        - The project's plan_b field should hold the SOL's account
        """
        order_account_b, sol_account_b = self.env['account.analytic.account'].create([
            {'name': 'Order Account B', 'plan_id': self.plan_b.id},
            {'name': 'SOL Account B', 'plan_id': self.plan_b.id},
        ])
        order_project = self.env['project.project'].create({
            'name': 'Order Project',
            self.plan_b._column_name(): order_account_b.id,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'project_id': order_project.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_delivery_manual5.id,
            'analytic_distribution': {f'{sol_account_b.id}': 100},
        })
        sale_order.action_confirm()
        project = sale_order_line.project_id

        self.assertTrue(project, "A project should be generated when confirming an order.")
        self.assertEqual(
            project[self.plan_b._column_name()], sol_account_b,
            "The SOL's account of plan_b should take precedence over the order project's one.",
        )
        self.assertIn(
            self.project_template_state.name, project.type_ids.mapped('name'),
            "The project should be generated from the template set on the product.",
        )

    def test_sol_analytic_distribution_project_template_service(self):
        sale_order = self.env['sale.order'].create({'partner_id': self.partner.id})
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_delivery_manual5.id,
        })
        self.assertFalse(
            sale_order_line.analytic_distribution,
            "No default analytic distribution should be set on the SOL as no project is linked to the SO, and we do not "
            "take the project template set on the product into account.",
        )
        sale_order.action_confirm()
        self.assertEqual(
            sale_order_line.analytic_distribution,
            {str(sale_order.project_id.account_id.id): 100},
            "The analytic distribution of the SOL should be set to the account of the generated project.",
        )

    def test_sol_analytic_distribution_task_in_project_service(self):
        self.project_global.account_id = self.analytic_account_sale
        sale_order = self.env['sale.order'].create({'partner_id': self.partner.id})
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_delivery_manual2.id,
        })
        self.assertEqual(
            sale_order_line.analytic_distribution,
            {str(self.project_global.account_id.id): 100},
            "The analytic distribution of the SOL should be set to the account of the project set on the product.",
        )

    def test_sol_analytic_distribution_multicompany_task(self):
        """Test that the analytic distribution on SOL uses the correct company's
        project when the product's project_id is company-dependent.

        Scenario:
        - Company A has project_a linked to the product
        - Company B has project_b linked to the product
        - Create a SO in Company B
        - The SOL's analytic distribution should come from project_b, not project_a
        """
        company_a = self.env.company
        company_b = self.add_company('base.test_company_template2', {'name': 'Company B'})
        self.assertNotEqual(company_a, company_b)

        analytic_account_a, analytic_account_b = self.env['account.analytic.account'].create([
            {
                'name': 'Analytic Account Company A',
                'plan_id': self.analytic_plan.id,
                'company_id': company_a.id,
            },
            {
                'name': 'Analytic Account Company B',
                'plan_id': self.analytic_plan.id,
                'company_id': company_b.id,
            }
        ])
        project_a, project_b = self.env['project.project'].create([
            {
                'name': 'Field Service (A)',
                'company_id': company_a.id,
                'account_id': analytic_account_a.id,
                'allow_billable': True,
            },
            {
                'name': 'Field Service (B)',
                'company_id': company_b.id,
                'account_id': analytic_account_b.id,
                'allow_billable': True,
            }
        ])
        product = self.env['product.product'].create({
            'name': 'Service Task Global Project MC',
            'type': 'service',
            'service_tracking': 'task_global_project',
            'company_id': False,
            'taxes_id': False,
        })

        # Set the company-dependent project_id for each company
        product.with_company(company_a).project_id = project_a
        product.with_company(company_b).project_id = project_b
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'company_id': company_b.id,
            'order_line': [Command.create({'product_id': product.id})],
        })
        sale_order_line = sale_order.order_line

        # The analytic distribution should come from project_b (Company B), not project_a
        self.assertEqual(sale_order_line.analytic_distribution, {str(analytic_account_b.id): 100})

    def test_project_analytic_distribution_on_invoice_lines(self):
        """
        Test that Analytic Distribution applies from Project to Invoice Lines (excluding payable/receivable lines).
        Steps:
          1. Create a project.
          2. Create an invoice with the project in context.
          3. Add an invoice line.
          4. Verify analytic distribution is applied.
        """

        invoice = self.env['account.move'].with_context({
            'default_move_type': 'out_invoice',
            'default_partner_id': self.project_global.partner_id.id,
            'project_id': self.project_global.id
        }).create({
            'invoice_line_ids': [Command.create({
                'product_id': self.product_delivery_manual1.id,
                'quantity': 1,
                'price_unit': 10,
            })]
        })

        filtered_lines = invoice.line_ids.filtered(lambda l: l.analytic_distribution)
        self.assertEqual(
            len(filtered_lines),
            1,
            "Analytic distribution is not set on the payable/receivable lines"
        )

    def test_get_so_mapping_domain_with_no_analytic_distribution(self):
        """
        Ensure _get_so_mapping_domain doesnt fail when analytic_distribution is not set
        """

        account = self.env['account.account'].create({
            'name': 'Receivable test account',
            'code': '00001',
            'account_type': 'asset_receivable',
        })

        move = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
        })

        line = self.env['account.move.line'].create({
            'move_id': move.id,
            'name': 'Line without analytic',
            'quantity': 1,
            'price_unit': 100,
            'account_id': account.id,
        })
        domain = line._get_so_mapping_domain()

        self.assertEqual(
            domain,
            Domain.FALSE,
            "Domain should be False when analytic_distribution is missing."
        )

    def test_payment_line_does_not_receive_project_analytic_distribution(self):
        """
        Ensure that when a payment is registered for a bill created from a project,
        the payment's own journal items do not receive the project's analytic distribution.
        """
        self.project_global.account_id = self.analytic_account_sale

        bill = self.env['account.move'].with_context(project_id=self.project_global.id).create({
            'move_type': 'in_invoice',
            'partner_id': self.partner.id,
            'invoice_date': '2024-01-01',
            'invoice_line_ids': [Command.create({
                'quantity': 1,
                'price_unit': 100,
                'account_id': self.company_data['default_account_expense'].id,
            })],
        })
        bill.action_post()

        self.assertEqual(
            bill.invoice_line_ids.analytic_distribution,
            {str(self.analytic_account_sale.id): 100},
            "The bill's journal items should receive the project's analytic distribution.",
        )

        payment_register = self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=bill.ids, project_id=self.project_global.id,
        ).create({})
        payment = payment_register._create_payments()

        self.assertFalse(
            any(str(self.analytic_account_sale.id) in (line.analytic_distribution or {})
                for line in payment.move_id.line_ids),
            "The payment's journal items should not receive the project's analytic distribution.",
        )

    def test_tax_line_does_not_receive_project_analytic_distribution(self):
        """
        Ensure that when an invoice opened from a project is edited by changing the customer and
        replacing the taxed line, the tax line does not receive the project's analytic distribution
        and the taxes are recomputed instead of keeping the amount of the removed line.
        """
        tax = self.tax_sale_a  # 15%
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [Command.create({
                'name': 'Line 1',
                'quantity': 1,
                'price_unit': 1000,
                'tax_ids': [Command.set(tax.ids)],
                'analytic_distribution': {str(self.analytic_account_sale.id): 100},
            })],
        })
        self.assertEqual(invoice.amount_tax, 150)

        # Open the invoice from the project, change the customer and replace the taxed line
        invoice.with_context(project_id=self.project_global.id).write({
            'partner_id': self.partner_b.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'Line 2',
                    'quantity': 1,
                    'price_unit': 500,
                    'tax_ids': [Command.set(tax.ids)],
                }),
                Command.delete(invoice.invoice_line_ids.id),
            ],
        })

        self.assertRecordValues(invoice, [{'amount_untaxed': 500.0, 'amount_tax': 75.0, 'amount_total': 575.0}])
        self.assertEqual(
            invoice.invoice_line_ids.analytic_distribution,
            {str(self.analytic_account_sale.id): 100},
            "The invoice line should receive the project's analytic distribution.",
        )
        self.assertFalse(
            invoice.line_ids.filtered('tax_repartition_line_id').analytic_distribution,
            "The tax line should not receive the project's analytic distribution.",
        )
