# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

from odoo import Command
from odoo.fields import Date, Domain
from odoo.tools import float_is_zero
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.addons.sale_timesheet.tests.common import TestCommonSaleTimesheet
from odoo.tests import Form, tagged, new_test_user

@tagged('-at_install', 'post_install')
class TestSaleTimesheet(TestCommonSaleTimesheet):
    """ This test suite provide tests for the 3 main flows of selling services:
            - Selling services based on ordered quantities
            - Selling timesheet based on delivered quantities
            - Selling milestones, based on manual delivered quantities
        For that, we check the task/project created, the invoiced amounts, the delivered
        quantities changes,  ...
    """
    _test_user_groups = None  # FIXME list needed groups

    def test_compute_commercial_partner(self):
        """Ensure user without project access can compute commercial partner without AccessError.
            Steps:
                1. Create a commercial partner and a sub-partner.
                2. Create a project assigned to the sub-partner and a task under that project. Link both to a timesheet.
                3. Create a restricted user with no access to the Project module but with Timesheet Administrator access.
                4. Compute the commercial partner as the restricted user and verify it's derived from the project partner.
                5. Set the task partner, recompute, and verify the commercial partner updates accordingly.
        """
        commercial_partner = self.env['res.partner'].create({'name': 'Commercial Partner'})
        sub_partner = self.env['res.partner'].create({'name': 'Sub Partner', 'parent_id': commercial_partner.id})
        project = self.env['project.project'].create({
            'name': 'Test Project',
            'partner_id': sub_partner.id,
            'privacy_visibility': 'followers',
            'task_ids': [Command.create({'name': 'Test Task'})]
        })
        timesheet = self.env['account.analytic.line'].create({
            'name': 'Test Timesheet',
            'project_id': project.id,
            'task_id': project.task_ids[0].id,
            'employee_id': self.employee_user.id,
        })
        timesheet_manager_no_project_user = new_test_user(self.env, login='no_project_user', groups='hr_timesheet.group_timesheet_manager')

        timesheet.with_user(timesheet_manager_no_project_user)._compute_commercial_partner()
        self.assertEqual(
            timesheet.commercial_partner_id,
            commercial_partner,
            "The commercial partner should match the partner linked to the project."
        )
        project.task_ids[0].partner_id = sub_partner.id
        timesheet.with_user(timesheet_manager_no_project_user)._compute_commercial_partner()
        self.assertEqual(
            timesheet.commercial_partner_id,
            commercial_partner,
            "The commercial partner should match the partner linked to the task."
        )

    def test_timesheet_order(self):
        """ Test timesheet invoicing with 'invoice on order' timetracked products
                1. create SO with 2 ordered product and confirm
                2. create invoice
                3. log timesheet
                4. add new SO line (ordered service)
                5. create new invoice
        """
        # create SO and confirm it
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
        })
        so_line_ordered_project_only = self.env['sale.order.line'].create({
            'product_id': self.product_order_timesheet4.id,
            'product_uom_qty': 10,
            'order_id': sale_order.id,
        })
        so_line_ordered_global_project = self.env['sale.order.line'].create({
            'product_id': self.product_order_timesheet2.id,
            'product_uom_qty': 50,
            'order_id': sale_order.id,
        })
        sale_order.action_confirm()
        task_serv2 = self.env['project.task'].search([('sale_line_id', '=', so_line_ordered_global_project.id)])
        project_serv1 = self.env['project.project'].search([('sale_line_id', '=', so_line_ordered_project_only.id)])

        self.assertEqual(sale_order.tasks_count, 1, "One task should have been created on SO confirmation")
        self.assertEqual(len(sale_order.project_ids), 2, "One project should have been created by the SO, when confirmed + the one from SO line 2 'task in global project'")
        self.assertEqual(sale_order.project_account_id, project_serv1.account_id, "The created project should be linked to the analytic account of the SO")

        # create invoice
        invoice1 = sale_order._create_invoices()[0]

        # let's log some timesheets (on the project created by so_line_ordered_project_only)
        timesheet1 = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task_serv2.project_id.id,
            'task_id': task_serv2.id,
            'unit_amount': 10.5,
            'employee_id': self.employee_user.id,
        })
        self.assertEqual(so_line_ordered_global_project.qty_delivered, 10.5, 'Timesheet directly on project does not increase delivered quantity on so line')
        self.assertEqual(sale_order.invoice_status, 'invoiced', 'Sale Timesheet: "invoice on order" timesheets should not modify the invoice_status of the so')
        self.assertEqual(timesheet1.billable_type, '02_billable_fixed', "Timesheets linked to SO line with ordered product shoulbe be billable fixed")
        self.assertFalse(timesheet1.reinvoice_move_id, "The timesheet1 should not be linked to the invoice, since we are in ordered quantity")

        timesheet2 = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task_serv2.project_id.id,
            'task_id': task_serv2.id,
            'unit_amount': 39.5,
            'employee_id': self.employee_user.id,
        })
        self.assertEqual(so_line_ordered_global_project.qty_delivered, 50, 'Sale Timesheet: timesheet does not increase delivered quantity on so line')
        self.assertEqual(sale_order.invoice_status, 'invoiced', 'Sale Timesheet: "invoice on order" timesheets should not modify the invoice_status of the so')
        self.assertEqual(timesheet2.billable_type, '02_billable_fixed', "Timesheets linked to SO line with ordered product shoulbe be billable fixed")
        self.assertFalse(timesheet2.reinvoice_move_id, "The timesheet should not be linked to the invoice, since we are in ordered quantity")

        timesheet3 = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task_serv2.project_id.id,
            'unit_amount': 10,
            'employee_id': self.employee_user.id,
        })
        self.assertEqual(so_line_ordered_project_only.qty_delivered, 0.0, 'Timesheet directly on project does not increase delivered quantity on so line')
        self.assertEqual(timesheet3.billable_type, '09_non_billable', "Timesheets without SO should be be 'non-billable'")
        self.assertFalse(timesheet3.reinvoice_move_id, "The timesheet should not be linked to the invoice, since we are in ordered quantity")

        # log timesheet on task in global project (higher than the initial ordrered qty)
        timesheet4 = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task_serv2.project_id.id,
            'task_id': task_serv2.id,
            'unit_amount': 5,
            'employee_id': self.employee_user.id,
        })
        self.assertEqual(sale_order.invoice_status, 'upselling', 'Sale Timesheet: "invoice on order" timesheets should not modify the invoice_status of the so')
        self.assertFalse(timesheet4.reinvoice_move_id, "The timesheet should not be linked to the invoice, since we are in ordered quantity")

        # add so line with produdct "create task in new project".
        so_line_ordered_task_in_project = self.env['sale.order.line'].create({
            'product_id': self.product_order_timesheet3.id,
            'product_uom_qty': 3,
            'order_id': sale_order.id,
        })

        self.assertEqual(sale_order.invoice_status, 'to invoice', 'Sale Timesheet: Adding a new service line (so line) should put the SO in "to invocie" state.')
        self.assertEqual(sale_order.tasks_count, 2, "Two tasks (1 per SO line) should have been created on SO confirmation")
        self.assertEqual(len(sale_order.project_ids), 2, "No new project should have been created by the SO, when selling 'new task in new project' product, since it reuse the one from 'project only'.")

        # get first invoice line of sale line linked to timesheet1
        invoice_line_1 = so_line_ordered_global_project.invoice_lines.filtered(lambda line: line.move_id == invoice1)

        self.assertEqual(so_line_ordered_global_project.product_uom_qty, invoice_line_1.quantity, "The invoice (ordered) quantity should not change when creating timesheet")

        # timesheet can be modified
        timesheet1.write({'unit_amount': 12})

        self.assertEqual(so_line_ordered_global_project.product_uom_qty, invoice_line_1.quantity, "The invoice (ordered) quantity should not change when modifying timesheet")

        # create second invoice
        invoice2 = sale_order._create_invoices()[0]

        self.assertEqual(len(sale_order.invoice_ids), 2, "A second invoice should have been created from the SO")
        self.assertTrue(float_is_zero(invoice2.amount_total - so_line_ordered_task_in_project.price_unit * 3, precision_digits=2), 'Sale: invoice generation on timesheets product is wrong')

        self.assertFalse(timesheet1.reinvoice_move_id, "The timesheet1 should not be linked to the invoice, since we are in ordered quantity")
        self.assertFalse(timesheet2.reinvoice_move_id, "The timesheet2 should not be linked to the invoice, since we are in ordered quantity")
        self.assertFalse(timesheet3.reinvoice_move_id, "The timesheet3 should not be linked to the invoice, since we are in ordered quantity")
        self.assertFalse(timesheet4.reinvoice_move_id, "The timesheet4 should not be linked to the invoice, since we are in ordered quantity")

        # validate the first invoice
        invoice1.action_post()

        self.assertEqual(so_line_ordered_global_project.product_uom_qty, invoice_line_1.quantity, "The invoice (ordered) quantity should not change when modifying timesheet")
        self.assertFalse(timesheet1.reinvoice_move_id, "The timesheet1 should not be linked to the invoice, since we are in ordered quantity")
        self.assertFalse(timesheet2.reinvoice_move_id, "The timesheet2 should not be linked to the invoice, since we are in ordered quantity")
        self.assertFalse(timesheet3.reinvoice_move_id, "The timesheet3 should not be linked to the invoice, since we are in ordered quantity")
        self.assertFalse(timesheet4.reinvoice_move_id, "The timesheet4 should not be linked to the invoice, since we are in ordered quantity")

        # timesheet can still be modified
        timesheet1.write({'unit_amount': 13})

    def test_timesheet_delivery(self):
        """ Test timesheet invoicing with 'invoice on delivery' timetracked products
                1. Create SO and confirm it
                2. log timesheet
                3. create invoice
                4. log other timesheet
                5. create a second invoice
                6. add new SO line (delivered service)
        """
        # create SO and confirm it
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
        })
        so_line_deliver_global_project = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_timesheet2.id,
            'product_uom_qty': 50,
            'order_id': sale_order.id,
        })
        so_line_deliver_task_project = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_timesheet3.id,
            'product_uom_qty': 20,
            'order_id': sale_order.id,
        })

        # confirm SO
        sale_order.action_confirm()
        task_serv1 = self.env['project.task'].search([('sale_line_id', '=', so_line_deliver_global_project.id)])
        task_serv2 = self.env['project.task'].search([('sale_line_id', '=', so_line_deliver_task_project.id)])
        project_serv2 = self.env['project.project'].search([('sale_line_id', '=', so_line_deliver_task_project.id)])

        self.assertEqual(task_serv1.project_id, self.project_global, "Sale Timesheet: task should be created in global project")
        self.assertTrue(task_serv1, "Sale Timesheet: on SO confirmation, a task should have been created in global project")
        self.assertTrue(task_serv2, "Sale Timesheet: on SO confirmation, a task should have been created in a new project")
        self.assertEqual(sale_order.invoice_status, 'no', 'Sale Timesheet: "invoice on delivery" should not need to be invoiced on so confirmation')
        self.assertEqual(sale_order.project_account_id, task_serv2.project_id.account_id, "SO should have create a project")
        self.assertEqual(sale_order.tasks_count, 2, "Two tasks (1 per SO line) should have been created on SO confirmation")
        self.assertEqual(len(sale_order.project_ids), 2, "One project should have been created by the SO, when confirmed + the one from SO line 1 'task in global project'")
        self.assertEqual(sale_order.project_account_id, project_serv2.account_id, "The created project should be linked to the analytic account of the SO")

        # let's log some timesheets
        timesheet1 = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task_serv1.project_id.id,  # global project
            'task_id': task_serv1.id,
            'unit_amount': 10.5,
            'employee_id': self.employee_manager.id,
        })
        self.assertEqual(so_line_deliver_global_project.invoice_status, 'to invoice', 'Sale Timesheet: "invoice on delivery" timesheets should set the so line in "to invoice" status when logged')
        self.assertEqual(so_line_deliver_task_project.invoice_status, 'no', 'Sale Timesheet: so line invoice status should not change when no timesheet linked to the line')
        self.assertEqual(sale_order.invoice_status, 'to invoice', 'Sale Timesheet: "invoice on delivery" timesheets should set the so in "to invoice" status when logged')
        self.assertEqual(timesheet1.billable_type, '04_billable_time', "Timesheets linked to SO line with delivered product shoulbe be billable time")
        self.assertFalse(timesheet1.reinvoice_move_id, "The timesheet1 should not be linked to the invoice yet")

        # invoice SO
        invoice1 = sale_order._create_invoices()
        self.assertTrue(float_is_zero(invoice1.amount_total - so_line_deliver_global_project.price_unit * 10.5, precision_digits=2), 'Sale: invoice generation on timesheets product is wrong')
        self.assertEqual(timesheet1.reinvoice_move_id, invoice1, "The timesheet1 should not be linked to the invoice 1, as we are in delivered quantity (even if invoice is in draft")
        with self.assertRaises(UserError):  # We can not modify timesheet linked to invoice (even draft ones)
            timesheet1.write({'unit_amount': 42})

        # log some timesheets again
        timesheet2 = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task_serv1.project_id.id,  # global project
            'task_id': task_serv1.id,
            'unit_amount': 39.5,
            'employee_id': self.employee_user.id,
        })
        self.assertEqual(so_line_deliver_global_project.invoice_status, 'to invoice', 'Sale Timesheet: "invoice on delivery" timesheets should set the so line in "to invoice" status when logged')
        self.assertEqual(so_line_deliver_task_project.invoice_status, 'no', 'Sale Timesheet: so line invoice status should not change when no timesheet linked to the line')
        self.assertEqual(sale_order.invoice_status, 'to invoice', 'Sale Timesheet: "invoice on delivery" timesheets should not modify the invoice_status of the so')
        self.assertEqual(timesheet2.billable_type, '04_billable_time', "Timesheets linked to SO line with delivered product shoulbe be billable time")
        self.assertFalse(timesheet2.reinvoice_move_id, "The timesheet2 should not be linked to the invoice yet")

        # create a second invoice
        invoice2 = sale_order._create_invoices()[0]
        self.assertEqual(len(sale_order.invoice_ids), 2, "A second invoice should have been created from the SO")
        self.assertEqual(so_line_deliver_global_project.invoice_status, 'invoiced', 'Sale Timesheet: "invoice on delivery" timesheets should set the so line in "to invoice" status when logged')
        self.assertEqual(sale_order.invoice_status, 'no', 'Sale Timesheet: "invoice on delivery" timesheets should be invoiced completely by now')
        self.assertEqual(timesheet2.reinvoice_move_id, invoice2, "The timesheet2 should not be linked to the invoice 2")
        with self.assertRaises(UserError):  # We can not modify timesheet linked to invoice (even draft ones)
            timesheet2.write({'unit_amount': 42})

        # add a line on SO
        so_line_deliver_only_project = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_timesheet4.id,
            'product_uom_qty': 5,
            'order_id': sale_order.id,
        })
        self.assertEqual(len(sale_order.project_ids), 2, "No new project should have been created by the SO, when selling 'project only' product, since it reuse the one from 'new task in new project'.")

        # let's log some timesheets on the project
        timesheet3 = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': project_serv2.id,
            'unit_amount': 7,
            'employee_id': self.employee_user.id,
        })
        self.assertTrue(float_is_zero(so_line_deliver_only_project.qty_delivered, precision_digits=2), "Timesheeting on project should not incremented the delivered quantity on the SO line")
        self.assertEqual(sale_order.invoice_status, 'to invoice', 'Sale Timesheet: "invoice on delivery" timesheets should have quantity to invoice')
        self.assertEqual(timesheet3.billable_type, '04_billable_time', "Timesheets with an amount > 0 should be 'billable time'")
        self.assertFalse(timesheet3.reinvoice_move_id, "The timesheet3 should not be linked to the invoice yet")

        # let's log some timesheets on the task (new task/new project)
        timesheet4 = self.env['account.analytic.line'].create({
            'name': 'Test Line 4',
            'project_id': task_serv2.project_id.id,
            'task_id': task_serv2.id,
            'unit_amount': 7,
            'employee_id': self.employee_user.id,
        })
        self.assertFalse(timesheet4.reinvoice_move_id, "The timesheet4 should not be linked to the invoice yet")

        # modify a non invoiced timesheet
        timesheet4.write({'unit_amount': 42})

        self.assertFalse(timesheet4.reinvoice_move_id, "The timesheet4 should not still be linked to the invoice")

        # validate the second invoice
        invoice2.action_post()

        self.assertEqual(timesheet1.reinvoice_move_id, invoice1, "The timesheet1 should not be linked to the invoice 1, even after validation")
        self.assertEqual(timesheet2.reinvoice_move_id, invoice2, "The timesheet2 should not be linked to the invoice 1, even after validation")
        self.assertFalse(timesheet3.reinvoice_move_id, "The timesheet3 should not be linked to the invoice, since we are in ordered quantity")
        self.assertFalse(timesheet4.reinvoice_move_id, "The timesheet4 should not be linked to the invoice, since we are in ordered quantity")

    def test_timesheet_manual(self):
        """ Test timesheet invoicing with 'invoice on delivery' timetracked products
        """
        # create SO and confirm it
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
        })
        so_line_manual_global_project = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_manual2.id,
            'product_uom_qty': 50,
            'order_id': sale_order.id,
        })
        so_line_manual_only_project = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_manual4.id,
            'product_uom_qty': 20,
            'order_id': sale_order.id,
        })

        # confirm SO
        sale_order.action_confirm()
        self.assertTrue(sale_order.project_ids, "Sales Order should have create a project")
        self.assertEqual(sale_order.invoice_status, 'no', 'Sale Timesheet: manually product should not need to be invoiced on so confirmation')

        project_serv2 = so_line_manual_only_project.project_id
        self.assertTrue(project_serv2, "A second project is created when selling 'project only' after SO confirmation.")
        self.assertEqual(sale_order.project_account_id, project_serv2.account_id, "The created project should be linked to the analytic account of the SO")

        # let's log some timesheets (on task and project)
        timesheet1 = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': self.project_global.id,  # global project
            'task_id': so_line_manual_global_project.task_id.id,
            'unit_amount': 6,
            'employee_id': self.employee_manager.id,
        })

        timesheet2 = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': self.project_global.id,  # global project
            'unit_amount': 3,
            'employee_id': self.employee_manager.id,
        })

        self.assertEqual(len(sale_order.project_ids), 2, "One project should have been created by the SO, when confirmed + the one coming from SO line 1 'task in global project'.")
        self.assertEqual(so_line_manual_global_project.task_id.sale_line_id, so_line_manual_global_project, "Task from a milestone product should be linked to its SO line too")
        self.assertEqual(timesheet1.billable_type, '08_billable_manual', "Milestone timesheet goes in billable manual category")
        self.assertTrue(float_is_zero(so_line_manual_global_project.qty_delivered, precision_digits=2), "Milestone Timesheeting should not incremented the delivered quantity on the SO line")
        self.assertEqual(so_line_manual_global_project.qty_to_invoice, 0.0, "Manual service should not be affected by timesheet on their created task.")
        self.assertEqual(so_line_manual_only_project.qty_to_invoice, 0.0, "Manual service should not be affected by timesheet on their created project.")
        self.assertEqual(sale_order.invoice_status, 'no', 'Sale Timesheet: "invoice on delivery" should not need to be invoiced on so confirmation')

        self.assertEqual(timesheet1.billable_type, '08_billable_manual', "Timesheets linked to SO line with ordered product shoulbe be billable fixed since it is a prepaid product.")
        self.assertEqual(timesheet2.billable_type, '09_non_billable', "Timesheets without SO should be be 'non-billable'")
        self.assertFalse(timesheet1.reinvoice_move_id, "The timesheet1 should not be linked to the invoice")
        self.assertFalse(timesheet2.reinvoice_move_id, "The timesheet2 should not be linked to the invoice")

        # invoice SO
        sale_order.order_line.write({'qty_delivered': 5})
        invoice1 = sale_order._create_invoices()

        for invoice_line in invoice1.invoice_line_ids:
            self.assertEqual(invoice_line.quantity, 5, "The invoiced quantity should be 5, as manually set on SO lines")

        self.assertFalse(timesheet1.reinvoice_move_id, "The timesheet1 should not be linked to the invoice, since timesheets are used for time tracking in milestone")
        self.assertFalse(timesheet2.reinvoice_move_id, "The timesheet2 should not be linked to the invoice, since timesheets are used for time tracking in milestone")

        # validate the invoice
        invoice1.action_post()

        self.assertFalse(timesheet1.reinvoice_move_id, "The timesheet1 should not be linked to the invoice, even after invoice validation")
        self.assertFalse(timesheet2.reinvoice_move_id, "The timesheet2 should not be linked to the invoice, even after invoice validation")

    def test_billable_type_of_project_billed_manually(self):
        """ A billable project whose billing type is 'manually' flags its timesheets as
            billable even when they have no sales order item set.
        """
        project = self.env['project.project'].create({
            'name': 'Training',
            'allow_timesheets': True,
            'allow_billable': True,
            'partner_id': self.partner_a.id,
        })
        self.assertEqual(project.billing_type, 'not_billable', "The default billing type is 'not_billable'")

        timesheet = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': project.id,
            'unit_amount': 3,
            'employee_id': self.employee_user.id,
        })
        self.assertFalse(timesheet.so_line)
        self.assertEqual(timesheet.billable_type, '09_non_billable')

        project.billing_type = 'manually'
        self.assertEqual(
            timesheet.billable_type, '08_billable_manual',
            "The timesheet should be billable manually even without any sales order item")

        project.allow_billable = False
        self.assertEqual(
            project.billing_type, 'not_billable',
            "A project which is not billable cannot be billed manually")
        self.assertEqual(timesheet.billable_type, '09_non_billable')

    def test_timesheet_invoice(self):
        """ Test to create invoices for the sale order with timesheets

            1) create sale order
            2) try to create an invoice for the timesheets 10 days before
            3) create invoice for the timesheets 6 days before
            4) create invoice for the timesheets 4 days before
            5) create invoice for the timesheets from today
        """
        today = Date.context_today(self.env.user)
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
        })
        # Section Line
        so_line_ordered_project_only = self.env['sale.order.line'].create({
            'name': "Section Name",
            'order_id': sale_order.id,
            'display_type': 'line_section',
        })
        so_line_deliver_global_project = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_timesheet2.id,
            'product_uom_qty': 50,
            'order_id': sale_order.id,
        })
        so_line_deliver_task_project = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_timesheet3.id,
            'product_uom_qty': 20,
            'order_id': sale_order.id,
        })
        so_line_deliver_timesheet = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_timesheet1.id,
            'product_uom_qty': 5,
            'order_id': sale_order.id,
        })

        # confirm SO
        sale_order.action_confirm()
        task_serv1 = self.env['project.task'].search([('sale_line_id', '=', so_line_deliver_global_project.id)])
        task_serv2 = self.env['project.task'].search([('sale_line_id', '=', so_line_deliver_task_project.id)])
        project_serv2 = self.env['project.project'].search([('sale_line_id', '=', so_line_deliver_task_project.id)])

        timesheet1 = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task_serv1.project_id.id,
            'task_id': task_serv1.id,
            'unit_amount': 10,
            'employee_id': self.employee_manager.id,
            'date': today - timedelta(days=6)
        })

        timesheet2 = self.env['account.analytic.line'].create({
            'name': 'Test Line 2',
            'project_id': task_serv1.project_id.id,
            'task_id': task_serv1.id,
            'unit_amount': 20,
            'employee_id': self.employee_manager.id,
            'date': today - timedelta(days=1)
        })

        timesheet3 = self.env['account.analytic.line'].create({
            'name': 'Test Line 3',
            'project_id': task_serv1.project_id.id,
            'task_id': task_serv1.id,
            'unit_amount': 10,
            'employee_id': self.employee_manager.id,
            'date': today - timedelta(days=5)
        })

        timesheet4 = self.env['account.analytic.line'].create({
            'name': 'Test Line 4',
            'project_id': task_serv2.project_id.id,
            'task_id': task_serv2.id,
            'unit_amount': 30,
            'employee_id': self.employee_manager.id
        })

        with self.assertRaises(AccessError, msg="The user should not have access to the SOL"):
            so_line_deliver_timesheet.with_user(self.user_employee_without_sales_access).fetch(['name'])

        # invalidate cache to make sure the SOL set on the timesheet is not in the cache since the user
        # should not be able to access on the SOL.
        self.env['sale.order.line'].invalidate_model()
        timesheet5 = self.env['account.analytic.line'].with_user(self.user_employee_without_sales_access).create({
            'name': 'Test Line 5',
            'project_id': task_serv2.project_id.id,
            'task_id': task_serv2.id,
            'unit_amount': 10,
            'employee_id': self.employee_without_sales_access.id,
            'so_line': so_line_deliver_timesheet.id,
        })

        self.assertEqual(so_line_deliver_global_project.invoice_status, 'to invoice')
        self.assertEqual(so_line_deliver_task_project.invoice_status, 'to invoice')
        self.assertEqual(sale_order.invoice_status, 'to invoice')

        # Context for sale.advance.payment.inv wizard
        self.context = {
            'active_model': 'sale.order',
            'active_ids': [sale_order.id],
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id
        }

        # invoice SO
        wizard = self.env['sale.advance.payment.inv'].with_context(self.context).create({
            'advance_payment_method': 'delivered',
            'date_start_invoice_timesheet': today - timedelta(days=16),
            'date_end_invoice_timesheet': today - timedelta(days=10)
        })

        self.assertTrue(wizard.invoicing_timesheet_enabled, 'The "date_start_invoice_timesheet" and "date_end_invoice_timesheet" field should be visible in the wizard because a product in sale order has service_policy to "Timesheet on Task"')

        with self.assertRaises(UserError):
            wizard.create_invoices()

        self.assertFalse(sale_order.invoice_ids, 'Normally, no invoice will be created because the timesheet logged is after the period defined in date_start_invoice_timesheet and date_end_invoice_timesheet field')

        wizard.write({
            'date_start_invoice_timesheet': today - timedelta(days=10),
            'date_end_invoice_timesheet': today - timedelta(days=6)
        })
        wizard.create_invoices()

        self.assertTrue(sale_order.invoice_ids, 'One invoice should be created because the timesheet logged is between the period defined in wizard')
        self.assertTrue(all(line.invoice_status == "to invoice" for line in sale_order.order_line if line.qty_delivered != line.qty_invoiced),
                        "All lines that still have some quantity to be invoiced should have an invoice status of 'to invoice', regardless if they were considered for previous invoicing, but didn't belong to the timesheet domain")

        invoice = sale_order.invoice_ids[0]
        self.assertEqual(so_line_deliver_global_project.qty_invoiced, timesheet1.unit_amount)

        # validate invoice
        invoice.action_post()

        wizard.write({
            'date_start_invoice_timesheet': today - timedelta(days=16),
            'date_end_invoice_timesheet': today - timedelta(days=4)
        })
        wizard.create_invoices()

        self.assertEqual(len(sale_order.invoice_ids), 2)
        invoice2 = sale_order.invoice_ids[-1]

        self.assertEqual(so_line_deliver_global_project.qty_invoiced, timesheet1.unit_amount + timesheet3.unit_amount, "The last invoice done should have the quantity of the timesheet 3, because the date this timesheet is the only one before the 'date_end_invoice_timesheet' field in the wizard.")

        wizard.write({
            'date_start_invoice_timesheet': today - timedelta(days=4),
            'date_end_invoice_timesheet': today
        })

        wizard.create_invoices()

        self.assertEqual(len(sale_order.invoice_ids), 3)
        invoice3 = sale_order.invoice_ids[-1]

        # Check if all timesheets have been invoiced
        self.assertEqual(so_line_deliver_global_project.qty_invoiced, timesheet1.unit_amount + timesheet2.unit_amount + timesheet3.unit_amount)
        self.assertTrue(so_line_deliver_task_project.invoice_lines)
        self.assertEqual(so_line_deliver_task_project.qty_invoiced, timesheet4.unit_amount)

    def test_transfert_project(self):
        """ Transfert task with timesheet to another project. """
        self.env.user.employee_ids = self.env['hr.employee'].create({'user_id': self.env.uid})
        Timesheet = self.env['account.analytic.line']
        Task = self.env['project.task']
        today = Date.context_today(self.env.user)

        task = Task.with_context(default_project_id=self.project_template.id).create({
            'name': 'first task',
            'partner_id': self.partner_b.id,
            'allocated_hours': 10,
            'sale_line_id': self.so.order_line[0].id
        })

        Timesheet.create({
            'project_id': self.project_template.id,
            'task_id': task.id,
            'name': 'my first timesheet',
            'unit_amount': 4,
        })

        timesheet_count1 = Timesheet.search_count([('project_id', '=', self.project_global.id)])
        timesheet_count2 = Timesheet.search_count([('project_id', '=', self.project_template.id)])
        self.assertEqual(timesheet_count1, 0, "No timesheet in project_global")
        self.assertEqual(timesheet_count2, 1, "One timesheet in project_template")
        self.assertEqual(len(task.timesheet_ids), 1, "The timesheet should be linked to task")

        # change project of task, non-validated timesheets will follow the project of task
        task.write({
            'project_id': self.project_global.id
        })

        timesheet_count1 = Timesheet.search_count([('project_id', '=', self.project_global.id)])
        timesheet_count2 = Timesheet.search_count([('project_id', '=', self.project_template.id)])
        self.assertEqual(timesheet_count1, 1, "One timesheet in project_global")
        self.assertEqual(timesheet_count2, 0, "No timesheet in project_template")
        self.assertEqual(len(task.timesheet_ids), 1, "The timesheet still should be linked to task")

        # Create an invoice
        context = {
            'active_model': 'sale.order',
            'active_ids': [self.so.id],
            'active_id': self.so.id,
            'default_journal_id': self.company_data['default_journal_sale'].id
        }
        wizard = self.env['sale.advance.payment.inv'].with_context(context).create({
            'advance_payment_method': 'delivered',
            'date_start_invoice_timesheet': today - timedelta(days=4),
            'date_end_invoice_timesheet': today,
        })
        wizard.create_invoices()

        Timesheet.create({
            'project_id': self.project_global.id,
            'task_id': task.id,
            'name': 'my second timesheet',
            'unit_amount': 6,
        })

        self.assertEqual(Timesheet.search_count([('project_id', '=', self.project_global.id)]), 2, "2 timesheets in project_global")

        # change project of task, only the timesheet not billed gets its project changed
        task.write({
            'project_id': self.project_template.id
        })

        timesheet_count1 = Timesheet.search_count([('project_id', '=', self.project_global.id)])
        timesheet_count2 = Timesheet.search_count([('project_id', '=', self.project_template.id)])
        self.assertEqual(timesheet_count1, 1, "One timesheet in project_global")
        self.assertEqual(timesheet_count2, 1, "One timesheet in project_template")
        self.assertEqual(len(task.timesheet_ids), 2, "The 2 timesheets still should be linked to task")

    def test_cancel_invoice_preserves_timesheet_sale_line(self):
        """After the task switches sale lines, cancelling the draft invoice must
        keep the timesheet and its delivered hours on the original line.
        """
        order = self._create_order_with_timesheet_lines(count=2)
        original_line, new_line = order.order_line
        timesheet = self._create_timesheet(original_line, Date.today(), 2)
        invoice = order._create_invoices()
        original_line.task_id.sale_line_id = new_line
        self.assertEqual(timesheet.so_line, original_line)
        invoice.button_cancel()
        self.assertEqual(timesheet.so_line, original_line)
        self.assertRecordValues(order.order_line, [
            {'qty_delivered': 2},
            {'qty_delivered': 0},
        ])

    def test_change_customer_and_SOL_after_invoiced_timesheet(self):
        sale_order1 = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
        })
        sale_order2 = self.env['sale.order'].create({
            'partner_id': self.partner_b.id,
            'partner_invoice_id': self.partner_b.id,
            'partner_shipping_id': self.partner_b.id,
        })
        so1_product_global_project_so_line = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_timesheet2.id,
            'product_uom_qty': 50,
            'order_id': sale_order1.id,
        })
        so2_product_global_project_so_line = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_timesheet2.id,
            'product_uom_qty': 20,
            'order_id': sale_order2.id,
        })

        sale_order1.action_confirm()
        sale_order2.action_confirm()

        task_so1 = self.env['project.task'].search([('sale_line_id', '=', so1_product_global_project_so_line.id)])
        task_so2 = self.env['project.task'].search([('sale_line_id', '=', so2_product_global_project_so_line.id)])

        self.assertEqual(self.partner_a, task_so1.partner_id, "The Customer of the first task should be equal to partner_a.")
        self.assertEqual(self.partner_b, task_so2.partner_id, "The Customer of the second task should be equal to partner_b.")
        self.assertEqual(sale_order1.partner_id, task_so1.partner_id, "The Customer of the first task should be equal to the Customer of the first Sales Order.")
        self.assertEqual(sale_order2.partner_id, task_so2.partner_id, "The Customer of the second task should be equal to the Customer of the second Sales Order.")

        task_so1_timesheet1 = self.env['account.analytic.line'].create({
            'name': 'Test Line1',
            'project_id': task_so1.project_id.id,
            'task_id': task_so1.id,
            'unit_amount': 5,
            'employee_id': self.employee_user.id,
        })

        invoice = sale_order1._create_invoices()
        invoice.action_post()

        self.assertEqual(self.partner_a, task_so1_timesheet1.partner_id, "The Task's Timesheet entry should have the same partner than on the task 1 and Sales Order 1.")

        task_so1_timesheet2 = self.env['account.analytic.line'].create({
            'name': 'Test Line2',
            'project_id': task_so1.project_id.id,
            'task_id': task_so1.id,
            'unit_amount': 3,
            'employee_id': self.employee_user.id,
        })

        task_so1.write({
            'partner_id': self.partner_b.id,
            'sale_line_id': so2_product_global_project_so_line.id,
        })

        self.assertEqual(self.partner_a, task_so1_timesheet1.partner_id, "The Task's first Timesheet entry should not have changed as it was already invoiced (its partner should still be partner_a).")
        self.assertEqual(self.partner_b, task_so1_timesheet2.partner_id, "The Task's second Timesheet entry should have its partner changed, as it was not invoiced and the Task's partner/customer changed.")
        self.assertEqual(so1_product_global_project_so_line, task_so1_timesheet1.so_line, "The Task's first Timesheet entry should not have changed as it was already invoiced (its so_line should still be equal to the first Sales Order line).")
        self.assertEqual(so2_product_global_project_so_line, task_so1_timesheet2.so_line, "The Task's second Timesheet entry should have it's so_line changed, as the Sales Order Item of the Task changed, and this entry was not invoiced.")

    def test_timesheet_upsell(self):
        """ Test timesheet upselling and email """

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
            'user_id': self.user_employee_company_B.id,
        })
        # create SO and confirm it
        uom_days = self.env.ref('uom.product_uom_day')
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_order_timesheet3.id,
            'product_uom_id': uom_days.id,
        })
        sale_order.action_confirm()
        task = sale_order_line.task_id

        # let's log some timesheets
        self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 8,
            'employee_id': self.employee_manager.id,
        })

        # 8 hours exceed the upsell threshold (90% of 1 day), the salesperson sells half a day more
        sale_order_line.product_uom_qty = 1.5
        sale_order._create_invoices()
        last_message_id = self.env['mail.message'].search([('model', '=', 'sale.order'), ('res_id', '=', sale_order.id)], limit=1).id or 0
        self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 5,
            'employee_id': self.employee_user.id,
        })

        self.assertEqual(sale_order.invoice_status, 'upselling', 'Sale Timesheet: "invoice on delivery" timesheets should not modify the invoice_status of the so')
        message_sent = self.env['mail.message'].search([
            ('id', '>', last_message_id),
            ('subject', 'like', 'To-Do'),
            ('model', '=', 'sale.order'),
            ('res_id', '=', sale_order.id),
        ])

        self.assertEqual(len(message_sent), 1, 'Sale Timesheet: An email should always be sent to the saleperson when the state of the sale order change to upselling')

        self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 5,
            'employee_id': self.employee_user.id,
        })

        message_sent = self.env['mail.message'].search([
            ('id', '>', last_message_id),
            ('subject', 'like', 'To-Do'),
            ('model', '=', 'sale.order'),
            ('res_id', '=', sale_order.id),
        ])
        self.assertEqual(len(message_sent), 1, 'Sale Timesheet: An email should only be sent to the saleperson when the state of the sale order change to upselling')

    def test_timesheet_upsell_copied_so(self):
        """ Test that copying a SO which had an upsell activity still create an upsell activity on the copy. """

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
            'user_id': self.user_employee_company_B.id,
        })
        # create SO and confirm it
        uom_days = self.env.ref('uom.product_uom_day')
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'product_id': self.product_order_timesheet3.id,
            'product_uom_id': uom_days.id,
        })
        sale_order.action_confirm()
        task = sale_order_line.task_id

        # let's log some timesheets
        self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 8,
            'employee_id': self.employee_manager.id,
        })

        # 8 hours exceed the upsell threshold (90% of 1 day), the salesperson sells half a day more
        sale_order_line.product_uom_qty = 1.5
        sale_order._create_invoices()
        last_message_id = self.env['mail.message'].search([('model', '=', 'sale.order'), ('res_id', '=', sale_order.id)], limit=1).id or 0
        self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 5,
            'employee_id': self.employee_user.id,
        })

        self.assertEqual(sale_order.invoice_status, 'upselling', 'Sale Timesheet: "invoice on delivery" timesheets should not modify the invoice_status of the so')
        message_sent = self.env['mail.message'].search([
            ('id', '>', last_message_id),
            ('subject', 'like', 'To-Do'),
            ('model', '=', 'sale.order'),
            ('res_id', '=', sale_order.id),
        ])

        self.assertEqual(len(message_sent), 1, 'Sale Timesheet: An email should always be sent to the saleperson when the state of the sale order change to upselling')

        self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 5,
            'employee_id': self.employee_user.id,
        })

        message_sent = self.env['mail.message'].search([
            ('id', '>', last_message_id),
            ('subject', 'like', 'To-Do'),
            ('model', '=', 'sale.order'),
            ('res_id', '=', sale_order.id),
        ])
        self.assertEqual(len(message_sent), 1, 'Sale Timesheet: An email should only be sent to the saleperson when the state of the sale order change to upselling')

        sale_order = sale_order.copy()
        sale_order.action_confirm()
        task = sale_order.order_line.task_id

        # let's log some timesheets
        self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 8,
            'employee_id': self.employee_manager.id,
        })

        sale_order._create_invoices()
        last_message_id = self.env['mail.message'].search([('model', '=', 'sale.order'), ('res_id', '=', sale_order.id)], limit=1).id or 0
        self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 5,
            'employee_id': self.employee_user.id,
        })

        self.assertEqual(sale_order.invoice_status, 'upselling', 'Sale Timesheet: "invoice on delivery" timesheets should not modify the invoice_status of the so')
        message_sent = self.env['mail.message'].search([
            ('id', '>', last_message_id),
            ('subject', 'like', 'To-Do'),
            ('model', '=', 'sale.order'),
            ('res_id', '=', sale_order.id),
        ])

        self.assertEqual(len(message_sent), 1, 'Sale Timesheet: An email should always be sent to the saleperson when the state of the sale order change to upselling')

        self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 5,
            'employee_id': self.employee_user.id,
        })

        message_sent = self.env['mail.message'].search([
            ('id', '>', last_message_id),
            ('subject', 'like', 'To-Do'),
            ('model', '=', 'sale.order'),
            ('res_id', '=', sale_order.id),
        ])
        self.assertEqual(len(message_sent), 1, 'Sale Timesheet: An email should only be sent to the saleperson when the state of the sale order change to upselling')

    def test_unlink_timesheet(self):
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
        })
        so_line = self.env['sale.order.line'].create({
            'name': self.product_delivery_timesheet2.name,
            'product_id': self.product_delivery_timesheet2.id,
            'product_uom_qty': 50,
            'price_unit': self.product_delivery_timesheet2.list_price,
            'order_id': sale_order.id,
        })
        sale_order.action_confirm()
        task = so_line.task_id

        # let's log some timesheets
        analytic_line = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 50,
            'employee_id': self.employee_manager.id,
        })

        move = sale_order._create_invoices()
        self.assertEqual(analytic_line.reinvoice_move_id, move, "The timesheet should be linked to move")

        move.with_context(check_move_validity=False).line_ids[0].unlink()
        self.assertFalse(analytic_line.reinvoice_move_id, "The timesheet should have been unlinked from move")

    def test_sale_order_with_multiple_project_templates(self):
        """Test when creating multiple projects for one sale order every project has its own allocated hours"""
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
        })

        project_template_1, project_template_2 = self.env['project.project'].create([
            {'name': 'Template 1'},
            {'name': 'Template 1'},
        ])

        product_1, product_2 = self.env['product.product'].create([
            {
                'name': "Service with template 1",
                'standard_price': 10,
                'list_price': 20,
                'type': 'service',
                'invoice_policy': 'order',
                'uom_id': self.uom_hour.id,
                'default_code': 'c1',
                'service_tracking': 'task_in_project',
                'project_id': False,  # will create a project,
                'project_template_id': project_template_1.id,
            }, {
                'name': "Service with template 2",
                'standard_price': 10,
                'list_price': 20,
                'type': 'service',
                'invoice_policy': 'order',
                'uom_id': self.uom_hour.id,
                'default_code': 'c2',
                'service_tracking': 'task_in_project',
                'project_id': False,  # will create a project,
                'project_template_id': project_template_2.id,
            },
        ])

        sale_order_line_template_1, sale_order_line_template_2 = self.env['sale.order.line'].create([
            {
                'order_id': sale_order.id,
                'name': product_1.name,
                'product_id': product_1.id,
                'product_uom_qty': 10,
                'price_unit': product_1.list_price,
            }, {
                'order_id': sale_order.id,
                'name': product_2.name,
                'product_id': product_2.id,
                'product_uom_qty': 5,
                'price_unit': product_2.list_price,
            },
        ])

        sale_order.action_confirm()
        self.assertEqual(10, sale_order_line_template_1.project_id.allocated_hours)
        self.assertEqual(5, sale_order_line_template_2.project_id.allocated_hours)

    def test_onchange_uom_service_product(self):
        uom_unit = self.env.ref('uom.product_uom_unit')
        uom_kg = self.env.ref('uom.product_uom_kgm')

        # Create product (consumable that will be switch to service)
        product_1 = self.env['product.template'].create([
            {
                'name': "Consumable to convert to service 1",
                'standard_price': 10,
            },
        ])
        product_2 = self.env['product.product'].create({
                'name': "Consumable to convert to service 2",
                'standard_price': 15,
        })

        # Initial uom should be unit
        self.assertEqual([product_1.uom_id.id, product_2.uom_id.id], [uom_unit.id]*2)
        products = [product_1, product_2] #perform the tests for both product and variants
        for product in products:
            # 1. product.template form: [uom: unit] --> change to service --> [uom: hour]
            with Form(product, view="sale_timesheet.view_product_timesheet_form") as product_form:
                product_form.type = 'service'
                product_form.service_policy = 'delivered_timesheet'
                self.assertEqual(product_form.uom_id.id, self.uom_hour.id)

            # 2. product.template form: [uom: kgm] --> change to service --> [uom: hour] --> change to consumable --> [uom: kgm]
            product.write({
                'type': 'consu',
                'uom_id': uom_kg.id,
            })
            with Form(product, view="sale_timesheet.view_product_timesheet_form") as product_form:
                product_form.type = 'service'
                product_form.service_policy = 'delivered_timesheet'
                self.assertEqual(product_form.uom_id.id, self.uom_hour.id)
                product_form.type = 'consu'
                self.assertEqual(product_form.uom_id.id, uom_kg.id)

    def test_allocated_hours_copy(self):
        """ This test ensures that the generated project's allocated_hours field is copied from the project template when it is set."""
        project_template = self.env['project.project'].create({
            'name': 'Template',
            'allocated_hours': 65,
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
            'project_template_id': project_template.id,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
        })
        sale_order_line = self.env['sale.order.line'].create({
            'order_id': sale_order.id,
            'name': product.name,
            'product_id': product.id,
            'product_uom_qty': 10,
            'price_unit': product.list_price,
        })
        project = sale_order_line._timesheet_create_project()
        self.assertTrue(
            project.allocated_hours == project_template.allocated_hours != sale_order_line.product_uom_qty,
            "The project's allocated hours should have been copied from its template, rather than the sale order line",
        )

    def test_non_consolidated_billing_service_timesheet(self):
        """
        When consolidated_billing is set to False, an invoice is created for each sale order
        Makes sure it works with sales orders linked to timesheets
        """

        sale_orders = self.env['sale.order'].create([{
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_delivery_timesheet2.id,
            })],
        }, {
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_delivery_timesheet2.id,
            })],
        }])
        sale_orders.action_confirm()

        self.env['account.analytic.line'].create([{
            'name': 'Timesheet',
            'task_id': task.id,
            'project_id': task.project_id.id,
            'unit_amount': 2,
            'employee_id': self.employee_user.id,
        } for task in sale_orders.tasks_ids])

        advance_payment = self.env['sale.advance.payment.inv'].with_context(active_ids=sale_orders.ids).create({
            'consolidated_billing': False,
        })

        invoices = advance_payment._create_invoices(sale_orders)

        self.assertEqual(len(invoices), 2, "The number of invoices created should be equal to the number of sales orders.")

    def test_timesheet_with_negative_time_spent(self):
        """
        Check the billable type of a timesheet with negative time spent
        and ensure that invoices can properly be created with negative timesheet
        """
        sale_order = self.env['sale.order'].create([{
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_delivery_timesheet2.id,
            })],
        }])
        so_line = sale_order.order_line
        sale_order.action_confirm()
        task1 = sale_order.tasks_ids
        timesheet = self.env['account.analytic.line'].create([
            {
                'name': 'Timesheet',
                'date': '2026-09-15',
                'task_id': task1.id,
                'project_id': task1.project_id.id,
                'unit_amount': -1,
                'employee_id': self.employee_user.id,
            },
        ])
        self.assertEqual(timesheet.billable_type, '04_billable_time')
        invoice = self._create_invoice_timesheet_over_period(sale_order, '2026-09-01', '2026-09-30')
        self.assertEqual(invoice.move_type, 'out_refund', 'Invoicing negative timesheets should create credit notes')
        self.assertEqual(self._get_valid_invoiced_lines(invoice).quantity, 1.0)
        invoice.action_post()
        self.assertRecordValues(so_line, [{
            'qty_delivered': -1.0,
            'qty_invoiced': -1.0,
        }])

    def test_linked_timesheet_after_invoice_reversal(self):
        """Test that timesheet entries end up linked to the correct invoice (or unlinked)
        depending on whether the reversal creates a replacement invoice.
        """

        # --- Reverse and create invoice (modify_moves) ---------------------------
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
        })
        so_line = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_timesheet2.id,
            'product_uom_qty': 1,
            'order_id': sale_order.id,
        })
        sale_order.action_confirm()
        task = so_line.task_id
        timesheet = self.env['account.analytic.line'].create({
            'name': 'Test Invoice Reversal',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 5,
            'employee_id': self.employee_user.id,
        })
        invoice = sale_order._create_invoices()[0]
        invoice.action_post()
        self.assertEqual(timesheet.reinvoice_move_id, invoice, "Timesheet should be linked to the invoice")
        reversal_wizard = self.env['account.move.reversal'].with_context(
            active_model='account.move',
            active_ids=invoice.ids
        ).create({
            'reason': 'full refund',
            'journal_id': invoice.journal_id.id,
        })
        reversal_wizard.modify_moves()

        new_invoice = reversal_wizard.new_move_ids.filtered(lambda m: m.move_type == 'out_invoice')
        self.assertTrue(new_invoice, "A new draft invoice should have been created")
        self.assertNotEqual(new_invoice, invoice, "The new invoice should not be the original invoice")
        self.assertEqual(
            timesheet.reinvoice_move_id,
            new_invoice,
            "Timesheet should be relinked to the newly created invoice"
        )

        with self.assertRaises(UserError, msg="Timesheet should be uneditable once relinked to the new invoice"):
            timesheet.write({'unit_amount': 7})
        sale_order2 = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
        })
        so_line1 = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_timesheet2.id,
            'product_uom_qty': 1,
            'order_id': sale_order2.id,
        })
        so_line2 = self.env['sale.order.line'].create({
            'product_id': self.product_delivery_timesheet3.id,
            'product_uom_qty': 1,
            'order_id': sale_order2.id,
        })
        sale_order2.action_confirm()
        task1 = so_line1.task_id
        task2 = so_line2.task_id
        timesheet1 = self.env['account.analytic.line'].create({
            'name': 'Timesheet Task 1',
            'project_id': task1.project_id.id,
            'task_id': task1.id,
            'unit_amount': 5,
            'employee_id': self.employee_user.id,
        })
        timesheet2 = self.env['account.analytic.line'].create({
            'name': 'Timesheet Task 2',
            'project_id': task2.project_id.id,
            'task_id': task2.id,
            'unit_amount': 5,
            'employee_id': self.employee_user.id,
        })
        invoice2 = sale_order2._create_invoices()[0]
        invoice2.action_post()
        self.assertEqual(timesheet1.reinvoice_move_id, invoice2, "Timesheet1 should be linked to the invoice")
        self.assertEqual(timesheet2.reinvoice_move_id, invoice2, "Timesheet2 should be linked to the invoice")

        refund_wizard = self.env['account.move.reversal'].with_context(
            active_model='account.move',
            active_ids=invoice2.ids
        ).create({
            'reason': 'partial refund',
            'journal_id': invoice2.journal_id.id,
        })
        refund_action = refund_wizard.refund_moves()
        credit_note = self.env['account.move'].browse(refund_action['res_id'])
        invoice_line_to_remove = credit_note.invoice_line_ids.filtered(
            lambda line: line.sale_line_ids.id == so_line2.id
        )
        invoice_line_to_remove.unlink()
        credit_note.action_post()
        self.assertFalse(timesheet1.reinvoice_move_id, "Timesheet1 should be cleared after refund of its task")
        self.assertEqual(timesheet2.reinvoice_move_id, invoice2, "Timesheet2 should still be linked, its line wasn't refunded")

        timesheet1.write({'unit_amount': 9})
        self.assertEqual(timesheet1.unit_amount, 9, "Timesheet1 should be editable again after plain reversal")

        # Make sure only the refunded line is invoiced again
        context = {
            'active_model': 'sale.order',
            'active_ids': sale_order2.ids,
            'default_journal_id': self.company_data['default_journal_sale'].id
        }
        wizard = self.env['sale.advance.payment.inv'].with_context(context).create({})
        invoice_dict = wizard.create_invoices()
        new_invoice = self.env['account.move'].browse(invoice_dict.get('res_id', []))
        self.assertEqual(len(new_invoice.invoice_line_ids), 1, "Only the refunded line should be invoiced again")
        self.assertEqual(new_invoice.invoice_line_ids.sale_line_ids, so_line1, "The invoiced line should be the refunded line")

    def test_invoice_with_already_invoiced_timesheets(self):
        """Checks that when an invoice is created, the hours that have already been invoiced aren't taken into
        account."""
        if not self.env['ir.module.module'].search([('name', '=', 'account_accountant'), ('state', '=', 'installed')]):
            self.skipTest("This test requires the installation of the account_account module")

        self.env['ir.config_parameter'].sudo().set_str('sale.invoiced_timesheet', 'approved')

        product = self.env['product.product'].create({
            'name': "Service delivered, create task in global project",
            'standard_price': 30,
            'list_price': 90,
            'type': 'service',
            'service_policy': 'delivered_timesheet',
            'invoice_policy': 'delivery',
            'default_code': 'SERV-DELI2',
            'service_type': 'timesheet',
            'service_tracking': 'task_global_project',
            'project_id': self.project_global.id,
            'taxes_id': False,
            'property_account_income_id': self.account_sale.id,
        })
        partner = self.env['res.partner'].create({'name': 'Toto'})
        sale_order = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [
                Command.create({'product_id': product.id, 'product_uom_qty': 2.0}),
            ],
        })
        sale_order.action_confirm()
        task = sale_order.tasks_ids
        timesheets = self.env['account.analytic.line'].create([{
            'name': 'Test Line',
            'date': '2026-01-08',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 2,
            'employee_id': self.employee_user.id,
            'company_id': self.company_data['company'].id,
        }] * 2)
        timesheets[0].validated = True
        context = {
            'active_model': 'sale.order',
            'active_ids': [self.so.id],
            'active_id': self.so.id,
            'default_journal_id': self.company_data['default_journal_sale'].id
        }
        wizard = self.env['sale.advance.payment.inv'].with_context(context).create({
            'advance_payment_method': 'delivered',
            'date_start_invoice_timesheet': '2026-01-01',
            'date_end_invoice_timesheet': '2026-01-31',
            'sale_order_ids': [(6, 0, sale_order.ids)],
        })
        invoice_dict = wizard.create_invoices()
        invoice = self.env['account.move'].browse(invoice_dict['res_id'])
        invoice.write({'invoice_date': '2026-01-08'})
        invoice.action_post()

        self.env['res.config.settings'].create({
            'invoicing_switch_threshold': '2026-01-31'
        }).execute()
        self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'date': '2026-02-08',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 1,
            'employee_id': self.employee_user.id,
            'company_id': self.company_data['company'].id,
        })
        wizard_2 = self.env['sale.advance.payment.inv'].with_context(context).create({
            'advance_payment_method': 'delivered',
            'date_start_invoice_timesheet': '2026-01-01',
            'date_end_invoice_timesheet': '2026-01-31',
            'sale_order_ids': [(6, 0, sale_order.ids)],

        })
        with self.assertRaises(UserError, msg='Should not be able to invoice already invoiced timesheets'):
            wizard_2.create_invoices()

    def test_invoice_remaining_qty_after_partial_invoice(self):
        """Invoicing part of a timesheet-delivered line, then invoicing again
        without a period, should bill the remaining delivered quantity even
        though every timesheet is already linked to the first invoice."""
        product = self.env['product.product'].create({
            'name': "Service delivered on timesheets",
            'list_price': 90,
            'type': 'service',
            'service_policy': 'delivered_timesheet',
            'invoice_policy': 'delivery',
            'service_type': 'timesheet',
            'service_tracking': 'task_global_project',
            'project_id': self.project_global.id,
            'taxes_id': False,
        })
        partner = self.env['res.partner'].create({'name': 'Toto'})
        sale_order = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [
                Command.create({'product_id': product.id, 'product_uom_qty': 10.0}),
            ],
        })
        sale_order.action_confirm()
        sol = sale_order.order_line
        task = sale_order.tasks_ids
        self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 10.0,
            'employee_id': self.employee_user.id,
        })
        context = {
            'active_model': 'sale.order',
            'active_ids': sale_order.ids,
            'active_id': sale_order.id,
        }
        wizard = self.env['sale.advance.payment.inv'].with_context(context).create({
            'advance_payment_method': 'delivered',
        })
        invoice = self.env['account.move'].browse(wizard.create_invoices()['res_id'])
        invoice.invoice_line_ids.filtered(lambda line: line.sale_line_ids).quantity = 6.0
        invoice.action_post()

        wizard_2 = self.env['sale.advance.payment.inv'].with_context(context).create({
            'advance_payment_method': 'delivered',
        })
        invoice_2 = self.env['account.move'].browse(wizard_2.create_invoices()['res_id'])
        self.assertEqual(invoice_2.invoice_line_ids.sale_line_ids, sol)
        self.assertEqual(invoice_2.invoice_line_ids.quantity, 4.0,
            "The second invoice should bill the remaining delivered hours.")

    def test_invoice_rounding_after_separate_timesheets(self):
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_delivery_timesheet2.id,
                'product_uom_qty': 1.0,
            })],
        })
        sale_order.action_confirm()
        sale_order_line = sale_order.order_line
        task = sale_order.tasks_ids
        context = {
            'active_model': 'sale.order',
            'active_ids': sale_order.ids,
            'active_id': sale_order.id,
        }

        invoice_quantities = []
        for minutes in [15, 50, 225, 75, 35]:
            self.env['account.analytic.line'].create({
                'name': f'Timesheet of {minutes} minutes',
                'project_id': task.project_id.id,
                'task_id': task.id,
                'unit_amount': minutes / 60,
                'employee_id': self.employee_user.id,
            })
            wizard = self.env['sale.advance.payment.inv'].with_context(context).create({
                'advance_payment_method': 'delivered',
            })
            invoice = self.env['account.move'].browse(wizard.create_invoices()['res_id'])
            invoice_quantities.append(invoice.invoice_line_ids.quantity)

        self.assertEqual(invoice_quantities, [0.25, 0.83, 3.75, 1.25, 0.59])
        self.assertEqual(sale_order_line.qty_delivered, 6.67)
        self.assertEqual(sale_order_line.qty_invoiced, sale_order_line.qty_delivered)

    def test_invoice_rounding_with_partial_period(self):
        sale_order = self._create_order_with_timesheet_lines()
        sale_order_line = sale_order.order_line
        selected_timesheet = self._create_timesheet(sale_order_line, '2026-01-01', 50 / 60)
        excluded_timesheet = self._create_timesheet(sale_order_line, '2026-01-02', 35 / 60)

        invoice = self._create_invoice_timesheet_over_period(
            sale_order, '2026-01-01', '2026-01-01'
        )

        self.assertEqual(self._get_valid_invoiced_lines(invoice).quantity, 0.83)
        self.assertEqual(selected_timesheet.reinvoice_move_id, invoice)
        self.assertFalse(excluded_timesheet.reinvoice_move_id)
        self.assertEqual(sale_order_line.qty_delivered, 1.42)
        self.assertEqual(sale_order_line.qty_invoiced, 0.83)

    def test_invoice_rounding_with_completely_bounded_period(self):
        sale_order = self._create_order_with_timesheet_lines()
        sale_order_line = sale_order.order_line
        self._create_timesheet(sale_order_line, '2026-01-01', 50 / 60)
        first_invoice = self._create_invoice_timesheet_over_period(sale_order)
        self.assertEqual(self._get_valid_invoiced_lines(first_invoice).quantity, 0.83)

        self._create_timesheet(sale_order_line, '2026-01-02', 35 / 60)
        final_invoice = self._create_invoice_timesheet_over_period(
            sale_order, '2026-01-02', '2026-01-02'
        )

        self.assertEqual(self._get_valid_invoiced_lines(final_invoice).quantity, 0.59)
        self.assertEqual(sale_order_line.qty_delivered, 1.42)
        self.assertEqual(sale_order_line.qty_invoiced, sale_order_line.qty_delivered)

    def test_invoice_rounding_up_with_completely_bounded_period(self):
        sale_order = self._create_order_with_timesheet_lines()
        sale_order_line = sale_order.order_line
        self._create_timesheet(sale_order_line, '2026-01-01', 43 / 60)
        first_invoice = self._create_invoice_timesheet_over_period(sale_order)
        self.assertEqual(self._get_valid_invoiced_lines(first_invoice).quantity, 0.72)

        self._create_timesheet(sale_order_line, '2026-01-02', 43 / 60)
        final_invoice = self._create_invoice_timesheet_over_period(
            sale_order, '2026-01-02', '2026-01-02'
        )

        self.assertEqual(self._get_valid_invoiced_lines(final_invoice).quantity, 0.71)
        self.assertEqual(sale_order_line.qty_delivered, 1.43)
        self.assertEqual(sale_order_line.qty_invoiced, sale_order_line.qty_delivered)

    def test_invoice_timesheet_uom_conversion_with_period(self):
        """
        Ensure that invoice quantities are correctly computed when the
        sale order line UoM differs from the timesheet UoM.
        """
        self.env.company.timesheet_encode_uom_id = self.uom_hour.id
        product = self.env['product.product'].create({
            'name': "Test service product",
            'standard_price': 30,
            'list_price': 90,
            'type': 'service',
            'service_policy': 'delivered_timesheet',
            'invoice_policy': 'delivery',
            'service_type': 'timesheet',
            'service_tracking': 'task_global_project',
            'project_id': self.project_global.id,
            'taxes_id': False,
            'uom_id': self.uom_hour.id,
        })
        uom_days = self.env.ref('uom.product_uom_day')
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [
                Command.create({'product_id': product.id, 'product_uom_qty': 3, 'product_uom_id': uom_days.id}),
            ],
        })
        sale_order.action_confirm()
        task = sale_order.tasks_ids
        self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'date': '2026-03-16',
            'project_id': task.project_id.id,
            'task_id': task.id,
            'unit_amount': 16,
            'employee_id': self.employee_user.id,
            'company_id': self.company_data['company'].id,
        })
        context = {
            'active_model': 'sale.order',
            'active_ids': [sale_order.id],
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id
        }
        wizard = self.env['sale.advance.payment.inv'].with_context(context).create({
            'advance_payment_method': 'delivered',
            'date_start_invoice_timesheet': '2026-03-16',
            'date_end_invoice_timesheet': '2026-03-20',
            'sale_order_ids': [(6, 0, sale_order.ids)],
        })
        invoice_dict = wizard.create_invoices()
        invoice = self.env['account.move'].browse(invoice_dict['res_id'])
        self.assertEqual(invoice.invoice_line_ids.quantity, 2)

    def test_partial_refund_timesheet_qty_to_invoice(self):
        """When a delivered-timesheet invoice line is partially refunded, the next invoice must
        only include the remaining non-invoiced hours."""

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_delivery_timesheet3.id,
                    'product_uom_qty': 1,
                }),
            ]
        })
        so_line = sale_order.order_line[0]
        sale_order.action_confirm()
        self.env['account.analytic.line'].create({
            'name': 'Timesheet 20h',
            'project_id': so_line.task_id.project_id.id,
            'task_id': so_line.task_id.id,
            'unit_amount': 20.0,
            'employee_id': self.employee_user.id,
        })
        invoice = sale_order._create_invoices()[0]
        invoice.action_post()
        self.assertEqual(so_line.qty_invoiced, 20.0)

        refund_wizard = self.env['account.move.reversal'].with_context(
            active_model='account.move',
            active_ids=invoice.ids,
        ).create({
            'reason': 'partial refund',
            'journal_id': invoice.journal_id.id,
        })
        refund_action = refund_wizard.refund_moves()
        credit_note = self.env['account.move'].browse(refund_action['res_id'])
        credit_note.invoice_line_ids.write({'quantity': 11.0})
        credit_note.action_post()
        self.assertEqual(so_line.qty_invoiced, 9.0)

        self.env['account.analytic.line'].create({
            'name': 'Timesheet 5h',
            'project_id': so_line.task_id.project_id.id,
            'task_id': so_line.task_id.id,
            'unit_amount': 5.0,
            'employee_id': self.employee_user.id,
        })

        context = {
            'active_model': 'sale.order',
            'active_ids': sale_order.ids,
            'default_journal_id': self.company_data['default_journal_sale'].id
        }
        wizard = self.env['sale.advance.payment.inv'].with_context(context).create({})
        invoice_dict = wizard.create_invoices()
        new_invoice = self.env['account.move'].browse(invoice_dict.get('res_id', []))
        self.assertEqual(len(new_invoice.invoice_line_ids), 1)
        self.assertEqual(new_invoice.invoice_line_ids.quantity, 16.0)
        self.assertEqual(so_line.timesheet_ids.reinvoice_move_id, new_invoice, "All timesheets should be linked to the newly created invoice")

    def test_portal_sale_order_timesheet_visibility(self):
        """
        Ensure a portal user only sees timesheets of subscribed SO lines.
        Steps:
        1. Create a portal user.
        2. Use one SO line from self.so.
        3. Create a second SO with product.
        4. Log timesheets on both SO lines' tasks.
        5. Subscribe portal user only to the first SO line's task.
        6. Verify:
        - User can sees timesheet for subscribed SO line (line 1).
        - User does not see timesheet for the other SO line (line 2).
        """
        portal_user = new_test_user(
            self.env,
            name='Portal user',
            login='portal_user',
            email='portal_user@example.com',
            groups='base.group_portal',
        )
        so_line_1 = self.so.order_line[1]
        sale_order_2 = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'user_id': self.user_employee_company_B.id,
        })
        so_line_2 = self.env['sale.order.line'].create({
            'order_id': sale_order_2.id,
            'product_id': self.product_order_timesheet3.id,
        })
        sale_order_2.action_confirm()
        AnalyticLine = self.env['account.analytic.line']
        timesheets_entry = AnalyticLine.create([
            {
                'name': 'Timesheet for line 1',
                'employee_id': self.employee_user.id,
                'task_id': so_line_1.task_id.id,
                'so_line': so_line_1.id,
            },
            {
                'name': 'Timesheet for line 2',
                'employee_id': self.employee_user.id,
                'task_id': so_line_2.task_id.id,
                'so_line': so_line_2.id,
            },
        ])
        timesheet_1, timesheet_2 = timesheets_entry[0], timesheets_entry[1]
        (so_line_1.task_id | so_line_2.task_id).message_subscribe(partner_ids=portal_user.partner_id.ids)
        domain = AnalyticLine.with_user(portal_user)._timesheet_get_portal_domain()
        domain = Domain.AND([
            domain,
            [('so_line', 'in', so_line_1.ids)]
        ])

        timesheets = AnalyticLine.search(domain)
        self.assertIn(
            timesheet_1.id, timesheets.ids,
            "Portal user should see the timesheet of the subscribed SO line (line 1)."
        )
        self.assertNotIn(
            timesheet_2.id, timesheets.ids,
            "Portal user should not see the timesheet of another SO line (line 2)."
        )

    def _create_timesheet(self, so_line, timesheet_date, unit_amount):
        return self.env['account.analytic.line'].create({
            'name': 'timesheet %s' % timesheet_date,
            'date': timesheet_date,
            'unit_amount': unit_amount,
            'project_id': so_line.task_id.project_id.id,
            'task_id': so_line.task_id.id,
            'employee_id': self.employee_user.id,
        })

    def _get_valid_invoiced_lines(self, move):
        return move.invoice_line_ids.filtered(lambda line: line.display_type == 'product')

    def _post_credit_note(self, invoice, quantities, invoice_date):
        wizard = self.env['account.move.reversal'].with_context(
            active_model='account.move', active_ids=invoice.ids,
        ).create({'reason': 'partial refund', 'journal_id': invoice.journal_id.id})
        credit_note = self.env['account.move'].browse(wizard.refund_moves()['res_id'])
        for move_line in self._get_valid_invoiced_lines(credit_note):
            for so_line, quantity in quantities.items():
                if so_line in move_line.sale_line_ids:
                    move_line.quantity = quantity
        credit_note.invoice_date = invoice_date
        credit_note.action_post()
        return credit_note

    def _create_invoice_timesheet_over_period(self, sale_order, start=False, end=False):
        wizard = self.env['sale.advance.payment.inv'].with_context(
            active_model='sale.order', active_ids=sale_order.ids, active_id=sale_order.id,
        ).create({
            'advance_payment_method': 'delivered',
            'date_start_invoice_timesheet': start,
            'date_end_invoice_timesheet': end,
        })
        return wizard._create_invoices(sale_order)

    def _create_order_with_timesheet_lines(self, count=1):
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_delivery_timesheet2.id,
                    'product_uom_qty': 1.0,
                }) for _ in range(count)
            ],
        })
        sale_order.action_confirm()
        return sale_order

    def test_period_invoice_does_not_rebill_refunded_invoice_hours(self):
        """A period covering already invoiced hours bills only the remainder.

        Posting a partial credit note releases every timesheet the reversed
        invoice had linked, so all of them look "not yet invoiced" again. A
        window covering them must still bill only qty_delivered - qty_invoiced.
        """
        sale_order = self._create_order_with_timesheet_lines()
        so_line = sale_order.order_line
        self._create_timesheet(so_line, '2026-06-15', 4.5)
        self._create_timesheet(so_line, '2026-07-23', 3.5)

        invoice = sale_order._create_invoices()
        invoice.invoice_date = '2026-08-04'
        invoice.action_post()
        self.assertEqual(so_line.qty_invoiced, 8.0)

        self._post_credit_note(invoice, {so_line: 3.5}, '2026-08-04')
        self.assertEqual(so_line.qty_invoiced, 4.5)

        self._create_timesheet(so_line, '2026-07-31', 1.0)
        self.assertEqual(so_line.qty_delivered, 9.0)

        move = self._create_invoice_timesheet_over_period(sale_order, '2026-06-01', '2026-07-31')

        self.assertEqual(move.move_type, 'out_invoice')
        self.assertEqual(self._get_valid_invoiced_lines(move).quantity, 4.5,
                         "the hours of the reversed invoice must not be billed twice")

    def test_period_invoice_after_refund_ignores_the_invoice_date(self):
        """Only the timesheet dates delimit a period, not the invoice's own date.

        With 4.5h of June already billed and 3.5h logged on 23/07, invoicing
        01-30/07 bills 3.5h whether the reversed invoice is dated inside or
        outside that window.
        """
        for invoice_date in ('2026-08-04', '2026-07-20'):
            sale_order = self._create_order_with_timesheet_lines()
            so_line = sale_order.order_line
            self._create_timesheet(so_line, '2026-06-15', 4.5)
            self._create_timesheet(so_line, '2026-07-23', 3.5)

            invoice = sale_order._create_invoices()
            invoice.invoice_date = invoice_date
            invoice.action_post()
            self._post_credit_note(invoice, {so_line: 3.5}, '2026-08-04')
            self._create_timesheet(so_line, '2026-07-31', 1.0)

            move = self._create_invoice_timesheet_over_period(sale_order, '2026-07-01', '2026-07-30')

            self.assertEqual(move.move_type, 'out_invoice',
                             "invoice dated %s produced a credit note" % invoice_date)
            self.assertEqual(self._get_valid_invoiced_lines(move).quantity, 3.5,
                             "invoice dated %s billed the wrong quantity" % invoice_date)

    def test_period_invoice_after_refund_is_computed_per_line(self):
        """One credit note must not disturb the other lines of the order.

        A: 4h billed, 1.5h credited -> 1.5h left to bill
        B: 5h billed, credited for 0h -> nothing left to bill
        C: 5h delivered, never billed -> 5h to bill
        """
        sale_order = self._create_order_with_timesheet_lines(count=3)
        line_a, line_b, line_c = sale_order.order_line
        self._create_timesheet(line_a, '2026-06-05', 4.0)
        self._create_timesheet(line_b, '2026-06-06', 5.0)

        invoice = sale_order._create_invoices()
        invoice.invoice_date = '2026-06-30'
        invoice.action_post()

        self._post_credit_note(invoice, {line_a: 1.5, line_b: 0.0}, '2026-07-01')
        self.assertEqual((line_a.qty_invoiced, line_b.qty_invoiced), (2.5, 5.0))

        self._create_timesheet(line_c, '2026-07-10', 5.0)

        move = self._create_invoice_timesheet_over_period(sale_order, '2026-06-01', '2026-07-31')

        billed = {}
        for move_line in self._get_valid_invoiced_lines(move):
            for so_line in move_line.sale_line_ids:
                billed[so_line] = move_line.quantity
        self.assertEqual(billed.get(line_a), 1.5)
        self.assertEqual(billed.get(line_c), 5.0)
        self.assertNotIn(line_b, billed, "a fully billed line must not be billed again")

    def test_period_invoice_of_an_over_invoiced_line(self):
        """An over-invoiced line is left out instead of being credited.

        8h delivered billed as 10h: invoicing a period must report nothing to
        invoice rather than emit a credit note for the 2h difference, and must
        not prevent the other lines of the order from being invoiced.
        """
        sale_order = self._create_order_with_timesheet_lines(count=2)
        line_a, line_b = sale_order.order_line
        self._create_timesheet(line_a, '2026-06-15', 8.0)

        invoice = sale_order._create_invoices()
        self._get_valid_invoiced_lines(invoice).write({'quantity': 10.0})
        invoice.invoice_date = '2026-06-30'
        invoice.action_post()
        self.assertEqual(line_a.qty_delivered - line_a.qty_invoiced, -2.0)

        with self.assertRaises(UserError):
            self._create_invoice_timesheet_over_period(sale_order, '2026-07-01', '2026-07-31')

        self._create_timesheet(line_b, '2026-07-10', 5.0)
        move = self._create_invoice_timesheet_over_period(sale_order, '2026-06-01', '2026-07-31')

        self.assertEqual(self._get_valid_invoiced_lines(move).sale_line_ids, line_b)
        self.assertEqual(self._get_valid_invoiced_lines(move).quantity, 5.0)

    def test_period_invoice_after_refund_of_an_over_invoiced_line(self):
        """Crediting an over-invoiced line reopens only the resulting difference.

        8h delivered billed as 10h, then 3h credited: net invoiced is 7h, so a
        single hour becomes billable again even though the credit note released
        all 8h of timesheet links.
        """
        sale_order = self._create_order_with_timesheet_lines()
        so_line = sale_order.order_line
        self._create_timesheet(so_line, '2026-06-15', 8.0)

        invoice = sale_order._create_invoices()
        self._get_valid_invoiced_lines(invoice).write({'quantity': 10.0})
        invoice.invoice_date = '2026-06-30'
        invoice.action_post()

        self._post_credit_note(invoice, {so_line: 3.0}, '2026-07-01')
        self.assertEqual(so_line.qty_invoiced, 7.0)

        move = self._create_invoice_timesheet_over_period(sale_order, '2026-06-01', '2026-07-31')

        self.assertEqual(move.move_type, 'out_invoice')
        self.assertEqual(self._get_valid_invoiced_lines(move).quantity, 1.0)

    def test_period_invoicing_after_manual_over_invoicing(self):
        sale_order = self._create_order_with_timesheet_lines()
        so_line = sale_order.order_line

        self.env['account.analytic.line'].create([
            {
                'name': 'Timesheet June (1 hour)',
                'date': '2026-06-15',
                'unit_amount': 1.0,
                'project_id': so_line.task_id.project_id.id,
                'task_id': so_line.task_id.id,
                'employee_id': self.employee_user.id,
            },
            {
                'name': 'Timesheet July (1 hour)',
                'date': '2026-07-15',
                'unit_amount': 1.0,
                'project_id': so_line.task_id.project_id.id,
                'task_id': so_line.task_id.id,
                'employee_id': self.employee_user.id,
            }
        ])

        invoice_june = self._create_invoice_timesheet_over_period(sale_order, '2026-06-01', '2026-06-30')
        self.assertEqual(self._get_valid_invoiced_lines(invoice_june).quantity, 1.0, "Should invoice the one hour of June")
        self._get_valid_invoiced_lines(invoice_june).write({'quantity': 11.0})
        invoice_june.action_post()

        self.assertEqual(so_line.qty_delivered, 2.0, "Should reflect both the hours of June and July")
        self.assertEqual(so_line.qty_invoiced, 11.0, "Should reflect the manual over-invoicing")

        invoice_july = self._create_invoice_timesheet_over_period(sale_order, '2026-07-01', '2026-07-31')
        self.assertEqual(self._get_valid_invoiced_lines(invoice_july).quantity, 1.0,
                         'We should invoice the timesheet of July, depsite over-billing the one of June')


