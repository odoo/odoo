# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests import tagged

from .common import TestCommonSaleTimesheet


@tagged('-at_install', 'post_install')
class TestSoLineDeterminedInTimesheet(TestCommonSaleTimesheet):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_company_b()
        cls.so = cls._create_confirmed_so()

    def test_sol_determined_when_project_is_task_rate(self):
        """ Test the sol give to the timesheet when the pricing type in the project is task rate

            Test Case:
            =========
            1) Create Task in project with pricing_type='task_rate',
            2) Compute the SOL for the task and check if we have the one containing the prepaid service product,
            3) Create timesheet and check if the SOL in this timesheet is the one in the task,
            4) Since the remaining hours of the prepaid service is equals to 0 hour,
                when we create a new task, the SOL in this one should be equal to False
            5) Change the SOL in the task and see if the SOL in the timesheet also changes.
        """
        # 1) Create Task in project with pricing_type='task_rate'
        task = self.env['project.task'].create({
            'name': 'Task',
            'project_id': self.project_task_rate.id,
        })

        # 2) Compute the SOL for the task and check if we have the one containing the prepaid service product
        # task._compute_sale_line()
        self.assertEqual(task.sale_line_id, self.so.order_line[-1], "The SOL in the task should be the one containing the prepaid service product.")
        self.assertTrue(all(sol.qty_delivered == 0 for sol in self.so.order_line), "The quantity delivered should be equal to 0 because we have no timesheet for each SOL containing in the SO.")

        # 3) Create timesheet and check if the SOL in this timesheet is the one in the task
        timesheet = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'unit_amount': 2,
            'employee_id': self.employee_manager.id,
            'project_id': self.project_task_rate.id,
            'task_id': task.id,
        })
        self.assertEqual(timesheet.so_line, task.sale_line_id, "The SOL in the timesheet should be the same than the one in the task.")
        self.assertEqual(self.so.order_line[-1].qty_delivered, 2, "The quantity delivered should be equal to 2.")
        self.assertEqual(task.remaining_hours_so, 0, "The remaining hours on the SOL containing the prepaid service product should be equals to 0.")

        # 4) Since the remaining hours of the prepaid service product is equals to 0 hour, when we create a new task, the SOL in this one should be equals to False
        task2 = self.env['project.task'].create({
            'name': 'Task 2',
            'project_id': self.project_task_rate.id,
        })
        self.assertFalse(task2.sale_line_id, "The SOL in this task should be equal to False")

        # 5) Change the SOL in the task and see if the SOL in the timesheet also changes.
        task.update({'sale_line_id': self.so.order_line[0].id})
        self.assertEqual(timesheet.so_line, task.sale_line_id, "The SOL in the timesheet should also change and be the same than the one in the task.")

    def test_sol_determined_when_project_is_project_rate(self):
        """ Test the sol give to the timesheet when the pricing type in the project is project rate

            Test Case:
            =========
            1) Define a SO and SOL in the project,
            2) Create task and check if the SOL is the one defined in the project,
            3) Create timesheet in the task and check if the SOL in the timesheet is the one in the task,
            4) Change the SOL in the task and check if the SOL in the timesheet has also changed.
        """
        # 1) Define a SO and SOL in the project
        self.project_project_rate = self.project_task_rate.copy({
            'name': 'Project with pricing_type="project_rate"',
            'sale_line_id': self.so.order_line[0].id,
        })

        # 2) Create task and check if the SOL is the one defined in the project
        task = self.env['project.task'].create({
            'name': 'Task',
            'project_id': self.project_project_rate.id,
        })
        self.assertEqual(task.sale_line_id, self.so.order_line[0], "The SOL in the task should be the one containing the prepaid service product.")
        self.assertTrue(all(sol.qty_delivered == 0 for sol in self.so.order_line), "The quantity delivered should be equal to 0 because we have no timesheet for each SOL containing in the SO.")

        # 3) Create timesheet in the task and check if the SOL in the timesheet is the one in the task
        timesheet = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'unit_amount': 1,
            'employee_id': self.employee_manager.id,
            'project_id': self.project_project_rate.id,
            'task_id': task.id,
        })
        self.assertTrue(timesheet.so_line == task.sale_line_id == self.so.order_line[0], "The SOL in the timesheet should be the same than the one in the task.")
        self.assertEqual(self.so.order_line[0].qty_delivered, 1, "The quantity delivered should be equal to 1.")

        # 4) Change the SOL in the task and check if the SOL in the timesheet has also changed
        task.update({'sale_line_id': self.so.order_line[1].id})
        self.assertTrue(timesheet.so_line == task.sale_line_id == self.so.order_line[1], "The SOL in the timesheet should also change and be the same than the one in the task.")

    def test_sol_determined_when_project_is_employee_rate(self):
        """ Test the sol give to the timesheet when the pricing type in the project is employee rate

            Test Case:
            =========
            1) Define a SO, SOL mapping for an employee in the project,
            2) Create task and check if the SOL is the one defined in the project,
            3) Create timesheet in the task and check if the SOL in the timesheet is the one in the task,
            4) Create timesheet in the task for the employee defined in the mapping and check if the SOL in this timesheet is the one defined in the mapping,
            5) Change the SOL in the task and check if only the SOL in the timesheet which does not concerne about the mapping changes,
            6) Change the SOL in the mapping and check if the timesheet conserne by the mapping has its SOL has been changed too.
        """
        # 1) Define a SO, SOL and mapping for an employee in the project,
        self.project_employee_rate = self.project_task_rate.copy({
            'name': 'Project with pricing_type="employee_rate"',
            'sale_line_id': self.so.order_line[0].id,
            'sale_line_employee_ids': [(0, 0, {
                'employee_id': self.employee_user.id,
                'sale_line_id': self.so.order_line[1].id,
            })]
        })
        mapping = self.project_employee_rate.sale_line_employee_ids

        # 2) Create task and check if the SOL is the one defined in the project,
        task = self.env['project.task'].create({
            'name': 'Task',
            'project_id': self.project_employee_rate.id,
        })
        self.assertEqual(task.sale_line_id, self.so.order_line[0], "The SOL in the task should be the one containing the prepaid service product.")
        self.assertTrue(all(sol.qty_delivered == 0 for sol in self.so.order_line), "The quantity delivered should be equal to 0 because we have no timesheet for each SOL containing in the SO.")

        # 3) Create timesheet in the task and check if the SOL in the timesheet is the one in the task,
        timesheet = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'unit_amount': 1,
            'auto_account_id': self.analytic_account_sale.id,
            'employee_id': self.employee_manager.id,
            'project_id': self.project_employee_rate.id,
            'task_id': task.id,
        })
        self.assertTrue(timesheet.so_line == task.sale_line_id == self.so.order_line[0], "The SOL in the timesheet should be the same than the one in the task.")
        self.assertEqual(self.so.order_line[0].qty_delivered, 1, "The quantity delivered should be equal to 1 for all SOLs in the SO.")

        # 4) Create timesheet in the task for the employee defined in the mapping and check if the SOL in this timesheet is the one defined in the # mapping,
        employee_user_timesheet = timesheet.copy({
            'name': 'Test Line Employee User',
            'employee_id': self.employee_user.id,
            'unit_amount': 2,
        })
        employee_user_timesheet._compute_so_line()
        self.assertTrue(employee_user_timesheet.so_line == self.project_employee_rate.sale_line_employee_ids[0].sale_line_id == self.so.order_line[1], "The SOL in the timesheet should be the one defined in the mapping for the employee user.")
        self.assertEqual(self.so.order_line[1].qty_delivered, 2, "The quantity delivered for this SOL should be equal to 2 hours.")

        # 5) Change the SOL in the task and check if only the SOL in the timesheet which does not concerne about the mapping changes,
        task.update({'sale_line_id': self.so.order_line[2].id})
        self.assertTrue(timesheet.so_line == task.sale_line_id == self.so.order_line[2], "The SOL in the timesheet should also change and be the same than the one in the task.")
        self.assertNotEqual(timesheet.so_line, employee_user_timesheet.so_line, "The SOL in the timesheet done by the employee user should not be the same than the one in the other timesheet in the task.")

        # 6) Change the SOL in the mapping and check if the timesheet conserne by the mapping has its SOL has been changed too.
        mapping.update({'sale_line_id': self.so.order_line[-1].id})
        self.assertTrue(employee_user_timesheet.so_line == mapping.sale_line_id == self.so.order_line[-1], "The SOL in the timesheet done by the employee user should be the one defined in the mapping.")
        self.assertNotEqual(timesheet.so_line, employee_user_timesheet.so_line, "The other timesheet should not have the SOL defined in the mapping.")

    def test_no_so_line_if_project_non_billable(self):
        """ Test if the timesheet created in task in non billable project does not have a SOL

            Test Case:
            =========
            1) Create task in a non billable project,
            2) Check if there is no SOL in task,
            3) Create timesheet in the task and check if it does not contain any SOL.
            4) Create a timesheet in the project without any task set for this timesheet.
            5) Check the timesheet has no SOL too since the project is non billable.
        """
        # 1) Create task in a non billable project,
        task = self.env['project.task'].create({
            'name': 'Test Task',
            'project_id': self.project_non_billable.id,
            'partner_id': self.partner_a.id,
        })
        # 2) Check if there is no SOL in task,
        self.assertFalse(task.sale_line_id, 'No SOL should be linked in this task because the project is non billable.')

        # 3) Create timesheet in the task and check if it does not contain any SOL.
        timesheet = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'unit_amount': 1,
            'employee_id': self.employee_manager.id,
            'project_id': task.project_id.id,
            'task_id': task.id,
        })
        self.assertFalse(timesheet.so_line, 'No SOL should be linked in this timesheet because the project is non billable.')

        # 4) Create a timesheet in the project without any task set for this timesheet.
        timesheet1 = self.env['account.analytic.line'].create({
            'name': 'Test Line 1',
            'unit_amount': 1,
            'project_id': task.project_id.id,
            'employee_id': self.employee_manager.id,
        })
        # 5) Check the timesheet has no SOL too since the project is non billable.
        self.assertFalse(timesheet1.so_line, 'This Timesheet is not billable since it has no task set and the project linked is not billable')

    def test_tranfer_project(self):
        """ Test if the SOL in timesheet is erased if the task of this timesheet changes the project
            from a billable project to a non billable project

            Test Case:
            =========
            1) Create task in project_task_rate,
            2) Check if the task has the SOL which contain the prepaid service product,
            3) Create timesheet in this task,
            4) Check if the timesheet contains the same SOL than the task,
            5) Move the task in a non billable project,
            6) Check if the task and timesheet has no SOL.
        """
        # 1) Create task in project_task_rate,
        task = self.env['project.task'].create({
            'name': 'Test Task',
            'project_id': self.project_task_rate.id,
        })

        # 2) Check if the task has the SOL which contain the prepaid service product,
        self.assertEqual(task.sale_line_id, self.so.order_line[-1], 'The SOL with prepaid service product should be linked to the task.')

        # 3) Create timesheet in this task,
        timesheet = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'unit_amount': 1,
            'employee_id': self.employee_manager.id,
            'project_id': task.project_id.id,
            'task_id': task.id,
        })

        # 4) Check if the timesheet contains the same SOL than the task,
        self.assertEqual(timesheet.so_line, task.sale_line_id, 'The timesheet should have the same SOL than the task.')

        # 5) Move the task in a non billable project,
        task.write({'project_id': self.project_non_billable.id})

        # 6) Check if the task and timesheet has no SOL.
        self.assertFalse(timesheet.so_line, 'No SOL should be linked to the timesheet because the project is non billable')

    def test_update_sol_when_modifying_employee_mapping(self):
        """
        Test the update of Sale Order Line (SOL) when modifying the employee/SOL mapping.

        Test Steps:
        ===========
        1. Create a billable project with a partner and a Sale Order Line (SOL).
        2. Create a task and make it non-billable by removing the SOL.
        3. Add timesheets for employee A on the task.
        4. Open the project form view → Invoicing tab → Add employee B to the employee/SOL mapping.
        5. Verify if the timesheets for employee A are billable based on the updated mapping.
        """

        project = self.project_task_rate.copy({
            'name': 'Project with Employee Rate Pricing',
            'sale_line_id': self.so.order_line[1].id,
        })

        task = self.env['project.task'].create({
            'name': 'Sample Task',
            'project_id': project.id,
            'sale_line_id': False,
        })

        timesheet = self.env['account.analytic.line'].create({
            'name': 'Sample Timesheet Entry',
            'unit_amount': 1,
            'employee_id': self.employee_manager.id,
            'project_id': project.id,
            'task_id': task.id,
        })

        # Add the SOL mapping for Employee User
        project.write({
            'sale_line_employee_ids': [Command.create({
                'employee_id': self.employee_user.id,
                'sale_line_id': self.so.order_line[0].id,
            })],
        })

        # Ensure the sale order line is correctly set before updating mapping
        self.assertFalse(task.sale_line_id, "Task should not associated with SOL.")
        self.assertFalse(timesheet.so_line, "Timesheet should not associated with SO line.")

        # Update mapping for Employee Manager
        project.write({
            'sale_line_employee_ids': [Command.create({
                'employee_id': self.employee_manager.id,
                'sale_line_id': self.so.order_line[0].id,
            })],
        })

        self.assertFalse(timesheet.so_line, "Timesheet should be linked to the correct Sale Order Line after mapping update.")
        self.assertFalse(task.sale_line_id, "Task should still not have a SOL set.")

    def test_sol_determined_with_multi_company_and_billing_rate(self):
        """ Test the sol give to the timesheet when the pricing type in the project is employee rate

            Test Case:
            =========
            1) Create an employee related to the user for each company,
            2) Define a SO, with 3 SOL creating tasks in a new billable project,
            3) Check that the default SOL linked to a newly created timesheet is the first one in the list aswell as the default for the project,
            4) Create SOL mapping between the other SOL and each employee,
            5) Check that depending on which company is activated, new timesheets linked to the project assign the correct SOL to the user.
        """
        # 1) Create an employee related to the user for each company

        comp1 = self.company_data.get('company')
        comp2 = self.company_data_2.get('company')

        self.env.user.with_company(comp1).action_create_employee()
        e1 = self.env.user.with_company(comp1).employee_id
        self.env.user.with_company(comp2).action_create_employee()
        e2 = self.env.user.with_company(comp2).employee_id

        # 2) Define a SO, with 3 SOL creating tasks in a new billable project

        so = self.env['sale.order'].create({
            'partner_id': self.partner_b.id,
            'partner_invoice_id': self.partner_b.id,
            'partner_shipping_id': self.partner_b.id,
        })

        so_lines = self.env['sale.order.line'].create([{
            'order_id': so.id,
            'product_id': self.product_delivery_timesheet3.id,
            'product_uom_qty': 1,
        }, {
            'order_id': so.id,
            'product_id': self.product_delivery_timesheet3.id,
            'product_uom_qty': 1,
        }, {
            'order_id': so.id,
            'product_id': self.product_delivery_timesheet3.id,
            'product_uom_qty': 1,
        }])

        so.action_confirm()

        # 3) Check that the default SOL linked to a newly created timesheet is the first one in the list aswell as the default for the project

        timesheet = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'unit_amount': 1,
            'auto_account_id': self.analytic_account_sale.id,
            'project_id': so_lines[0].project_id.id,
        })
        self.assertTrue(timesheet.so_line == timesheet.project_id.sale_line_id == so_lines[0])

        # 4) Create SOL mapping between the other SOL and each employee

        mapping = self.env['project.sale.line.employee.map'].create([{
            'project_id': so_lines[0].project_id.id,
            'employee_id': e1.id,
            'sale_line_id': so_lines[2].id

        }, {
            'project_id': so_lines[0].project_id.id,
            'employee_id': e2.id,
            'sale_line_id': so_lines[1].id
        }])
        so_lines[0].project_id.sale_line_employee_ids = mapping

        # 5) Check that depending on which company is activated, new timesheets linked to the project assign the correct SOL to the user.

        timesheet = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'unit_amount': 1,
            'auto_account_id': self.analytic_account_sale.id,
            'project_id': so_lines[0].project_id.id,
        })
        self.assertEqual(timesheet.so_line.id, so_lines[2].id)

        timesheet = self.env['account.analytic.line'].sudo().with_company(comp2).create({
            'name': 'Test Line',
            'unit_amount': 1,
            'auto_account_id': self.analytic_account_sale.id,
            'project_id': so_lines[0].project_id.id,
        })
        self.assertEqual(timesheet.so_line.id, so_lines[1].id)
