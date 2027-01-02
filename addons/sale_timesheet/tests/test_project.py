# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

from odoo import Command
from .common import TestCommonSaleTimesheet
from odoo.tests import tagged, Form
from odoo.tools.safe_eval import expr_eval


@tagged('post_install', '-at_install')
class TestProject(TestCommonSaleTimesheet):

    _test_user_groups = None  # FIXME list needed groups

    def setUp(self):
        super().setUp()
        self.project_global.write({
            'sale_line_id': self.so.order_line[0].id,
        })

    def test_fetch_sale_order_items(self):
        """ Test _fetch_sale_order_items and _get_sale_order_items methods
            This test will check we have the SOLs linked to the project and its tasks.
            Test Case:
            =========
            1) No SOLs and SO should be found on a non billable project
            2) Sol linked to the project should be fetched
            3) SOL linked to the project and its task should be fetched
            4) Add a employee mapping and check the SOL of this mapping is fetched with the others.
            5) remove the SOL linked to the project and check the SOL linked to the task is fetched
            6) Add an additional domain in the tasks to check if we can fetch with an additional filter
                for instance, only the SOLs linked to the folded tasks.
            7) Set allàw_billable=False and check no SOL is found since the project is not billable.
        """
        self.assertFalse(self.project_non_billable._fetch_sale_order_items())
        self.assertFalse(self.project_non_billable._get_sale_order_items())
        self.assertFalse(self.project_non_billable._get_sale_orders())

        sale_item = self.so.order_line[0]
        self.env.invalidate_all()
        expected_task_sale_order_items = self.project_global.tasks.sale_line_id
        expected_sale_order_items = sale_item | expected_task_sale_order_items
        self.assertEqual(self.project_global._fetch_sale_order_items(), expected_sale_order_items)
        self.assertEqual(self.project_global._get_sale_order_items(), expected_sale_order_items)
        self.assertEqual(self.project_global._get_sale_orders(), self.so)

        task = self.env['project.task'].create({
            'name': 'Task with SOL',
            'project_id': self.project_global.id,
            'sale_line_id': self.so.order_line[1].id,
        })

        self.assertEqual(task.project_id, self.project_global)
        self.assertEqual(task.sale_line_id, self.so.order_line[1])
        self.assertEqual(task.sale_order_id, self.so)
        sale_lines = self.project_global._get_sale_order_items()
        self.assertEqual(sale_lines, task.sale_line_id + self.project_global.sale_line_id, 'The Sales Order Items found should be the one linked to the project and the one of project task.')
        self.assertEqual(self.project_global._get_sale_orders(), self.so, 'The Sales Order fetched should be the one of the both sale_lines fetched.')

        employee_mapping = self.env['project.sale.line.employee.map'].create({
            'project_id': self.project_global.id,
            'employee_id': self.employee_user.id,
            'sale_line_id': self.so.order_line[-1].id,
        })
        expected_sale_order_items |= employee_mapping.sale_line_id
        self.assertEqual(self.project_global._get_sale_order_items(), expected_sale_order_items)
        self.assertEqual(self.project_global._get_sale_orders(), expected_sale_order_items.order_id)

        self.project_global.write({
            'sale_line_id': False,
        })
        self.env.invalidate_all()
        expected_task_sale_order_items |= task.sale_line_id
        self.assertEqual(self.project_global._get_sale_order_items(), expected_task_sale_order_items | employee_mapping.sale_line_id)
        self.assertEqual(self.project_global._get_sale_orders(), self.so)

        new_stage = self.env['project.task.type'].create({
            'name': 'New',
            'sequence': 1,
            'project_ids': [Command.set(self.project_global.ids)],
        })
        done_stage = self.env['project.task.type'].create({
            'name': 'Done',
            'sequence': 2,
            'project_ids': [Command.set(self.project_global.ids)],
            'fold': True,
        })
        task.write({
            'stage_id': done_stage.id,
        })
        self.env.flush_all()
        self.assertEqual(self.project_global._fetch_sale_order_items({'project.task': [('stage_id.fold', '=', False)]}), employee_mapping.sale_line_id)
        self.assertEqual(self.project_global._fetch_sale_order_items({'project.task': [('stage_id.fold', '=', True)]}), task.sale_line_id | employee_mapping.sale_line_id)

        task2 = self.env['project.task'].create({
            'name': 'Task 2',
            'project_id': self.project_global.id,
            'sale_line_id': sale_item.id,
            'stage_id': new_stage.id,
        })

        self.assertEqual(self.project_global._fetch_sale_order_items({'project.task': [('stage_id.fold', '=', False)]}), task2.sale_line_id | employee_mapping.sale_line_id)
        self.assertEqual(self.project_global._fetch_sale_order_items({'project.task': [('stage_id.fold', '=', True)]}), task.sale_line_id | employee_mapping.sale_line_id)

        self.project_global.allow_billable = False
        self.assertFalse(self.project_global._get_sale_order_items())
        self.assertFalse(self.project_global._get_sale_orders())

    def test_compute_cost_in_employee_mappings(self):
        self.assertFalse(self.project_global.sale_line_employee_ids)
        employee_mapping = self.env['project.sale.line.employee.map'] \
            .with_context(default_project_id=self.project_global.id) \
            .create({
                'employee_id': self.employee_manager.id,
                'sale_line_id': self.project_global.sale_line_id.id,
            })
        self.assertFalse(employee_mapping.is_cost_changed)
        self.assertEqual(employee_mapping.cost, self.employee_manager.hourly_cost)

        employee_mapping.cost = 5
        self.assertTrue(employee_mapping.is_cost_changed)
        self.assertEqual(employee_mapping.cost, 5)

        self.employee_manager.hourly_cost = 80
        self.assertTrue(employee_mapping.is_cost_changed)
        self.assertEqual(employee_mapping.cost, 5)

        employee_mapping.employee_id = self.employee_user
        self.assertTrue(employee_mapping.is_cost_changed)
        self.assertEqual(employee_mapping.cost, 5)

        employee_mapping.cost = self.employee_user.hourly_cost
        employee_mapping.employee_id = self.employee_company_B
        self.assertEqual(employee_mapping.cost, self.employee_company_B.hourly_cost)

    def test_employee_mapping_cost_with_hourly_cost_versions(self):
        """ Unless its cost is manually changed, an employee mapping shows the current
            cost of the employee and the timesheets use the cost of the employee on
            their date. A manually changed cost is used for all the timesheets.
        """
        employee = self.employee_without_sales_access
        employee.version_id.date_version = '2024-01-01'
        employee.hourly_cost = 10.0
        employee.create_version({'date_version': '2025-01-01', 'hourly_cost': 20.0})
        self.project_global.date_start = '2024-06-01'
        employee_mapping = self.env['project.sale.line.employee.map'].create({
            'project_id': self.project_global.id,
            'employee_id': employee.id,
            'sale_line_id': self.project_global.sale_line_id.id,
        })
        self.assertEqual(self.project_global.pricing_type, 'employee_rate')
        self.assertRecordValues(employee_mapping, [{'cost': 20.0, 'is_cost_changed': False}])

        timesheets = self.env['account.analytic.line'].with_user(self.user_employee_without_sales_access).create([{
            'name': '/',
            'project_id': self.project_global.id,
            'unit_amount': 1,
            'date': timesheet_date,
        } for timesheet_date in ('2024-06-01', '2025-06-01')])
        self.assertRecordValues(timesheets, [{'amount': -10.0}, {'amount': -20.0}])

        employee_mapping.cost = 50.0
        self.assertTrue(employee_mapping.is_cost_changed)
        timesheets.with_user(self.user_employee_without_sales_access).write({'unit_amount': 2})
        self.assertRecordValues(timesheets, [{'amount': -100.0}, {'amount': -100.0}])

    def test_analytic_account_balance(self):
        """
            1) Add new billable project
            2) Add Employee/SOL mapping in the project
            3) Add Task and Timesheet with the same user
            4) Assert analytic_account_balance is calculated
        """
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_b.id,
        })
        sale_line = self.env['sale.order.line'].create({
            'name': self.product_delivery_timesheet1.name,
            'product_id': self.product_delivery_timesheet1.id,
            'product_uom_qty': 1,
            'price_unit': self.product_delivery_timesheet1.list_price,
            'order_id': sale_order.id,
        })

        unit_amount = 6
        expected_analytic_account_balance = -50 * unit_amount
        self.project_global.write({
            'sale_line_id': sale_line.id,
            'sale_line_employee_ids': [
                Command.create({
                    'employee_id': self.employee_user.id,
                    'sale_line_id': sale_line.id,
                    'cost': 50,
                }),
            ],
        })
        self.assertFalse(self.project_global.analytic_account_balance)

        self.env['project.task'].create({
            'name': 'task A',
            'project_id': self.project_global.id,
            'allocated_hours': 10,
            'timesheet_ids': [
                Command.create({
                    'name': '/',
                    'employee_id': self.employee_user.id,
                    'unit_amount': unit_amount,
                }),
            ],
        })

        self.project_global.invalidate_recordset()
        self.project_global.account_id.invalidate_recordset()
        self.assertEqual(self.project_global.analytic_account_balance, expected_analytic_account_balance)

    def test_open_product_form_with_default_service_policy(self):
        form = Form(self.env['product.product'].with_context(
            default_type='service',
            default_service_policy='delivered_timesheet',
        ))
        self.assertEqual('delivered_timesheet', form.service_policy)

    def test_open_product_form_with_default_uom_id(self):
        """ Test default product uom fallback when product is not service type """
        uom_dozen = self.env.ref('uom.product_uom_dozen')
        product_form = Form(self.env['product.product'].with_context(
            default_uom_id=uom_dozen.id,
        ))
        self.assertEqual(uom_dozen, product_form.uom_id, "Default uom should be Dozen")
        product_form.type = 'service'
        product_form.service_policy = 'delivered_timesheet'
        uom_hour = self.env.ref('uom.product_uom_hour')
        self.assertEqual(
            uom_hour,
            product_form.uom_id,
            "Uom should be updated to Hour for service_type=`timesheet` product"
        )
        product_form.type = 'consu'
        self.assertEqual(
            uom_dozen,
            product_form.uom_id,
            "Uom should be updated to Dozen for `Goods` type product"
        )

    def test_duplicate_project_allocated_hours(self):
        self.project_global.allocated_hours = 10
        self.assertEqual(self.project_global.copy().allocated_hours, 10)

    def test_project_creation_timesheet_account_companies(self):
        project_template = self.env['project.project'].create({
            'name': 'Project template',
            'is_template': True,
            'company_id': False,
            'allow_timesheets': True,
            'allow_billable': True,
        })

        self.partner_b.company_id = self.company

        wizard = self.env['project.template.create.wizard'].create({
            'template_id': project_template.id,
            'name': 'New Project from Template',
            'partner_id': self.partner_b.id,
        })
        new_project = wizard._create_project_from_template()

        self.assertEqual(new_project.company_id, self.partner_b.company_id)

    def test_sale_lines_returned_for_parent_and_child_partner(self):
        """
        Test that sale order lines are correctly retrieved when the parent or child partner is set on the project.
        Steps:
        1. Set a child partner as a delivery contact under a parent partner
        2. Create a sale order for each partner with a service product.
        3. Confirm both sale orders.
        4. Assign the parent partner to the project.
        5. Verify that child partner's sale order lines are returned.
        6. Assign the child partner to the project.
        7. Verify parent partner's sale order lines are returned.
        """
        self.partner.write({
            'type': 'delivery',
            'parent_id': self.partner_b.id
        })
        sale_orders = sale_order_1, sale_order_2 = self.env['sale.order'].create([
            {
                'partner_id': self.partner_b.id,
                'order_line': [
                    Command.create({
                        'product_id': self.product_order_timesheet1.id,
                        'product_uom_qty': 10,
                    })
                ]
            },
            {
                'partner_id': self.partner.id,
                'order_line': [
                    Command.create({
                        'product_id': self.product_order_timesheet2.id,
                        'product_uom_qty': 5,
                    })
                ]
            }
        ])
        sale_orders.action_confirm()

        self.project_global.partner_id = self.partner_b.id
        domain = self.project_global.sale_line_employee_ids._domain_sale_line_id()
        evaluated_domain = expr_eval(re.sub(r'\bpartner_id\b', str(self.project_global.partner_id.id), repr(domain)))
        sale_order_lines = self.env['sale.order.line'].search(evaluated_domain)
        self.assertIn(sale_order_2.order_line, sale_order_lines, "Expected sale order lines of child partner")

        self.project_global.partner_id = self.partner.id
        domain = self.project_global.sale_line_employee_ids._domain_sale_line_id()
        evaluated_domain = expr_eval(re.sub(r'\bpartner_id\b', str(self.project_global.partner_id.id), repr(domain)))
        sale_order_lines = self.env['sale.order.line'].search(evaluated_domain)
        self.assertIn(sale_order_1.order_line, sale_order_lines, "Expected sale order lines of parent partner")
