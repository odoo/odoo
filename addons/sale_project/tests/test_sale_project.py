# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, SUPERUSER_ID, fields
from odoo.fields import Datetime, Domain
from odoo.tests import Form, new_test_user, tagged
from odoo.tools.safe_eval import safe_eval

from .common import TestSaleProjectCommon


@tagged('post_install', '-at_install')
class TestSaleProject(TestSaleProjectCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.project_plan, _other_plans = cls.env['account.analytic.plan']._get_all_plans()
        cls.analytic_plan = cls.env['account.analytic.plan'].create({
            'name': 'Plan Test',
        })
        cls.analytic_account_sale = cls.env['account.analytic.account'].create({
            'name': 'Project for selling timesheet - AA',
            'plan_id': cls.analytic_plan.id,
            'code': 'AA-2030'
        })
        cls.analytic_account = cls.env['account.analytic.account'].create({
            'name': 'Main AA of Project',
            'plan_id': cls.project_plan.id,
        })

        # Create projects
        cls.project_global = cls.env['project.project'].create({
            'name': 'Global Project',
            'account_id': cls.analytic_account.id,
            cls.analytic_plan._column_name(): cls.analytic_account_sale.id,
            'allow_billable': True,
        })
        cls.project_template = cls.env['project.project'].create({
            'name': 'Project TEMPLATE for services',
        })
        cls.project_template_state = cls.env['project.task.type'].create({
            'name': 'Only stage in project template',
            'sequence': 1,
            'project_ids': [(4, cls.project_template.id)]
        })
        cls.task_template = cls.env['project.task'].create({
            'name': 'test task template',
            'project_id': cls.project_template.id,
            'is_template': True,
        })

        # Create service products
        uom_hour = cls.env.ref('uom.product_uom_hour')

        cls.product_order_service1 = cls.env['product.product'].create({
            'name': "Service Ordered, create no task",
            'standard_price': 11,
            'list_price': 13,
            'type': 'service',
            'invoice_policy': 'order',
            'uom_id': uom_hour.id,
            'default_code': 'SERV-ORDERED1',
            'service_tracking': 'no',
            'project_id': False,
        })
        cls.product_order_service2 = cls.env['product.product'].create({
            'name': "Service Ordered, create task in global project",
            'standard_price': 30,
            'list_price': 90,
            'type': 'service',
            'invoice_policy': 'order',
            'uom_id': uom_hour.id,
            'default_code': 'SERV-ORDERED2',
            'service_tracking': 'task_global_project',
            'project_id': cls.project_global.id,
        })
        cls.product_order_service3 = cls.env['product.product'].create({
            'name': "Service Ordered, create task in new project",
            'standard_price': 10,
            'list_price': 20,
            'type': 'service',
            'invoice_policy': 'order',
            'uom_id': uom_hour.id,
            'default_code': 'SERV-ORDERED3',
            'service_tracking': 'task_in_project',
            'project_id': False,  # will create a project
        })
        cls.product_order_service4 = cls.env['product.product'].create({
            'name': "Service Ordered, create project only",
            'standard_price': 15,
            'list_price': 30,
            'type': 'service',
            'invoice_policy': 'order',
            'uom_id': uom_hour.id,
            'default_code': 'SERV-ORDERED4',
            'service_tracking': 'project_only',
            'project_id': False,
        })

        # Create partner
        cls.partner = cls.env['res.partner'].create({'name': "Mur en béton"})

        # Create additional analytic plans at setup to avoid adding fields in project.project between tests
        cls.analytic_plan_1 = cls.env['account.analytic.plan'].create({'name': 'Sale Project Plan 1'})
        cls.analytic_plan_2 = cls.env['account.analytic.plan'].create({'name': 'Sale Project Plan 2'})
        cls.analytic_account_1 = cls.env['account.analytic.account'].create({
            'name': 'Analytic Account - Plan 1',
            'plan_id': cls.analytic_plan_1.id,
        })
        cls.analytic_account_2 = cls.env['account.analytic.account'].create({
            'name': 'Analytic Account - Plan 2',
            'plan_id': cls.analytic_plan_2.id,
        })

    def test_sale_order_with_project_task(self):
        SaleOrder = self.env['sale.order']
        SaleOrderLine = self.env['sale.order.line']

        sale_order = SaleOrder.create({
            'partner_id': self.partner.id,
            'partner_invoice_id': self.partner.id,
            'partner_shipping_id': self.partner.id,
        })
        so_line_order_no_task = SaleOrderLine.create({
            'product_id': self.product_order_service1.id,
            'product_uom_qty': 10,
            'order_id': sale_order.id,
        })

        so_line_order_task_in_global = SaleOrderLine.create({
            'name': "Description for global task.",
            'product_id': self.product_order_service2.id,
            'product_uom_qty': 10,
            'order_id': sale_order.id,
        })

        self.product_order_service3.description_sale = "Task in New Project"
        so_line_order_new_task_new_project = SaleOrderLine.create({
            'name': "Description for new project task.",
            'product_id': self.product_order_service3.id,
            'product_uom_qty': 10,
            'order_id': sale_order.id,
        })
        so_line_order_new_task_new_project2 = SaleOrderLine.create({
            'product_id': self.product_order_service3.id,
            'product_uom_qty': 10,
            'order_id': sale_order.id,
        })

        so_line_order_only_project = SaleOrderLine.create({
            'product_id': self.product_order_service4.id,
            'product_uom_qty': 10,
            'order_id': sale_order.id,
        })
        sale_order.action_confirm()

        # service_tracking 'no'
        self.assertFalse(so_line_order_no_task.project_id, "The project should not be linked to no task product")
        self.assertFalse(so_line_order_no_task.task_id, "The task should not be linked to no task product")
        # service_tracking 'task_global_project'
        self.assertFalse(so_line_order_task_in_global.project_id, "Only task should be created, project should not be linked")
        self.assertEqual(self.project_global.tasks.sale_line_id, so_line_order_task_in_global, "Global project's task should be linked to so line")
        self.assertEqual(
            so_line_order_task_in_global.task_id.name,
            f"{sale_order.name} - Description for global task.",
            "Task name in global project should include SO name and the single-line SOL description.",
        )
        self.assertFalse(
            so_line_order_task_in_global.task_id.description,
            "Task description should be empty for single-line SOL descriptions."
        )
        #  service_tracking 'task_in_project'
        self.assertTrue(so_line_order_new_task_new_project.project_id, "Sales order line should be linked to newly created project")
        self.assertTrue(so_line_order_new_task_new_project.task_id, "Sales order line should be linked to newly created task")
        self.assertEqual(
            so_line_order_new_task_new_project.task_id.name,
            "Description for new project task.",
            "Task name should be the single-line SOL description.",
        )
        self.assertFalse(
            so_line_order_new_task_new_project.task_id.description,
            "Task description should be empty for single-line SOL descriptions."
        )
        self.assertEqual(
            so_line_order_new_task_new_project2.task_id.name,
            self.product_order_service3.description_sale,
            "Task name should be the product's default sales description."
        )
        # service_tracking 'project_only'
        self.assertFalse(so_line_order_only_project.task_id, "Task should not be created")
        self.assertTrue(so_line_order_only_project.project_id, "Sales order line should be linked to newly created project")

        self.assertEqual(self.env['sale.order'].search([('tasks_ids', 'in', so_line_order_new_task_new_project.task_id.ids)]), sale_order)
        self.assertEqual(self.env['sale.order'].search([('tasks_ids', '=', so_line_order_new_task_new_project.task_id.id)]), sale_order)
        self.assertEqual(self.env['sale.order'].search([('tasks_ids.project_id', '=', so_line_order_new_task_new_project.project_id.id)]), sale_order)

        self.assertEqual(self.project_global._get_sale_order_items(), self.project_global.sale_line_id | self.project_global.tasks.sale_line_id, 'The _get_sale_order_items should returns all the SOLs linked to the project and its active tasks.')

        sale_order_2 = SaleOrder.create({
            'partner_id': self.partner.id,
            'partner_invoice_id': self.partner.id,
            'partner_shipping_id': self.partner.id,
        })
        sale_line_1_order_2 = SaleOrderLine.create({
            'product_id': self.product_order_service1.id,
            'product_uom_qty': 10,
            'price_unit': self.product_order_service1.list_price,
            'order_id': sale_order_2.id,
        })
        sale_order_2.action_confirm()
        task = self.env['project.task'].create({
            'name': 'Task',
            'sale_line_id': sale_line_1_order_2.id,
            'project_id': self.project_global.id,
        })
        self.assertEqual(task.sale_line_id, sale_line_1_order_2)
        self.assertIn(task.sale_line_id, self.project_global._get_sale_order_items())
        self.assertEqual(self.project_global._get_sale_orders(), sale_order | sale_order_2)

    def test_sol_product_type_update(self):
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'partner_invoice_id': self.partner.id,
            'partner_shipping_id': self.partner.id,
        })
        self.product_order_service3.type = 'consu'
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'name': self.product_order_service3.name,
            'product_id': self.product_order_service3.id,
            'product_uom_qty': 5,
            'price_unit': self.product_order_service3.list_price
        })
        self.assertFalse(sale_order_line.is_service, "As the product is consumable, the SOL should not be a service")

        self.product_order_service3.type = 'service'
        self.assertTrue(sale_order_line.is_service, "As the product is a service, the SOL should be a service")

    def test_cancel_so_linked_to_project(self):
        """ Test that cancelling a SO linked to a project will not raise an error """
        # Ensure user don't have edit right access to the project
        group_sale_manager = self.env.ref('sales_team.group_sale_manager')
        group_project_user = self.env.ref('project.group_project_user')
        self.env.user.write({'group_ids': [(6, 0, [group_sale_manager.id, group_project_user.id])]})
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'partner_invoice_id': self.partner.id,
            'partner_shipping_id': self.partner.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'name': self.product_order_service2.name,
            'product_id': self.product_order_service2.id,
            'order_id': sale_order.id,
        })
        self.assertFalse(self.project_global.tasks.sale_line_id, "The project tasks should not be linked to the SOL")

        sale_order.action_confirm()
        self.assertEqual(self.project_global.tasks.sale_line_id.id, sale_order_line.id, "The project tasks should be linked to the SOL from the SO")
        #use of sudo() since the env.user does not have the access right to edit projects.
        self.project_global.sudo().sale_line_id = sale_order_line
        sale_order.action_cancel()

    def test_links_with_sale_order_line(self):
        """
            Check that the subtasks are linked to the correct sale order line.
        """
        product_A, product_B, product_C = self.env['product.product'].create([
            {
                'name': 'product_A',
                'lst_price': 100.0,
                'type': 'service',
                'service_tracking': 'task_in_project',
            },
            {
                'name': 'product_B',
                'lst_price': 100.0,
                'type': 'service',
                'service_tracking': 'task_in_project',
            },
            {
                'name': 'product_C',
                'lst_price': 100.0,
                'type': 'service',
                'service_tracking': 'task_in_project',
            },
        ])
        sale_order_first, sale_order_second = self.env['sale.order'].create([
            {
                'partner_id': self.partner.id,
                'order_line': [
                    Command.create({'product_id': product_A.id}),
                    Command.create({'product_id': product_B.id}),
                ]
            },
            {
                'partner_id': self.partner.id,
                'order_line': [
                    Command.create({'product_id': product_C.id}),
                ]
            }
        ])
        (sale_order_first + sale_order_second).action_confirm()

        sale_order_line_A = sale_order_first.order_line.filtered(lambda sol: sol.product_id == product_A)
        sale_order_line_B = sale_order_first.order_line - sale_order_line_A
        sale_order_line_C = sale_order_second.order_line

        project_first = sale_order_first.project_ids
        project_second = sale_order_second.project_ids

        task_A = sale_order_first.tasks_ids.filtered(lambda task: task.sale_line_id == sale_order_line_A)
        task_B = sale_order_first.tasks_ids - task_A
        task_C = sale_order_second.tasks_ids

        # [CASE 1] Parent in the same project --> use parent's sale order line
        task_A.write({
            'child_ids': [
                Command.create({'name': 'Sub A in first project', 'project_id': project_first.id}),
            ]
        })
        task_B.write({
            'child_ids': [
                Command.create({'name': 'Sub B in first project', 'project_id': project_first.id}),
            ]
        })
        task_C.write({
            'child_ids': [
                Command.create({'name': 'Sub C in second project', 'project_id': project_second.id}),
            ]
        })
        self.assertEqual(task_A.child_ids.sale_line_id, sale_order_line_A)
        self.assertEqual(task_B.child_ids.sale_line_id, sale_order_line_B)
        self.assertEqual(task_C.child_ids.sale_line_id, sale_order_line_C)

        # [CASE 2] Parent in an other project --> use parent's sale_order line
        task_B.write({
            'child_ids': [
                Command.create({'name': 'Sub B in second project', 'project_id': project_second.id}),
            ]
        })
        sub_B_second = task_B.child_ids.filtered(lambda sub: sub.name == 'Sub B in second project')
        self.assertEqual(sub_B_second.sale_line_id, sale_order_line_B)

        # [CASE 3] Without parent --> use sale order line of the project
        task_D = self.env['project.task'].create({
            'name': 'Task D',
            'project_id': project_first.id,
        })
        self.assertEqual(task_D.sale_line_id, project_first.sale_line_id)

    def test_compute_project_and_task_button(self):
        """
            Ensures that when a sale order has at least one sol with a service product whose service-policy is either delivered on milestone or ordered prepaid, then the
            show_create_project_button is set to True. If the sale order also has one project linked to it, then the show_project_and_task_button should be True, and the show_create_button
            should be updated to False
        """
        sale_order_1 = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'partner_invoice_id': self.partner.id,
            'partner_shipping_id': self.partner.id,
        })
        sale_order_2 = sale_order_1.copy()
        sale_order_3 = sale_order_1.copy()
        (sale_order_1 | sale_order_2 | sale_order_3).action_confirm()
        # consumable product, manual service product
        self.env['sale.order.line'].create([{
            'product_id': self.product_consumable.id,
            'order_id': sale_order_1.id,
        }])
        self.assertFalse(sale_order_1.show_project_button, "There is no project on the sale order, the button should be hidden")
        # add a milestone product
        line_delivered_milestone = self.env['sale.order.line'].create({
            'product_id': self.product_service_delivered_milestone.id,
            'order_id': sale_order_1.id,
        })
        # the user does not have project creation right
        user_wrong_group = new_test_user(self.env, groups='sales_team.group_sale_manager,project.group_project_user', login='wendy', name='wendy')
        sale_order_1.with_user(user_wrong_group)._compute_show_project_and_task_button()
        self.assertFalse(sale_order_1.show_create_project_button, "The user does not have the right to create a new project, the button should be hidden")
        self.assertFalse(sale_order_1.show_project_button, "There is no project on the sale order, the button should be hidden")
        # the user has project creation right
        sale_order_1._compute_show_project_and_task_button()
        self.assertTrue(sale_order_1.show_create_project_button, "There is a product service with the service_policy set on 'delivered on milestone' on the sale order, the button should be displayed")
        self.assertFalse(sale_order_1.show_project_button, "There is no project on the sale order, the button should be hidden")
        # add a project to the SO
        line_delivered_milestone.project_id = self.project_global
        sale_order_1._compute_show_project_and_task_button()
        self.assertTrue(sale_order_1.show_project_button, "There is a product service with the service_policy set on 'delivered on milestone' and a project on the sale order, the button should be displayed")

        # add an ordered_prepaid service product
        line_prepaid = self.env['sale.order.line'].create({
            'product_id': self.product_service_ordered_prepaid.id,
            'order_id': sale_order_2.id,
        })
        sale_order_2._compute_show_project_and_task_button()
        self.assertTrue(sale_order_2.show_create_project_button, "There is a product service with the service_policy set on 'ordered_prepaid' on the sale order, the button should be displayed")
        self.assertFalse(sale_order_2.show_project_button, "There is no project on the sale order, the button should be hidden")
        # create a new task, whose sale order item is a sol of the SO
        task = self.env['project.task'].create({
            'name': 'Test Task',
            'project_id': self.project_global.id,
            'sale_line_id': line_prepaid.id,
        })
        sale_order_2._compute_tasks_ids()
        sale_order_2._compute_show_project_and_task_button()
        self.assertTrue(sale_order_2.show_create_project_button, "There is a product service with the service_policy set on 'ordered_prepaid' on the sale order, the button should be displayed")
        self.assertFalse(sale_order_2.show_project_button, "There is no project on the sale order, the button should be hidden")
        self.assertEqual(sale_order_2.tasks_ids, task)
        task.action_convert_to_template()
        sale_order_2._compute_tasks_ids()
        sale_order_2._compute_show_project_and_task_button()
        self.assertFalse(sale_order_2.show_project_button, 'The button should no longer be visible since no tasks are linked to the SO.')
        self.assertFalse(sale_order_2.tasks_ids, 'No tasks should be linked to the SO since the task has been converted into a template.')

        # add a manual service product
        self.env['sale.order.line'].create({
            'product_id': self.product_service_delivered_manual.id,
            'order_id': sale_order_3.id,
        })
        sale_order_3._compute_show_project_and_task_button()
        self.assertTrue(sale_order_3.show_create_project_button, "There is a product service with the service_policy set on 'manual' on the sale order, the button should be displayed")
        self.assertFalse(sale_order_3.show_project_button, "There is no project on the sale order, the button should be hidden")

    def test_create_task_from_template_line(self):
        """
        When we add an SOL from a template that is a service that has a service_policy that will generate a task,
        even if default_task_id is present in the context, a new task should be created when confirming the SO.
        """
        default_task = self.env['project.task'].create({
            'name': 'Task',
            'project_id': self.project_global.id
        })
        sale_order = self.env['sale.order'].with_context(default_task_id=default_task.id).create({
            'partner_id': self.partner.id,
        })
        quotation_template = self.env['sale.order.template'].create({
            'name': 'Test quotation',
        })
        quotation_template.write({
            'sale_order_template_line_ids': [
                Command.set(
                    self.env['sale.order.template.line'].create([{
                        'name': self.product_order_service2.display_name,
                        'sale_order_template_id': quotation_template.id,
                        'product_id': self.product_order_service2.id,
                    }, {
                        'name': self.product_order_service3.display_name,
                        'sale_order_template_id': quotation_template.id,
                        'product_id': self.product_order_service3.id,
                    }]).ids
                )
            ]
        })
        sale_order.with_context(default_task_id=default_task.id).write({
            'sale_order_template_id': quotation_template.id,
        })
        sale_order.with_context(default_task_id=default_task.id)._onchange_sale_order_template_id()
        self.assertFalse(sale_order.order_line.mapped('task_id'),
                         "SOL should have no related tasks, because they are from services that generates a task")
        sale_order.action_confirm()
        self.assertEqual(sale_order.tasks_count, 2, "SO should have 2 related tasks")
        self.assertNotIn(default_task, sale_order.tasks_ids, "SO should link to the default task from the context")

    def test_project_creation_on_so_confirm_with_account(self):
        # Ensures that the company of the account of the SO is propagated to the project.
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'partner_invoice_id': self.partner.id,
            'partner_shipping_id': self.partner.id,
        })
        analytic_account_company = self.env['account.analytic.account'].create({
            'name': 'Account with company',
            'plan_id': self.analytic_plan.id,
            'company_id': self.env.company.id,
        })
        analytic_plan_name = self.analytic_plan._column_name()
        project = self.env['project.project'].create({
            'name': 'SO Project',
            analytic_plan_name: analytic_account_company.id,
        })
        sale_order.project_id = project
        self.env['sale.order.line'].create({
            'name': self.product_order_service2.name,
            'product_id': self.product_order_service3.id,
            'order_id': sale_order.id,
        })
        self.assertTrue(sale_order.project_id[analytic_plan_name], "The SO should have an analytic account before it is confirmed.")
        sale_order.action_confirm()
        self.assertEqual(self.env.company, sale_order.project_id[analytic_plan_name].company_id, "The company of the account should be the company of the SO.")
        self.assertEqual(sale_order.project_id[analytic_plan_name], sale_order.project_ids[analytic_plan_name], "The project created for the SO and the project of the SO should have the same account.")
        self.assertEqual(self.env.company, sale_order.project_ids.company_id, "The project created for the SO should have the same company as its account.")

    def test_project_creation_on_so_with_manual_analytic(self):
        """ Tests that the manually added analytic account (of a plan other than projects) and the project account
            created when the SO is confirmed are both still in the line after confirmation.
        """
        analytic_distribution_manual = {str(self.analytic_account_sale.id): 100}
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'partner_invoice_id': self.partner.id,
            'partner_shipping_id': self.partner.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_order_service3.id,
                    'analytic_distribution': analytic_distribution_manual,
                }),
            ],
        })
        self.assertEqual(sale_order.order_line.analytic_distribution, analytic_distribution_manual)
        sale_order.action_confirm()
        expected_analytic_distribution = {f"{self.analytic_account_sale.id},{sale_order.order_line.project_id.account_id.id}": 100}
        self.assertEqual(sale_order.order_line.analytic_distribution, expected_analytic_distribution)

    def test_project_on_sol_with_analytic_distribution_model(self):
        """ If a line has a distribution coming from an analytic distribution model, and the sale order has a project,
            both the project account and the accounts from the ADM should still be in the line after confirmation.
            The Project account should appear on all lines if there are several Analytic Distribution Models applying.
        """
        # We create one distribution model with two accounts in one line, based on product
        # and a second model with a different plan, based on partner
        self.env['account.analytic.distribution.model'].create([{
            'product_id': self.product_a.id,
            'analytic_distribution': {','.join([str(self.analytic_account_1.id), str(self.analytic_account_2.id)]): 100},
            'company_id': self.company.id,
        }, {
            'partner_id': self.partner.id,
            'analytic_distribution': {self.analytic_account_sale.id: 100},
            'company_id': self.company.id,
        }])

        project = self.env['project.project'].create({
            'name': 'Project Test',
            'account_id': self.analytic_account.id,
            'allow_billable': True,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'partner_invoice_id': self.partner.id,
            'partner_shipping_id': self.partner.id,
            'project_id': project.id,
            'order_line': [
                Command.create({'product_id': self.product_a.id}),
            ],
        })
        expected_analytic_distribution = {
            f"{self.analytic_account_sale.id},{self.analytic_account_1.id},{self.analytic_account_2.id},{project.account_id.id}": 100,
        }
        self.assertEqual(sale_order.order_line.analytic_distribution, expected_analytic_distribution)

        # If the project is removed from the SO, only the analytic distribution is still in the line
        sale_order.project_id = None
        expected_analytic_distribution_no_project = {
            f"{self.analytic_account_sale.id},{self.analytic_account_1.id},{self.analytic_account_2.id}": 100
        }
        self.assertEqual(
            sale_order.order_line.analytic_distribution,
            expected_analytic_distribution_no_project
        )

        # If project is added and the SO is confirmed, both analytic distributions are in the line
        sale_order.project_id = project
        sale_order.action_confirm()
        self.assertEqual(sale_order.order_line.analytic_distribution, expected_analytic_distribution)

        # The analytic distribution shouldn't change on items added after setting a project on the SO
        with Form(sale_order) as so:
            with so.order_line.new() as line:
                line.product_id = self.product_a
        self.assertEqual(sale_order.order_line[-1].analytic_distribution, expected_analytic_distribution)

    def test_exclude_archived_projects_in_stat_btn_related_view(self):
        """Checks if the project stat-button action includes both archived and active projects."""
        # Setup
        project_A = self.env['project.project'].create({'name': 'Project_A'})
        project_B = self.env['project.project'].create({'name': 'Project_B'})

        product_A = self.env['product.product'].create({
            'name': 'product A',
            'list_price': 1.0,
            'type': 'service',
            'service_tracking': 'task_global_project',
            'project_id':project_A.id,
        })
        product_B = self.env['product.product'].create({
            'name': 'product B',
            'list_price': 2.0,
            'type': 'service',
            'service_tracking': 'task_global_project',
            'project_id':project_B.id,
        })

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'partner_invoice_id': self.partner.id,
            'partner_shipping_id': self.partner.id,
        })

        SaleOrderLine = self.env['sale.order.line']
        SaleOrderLine.create({
            'name': product_A.name,
            'product_id': product_A.id,
            'product_uom_qty': 10,
            'price_unit': product_A.list_price,
            'order_id': sale_order.id,
        })
        SaleOrderLine.create({
            'name': product_B.name,
            'product_id': product_B.id,
            'product_uom_qty': 10,
            'price_unit': product_B.list_price,
            'order_id': sale_order.id,
        })
        sale_order._action_confirm()

        def get_project_ids_from_action_domain(action):
            for el in action['domain']:
                if len(el) == 3 and el[0] == 'id' and el[1] == 'in':
                    domain_proj_ids = el[2]
                    break
            else:
                raise Exception(f"Couldn't find projects ids in the following action domain: {action['domain']}")
            return domain_proj_ids

        # Check if button action includes both projects BEFORE archivization
        action = sale_order.action_view_project_ids()
        self.assertEqual(len(get_project_ids_from_action_domain(action)), 2, "Domain should contain 2 projects.")
        self.assertEqual(sale_order.project_count, 2, "Expected 2 projects linked to the sale order.")

        # Check if button action includes both projects AFTER archivization
        project_B.write({'active': False})
        sale_order._compute_project_ids()
        self.assertEqual(sale_order.project_count, 1, "Expected 1 project linked to the sale order.")

        action = sale_order.action_view_project_ids()
        self.assertEqual(
            action['xml_id'],
            'project.act_project_project_2_project_task_all',
            "xml_id mismatch: expected 'project.act_project_project_2_project_task_all', got %s" % action['xml_id']
        )
        self.assertEqual(
            action['type'],
            'ir.actions.act_window',
            "type mismatch: expected 'ir.actions.act_window', got %s" % action['type']
        )
        self.assertEqual(
            action['res_model'],
            'project.task',
            "res_model mismatch: expected 'project.task', got %s" % action['res_model']
        )

    def test_sale_order_line_view_form_editable(self):
        """ Check the behavior of the form view editable of `sale.order.line` introduced in that module

            Test Case:
            =========
            1. create SO to use it as default_order_id when the SOL will be created by the editable form
            2. open form view of `sale.order.line` to create and edit a SOL
            3. create on the fly a product and check default values of that product
                3.1. type should be "service"
                3.2. service_policy should be "ordered_prepaid" (Prepaid/Fixed Price)
            4. check if the qty_delivered is editable
                4.1. if sale_timesheet is installed then the field should be readonly otherwise editable
            5. change the product set on the SOL form view to service product with invoice policy to 'delivered_milestones'
            6. check if the qty_delivered field is readonly
            7. change the product set on the SOL form view to service product with invoice policy to 'ordered_prepaid'
            8. check if the qty_delivered is editable
                8.1. if sale_timesheet is installed then the field should be readonly otherwise editable
            9. change the product set on the SOL form view to service product with invoice policy to 'delivered_manual'
            10. check if the qty_delivered is editable
        """
        so = self.env['sale.order'].create({
            'partner_id': self.partner.id,
        })
        so.action_confirm()
        SaleOrderLine = self.env['sale.order.line'].with_context(default_order_id=so.id)
        self.assertEqual(self.product_service_ordered_prepaid.service_policy, 'ordered_prepaid')
        self.assertEqual(self.product_service_delivered_milestone.service_policy, 'delivered_milestones')
        self.assertEqual(self.product_service_delivered_manual.service_policy, 'delivered_manual')
        with Form(SaleOrderLine, 'sale_project.sale_order_line_view_form_editable') as sol_form:
            product_context = sol_form._get_context('product_id')
            product = sol_form.product_id.with_context(product_context).new({
                'name': 'Test product',
                # `new()` skips `default_get` of `reinvoice_policy` since its not a dependency of
                # `_compute_qty_delivered_method`, so it must be correct before the first
                # compute run or it will never hold right value in memory since the record is not
                # yet committed to DB
                'reinvoice_policy': 'no',
            })
            self.assertEqual(product.type, 'service')
            self.assertEqual(product.type, 'service')
            self.assertEqual(product.service_policy, 'ordered_prepaid')
            sol_form.product_id = product
            is_readonly = product.service_type != 'manual'
            self.assertEqual(sol_form._get_modifier('qty_delivered', 'readonly'), is_readonly)
            if is_readonly:
                self.assertEqual(sol_form.qty_delivered_method, 'timesheet')
                self.assertEqual(sol_form.qty_delivered, 0, 'quantity delivered is readonly')
            else:
                sol_form.qty_delivered = 1
                self.assertEqual(sol_form.qty_delivered_method, 'manual')
                self.assertEqual(sol_form.qty_delivered, 1, 'quantity delivered is editable')
                sol_form.qty_delivered = 0  # reset for the next test case

            sol_form.product_id = self.product_service_delivered_milestone
            self.assertTrue(sol_form._get_modifier('qty_delivered', 'readonly'))
            self.assertEqual(sol_form.qty_delivered_method, 'milestones')

            sol_form.product_id = self.product_service_ordered_prepaid
            is_readonly = self.product_service_ordered_prepaid.service_type != 'manual'
            self.assertEqual(sol_form._get_modifier('qty_delivered', 'readonly'), is_readonly)
            if is_readonly:  # then sale_timesheet module installed
                self.assertEqual(sol_form.qty_delivered_method, 'timesheet')
                self.assertEqual(sol_form.qty_delivered, 0, 'quantity delivered is readonly')
            else:
                sol_form.qty_delivered = 1
                self.assertEqual(sol_form.qty_delivered_method, 'manual')
                self.assertEqual(sol_form.qty_delivered, 1, 'quantity delivered is editable')
                sol_form.qty_delivered = 0  # reset for the next test case

            sol_form.product_id = self.product_service_delivered_manual
            self.assertFalse(sol_form._get_modifier('qty_delivered', 'readonly'))
            sol_form.qty_delivered = 1
            self.assertEqual(sol_form.qty_delivered_method, 'manual')
            self.assertEqual(sol_form.qty_delivered, 1, 'quantity delivered is editable')

    def test_generated_project_stages(self):
        """ This test checks that when a project is created on SO confirmation, the following stages are automatically
            generated for the new project (assuming there is no project template set on the product):
            - New
            - In Progress
            - Done
        """
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
        })
        product = self.env['product.product'].create({
            'name': "Service with template",
            'standard_price': 10,
            'list_price': 20,
            'type': 'service',
            'invoice_policy': 'order',
            'uom_id': self.uom_hour.id,
            'default_code': 'c1',
            'service_tracking': 'task_in_project',
            'project_id': False,  # will create a project,
            'project_template_id': False, # no project template
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'name': product.name,
            'product_id': product.id,
            'product_uom_qty': 10,
            'price_unit': product.list_price,
        })
        names = ['New', 'In Progress', 'Done']
        project = sale_order_line._timesheet_create_project()
        self.assertEqual(names, project.type_ids.mapped('name'), "The project stages' name should be equal to: %s" % names)

    def test_sale_order_items_of_the_project_status(self):
        """
        Checks that the sale order items appearing in the project status display every
        sale.order.line referrencing a product ignores the notes and sections
        """
        project = self.env['project.project'].create({
            'name': 'Project X',
            'partner_id': self.partner.id,
            'allow_billable': True,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_order_service1.id,
                    'product_uom_qty': 1,
                }),
                Command.create({
                    'name': "Section",
                    'display_type': "line_section",
                }),
                Command.create({
                    'name': "notes",
                    'display_type': "line_section",
                }),
                Command.create({
                    'product_id': self.product_a.id,
                    'product_uom_qty': 1,
                }),
            ],
            'project_id': project.id,
        })
        relevant_sale_order_lines = sale_order.order_line.filtered(lambda sol: sol.product_id)
        reported_sale_order_lines = self.env['sale.order.line'].search(project.action_view_sols()['domain'])
        self.assertEqual(project.sale_order_line_count, 2)
        self.assertEqual(relevant_sale_order_lines, reported_sale_order_lines)

    def test_project_tasks_active_on_so_confirm(self):
        """ Test if project and task are well unarchived when a SO with a service product using a project template
            is confirmed.
        """
        # Create archived Project template with one task
        self.archived_project_template = self.env['project.project'].create({
            'name': 'Archived project template',
            'allow_billable': True,
        })
        self.archived_project_template_task = self.env['project.task'].create({
            'name': 'Task 1',
            'project_id': self.archived_project_template.id,
        })
        self.archived_project_template.active = False

        # Create service product using the project template
        service_with_project_template = self.env['product.product'].create({
            'name': 'Service with archived project template',
            'type': 'service',
            'invoice_policy': 'order',
            'service_tracking': 'task_in_project',
            'project_template_id': self.archived_project_template.id,
        })

        # Create SO with the service product
        sale_order = self.env['sale.order'].create({'partner_id': self.partner.id})
        self.env['sale.order.line'].create({
            'product_id': service_with_project_template.id,
            'order_id': sale_order.id,
        })

        self.assertFalse(len(sale_order.project_ids), "The SO should not have linked project before it is confirmed.")
        sale_order.action_confirm()
        self.assertEqual(len(sale_order.project_ids), 1, "The SO should have created project after it is confirmed.")
        self.assertTrue(sale_order.project_ids.active, "The project should be active when SO is confirmed.")
        self.assertTrue(all(sale_order.project_ids.with_context(active_test=False).tasks.mapped('active')), "All tasks should be unarchived for the project created when SO is confirmed.")

    def test_sale_order_with_project_task_from_multi_companies(self):
        uom_hour = self.env.ref("uom.product_uom_hour")
        will_smith = self.env["res.partner"].create({"name": "Will Smith"})
        multi_company_project = self.env["project.project"].create({
            "name": "Multi Company Project",
            "company_id": None,
            "allow_billable": True,
        })

        company_a, company_b = self.env['res.company'].create([
            {"name": "Company A"},
            {"name": "Company B"},
        ])

        # cannot be done in batch because of `_check_sale_product_company` constraint
        product_a, product_b = (
            self.env["product.product"].with_company(company).create({
                "name": "Task Creating Product",
                "standard_price": 30,
                "list_price": 90,
                "type": "service",
                "service_tracking": "task_global_project",
                "invoice_policy": "order",
                "uom_id": uom_hour.id,
                "project_id": multi_company_project.id,
            })
            for company in [company_a, company_b]
        )
        sale_order_a, sale_order_b = self.env["sale.order"].create([
            {
                "partner_id": will_smith.id,
                "order_line": [
                    Command.create({
                        "product_id": product.id,
                        "product_uom_qty": 10,
                    }),
                    Command.create({
                        "product_id": product.id,
                        "product_uom_qty": 10,
                    }),
                ],
                'company_id': company.id,
            }
            for company, product in zip([company_a, company_b], [product_a, product_b])
        ])
        (sale_order_a + sale_order_b).action_confirm()

        for company in [company_a, company_b]:
            self.assertEqual(multi_company_project.with_company(company).sale_order_count, 2, "Expected all sale orders to be counted by project")
            self.assertEqual(
                multi_company_project.with_company(company).sale_order_line_count,
                len(sale_order_a.order_line) + len(sale_order_b.order_line),  # expect 4
                "Expected all sale order lines lines to be counted by project")
            sale_order_action = multi_company_project.with_company(company).action_view_sos()
            self.assertEqual(sale_order_action["type"], "ir.actions.act_window")
            self.assertEqual(sale_order_action["res_model"], "sale.order")

    def test_sale_order_amount_total_multi_currency(self):
        eur = self.setup_other_currency('EUR', rates=[('2016-01-01', 2.0)])
        eur_pricelist = self.env['product.pricelist'].create({
            'name': 'EUR Pricelist',
            'currency_id': eur.id,
        })
        project = self.env['project.project'].create({
            'name': 'Multi-currency Project',
            'allow_billable': True,
        })
        product = self.env['product.product'].create({
            'name': 'Service in multi-currency project',
            'type': 'service',
            'service_tracking': 'task_global_project',
            'project_id': project.id,
        })
        sale_orders = self.env['sale.order'].create([{
            'partner_id': self.partner.id,
            'pricelist_id': pricelist.id,
            'order_line': [Command.create({
                'product_id': product.id,
                'price_unit': 200,
                'tax_ids': False,
            })],
        } for pricelist in (self.env['product.pricelist'], eur_pricelist)])
        sale_orders.action_confirm()

        self.assertEqual(project.sale_order_count, 2)
        self.assertEqual(project.sale_order_amount_total, 300, "The EUR order should be converted to the project currency")

    def test_multi_company_so_creation(self):
        # SO with project template with non-superuser company_id able creates project with proper company
        company = self.add_company('base.test_company_template', {
            'name': 'Multi-Company Test Company',
            'currency_id': self.env.ref('base.EUR').id,
        })
        self.assertNotEqual(company, self.env.company)

        company_project_template = self.env['project.project'].with_company(company).create({
            'name': 'Multi-Company Test Company Project Template',
            'company_id': company.id,
        })

        product_with_project_template = self.env['product.product'].with_company(company).create({
            'name': 'product with template',
            'list_price': 1,
            'type': 'service',
            'service_tracking': 'project_only',
            'project_template_id': company_project_template.id,
        })

        # SOs with one created project
        sale_order = self.env['sale.order'].with_company(company).create({'partner_id': self.partner.id})
        self.env['sale.order.line'].with_company(company).create({
            'product_id': product_with_project_template.id,
            'order_id': sale_order.id,
        })
        sale_order_sudo = sale_order.with_user(SUPERUSER_ID)
        sale_order_sudo.action_confirm()
        self.assertEqual(company_project_template.company_id, sale_order.project_ids[0].company_id, "The created project should have the same company as the template")

    def test_creating_AA_when_adding_service_to_confirmed_so(self):
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'partner_invoice_id': self.partner.id,
            'partner_shipping_id': self.partner.id,
        })

        self.env['sale.order.line'].create({
            'product_id': self.product_a.id,
            'product_uom_qty': 1,
            'order_id': sale_order.id,
        })

        sale_order.action_confirm()
        self.assertFalse(sale_order.project_account_id)

        self.env['sale.order.line'].create({
            'product_id': self.product_order_service4.id,
            'product_uom_qty': 1,
            'order_id': sale_order.id,
        })

        self.assertTrue(sale_order.project_account_id)

    def test_cancel_multiple_quotations(self):
        quotations = self.env['sale.order'].create([
            {
                'partner_id': self.partner.id,
                'order_line': [
                    Command.create({'product_id': self.product.id}),
                ],
            },
            {
                'partner_id': self.partner.id,
                'order_line': [
                    Command.create({'product_id': self.product.id}),
                ],
            }
        ])
        quotations._action_cancel()
        self.assertEqual(set(quotations.mapped('state')), {'cancel'}, "Both quotations are in 'cancel' state.")

    def test_onchange_sale_fields(self):
        SaleOrder, SaleOrderLine = self.env['sale.order'], self.env['sale.order.line']
        sale_orders = sale_order_0, sale_order_1 = SaleOrder.create([{'partner_id': self.partner.id}] * 2)
        sale_order_line_0, sale_order_line_1 = SaleOrderLine.create([{
            'order_id': sale_order.id,
            'product_id': self.service_product.id,
        } for sale_order in sale_orders])

        self.project_global.partner_id = self.partner
        with Form(self.project_global) as project_form:
            project_form.sale_line_id = sale_order_line_0
            self.assertEqual(
                project_form.reinvoiced_sale_order_id, sale_order_0,
                "Project's sale order should match its sale order line's order.",
            )
            project_form.sale_line_id = SaleOrderLine
            project_form.reinvoiced_sale_order_id = sale_order_1
            self.assertEqual(
                project_form.sale_line_id, sale_order_line_1,
                "Project's sale order line should match its sale order's first line.",
            )

            project_form.reinvoiced_sale_order_id = sale_order_0
            self.assertEqual(
                project_form.sale_line_id, sale_order_line_1,
                "Project's sale order line shouldn't have change as it was already set.",
            )

            project_form.reinvoiced_sale_order_id = sale_order_1
            project_form.sale_line_id = sale_order_line_0
            self.assertEqual(
                project_form.reinvoiced_sale_order_id, sale_order_1,
                "Project's sale order shouldn't have change as it was already set.",
            )

    def test_task_compute_sale_order_id(self):
        """
        Check whether a task's sale_order_id is set iff its partner_id matches
        the SO's partner_id, partner_invoice_id, or partner_shipping_id fields.
        """
        project_user = new_test_user(
            self.env,
            name='Project user',
            login='Project user',
            groups='project.group_project_user',
        )
        partners = [
            self.partner,    # partner_id
            self.partner_a,  # partner_invoice_id
            self.partner_b,  # partner_shipping_id
            self.env['res.partner'].create({'name': "unrelated partner"}),
        ]
        sale_order = self.env['sale.order'].create({
            'partner_id': partners[0].id,
            'partner_invoice_id': partners[1].id,
            'partner_shipping_id': partners[2].id,
            'order_line': [Command.create({'product_id': self.product_order_service1.id})],
        })
        sale_order.action_confirm()

        task0, task1, task2, task3 = self.env['project.task'].with_user(project_user).create([{
            'name': f"Task {i}",
            'sale_line_id': sale_order.order_line.id,
            'project_id': self.project_global.id,
            'partner_id': partner.id,
        } for i, partner in enumerate(partners)])

        self.assertEqual(task0.sale_order_id, sale_order, "Task matches SO's partner_id")
        self.assertEqual(task1.sale_order_id, sale_order, "Task matches SO's partner_invoice_id")
        self.assertEqual(task2.sale_order_id, sale_order, "Task matches SO's partner_shipping_id")
        self.assertFalse(task3.sale_order_id, "Task partner doesn't match any of the SO partners")

        task3.with_user(project_user).write({
            'partner_id': self.partner.id,
            'sale_line_id': sale_order.order_line.id,
        })
        self.assertEqual(task3.sale_order_id, sale_order, "Task matches SO's partner_id")

    def test_project_template_company(self):
        """
        When exactly one project is created on SO confirmation, and a project template is being used,
        the company of the created project should be the same as on the template.
        """
        product_with_project_template = self.env['product.product'].create({
            'name': 'product with template',
            'list_price': 1,
            'type': 'service',
            'service_tracking': 'project_only',
            'project_template_id': self.project_template.id,
        })

        # SOs with one created project
        for company_id in (False, self.company.id):
            self.project_template.company_id = company_id

            sale_order = self.env['sale.order'].create({'partner_id': self.partner.id})
            self.env['sale.order.line'].create({
                'product_id': product_with_project_template.id,
                'order_id': sale_order.id,
            })
            sale_order.action_confirm()
            self.assertEqual(self.project_template.company_id, sale_order.project_ids[0].company_id, "The created project should have the same company as the template")

        # SO with two created projects
        self.project_template.company_id = False
        other_product = self.env['product.product'].create({
            'name': 'other product',
            'list_price': 1,
            'type': 'service',
            'service_tracking': 'task_in_project',
        })

        sale_order = self.env['sale.order'].create({'partner_id': self.partner.id})
        self.env['sale.order.line'].create([{
            'product_id': product.id,
            'order_id': sale_order.id,
        } for product in (other_product, product_with_project_template)])
        sale_order.action_confirm()
        for project in sale_order:
            self.assertEqual(project.company_id, sale_order.company_id, "The company of the created project should be unchanged (and therefore the company of the SO)")

    def test_action_view_project_ids(self):
        order = self.env['sale.order'].create({
            'name': 'Project Order',
            'partner_id': self.partner.id
        })

        sol = self.env['sale.order.line'].create({
            'product_id': self.product_order_service4.id,
            'order_id': order.id,
        })

        order.action_confirm()
        action = order.action_view_project_ids()
        self.assertEqual(action['type'], 'ir.actions.act_window', 'Should return a window action')
        self.assertEqual(action['context']['default_sale_line_id'], sol.id, 'The SOL linked to the SO should be chosen as default value')

        self.product_order_service4.type = 'consu'
        action = order.action_view_project_ids()
        self.assertEqual(action['type'], 'ir.actions.act_window', 'Should return a window action')
        self.assertFalse(action['context']['default_sale_line_id'], 'No SOL should be set by default since the product changed')

    def test_copy_so_doesnt_copy_project(self):
        origin = self.env['sale.order'].create({
            'name': 'Project Order',
            'partner_id': self.partner.id
        })
        self.env['sale.order.line'].create({
            'product_id': self.product_order_service4.id,
            'order_id': origin.id,
        })
        origin.action_confirm()
        self.assertTrue(origin.project_id)
        self.assertEqual(
            origin.order_line.analytic_distribution,
            origin.order_line.project_id._get_analytic_distribution(),
        )
        copy = origin.copy()
        self.assertFalse(copy.project_id)
        self.assertFalse(copy.order_line.analytic_distribution)
        copy.action_confirm()
        self.assertTrue(copy.project_id)
        self.assertEqual(
            copy.order_line.analytic_distribution,
            copy.order_line.project_id._get_analytic_distribution(),
        )

    def test_non_confirm_sale_order_on_task_save(self):
        sale_order = self.env['sale.order'].create({
            'name': 'Sale Order',
            'partner_id': self.partner.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_order_service1.id,
        })
        self.assertEqual(sale_order.state, 'draft')

        task = self.env['project.task'].create({
            'name': 'Task',
            'project_id': self.project_global.id,
        })
        task.write({'sale_line_id': sale_order_line.id})
        self.assertEqual(sale_order.state, 'draft')

    def test_non_confirm_sale_order_on_project_creation(self):
        sale_order = self.env['sale.order'].create({
            'name': 'Sale Order',
            'partner_id': self.partner.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_order_service1.id,
        })
        self.assertEqual(sale_order.state, 'draft')

        self.env['project.project'].create({
            'name': 'Project',
            'sale_line_id': sale_order_line.id,
        })
        self.assertEqual(sale_order.state, 'draft')

    def test_create_project_on_fly(self):
        """
            Steps:
                1) Create a sale order with multiple order lines.
                2) On fly create a project
                3) Verify the project's default values.
                3) Confirm the sale order.
                4) Repeat step 2 and step 3.
        """

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [
                Command.create({'product_id': self.product_order_service1.id, 'sequence': 2}),
                Command.create({'product_id': self.product_order_service2.id, 'sequence': 1}),
                Command.create({'product_id': self.product_order_service3.id, 'sequence': 3}),
            ],
        })

        def _create_project_on_fly():
            with Form(
                self.env['project.project'].with_context(
                    default_partner_id=sale_order.partner_id.id,
                    order_id=sale_order.id,
                    order_state=sale_order.state
                )
            ) as project_form:
                project_form.name = "Test Project"
            return project_form.save()

        project = _create_project_on_fly()
        self.assertListEqual(
            [project.partner_id, project.reinvoiced_sale_order_id.id, project.sale_line_id.id],
            [sale_order.partner_id, sale_order.id, sale_order.order_line[0].id],
        )

        sale_order.action_confirm()
        project = _create_project_on_fly()
        self.assertListEqual(
            [project.partner_id.id, project.reinvoiced_sale_order_id.id, project.sale_line_id.id],
            [sale_order.partner_id.id, sale_order.id, sale_order.order_line[0].id],
        )

    def test_analytics_on_so_confirmation_no_project(self):
        # Config 1: no project_id on the SO
        self.product_order_service3.project_template_id = self.project_template
        so = self.env['sale.order'].create({'partner_id': self.partner.id})
        sol_no_project, sol_task_in_global_project, sol_task_in_template_project, sol_new_project = self.env['sale.order.line'].create([
            {'order_id': so.id, 'product_id': self.product_order_service1.id, 'sequence': 1}, # no service_tracking
            {'order_id': so.id, 'product_id': self.product_order_service2.id, 'sequence': 2}, # service_tracking: 'task_global_project'
            {'order_id': so.id, 'product_id': self.product_order_service3.id, 'sequence': 3}, # service_tracking': 'task_in_project'
            {'order_id': so.id, 'product_id': self.product_order_service4.id, 'sequence': 4}, # service_tracking: 'project_only'
        ])
        n_analytic_accounts = self.env['account.analytic.account'].search_count([])
        so.action_confirm()
        self.assertEqual(
            n_analytic_accounts + 1,
            self.env['account.analytic.account'].search_count([]),
            "Only one analytic account should have been created due to the generation of both `sol_task_in_template_project` and `sol_new_project` projects."
        )
        self.assertEqual(len(so.order_line.project_id | so.order_line.task_id.project_id), 3, "Three projects should be linked to the SO.")
        self.assertFalse(sol_no_project.project_id, "`sol_no_project` should not generate any project.")
        self.assertEqual(
            so.project_id,
            sol_task_in_template_project.project_id,
            "The project of the SO should be set to the project with the lowest (sequence, id)."
        )
        self.assertNotEqual(
            sol_task_in_global_project.project_id.account_id,
            sol_task_in_template_project.project_id.account_id,
            "As the project of `sol_task_in_global_project` was not generated but already defined, its AA was kept the same."
        )
        self.assertEqual(
            sol_task_in_template_project.project_id.account_id,
            sol_new_project.project_id.account_id,
            "As the projects of `sol_task_in_template_project` and `sol_new_project` were generated, they share the same AA which was created after SO confirmation."
        )

    def test_analytics_on_so_confirmation_project_with_accounts(self):
        # Config 2: a project_id on the SO with AAs
        # Also add an AA to the project template
        plan_name = self.analytic_plan._column_name()
        self.project_template[plan_name] = self.analytic_account_sale
        self.product_order_service3.project_template_id = self.project_template
        so = self.env['sale.order'].create({'partner_id': self.partner.id, 'project_id': self.project_global.id})
        sol_task_in_template_project, sol_new_project = self.env['sale.order.line'].create([
            {'order_id': so.id, 'product_id': self.product_order_service3.id},
            {'order_id': so.id, 'product_id': self.product_order_service4.id},
        ])
        so.action_confirm()
        self.assertEqual(len(so.order_line.project_id), 2, "Two projects should be linked to the SO.")
        self.assertEqual(
            self.project_global.account_id,
            sol_task_in_template_project.project_id.account_id,
            "The main AA of the project of `sol_task_in_template_project` should be the same as the main AA of the project set on the SO."
        )
        self.assertEqual(
            self.project_template[plan_name],
            sol_task_in_template_project.project_id[plan_name],
            "The other AA of the project of `sol_task_in_template_project` should be the same as the other AA of its project template."
        )
        self.assertEqual(
            self.project_global.account_id,
            sol_new_project.project_id.account_id,
            "The main AA of the project of `sol_new_project` should should be the same the main AA of the project set on the SO."
        )
        self.assertEqual(
            self.project_global[plan_name],
            sol_new_project.project_id[plan_name],
            "The other AA of the project of `sol_new_project` should be the same as the other AA of the project set on the SO."
        )

    def test_analytics_on_so_confirmation_project_without_account(self):
        # Config 3: a project_id on the SO without AA
        self.product_order_service3.project_template_id = self.project_template
        self.project_global.account_id = False
        so = self.env['sale.order'].create({'partner_id': self.partner.id, 'project_id': self.project_global.id})
        sol_task_in_template_project, sol_new_project = self.env['sale.order.line'].create([
            {'order_id': so.id, 'product_id': self.product_order_service3.id},
            {'order_id': so.id, 'product_id': self.product_order_service4.id},
        ])
        so.action_confirm()
        self.assertEqual(len(so.order_line.project_id), 2, "Two projects should be linked to the SO.")
        self.assertFalse(self.project_global.account_id, "The AA of the project of the SO should still be empty.")
        self.assertEqual(
            sol_task_in_template_project.project_id.account_id,
            sol_new_project.project_id.account_id,
            "As the projects of `sol_task_in_template_project` and `sol_new_project` were generated, they share the same AA which was created after SO confirmation."
        )

    def test_global_project_service_takes_so_project_on_so_confirmation(self):
        self.product_order_service2.project_id = False
        so = self.env['sale.order'].create({'partner_id': self.partner.id})
        sol_task_in_global_project, sol_new_project = self.env['sale.order.line'].create([
            {'order_id': so.id, 'product_id': self.product_order_service2.id},
            {'order_id': so.id, 'product_id': self.product_order_service3.id},
        ])
        so.action_confirm()
        self.assertEqual(
            so.project_id,
            sol_new_project.project_id,
            "The project of the SO should be set to the project that was generated by `sol_new_project` at SO confirmation."
        )
        self.assertEqual(
            so.project_id,
            sol_task_in_global_project.task_id.project_id,
            "The project of the task of `sol_task_in_global_project` should be set to the project of the SO."
        )

    def test_global_project_service_takes_so_project_on_already_confirmed_so(self):
        self.product_order_service2.project_id = False
        so = self.env['sale.order'].create({'partner_id': self.partner.id})
        so.action_confirm()
        sol_task_in_global_project, sol_new_project = self.env['sale.order.line'].create([
            {'order_id': so.id, 'product_id': self.product_order_service2.id},
            {'order_id': so.id, 'product_id': self.product_order_service3.id},
        ])
        self.assertEqual(
            so.project_id,
            sol_new_project.project_id,
            "The project of the SO should be set to the project that was generated by `sol_new_project` after adding the SOLs in batch to the SO."
        )
        self.assertEqual(
            so.project_id,
            sol_task_in_global_project.task_id.project_id,
            "The project of the task of `sol_task_in_global_project` should be set to the project of the SO."
        )

    def test_so_confirmation_in_batch(self):
        so1, so2 = self.env['sale.order'].create([{
            'partner_id': self.partner.id,
            'order_line': [Command.create({'product_id': self.product_order_service3.id})],
        } for _dummy in range(2)])
        (so1 | so2).action_confirm()
        self.assertEqual(
            so1.project_id,
            so1.order_line.project_id,
            "The project of `so1` should be set to the project that was generated at SO confirmation."
        )
        self.assertEqual(
            so2.project_id,
            so2.order_line.project_id,
            "The project of `so1` should be set to the project that was generated at SO confirmation."
        )

    def test_task_template_reset_on_project_write(self):
        """ Writing the project of a product resets the task template of another project,
            in the current company only.
        """
        product = self.env['product.template'].create({
            'name': 'Test product with task template',
            'type': 'service',
            'service_tracking': 'task_global_project',
            'project_id': self.project_template.id,
            'task_template_id': self.task_template.id,
        })
        company_b = self.env['res.company'].create({'name': 'Company B'})
        product_b = product.sudo().with_company(company_b)
        product_b.write({
            'project_id': self.project_template.id,
            'task_template_id': self.task_template.id,
        })

        product.project_id = self.project_global
        self.assertFalse(product.task_template_id)
        self.assertEqual(product_b.task_template_id, self.task_template)

        product.write({'project_id': self.project_template.id, 'task_template_id': self.task_template.id})
        self.assertEqual(product.task_template_id, self.task_template)

    def test_so_confirmation_batch_task_template(self):
        """
        Sales order lines from different sales orders should generate 1 task
        by task template for every sale order when they are confirmed in batch.
        """
        product = self.env['product.product'].create({
            'name': 'Test product with task template',
            'type': 'service',
            'service_tracking': 'task_global_project',
            'project_id': self.project_global.id,
            'task_template_id': self.task_template.id,
            'service_policy': 'ordered_prepaid',
        })
        so_1, so_2 = self.env['sale.order'].create([
            {
                'partner_id': self.partner.id,
                'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': 1})],
            },
            {
                'partner_id': self.partner.id,
                'order_line': [
                    Command.create({'product_id': product.id, 'product_uom_qty': 1}),
                    Command.create({'product_id': product.id, 'product_uom_qty': 1}),
                ],
            },
        ])
        (so_1 | so_2).action_confirm()
        self.assertEqual(len(so_1.tasks_ids), 1)
        self.assertEqual(len(so_2.tasks_ids), 1, "Only 1 task should be created if multiple SOLs share the same task template")

    def test_group_expand_sales_order(self):
        """
        1. Create a sale order "Test Order" and a linked project task "Test Task."
        2. Set context with `gantt_start_date` and `gantt_scale`.
        3. Call `_group_expand_sales_order` and assert no sale orders are displayed without scheduled tasks.
        4. Call `_group_expand_sales_order` with "Test" and assert the matching sale order is displayed.
        """
        order = self.env['sale.order'].create({'name': 'Test Order', 'partner_id': self.partner.id})
        self.env['project.task'].create({
            'name': 'Test Task',
            'project_id': self.project_global.id,
            'sale_order_id': order.id,
        })
        Task = self.env['project.task'].with_context({
            'gantt_start_date': Datetime.to_datetime('2023-01-01'),
            'gantt_scale': 'month',
        })

        displayed_sale_order = Task._group_expand_sales_order(None, Domain.TRUE)
        self.assertFalse(
            displayed_sale_order,
            'Sale orders without scheduled tasks should not be displayed in the Gantt view',
        )

        displayed_sale_order = Task._group_expand_sales_order(None, [('sale_order_id', 'ilike', 'Test')])
        self.assertEqual(order, displayed_sale_order, 'The matching sale order should be displayed in the Gantt view')

    def test_so_with_service_product_negative_qty(self):
        so = self.env['sale.order'].create({'partner_id': self.partner.id})
        sol = self.env['sale.order.line'].create({
            'order_id': so.id,
            'product_id': self.product_order_service2.id,
            'product_uom_qty': -5,
        })
        so.action_confirm()
        self.assertFalse(self.product_order_service2.project_id.task_ids)
        self.assertFalse(sol.task_id)

    def test_create_sale_order_for_project(self):
        """ Test when user creates a SO inside stat button displayed in project form view

            Test Case
            =========
            When the user clicks on the stat button `Make Billable`, the `create_for_project_id` is added
            to the contex. With that context, we will make sure the action_confirm will do nothing if the
            user clicks on it since the SO will not automatically be confirmed in that use case.
        """
        self.project_global.partner_id = self.partner
        action_dict = self.project_global.with_context(
            create_for_project_id=self.project_global.id,
            default_project_id=self.project_global.id,
            default_partner_id=self.partner.id
        ).action_view_sos()
        sale_order = self.env['sale.order'].with_context(action_dict['context']).create({
            'order_line': [Command.create({
                'product_id': self.product_order_service2.id,
                'product_uom_qty': 2,
            })],
        })
        self.assertEqual(sale_order.partner_id, self.partner)
        self.assertEqual(sale_order.project_id, self.project_global)
        self.assertEqual(sale_order.state, 'draft')
        self.assertEqual(self.project_global.sale_line_id, sale_order.order_line)

        sale_order.action_confirm()  # no error should be raised even if the SO is already confirmed

    def test_project_creation_from_sol_with_goods_type_product_should(self):
        """ Test that a project can be created from a confirmed sale order containing a 'goods' type product.
        Steps:
            - Create a sale order with a consumable (goods-type) product.
            - Confirm the sale order.
            - Trigger 'Create Project' action from the sale order.
            - Fill out and save the project form.
            - Ensure the created project is correctly linked to the sale order,
                but not to a specific sale order line.
        """
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_consumable.id,
                }),
            ],
        })

        sale_order.action_confirm()
        action = sale_order.action_create_project()

        with Form(self.env['project.project'].with_context(action['context'])) as project_form:
            project_form.name = "test project"
            project = project_form.save()

        self.assertEqual(project.reinvoiced_sale_order_id.id, sale_order.id, "The project should be linked to the SO.")
        self.assertFalse(project.sale_line_id, "The project should not be linked to sale order line.")

    def test_analytics_on_so_confirmation_with_project_templates(self):
        project_template_1, project_template_2 = self.env['project.project'].create([
            {'name': 'Project Template 1', 'is_template': True},
            {'name': 'Project Template 2', 'is_template': True},
        ])
        product_with_project_template_1, product_with_project_template_2 = self.env['product.product'].create([
            {
                'name': 'Product with Project Template 1',
                'type': 'service',
                'service_tracking': 'project_only',
                'project_template_id': project_template_1.id,
            },
            {
                'name': 'Product with Project Template 2',
                'type': 'service',
                'service_tracking': 'project_only',
                'project_template_id': project_template_2.id,
            },
        ])
        so = self.env['sale.order'].create({'partner_id': self.partner.id})
        sol_1, sol_2 = self.env['sale.order.line'].create([
            {'order_id': so.id, 'product_id': product_with_project_template_1.id, 'sequence': 1},
            {'order_id': so.id, 'product_id': product_with_project_template_2.id, 'sequence': 2},
        ])
        n_analytic_accounts = self.env['account.analytic.account'].search_count([])
        so.action_confirm()
        self.assertEqual(
            n_analytic_accounts + 1,
            self.env['account.analytic.account'].search_count([]),
            "Only one analytic account should have been created due to the generation of both `sol_1` and `sol_2` projects.",
        )
        self.assertEqual(len(so.order_line.project_id), 2, "Two projects should be linked to the SO.")
        self.assertEqual(
            so.project_id,
            sol_1.project_id,
            "The project of the SO should be set to the project with the lowest (sequence, id).",
        )
        self.assertEqual(
            sol_1.project_id.account_id,
            sol_2.project_id.account_id,
            "As the projects of `sol_1` and `sol_2` were generated, they share the same AA which was created after SO confirmation.",
        )
        self.assertEqual(
            sol_1.analytic_distribution,
            {str(so.project_id.account_id.id): 100},
            "The analytic distribution of `sol_1` should be set to the reference AA of the SO.",
        )
        self.assertEqual(
            sol_2.analytic_distribution,
            {str(so.project_id.account_id.id): 100},
            "The analytic distribution of `sol_2` should be set to the reference AA of the SO.",
        )

    def test_so_with_project_template(self):
        """ Test that a SO with a product using a project template creates the project
            and the task on SO confirmation, and set project's company to the product's template company.
        """
        product_with_project_template = self.env['product.product'].create({
            'name': 'product with template',
            'list_price': 1,
            'type': 'service',
            'service_tracking': 'project_only',
            'project_template_id': self.project_template.id,
        })
        partner = self.env['res.partner'].create({'name': 'Test Partner', 'company_id': self.env.company.id})
        sale_order = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [Command.create({'product_id': product_with_project_template.id})],
        })
        sale_order.action_confirm()
        self.assertEqual(sale_order.project_ids[0].company_id, self.project_template.company_id)
        self.assertEqual(sale_order.project_ids[0].account_id.company_id, partner.company_id)

    def test_template_hours_applied_and_fallback_hours_used_for_additional_tasks(self):
        """
        Steps:
        1. Set task template allocated_hours = 20.
        2. Create 2 products: 2 linked to template.
        3. Confirm sale order.
        4. Expect:
           - 1 task created.
           - Template-based task gets 20 hrs.
        """
        self.task_template.allocated_hours = 20
        product_1, product_2 = self.env['product.product'].create([{
            'name': 'Test product 1',
            'type': 'service',
            'service_tracking': 'task_global_project',
            'project_id': self.project_global.id,
            'task_template_id': self.task_template.id,
            'service_policy': 'ordered_prepaid',
        }, {
            'name': 'Test product 2',
            'type': 'service',
            'service_tracking': 'task_in_project',
            'project_template_id': self.project_global.id,
            'task_template_id': self.task_template.id,
            'service_policy': 'ordered_prepaid',
        }])
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
        })
        sol1, sol2 = self.env['sale.order.line'].create([{
            'order_id': order.id,
            'product_id': product_1.id,
            'product_uom_qty': 2,
        }, {
            'order_id': order.id,
            'product_id': product_2.id,
            'product_uom_qty': 10,
        }])

        order.action_confirm()
        self.assertEqual(order.tasks_count, 1, "1 task should be created")
        self.assertEqual((sol1 + sol2).task_id.allocated_hours, 20, "Template task should get 20 hrs")

    def test_allocated_hours_computed_from_quantity_when_template_hours_missing(self):
        """
        Steps:
        1. Create a template without allocated_hours.
        2. Create product using the template with quantity 2.
        3. Confirm sale order.
        4. Expect:
           - 1 task created.
           - Task gets 2 hrs based on order quantity.
        """
        product = self.env['product.product'].create([{
            'name': 'Test product',
            'type': 'service',
            'service_tracking': 'task_global_project',
            'project_id': self.project_global.id,
            'task_template_id': self.task_template.id,
            'service_policy': 'ordered_prepaid',
        }])
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [
                Command.create({
                    'product_id': product.id,
                    'product_uom_qty': 2,
                }),
            ],
        })

        order.action_confirm()
        self.assertEqual(order.tasks_count, 1, "1 task should be created")
        self.assertEqual(order.tasks_ids.allocated_hours, 2, "Task should get 2 hrs from qty")

    def test_zero_hours_assigned_when_service_policy_is_manual(self):
        """
        Steps:
        1. Create product with delivered_manual service policy.
        2. Link it to task template.
        3. Confirm sale order.
        4. Expect:
           - 1 task created.
           - Task has 0 allocated hours.
        """
        product = self.env['product.product'].create([{
            'name': 'Test product',
            'type': 'service',
            'service_tracking': 'task_global_project',
            'project_id': self.project_global.id,
            'task_template_id': self.task_template.id,
            'service_policy': 'delivered_manual',
        }])
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [
                Command.create({
                    'product_id': product.id,
                    'product_uom_qty': 2,
                }),
            ],
        })

        order.action_confirm()
        self.assertEqual(order.tasks_count, 1, "1 task should be created")
        self.assertEqual(order.tasks_ids.allocated_hours, 0, "Task should get 0 hrs (manual policy)")

    def test_create_project_from_sale_order(self):
        """Test that a project created from a sale order is linked to that sale order."""
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [Command.create({'product_id': self.product_order_service1.id})],
        })
        sale_order.action_confirm()
        action = sale_order.action_create_project()
        project = self.env['project.project'].with_context(action['context']).create({
            'name': 'Test Project',
            'allow_billable': True,
        })
        self.assertEqual(sale_order.project_id, project, "The created project should be linked to this sale order")
        self.assertEqual(project.reinvoiced_sale_order_id, sale_order, "The created project should be linked to this sale order")

    def test_create_project_from_sale_order_none_service_type(self):
        """Test that a project created from a sale order is linked to that sale order."""
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [Command.create({'product_id': self.company_data['product_order_cost'].id})],
        })
        sale_order.action_confirm()
        action = sale_order.action_create_project()
        project = self.env['project.project'].with_context(action['context']).create({
            'name': 'Test Project',
            'allow_billable': True,
        })
        self.assertEqual(sale_order.project_id, project, "The created project should be linked to this sale order")

    def test_sale_order_project_task_smartbutton(self):
        """Test to verify that the project & task smart button is visible when a project is linked to a sale order.
        Steps:
            - Create a sale order with a product of type 'goods'.
            - Create a project and link it to the sale order.
            - Create a task and link it to the project.
            - Verify that the project is linked to the sale order.
            - Verify that the task is linked to the sale order.
            - Verify that the project & task smart button is visible.
            - Confirm the sale order.
            - Verify the visibility of the project & task smart button.
        """

        sale_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                Command.create({
                    "product_id": self.product_a.id,
                    "product_uom_qty": 1,
                }),
            ],
        })

        project = self.env["project.project"].create({
            "name": "Project X",
            "partner_id": self.partner.id,
            "allow_billable": True,
            "reinvoiced_sale_order_id": sale_order.id,
        })

        self.env["project.task"].create({
            "name": "task 1",
            "project_id": project.id,
        })

        self.assertEqual(
            (sale_order.project_count, sale_order.tasks_count),
            (1, 0),
            "Project must be linked and tasks without SO lines should not be linked to the sales order."
        )
        self.assertTrue(
            sale_order.show_project_button,
            "The project smart buttons should be visible in the sale order."
        )

        sale_order.action_confirm()
        sale_order._compute_show_project_and_task_button()

        self.assertTrue(
            sale_order.show_project_button,
            "The project smart buttons should be shown in the sale order."
        )

    def test_project_creation_with_and_without_template(self):
        """
        Test creating a project from a sale order, both with and without using a project template.
        Steps:
        ------
        1. Create a project template with one task.

        Flow 1: Project creation without template
        -----------------------------------------
        2. Create a sale order and confirm it.
        3. Open the create project wizard without selecting any template.
        4. Create the project.
        5. Assert:
            - The project has no tasks.
            - The project is linked to the sale order.

        Flow 2: Project creation with template
        --------------------------------------
        6. Create a new sale order and confirm it.
        7. Open the create project wizard and select the template.
        8. Create the project.
        9. Assert:
            - The project has one task (copied from template).
            - The project is linked to the sale order.
        """
        template_project = self.env['project.project'].create({
            'name': 'Template Project',
            'is_template': True,
            'task_ids': [Command.create({'name': 'Task 1'})],
        })
        sale_order_1 = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [Command.create({'product_id': self.product_consumable.id})],
        })
        sale_order_1.action_confirm()
        action_1 = sale_order_1.action_create_project()
        view_id = self.env.ref('sale_project.sale_project_view_form_simplified_template').id

        with Form(self.env[action_1['res_model']].with_context(action_1['context']), view=view_id) as wizard:
            project_action_1 = wizard.save().action_create_project_from_so()
        project_1 = self.env['project.project'].browse(project_action_1['context']['default_project_id'])
        self.assertFalse(project_1.task_ids, "Project should not have tasks when created without template.")
        self.assertEqual(
            project_1.reinvoiced_sale_order_id,
            sale_order_1,
            "Project should be linked to the sale order."
        )
        self.assertEqual(
            project_1.name,
            '%s - %s - %s' % (sale_order_1.name, self.partner.name, self.product_consumable.name),
            "Project name should be 'SO ref - Customer Name - Product Name'",
        )

        sale_order_2 = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [Command.create({'product_id': self.product_consumable.id})],
        })
        sale_order_2.action_confirm()
        action_2 = sale_order_2.action_create_project()
        with Form(self.env[action_2['res_model']].with_context(action_2['context']), view=view_id) as wizard:
            wizard.template_id = template_project
            project_action_2 = wizard.save().action_create_project_from_so()
        project_2 = self.env['project.project'].browse(project_action_2['context']['default_project_id'])
        self.assertEqual(project_2.task_count, 1, "Project should have 1 task copied from the template.")
        self.assertEqual(
            project_2.reinvoiced_sale_order_id,
            sale_order_2,
            "Project should be linked to the sale order."
        )
        self.assertEqual(
            project_2.name,
            '%s - %s - %s' % (sale_order_2.name, self.partner.name, template_project.name),
            "Project name should be 'SO ref - Customer Name - Template Name'",
        )

    def test_task_sol_default_after_removing_so_from_project(self):
        """
        Steps:
        1. Create two project templates.
        2. Create two service products, each linked to one of the templates.
        3. Create a Sale Order with these two products and confirm it.
        4. Verify that two projects are created from the SO, each linked to its SOL.
        5. Remove the SO and SOL from the second project.
        6. Create a task in the second project **without context**, should not link any SOL.
        7. Create a task in the second project **with context** (from SO action), should pick the original SOL.
        """
        template_1, template_2 = self.env['project.project'].create([
            {'name': 'Project Template 1', 'is_template': True},
            {'name': 'Project Template 2', 'is_template': True},
        ])
        product_1, product_2 = self.env['product.product'].create([
            {
                'name': 'Product with Project Template 1',
                'type': 'service',
                'invoice_policy': 'order',
                'service_tracking': 'project_only',
                'project_template_id': template_1.id,
            },
            {
                'name': 'Product with Project Template 2',
                'type': 'service',
                'invoice_policy': 'order',
                'service_tracking': 'project_only',
                'project_template_id': template_2.id,
            },
        ])
        so = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [
                Command.create({
                    'product_id': product_1.id,
                    'product_uom_qty': 1,
                }),
                Command.create({
                    'product_id': product_2.id,
                    'product_uom_qty': 1,
                }),
            ],
        })
        so.action_confirm()
        projects = self.env['project.project'].search([('sale_line_id', 'in', so.order_line.ids)])
        self.assertEqual(len(projects), 2, "Two projects should be created from the SO")
        project2 = projects[1]
        sol2 = project2.sale_line_id
        self.assertTrue(sol2, "Second project should have a SOL linked")

        project2.write({'sale_order_id': False, 'sale_line_id': False})

        task_no_context = self.env['project.task'].create({
            'name': 'Task without context',
            'project_id': project2.id,
        })
        self.assertFalse(task_no_context.sale_line_id, "Task without context should not have SOL")

        task_with_context = self.env['project.task'].with_context(
            from_sale_order_action=True,
            default_sale_order_id=so.id,
            active_id=project2.id,
        ).create({'name': 'Task with context', 'project_id': project2.id})
        self.assertEqual(
            task_with_context.sale_line_id, sol2,
            "Task with context should pick the original SOL even if removed from project"
        )

    def test_enable_milestones_settings_of_project_on_so_confirmation(self):
        self.product_service_delivered_milestone.service_tracking = 'project_only'
        so = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [
                Command.create({'product_id': self.product_order_service4.id, 'sequence': 1}),  # service_tracking: 'project_only', not based on project template, invoice policy: order
                Command.create({'product_id': self.product_service_delivered_milestone.id, 'sequence': 2}),  # service_tracking: 'project_only', not based on project template, invoice policy: milestones
            ],
        })
        so.action_confirm()
        self.assertEqual(len(so.project_ids), 1, 'One project should be generated and linked to the SO.')
        self.assertTrue(
            so.project_ids.allow_milestones,
            'The generated project should have the "Allow Milestones" setting enabled, as one of the products has invoice policy based on milestones.',
        )

    def test_sale_order_lines_associated_sale_orders_of_parent_and_child_partners(self):
        """
        Test Case Steps:
        1. Create a child partner linked to the parent partner.
        2. Create sale orders for both the parent and child partners.
        3. Confirm both sale orders.
        4. Set the parent partner on the project and fetch the sale order lines.
        5. Verify that child partner's sale order lines are returned.
        6. Set the child partner on the project and fetch the sale order lines.
        7. Verify parent partner's sale order lines are returned.
        """
        child_partner = self.env['res.partner'].create({
            'name': 'Child Partner',
            'parent_id': self.partner.id,
        })
        sale_orders = sale_order_1, sale_order_2 = self.env['sale.order'].create([
            {
                'partner_id': self.partner.id,
                'order_line': [
                    Command.create({
                        'product_id': self.product_order_service1.id,
                        'product_uom_qty': 10,
                    })
                ]
            },
            {
                'partner_id': child_partner.id,
                'order_line': [
                    Command.create({
                        'product_id': self.product_order_service2.id,
                        'product_uom_qty': 5,
                    })
                ]
            }
        ])
        sale_orders.action_confirm()

        self.project_global.partner_id = self.partner.id
        domain = self.project_global._domain_sale_line_id()
        evaluated_domain = safe_eval(str(domain), {'partner_id': self.project_global.partner_id.id})
        sale_order_lines = self.env['sale.order.line'].search(evaluated_domain)
        self.assertIn(sale_order_2.order_line, sale_order_lines, "Expected sale order lines of child partner")

        self.project_global.partner_id = child_partner.id
        domain = self.project_global._domain_sale_line_id()
        evaluated_domain = safe_eval(str(domain), {'partner_id': self.project_global.partner_id.id})
        sale_order_lines = self.env['sale.order.line'].search(evaluated_domain)
        self.assertIn(sale_order_1.order_line, sale_order_lines, "Expected sale order lines of parent partner")

    def test_sale_order_creation_without_service_product_for_project(self):
        """Test that a sale order is created for a project using a non-service product"""
        self.project_global.partner_id = self.partner
        action_dict = self.project_global.with_context(
            create_for_project_id=self.project_global.id,
            default_project_id=self.project_global.id,
            default_partner_id=self.partner.id
        ).action_view_sos()

        self.product_milestone.type = 'consu'
        sale_order = self.env['sale.order'].with_context(action_dict['context']).create({
            'order_line': [Command.create({
                'product_id': self.product_milestone.id,
                'product_uom_qty': 1,
            })],
        })

        self.assertEqual(sale_order.project_id, self.project_global)
        self.assertEqual(sale_order.partner_id, self.partner)
        self.assertFalse(self.project_global.sale_line_id)
        self.assertEqual(self.project_global.reinvoiced_sale_order_id, sale_order)

    def test_allocated_hours_manual_delivery_service(self):
        """
        Test that allocated_hours match the quantity ordered on creation
        when the service product has 'delivered_manual' service policy.
        """
        self.product_service_delivered_manual.service_tracking = 'task_in_project'
        so = self.env['sale.order'].create({'partner_id': self.partner.id})
        sol = self.env['sale.order.line'].create({
            'order_id': so.id,
            'product_id': self.product_service_delivered_manual.id,
            'product_uom_qty': 10,
        })
        so.action_confirm()
        self.assertEqual(sol.task_id.allocated_hours, 10, "The allocated hours should be 10.")

    def test_quotation_with_zero_unit_project_service(self):
        """
        Test checking that a project doesn't get created on order when ordering 0 units of the corresponding
         product service if it is optional. If the unit is increased to 1, a project should be created.
        """
        sale_order_with_option = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_a.id,
                    'product_uom_qty': 1,
                }),
                Command.create({
                    'display_type': 'line_section',
                    'name': "Optional products",
                    'is_optional': True,
                }),
                Command.create({
                    'product_id': self.product_order_service4.id,
                    'product_uom_qty': 0,
                }),
            ],
        })
        optional_product_line = sale_order_with_option.order_line.filtered(lambda line: not line.display_type and line._is_line_optional())
        sale_order_with_option.action_confirm()
        self.assertFalse(optional_product_line.project_id)
        optional_product_line.write({'product_uom_qty': 1})
        self.assertEqual(optional_product_line.project_id.sale_order_id, sale_order_with_option)

    def test_subtask_inherits_sale_line_from_template(self):
        """Test that subtasks created from project template inherit sale_line_id from parent task."""

        project_template = self.env['project.project'].create({
            'name': 'Project Template with Subtasks',
        })
        parent_task_template = self.env['project.task'].create({
            'name': 'Parent Task Template',
            'project_id': project_template.id,
        })
        self.env['project.task'].create([
            {
                'name': 'Subtask Template 1',
                'parent_id': parent_task_template.id,
                'project_id': project_template.id,
            },
            {
                'name': 'Subtask Template 2',
                'parent_id': parent_task_template.id,
                'project_id': project_template.id,
            }
        ])

        service_product = self.env['product.product'].create({
            'name': 'Service with Project Template',
            'standard_price': 20,
            'list_price': 40,
            'type': 'service',
            'invoice_policy': 'delivery',
            'uom_id': self.uom_hour.id,
            'service_tracking': 'task_in_project',
            'project_id': False,
            'project_template_id': project_template.id,
        })

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': service_product.id,
            'product_uom_qty': 1,
        })
        sale_order.action_confirm()

        created_project = sale_order_line.project_id
        self.assertTrue(created_project, "A new project should have been created")

        created_tasks = created_project.task_ids
        parent_task = created_tasks.filtered(lambda t: not t.parent_id)
        subtasks = created_tasks.filtered(lambda t: t.parent_id)

        self.assertEqual(len(subtasks), 2, "Should have exactly two subtasks from template")
        self.assertEqual(parent_task.sale_line_id, sale_order_line, "Parent task should have sale_line_id set")

        for subtask in subtasks:
            self.assertEqual(subtask.sale_line_id, sale_order_line, "Subtask '%s' should inherit sale_line_id from parent task" % subtask.name)

    def test_section_sale_line_from_template_has_no_task(self):
        default_task = self.env['project.task'].create({
            'name': 'Task',
            'project_id': self.project_global.id
        })
        sale_order = self.env['sale.order'].with_context(default_task_id=default_task.id).create({
            'partner_id': self.partner.id,
        })

        quotation_template = self.env['sale.order.template'].create({
            'name': 'Test quotation with section',
        })
        quotation_template.write({
            'sale_order_template_line_ids': [
                Command.set(
                    self.env['sale.order.template.line'].create([{
                        'name': 'section 1',
                        'sale_order_template_id': quotation_template.id,
                        'display_type': 'line_section',
                    }]).ids
                )
            ]
        })

        sale_order.with_context(default_task_id=default_task.id).write({
            'sale_order_template_id': quotation_template.id,
        })
        sale_order.with_context(default_task_id=default_task.id)._onchange_sale_order_template_id()
        self.assertFalse(sale_order.order_line.mapped('task_id'), "SOL should have no related tasks, because it is a section")

    def test_aal_category_report_and_billable_type_sale_project(self):
        """ This test ensures that aal are generated with the correct billable type and category report. """
        lines = self.env['account.analytic.line'].create([{
            'account_id': self.project_global.account_id.id,
            'name': 'other revenue',
            'amount': 500,
            'unit_amount': 1,
        }, {
            'account_id': self.project_global.account_id.id,
            'name': 'other cost',
            'amount': -500,
            'unit_amount': 1,
        }])
        self.assertEqual(lines[0].category_report, 'revenues')
        self.assertEqual(lines[0].billable_type, '11_other_revenues')
        self.assertEqual(lines[1].category_report, 'costs')
        self.assertEqual(lines[1].billable_type, '30_other_costs')

        vendor_bill = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'invoice_date': fields.Date.today(),
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [Command.create({
                'quantity': 1,
                'price_unit': 10,
                'analytic_distribution': {self.project_global.account_id.id: 100},
            })],
        })
        vendor_bill.action_post()
        line_vendor_bill = self.env['account.analytic.line'].search([('account_id', '=', self.project_global.account_id.id), ('category', '=', 'vendor_bill')])
        self.assertEqual(line_vendor_bill.category_report, 'costs')
        self.assertEqual(line_vendor_bill.billable_type, '12_vendor_bill')

    def test_aal_billable_type_service_revenue_per_policy(self):
        products = {
            '01_revenues_fixed': self.product_service_ordered_prepaid,
            '05_revenues_milestones': self.product_service_delivered_milestone,
            '07_revenues_manual': self.product_service_delivered_manual,
        }
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({'product_id': product.id}) for product in products.values()],
        })
        vals = {
            'account_id': self.project_global.account_id.id,
            'name': 'revenue',
            'amount': 100,
            'unit_amount': 1,
        }
        from_product = self.env['account.analytic.line'].create([
            {**vals, 'product_id': product.id} for product in products.values()
        ])
        from_so_line = self.env['account.analytic.line'].create([
            {**vals, 'so_line': so_line.id} for so_line in sale_order.order_line
        ])
        self.assertEqual(from_product.mapped('billable_type'), list(products))
        self.assertEqual(
            from_so_line.mapped('billable_type'), list(products),
            "The invoicing policy of the service decides, whether the line carries the product or the sales order item",
        )

    def test_aal_billable_type_materials(self):
        line = self.env['account.analytic.line'].create({
            'account_id': self.project_global.account_id.id,
            'name': 'materials',
            'amount': 500,
            'unit_amount': 1,
            'product_id': self.product_consumable.id,
        })
        self.assertEqual(line.billable_type, '19_materials', "Revenue on a goods product should be reported as materials")
        self.assertEqual(line.category_report, 'revenues')

    def test_compute_project_required(self):
        """
            Ensure a Sales Order doesn't require a project when any order line
            already handles project/task creation.
        """
        # CASE A: single task_global_project -> project_required should be True
        sale_order = self.env['sale.order'].create({'partner_id': self.partner.id})
        self.product_order_service2.project_id = False
        self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_order_service2.id,
            'product_uom_qty': 1,
        })
        self.assertTrue(sale_order.project_required, "Project required on SO if line has service tracking task and no project is set")

        # CASE B: task_global_project + project_only → project_required = False
        sale_order_1 = self.env['sale.order'].create({'partner_id': self.partner.id})
        self.env['sale.order.line'].create([
            {
                'order_id': sale_order_1.id,
                'product_id': self.product_order_service2.id,
                'product_uom_qty': 2,
            },
            {
                'order_id': sale_order_1.id,
                'product_id': self.product_order_service4.id,
                'product_uom_qty': 4,
            }
        ])
        self.assertFalse(sale_order_1.project_required, "Project should not be required on SO if line has service tracking project")

        # CASE C: task_global_project but product already has project -> project_required should be False
        project = self.env['project.project'].create({'name': 'Product Project'})
        self.product_order_service2.project_id = project.id

        sale_order = self.env['sale.order'].create({'partner_id': self.partner.id})
        self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_order_service2.id,
            'product_uom_qty': 1,
        })
        self.assertFalse(sale_order.project_required, "Project should not be required on SO if product in orderline already has project")

    def test_so_with_create_on_order_nothing_milestone_products(self):
        """
        Check whether a milestone is linked with the sale order.
        Steps:
          - Create a sale order
          - Use a delivered milestone product
          - Confirm the sale order
          - Check the milestone is created and linked
        """
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'project_id': self.project_global.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_service_delivered_milestone.id,
                    'product_uom_qty': 1,
                }),
            ],
        })

        sale_order.action_confirm()

        self.assertEqual(
            sale_order.milestone_count, 1,
            "There should be a milestone linked to the sale order line."
        )

    def test_project_and_task_linked_to_draft_sol(self):
        """
        This test purpose is to ensure that the user is able to link a So/sol in draft state to projects and tasks.
        """
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'partner_invoice_id': self.partner.id,
            'partner_shipping_id': self.partner.id,
        })
        so_line_order_no_task = self.env['sale.order.line'].create({
            'product_id': self.product_order_service1.id,
            'product_uom_qty': 10,
            'order_id': sale_order.id,
        })
        task = self.env['project.task'].create({
            'name': 'Task',
            'project_id': self.project_global.id,
            'sale_line_id': so_line_order_no_task.id,
        })
        self.assertEqual(task.sale_line_id, so_line_order_no_task)
        self.project_global.sale_line_id = so_line_order_no_task.id
        self.assertEqual(self.project_global.sale_line_id, so_line_order_no_task)

    def test_sale_order_amount_total_linked_so_batch(self):
        """ Test that sale_order_amount_total is computed correctly in batch
            for projects with linked SOs whose lines have no project_id.
        """
        project_2 = self.env['project.project'].create({
            'name': 'Project Test',
            'account_id': self.analytic_account.id,
            'allow_billable': True,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'project_id': self.project_global.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_order_service1.id,
                    'product_uom_qty': 2,
                    'price_unit': 50.0,
                }),
                Command.create({
                    'product_id': self.product_order_service2.id,
                    'product_uom_qty': 1,
                    'price_unit': 40.0,
                    'project_id': project_2.id,
                }),
            ],
        })
        sale_order.action_confirm()

        # Batch compute (len > 1)
        projects = self.project_global | project_2

        self.assertEqual(
            projects.mapped('sale_order_amount_total'),
            [sale_order.amount_total, sale_order.amount_total],
            "Both projects must include the SO total as each is linked to at least one order line.",
        )

    def test_task_deadline_from_so_delivery_date(self):
        """Test that the task deadline is set from the SO delivery date when the product is tracked by task."""
        task_template_with_no_deadline = self.task_template.copy()
        self.task_template.date_deadline = fields.Date.add(fields.Date.context_today(self), days=5)

        product_1, product_2, product_3 = self.env['product.product'].create([{
            'name': 'Test product 1 - task template with deadline',
            'type': 'service',
            'service_tracking': 'task_global_project',
            'project_id': self.project_global.id,
            'task_template_id': self.task_template.id,
            'service_policy': 'ordered_prepaid',
        }, {
            'name': 'Test product 2 - no task template',
            'type': 'service',
            'service_tracking': 'task_global_project',
            'project_id': self.project_global.id,
            'service_policy': 'ordered_prepaid',
        }, {
            'name': 'Test product 3 - task template without deadline',
            'type': 'service',
            'service_tracking': 'task_global_project',
            'project_id': self.project_global.id,
            'task_template_id': task_template_with_no_deadline.id,
            'service_policy': 'ordered_prepaid',
        }])

        so = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'commitment_date': fields.Date.to_string(fields.Date.add(fields.Date.context_today(self), days=10)),
        })
        task_template_with_deadline, task_without_template, task_template_without_deadline = self.env['sale.order.line'].create([
            {'order_id': so.id, 'product_id': product_1.id},  # template with deadline
            {'order_id': so.id, 'product_id': product_2.id},  # no template
            {'order_id': so.id, 'product_id': product_3.id},  # template no deadline
        ])
        so.action_confirm()

        # Case 1: Template HAS deadline → must NOT be overridden by SO delivery date
        self.assertNotEqual(
            task_template_with_deadline.task_id.date_deadline.date(),
            so.commitment_date.date(),
            "Task with template deadline should NOT be overridden by SO delivery date",
        )

        # Case 2: No template → deadline must equal SO delivery date
        self.assertTrue(task_without_template.task_id.date_deadline, "Task Deadline should be set")
        self.assertEqual(
            task_without_template.task_id.date_deadline.date(),
            so.commitment_date.date(),
            "Task without template should get SO delivery date as deadline",
        )

        # Case 3: Template NO deadline → deadline must equal SO delivery date
        self.assertTrue(task_template_without_deadline.task_id.date_deadline)
        self.assertEqual(
            task_template_without_deadline.task_id.date_deadline.date(),
            so.commitment_date.date(),
            "Task template with no deadline should get SO delivery date as deadline",
        )

        # Case 4: No SO delivery date → deadline must be empty
        so_no_date = self.env['sale.order'].create({'partner_id': self.partner.id})
        sol_no_date = self.env['sale.order.line'].create(
            {'order_id': so_no_date.id, 'product_id': product_2.id, 'sequence': 1}
        )
        so_no_date.action_confirm()
        self.assertFalse(
            sol_no_date.task_id.date_deadline,
            "Task deadline should be empty when SO has no delivery date",
        )

    def test_project_deadline_from_so_delivery_date(self):
        """Test that the project deadline is set from the SO delivery date."""
        project_template_without_deadline = self.project_template.copy({'is_template': True})
        self.project_template.write({
            'is_template': True,
            'date_start': fields.Date.context_today(self),
            'date': fields.Date.add(fields.Date.context_today(self), days=5),
        })

        product_1, product_2, product_3 = self.env['product.product'].create([{
            'name': 'Test product 1 - no project template',
            'type': 'service',
            'service_tracking': 'project_only',
        }, {
            'name': 'Test product 2 - project template with deadline',
            'type': 'service',
            'service_tracking': 'project_only',
            'project_template_id': self.project_template.id,
        }, {
            'name': 'Test product 3 - project template without deadline',
            'type': 'service',
            'service_tracking': 'project_only',
            'project_template_id': project_template_without_deadline.id,
        }])

        so = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'commitment_date': fields.Date.add(fields.Date.context_today(self), days=10),
        })

        project_with_no_template, project_with_planned_date, project_without_planned_date = self.env['sale.order.line'].create([
            {'order_id': so.id, 'product_id': product_1.id},  # no template
            {'order_id': so.id, 'product_id': product_2.id},  # template with deadline
            {'order_id': so.id, 'product_id': product_3.id},  # template no deadline
        ])
        so.action_confirm()

        # Case 1: No template → inherit SO delivery date
        self.assertTrue(project_with_no_template.project_id.date, "Project deadline should be set")
        self.assertTrue(project_with_no_template.project_id.date_start, "Project start date should be set")
        self.assertEqual(
            project_with_no_template.project_id.date,
            so.commitment_date.date(),
            "Project without template should inherit SO delivery date",
        )

        # Case 2: Template HAS deadline → must NOT be overridden
        self.assertEqual(
            project_with_planned_date.project_id.date,
            self.project_template.date,
            "Project template deadline should not be overridden",
        )

        # Case 3: Template NO deadline → inherit SO delivery date
        self.assertTrue(project_without_planned_date.project_id.date)
        self.assertEqual(
            project_without_planned_date.project_id.date,
            so.commitment_date.date(),
            "Project template without deadline should inherit SO delivery date",
        )

        # Case 4: No SO delivery date → keep empty
        so_no_date = self.env['sale.order'].create({'partner_id': self.partner.id})
        sol_no_date = self.env['sale.order.line'].create({
            'order_id': so_no_date.id,
            'product_id': product_1.id,
        })
        so_no_date.action_confirm()

        self.assertFalse(sol_no_date.project_id.date, "Project deadline should be empty when SO has no delivery date")
        self.assertFalse(sol_no_date.project_id.date_start, "Project start date should be empty when SO has no delivery date")

    def test_project_deadline_from_so_delivery_date_via_wizard(self):
        """Test that the project deadline is set from the SO delivery date when project is created via wizard."""

        project_template_without_dates = self.project_template.copy()
        self.project_template.write({'date_start': fields.Date.context_today(self), 'date': fields.Date.add(fields.Date.context_today(self), days=5)})

        so = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'commitment_date': fields.Date.add(fields.Date.context_today(self), days=10),
            'order_line': [
                Command.create({'product_id': self.product_order_service1.id}),
            ],
        })
        so.action_confirm()

        action = so.action_create_project()
        view_id = self.env.ref('sale_project.sale_project_view_form_simplified_template').id

        # # Case 1: No template → project deadline = SO delivery date
        with Form(self.env[action['res_model']].with_context(action['context']), view=view_id) as wizard:
            project_action = wizard.save().action_create_project_from_so()
        project_no_template = self.env['project.project'].browse(project_action['context']['default_project_id'])

        self.assertTrue(project_no_template.date, "Project deadline should be set")
        self.assertTrue(project_no_template.date_start, "Project start date should be set")
        self.assertEqual(
            project_no_template.date,
            so.commitment_date.date(),
            "Project without template should get SO delivery date as deadline",
        )

        # Case 2: Template WITH dates → do not override, shift relative to today
        with Form(self.env[action['res_model']].with_context(action['context']), view=view_id) as wizard:
            wizard.template_id = self.project_template
            project_action = wizard.save().action_create_project_from_so()
        project_with_template = self.env['project.project'].browse(project_action['context']['default_project_id'])

        self.assertNotEqual(
            project_with_template.date,
            so.commitment_date.date(),
            "Project with template dates should NOT be overridden by SO delivery date",
        )

        # Case 3: Template WITHOUT dates → project deadline = SO delivery date
        with Form(self.env[action['res_model']].with_context(action['context']), view=view_id) as wizard:
            wizard.template_id = project_template_without_dates
            project_action = wizard.save().action_create_project_from_so()
        project_template_no_dates = self.env['project.project'].browse(project_action['context']['default_project_id'])

        self.assertTrue(project_template_no_dates.date, "Project deadline should be set")
        self.assertTrue(project_template_no_dates.date_start, "Project start date should be set")
        self.assertEqual(
            project_template_no_dates.date,
            so.commitment_date.date(),
            "Project template without dates should get SO delivery date as deadline",
        )

        # Case 4: No SO delivery date → deadline empty
        so_no_date = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [
                Command.create({'product_id': self.product_order_service1.id}),
            ],
        })

        so_no_date.action_confirm()
        action_no_date = so_no_date.action_create_project()
        with Form(self.env[action_no_date['res_model']].with_context(action_no_date['context']), view=view_id) as wizard:
            project_action = wizard.save().action_create_project_from_so()
        project_no_date = self.env['project.project'].browse(project_action['context']['default_project_id'])

        self.assertFalse(project_no_date.date, "Project deadline should be empty when SO has no delivery date")
        self.assertFalse(project_no_date.date_start, "Project start date should be empty when SO has no delivery date")

    def test_project_deadline_from_so_delivery_date_via_project_field(self):
        """Test that the project deadline is set from the SO delivery date
        when project is linked directly via the Project field on the SO form."""

        so = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'commitment_date': fields.Date.add(fields.Date.context_today(self), days=10),
            'project_id': self.project_global.id,
        })
        so.action_confirm()

        self.assertTrue(so.project_id.date, "Project deadline should be set on SO confirmation")
        self.assertTrue(so.project_id.date_start, "Project start date should be set on SO confirmation")
        self.assertEqual(so.project_id.date, so.commitment_date.date(), "Project deadline should equal SO delivery date")