@tagged('-at_install', 'post_install')
class TestSaleTimesheetAnalyticPlan(TestCommonSaleTimesheet):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.plan_b, cls.plan_c = cls.env['account.analytic.plan'].create([
            {'name': 'plan 2'},
            {'name': 'plan 3'},
        ])

    def test_timesheet_get_accounts_from_sol(self):
        project_analytic_plan, _other_plans = self.env['account.analytic.plan']._get_all_plans()
        other_analytic_plan2 = self.plan_b
        analytic_account1, analytic_account2 = self.env['account.analytic.account'].create([
            {
                'name': 'Analytic Account 1',
                'plan_id': project_analytic_plan.id,
            },
            {
                'name': 'Analytic Account 2',
                'plan_id': other_analytic_plan2.id,
            },
        ])
        sale_order = self.env['sale.order'].create({
            'name': 'SO Test',
            'partner_id': self.partner_a.id,
        })
        so_line1 = self.env['sale.order.line'].create({
            'product_id': self.product_order_timesheet4.id,
            'product_uom_qty': 10,
            'order_id': sale_order.id,
            'analytic_distribution': {f'{analytic_account1.id},{analytic_account2.id}': 100},
        })
        timesheet = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': self.project_global.id,
            'unit_amount': 50,
            'employee_id': self.employee_manager.id,
            'so_line': so_line1.id,
        })
        self.assertEqual(timesheet.account_id, analytic_account1)
        self.assertEqual(timesheet[other_analytic_plan2._column_name()], analytic_account2)

        # Create another analytic account and a new SOL to assign it to the timesheet
        other_analytic_plan3 = self.plan_c
        analytic_account3 = self.env['account.analytic.account'].create({
            'name': 'Analytic Account 3',
            'plan_id': other_analytic_plan3.id,
        })
        so_line2 = self.env['sale.order.line'].create({
            'product_id': self.product_order_timesheet4.id,
            'product_uom_qty': 10,
            'order_id': sale_order.id,
            'analytic_distribution': {f'{analytic_account1.id},{analytic_account3.id}': 100},
        })
        timesheet.so_line = so_line2
        self.assertEqual(timesheet.account_id, analytic_account1)
        self.assertFalse(timesheet[other_analytic_plan2._column_name()])
        self.assertEqual(timesheet[other_analytic_plan3._column_name()], analytic_account3)

    def test_timesheet_get_accounts_from_sol_fallback_on_project(self):
        _project_analytic_plan, other_plans = self.env['account.analytic.plan']._get_all_plans()
        other_analytic_plan2 = self.plan_b
        analytic_account2 = self.env['account.analytic.account'].create({
            'name': 'Analytic Account 2',
            'plan_id': other_analytic_plan2.id,
        })
        sale_order = self.env['sale.order'].create({
            'name': 'SO Test',
            'partner_id': self.partner_a.id,
        })
        so_line = self.env['sale.order.line'].create({
            'product_id': self.product_order_timesheet3.id,
            'order_id': sale_order.id,
        })
        sale_order.action_confirm()
        so_project = sale_order.project_id
        so_line.analytic_distribution = {str(analytic_account2.id): 100}
        timesheet = self.env['account.analytic.line'].create({
            'name': 'Timesheet',
            'project_id': so_project.id,
            'unit_amount': 1,
            'employee_id': self.employee_manager.id,
            'so_line': so_line.id,
        })
        self.assertEqual(
            timesheet._get_analytic_accounts(),
            so_project.account_id | analytic_account2,
            "The analytic accounts should be the account_id from the project and the accounts from the SOL's distribution",
        )

    def test_mandatory_plan_timesheet_applicability_from_sol(self):
        plan_a = self.analytic_plan
        plan_b = self.plan_b
        analytic_account, _dummy = self.env['account.analytic.account'].create([{
            'name': 'account',
            'plan_id': plan.id,
        } for plan in (plan_a, plan_b)])
        self.env['account.analytic.applicability'].create({
            'business_domain': 'timesheet',
            'applicability': 'mandatory',
            'analytic_plan_id': plan_b.id,
        })
        sale_order = self.env['sale.order'].create({
            'name': 'SO Test',
            'partner_id': self.partner_a.id,
        })
        so_line = self.env['sale.order.line'].create({
            'product_id': self.product_order_timesheet4.id,
            'product_uom_qty': 10,
            'order_id': sale_order.id,
            'analytic_distribution': {f'{analytic_account.id}': 100},
        })
        with self.assertRaises(ValidationError):
            # The analytic plan 'other_analytic_plan' is mandatory on the sale order line linked to the timesheet
            self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': self.project_global.id,
            'unit_amount': 50,
            'employee_id': self.employee_manager.id,
            'so_line': so_line.id,
        })

    def test_timesheet_get_accounts_from_sol_with_fallback_on_project_accounts(self):
        project_analytic_plan, _other_plans = self.env['account.analytic.plan']._get_all_plans()
        other_analytic_plan2 = self.plan_b
        analytic_account1, analytic_account2 = self.env['account.analytic.account'].create([
            {
                'name': 'Analytic Account 1',
                'plan_id': project_analytic_plan.id,
            },
            {
                'name': 'Analytic Account 2',
                'plan_id': other_analytic_plan2.id,
            },
        ])
        sale_order = self.env['sale.order'].create({
            'name': 'Test  SO',
            'partner_id': self.partner_a.id,
        })
        so_line = self.env['sale.order.line'].create({
            'product_id': self.product_order_timesheet4.id,
            'product_uom_qty': 10,
            'order_id': sale_order.id,
            'analytic_distribution': {str(analytic_account1.id): 100},
        })
        project = self.env['project.project'].create({
            'name': 'Test Project',
            'account_id': analytic_account1.id,
            other_analytic_plan2._column_name(): analytic_account2.id,
        })
        timesheet = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': project.id,
            'unit_amount': 50,
            'employee_id': self.employee_manager.id,
            'so_line': so_line.id,
        })
        self.assertEqual(
            timesheet._get_analytic_accounts(),
            analytic_account1 | analytic_account2,
            "As the timesheet SOL's distribution only contains the main account of the project, we fallback on the project's accounts and add them to the distribution.",
        )

    def test_remove_so_line_upon_change_project(self):
        sale_order = self.env['sale.order'].create({
            'name': 'SO Test',
            'partner_id': self.partner_a.id,
        })
        so_line = self.env['sale.order.line'].create({
            'product_id': self.product_order_timesheet4.id,
            'product_uom_qty': 10,
            'order_id': sale_order.id,
            'analytic_distribution': {f'{self.analytic_account_sale.id}': 100},
        })
        analytic_line = self.env['account.analytic.line'].create({
            'name': 'Test Line',
            'project_id': self.project_global.id,
            'unit_amount': 50,
            'employee_id': self.employee_manager.id,
            'is_so_line_edited': True,
            'so_line': so_line.id,
        })

        self.assertEqual(analytic_line.so_line, so_line)
        self.assertTrue(analytic_line.is_so_line_edited)

        analytic_line.write({
            'project_id': self.project_non_billable.id,
        })

        self.assertFalse(analytic_line.so_line)
        self.assertFalse(analytic_line.is_so_line_edited)

    def test_create_timesheet_entry_from_so(self):
        sale_order = self.env['sale.order'].create({
            'name': 'Amazing SO',
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_delivery_timesheet2.id,
            }) for _ in range(2)],
        })
        first_sol, second_sol = sale_order.order_line
        sale_order.action_confirm()

        action = sale_order.action_view_timesheet()
        self.env[action['res_model']].with_context(action['context']).create([
            {
                'task_id': first_sol.task_id.id,
                'unit_amount': 3,
                'employee_id': self.employee_user.id,
            },
            {
                'task_id': second_sol.task_id.id,
                'unit_amount': 5,
                'employee_id': self.employee_user.id,
            },
        ])._compute_so_line()
        self.assertEqual(first_sol.qty_delivered, 3.0)
        self.assertEqual(second_sol.qty_delivered, 5.0)

    def test_archive_employee_with_invoiced_timesheet(self):
        """ Test that registering departure ignores future timesheets linked to posted invoices,
            allowing the departure to succeed while preserving the invoiced timesheet. """
        today = Date.context_today(self.env.user)
        yesterday = today - timedelta(days=1)
        tomorrow = today + timedelta(days=1)

        self.employee_manager.version_ids.sudo().write({
            'date_version': today - timedelta(days=10),
            'contract_date_start': today - timedelta(days=10),
        })

        invoiced_timesheet = self.env['account.analytic.line'].create({
            'project_id': self.project_global.id,
            'name': 'Future Invoiced Timesheet',
            'unit_amount': 2,
            'employee_id': self.employee_manager.id,
            'date': tomorrow,
        })

        standard_timesheet = self.env['account.analytic.line'].create({
            'project_id': self.project_global.id,
            'name': 'Future Standard Timesheet',
            'unit_amount': 2,
            'employee_id': self.employee_manager.id,
            'date': tomorrow,
        })

        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_date': today,
            'invoice_line_ids': [Command.create({
                'name': 'Consulting Services',
                'price_unit': 100.0,
                'quantity': 2.0,
            })],
        })
        invoice.action_post()

        invoiced_timesheet.sudo().write({
            'reinvoice_move_id': invoice.id,
        })

        self.env['hr.employee.departure'].sudo().with_context(employee_termination=True).create({
            'employee_id': self.employee_manager.id,
            'departure_date': yesterday,
        }).action_register()

        self.assertFalse(self.employee_manager.active, "The employee should be successfully archived.")
        self.assertFalse(standard_timesheet.exists(), "The standard future timesheet should be deleted.")
        self.assertTrue(invoiced_timesheet.exists(), "The invoiced future timesheet should be ignored and kept in the database.")
