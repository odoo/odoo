# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests import Form, new_test_user
from odoo.addons.sale.tests.common import TestSaleCommon
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import tagged
from psycopg2.errors import NotNullViolation


@tagged('post_install', '-at_install')
class TestSoLineMilestones(TestSaleCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids += cls.quick_ref('project.group_project_manager')

        cls.env.user.group_ids += cls.env.ref('project.group_project_milestone')
        uom_hour = cls.env.ref('uom.product_uom_hour')

        cls.product_delivery_milestones1 = cls.env['product.product'].create({
            'name': "Milestones 1, create project only",
            'standard_price': 15,
            'list_price': 30,
            'type': 'service',
            'invoice_policy': 'delivery',
            'uom_id': uom_hour.id,
            'default_code': 'MILE-DELI4',
            'service_type': 'milestones',
            'service_tracking': 'project_only',
        })
        cls.product_delivery_milestones2 = cls.env['product.product'].create({
            'name': "Milestones 2, create project only",
            'standard_price':20,
            'list_price': 35,
            'type': 'service',
            'invoice_policy': 'delivery',
            'uom_id': uom_hour.id,
            'default_code': 'MILE-DELI4',
            'service_type': 'milestones',
            'service_tracking': 'project_only',
        })
        cls.product_delivery_milestones3 = cls.env['product.product'].create({
            'name': "Milestones 3, create project & task",
            'standard_price': 20,
            'list_price': 35,
            'type': 'service',
            'invoice_policy': 'delivery',
            'uom_id': uom_hour.id,
            'default_code': 'MILE-DELI4',
            'service_type': 'milestones',
            'service_tracking': 'task_in_project',
        })

        cls.sale_order = cls.env['sale.order'].create({
            'partner_id': cls.partner_a.id,
            'partner_invoice_id': cls.partner_a.id,
            'partner_shipping_id': cls.partner_a.id,
        })
        cls.sol1 = cls.env['sale.order.line'].create({
            'product_id': cls.product_delivery_milestones1.id,
            'product_uom_qty': 20,
            'order_id': cls.sale_order.id,
        })
        cls.sol2 = cls.env['sale.order.line'].create({
            'product_id': cls.product_delivery_milestones2.id,
            'product_uom_qty': 30,
            'order_id': cls.sale_order.id,
        })
        cls.sale_order.action_confirm()

        cls.project = cls.sol1.project_id

        cls.milestone1 = cls.env['project.milestone'].create({
            'name': 'Milestone 1',
            'project_id': cls.project.id,
            'is_reached': False,
            'sale_line_ids': [Command.link(cls.sol1.id)],
            'quantity_percentage': 0.5,
        })

    def test_reached_milestones_delivered_quantity(self):
        self.milestone2 = self.env['project.milestone'].create({
            'name': 'Milestone 2',
            'project_id': self.project.id,
            'is_reached': False,
            'sale_line_ids': [Command.link(self.sol2.id)],
            'quantity_percentage': 0.2,
        })
        self.milestone3 = self.env['project.milestone'].create({
            'name': 'Milestone 3',
            'project_id': self.project.id,
            'is_reached': False,
            'sale_line_ids': [Command.link(self.sol2.id)],
            'quantity_percentage': 0.4,
        })

        self.assertEqual(self.sol1.qty_delivered, 0.0, "Delivered quantity should start at 0")
        self.assertEqual(self.sol2.qty_delivered, 0.0, "Delivered quantity should start at 0")

        self.milestone1.is_reached = True
        self.assertEqual(self.sol1.qty_delivered, 10.0, "Delivered quantity should update after a milestone is reached")

        self.milestone2.is_reached = True
        self.assertEqual(self.sol2.qty_delivered, 6.0, "Delivered quantity should update after a milestone is reached")

        self.milestone3.is_reached = True
        self.assertEqual(self.sol2.qty_delivered, 18.0, "Delivered quantity should update after a milestone is reached")

    def test_update_reached_milestone_quantity(self):
        self.milestone1.is_reached = True
        self.assertEqual(self.sol1.qty_delivered, 10.0, "Delivered quantity should start at 10")

        self.milestone1.quantity_percentage = 0.75
        self.assertEqual(self.sol1.qty_delivered, 15.0, "Delivered quantity should update after a milestone's quantity is updated")

    def test_remove_reached_milestone(self):
        self.milestone1.is_reached = True
        self.assertEqual(self.sol1.qty_delivered, 10.0, "Delivered quantity should start at 10")

        self.milestone1.unlink()
        self.assertEqual(self.sol1.qty_delivered, 0.0, "Delivered quantity should update when a milestone is removed")

    def test_compute_sale_line_in_task(self):
        task = self.env['project.task'].create({
            'name': 'Test Task',
            'project_id': self.project.id,
        })
        self.assertEqual(task.sale_line_id, self.sol1, 'The task should have the one of the project linked')
        self.project.sale_line_id = False
        task.sale_line_id = False
        self.assertFalse(task.sale_line_id)
        task.write({'milestone_id': self.milestone1.id})
        self.assertEqual(task.sale_line_id, self.sol1, 'The task should have the SOL from the milestone.')
        self.project.sale_line_id = self.sol2
        self.assertEqual(task.sale_line_id, self.sol1, 'The task should keep the SOL linked to the milestone.')

    def test_milestone_sale_lines_single_order(self):
        """ A milestone's sales order items must all belong to one sales order,
            whoever writes them (form, RPC, import or code). """
        other_order = self.env['sale.order'].create({
            'partner_id': self.partner_b.id,
            'order_line': [Command.create({'product_id': self.product_delivery_milestones1.id, 'product_uom_qty': 5})],
        })
        other_sol = other_order.order_line

        self.milestone1.sale_line_ids = [Command.link(self.sol2.id)]
        self.assertEqual(self.milestone1.sale_line_ids, self.sol1 | self.sol2, "SOLs of the same order can share a milestone.")

        with self.assertRaises(ValidationError):
            self.milestone1.sale_line_ids = [Command.link(other_sol.id)]
        with self.assertRaises(ValidationError):
            self.env['project.milestone'].create({
                'name': 'Milestone across orders',
                'project_id': self.project.id,
                'sale_line_ids': [Command.set((self.sol1 | other_sol).ids)],
            })

    def test_default_values_milestone(self):
        """ A new milestone should default its sale order items to all the
            SOLs of the project's sale order with delivery based on milestones.
        """
        project = self.env['project.project'].create({
            'name': 'Test project',
            'sale_line_id': self.sol2.id,
        })
        milestone = self.env['project.milestone'].with_context({'default_project_id': project.id}).create({
            'name': 'Test milestone',
            'project_id': project.id,
            'is_reached': False,
        })
        # sol1 is expected too, as it belongs to the same SO from setUpClass
        self.assertEqual(milestone.sale_line_ids, self.sol1 | self.sol2, "The milestone should default to all the SOLs of the project's SO with delivery based on milestones")

    def test_create_milestone_on_project_set_on_sales_order(self):
        """
        Regression Test:
        If we confirm an SO with a service with a delivery based on milestones,
        that creates both a project & task, and we set a project on the SO,
        the project for the milestone should be the one set on the SO,
        and no ValidationError or NotNullViolation should be raised.
        """
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'partner_invoice_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a.id,
        })
        self.env['sale.order.line'].create({
            'product_id': self.product_delivery_milestones3.id,
            'product_uom_qty': 20,
            'order_id': sale_order.id,
        })
        try:
            sale_order.action_confirm()
        except (ValidationError, NotNullViolation):
            self.fail("The sale order should be confirmed, "
                      "and no ValidationError or NotNullViolation should be raised, "
                      "for a missing project on the milestone.")

    def test_so_with_milestone_products(self):
        """
        If a SO contains products invoiced based on milestones, a milestone should be created for each of them
        in their project.
        """
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
        })
        products = self.product_delivery_milestones1 | self.product_delivery_milestones2 | self.product_delivery_milestones3
        products.service_tracking = 'task_in_project'

        self.env['sale.order.line'].create([{
            'product_id': product.id,
            'product_uom_qty': 20,
            'order_id': sale_order.id,
        } for product in products])
        sale_order.action_confirm()
        project = sale_order.project_ids
        self.assertEqual(len(project.milestone_ids), 3, "The project should have a milestone for each product.")
        self.assertCountEqual({m.name for m in project.milestone_ids}, {f"[{products[0].default_code}] {p.name}" for p in products}, "The milestones should be named after the products.")

    def test_project_template_with_milestones(self):
        """
        If a milestone product has a project template with configured milestones, use those instead of creating
        a new milestone and set a quantity equal to the quantity of the SOL divided by the number of milestones.
        """
        project_template = self.env['project.project'].create({
            'name': 'Project Template',
            'allow_milestones': True,
        })
        self.env['project.milestone'].create([{
            'project_id': project_template.id,
            'name': str(i),
        } for i in range(4)])
        self.product_delivery_milestones1.project_template_id = project_template.id

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
        })
        self.env['sale.order.line'].create({
            'product_id': self.product_delivery_milestones1.id,
            'product_uom_qty': 20,
            'order_id': sale_order.id,
        })
        sale_order.action_confirm()

        project = sale_order.project_ids
        self.assertEqual(len(project.milestone_ids), 4, "The generated project should have 4 milestones.")
        self.assertEqual({m.quantity_percentage for m in project.milestone_ids}, {0.25}, "All milestones of the generated project should have a quantity percentage of 25%.")
        self.assertTrue(project.allow_milestones, "The project should allow milestones as it was created from a product configured to create milestones.")

    def test_project_template_with_custom_milestones(self):
        """
        If a milestone product has a project template with configured milestones, and each milestone has
        a custom quantity percentage, use those instead of setting a quantity equally for all milestones.
        """
        project_template = self.env['project.project'].create({
            'name': 'Project Template',
            'allow_milestones': True,
        })
        self.env['project.milestone'].create([{
            'project_id': project_template.id,
            'name': str(i),
            'quantity_percentage': round(0.1 * (i + 1), 2),
        } for i in range(4)])
        self.product_delivery_milestones1.project_template_id = project_template.id

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
        })
        self.env['sale.order.line'].create({
            'product_id': self.product_delivery_milestones1.id,
            'product_uom_qty': 20,
            'order_id': sale_order.id,
        })
        sale_order.action_confirm()

        project = sale_order.project_ids
        self.assertEqual({m.quantity_percentage for m in project.milestone_ids}, {0.1, 0.2, 0.3, 0.4}, "All milestones of the generated project should have a custom quantity percentage.")

    def test_project_template_with_milestones_multiple_products(self):
        """
        If multiple products use the same project template, which has configured milestones, they should share the milestones
        """
        project_template = self.env['project.project'].create({
            'name': 'Project Template',
            'allow_milestones': True,
        })
        self.env['project.milestone'].create([{
            'project_id': project_template.id,
            'name': str(i),
        } for i in range(4)])
        products = self.product_delivery_milestones1 | self.product_delivery_milestones2
        products.write({
            'project_template_id': project_template.id,
            'service_tracking': 'task_in_project',
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
        })
        sol_a, sol_b = order_lines = self.env['sale.order.line'].create([{
            'product_id': product.id,
            'product_uom_qty': qty,
            'order_id': sale_order.id,
        } for product, qty in zip(products, (10, 50))])
        sale_order.action_confirm()

        project = sale_order.project_ids
        self.assertEqual(len(project.milestone_ids), 4, "The project should have 4 milestones")
        for milestone in project.milestone_ids:
            self.assertEqual(milestone.sale_line_ids, order_lines, "Both SOLs should be linked to each of the milestones")
        self.assertTrue(project.allow_milestones, "The project should allow milestones as it was created from a product configured to create milestones.")

        # each milestone covers 25% of the ordered quantity of every SOL linked to it
        milestone_1, milestone_2 = project.milestone_ids[:2]
        milestone_1.is_reached = True
        self.assertEqual(sol_a.qty_delivered, 2.5, "Reaching a shared milestone should deliver its percentage of each SOL")
        self.assertEqual(sol_b.qty_delivered, 12.5, "Reaching a shared milestone should deliver its percentage of each SOL")

        milestone_2.is_reached = True
        self.assertEqual(sol_a.qty_delivered, 5.0, "Delivered quantity should add up over the reached milestones")
        self.assertEqual(sol_b.qty_delivered, 25.0, "Delivered quantity should add up over the reached milestones")

        milestone_1.is_reached = False
        self.assertEqual(sol_a.qty_delivered, 2.5, "Delivered quantity should drop when a milestone is no longer reached")
        self.assertEqual(sol_b.qty_delivered, 12.5, "Delivered quantity should drop when a milestone is no longer reached")

    def test_subtask_milestone_sol(self):
        """ A task should keep its sale line according to its milestone is changed. """
        # Create a sale order with two milestone lines
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_delivery_milestones3.id,
                    'product_uom_qty': 1,
                    'name': name,
                }) for name in ["m1", "m2"]
            ]
        })
        sale_order.action_confirm()

        # Case 1: parent task is present set SOL according parent's SOL
        parent_task = self.env['project.task'].create({
            'name': 'Test Task',
            'partner_id': self.partner.id,
            'project_id': sale_order.project_id.id,
            'sale_line_id': self.sol1.id
        })
        tasks = sale_order.project_id.task_ids
        tasks[0].parent_id = parent_task.id
        with Form(tasks[0]) as task_form:
            task_form.sale_line_id = self.env['sale.order.line']
            task_form.milestone_id = tasks[1].milestone_id
        self.assertEqual(tasks[0].sale_line_id,
                         parent_task.sale_line_id,
                         "Task should have the correct sale line based on parent task.")

        # Case 2: parent task not present set SOL according Milestone's SOL
        tasks[0].parent_id = False
        with Form(tasks[0]) as task_form:
            task_form.sale_line_id = self.env['sale.order.line']
            task_form.milestone_id = tasks[0].milestone_id
        self.assertEqual(tasks[0].sale_line_id,
                         tasks[0].milestone_id.sale_line_ids,
                         "Task should have the correct sale line based on milestone.")

        # Case 3: parent task and milestone not present set SOL according project's SOL
        with Form(tasks[0]) as task_form:
            task_form.sale_line_id = self.env['sale.order.line']
            task_form.milestone_id = self.env['project.milestone']
        self.assertEqual(tasks[0].sale_line_id,
                         tasks[0].project_id.sale_line_id,
                         "Task should have the correct sale line based on project.")

    def test_milestone_handling_task_global_project(self):
        """Test milestone is set on task for task_global_project tracking."""
        project2 = self.env['project.project'].create({'name': 'Test Project 2', 'allow_milestones': True})
        (self.product_delivery_milestones1 | self.product_delivery_milestones2).write({
            'service_tracking': 'task_global_project',
        })
        self.product_delivery_milestones1.project_id = self.project
        self.product_delivery_milestones2.project_id = project2

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({'product_id': p.id, 'product_uom_qty': 10})
                          for p in [self.product_delivery_milestones1, self.product_delivery_milestones2]],
        })
        sale_order.action_confirm()

        for sol in sale_order.order_line:
            self.assertEqual(sol.task_id.milestone_id.sale_line_ids, sol)

    def test_milestone_handling_mixed_project_configuration(self):
        """Test milestone handling when product has no project (falls back to SO project)."""
        (self.product_delivery_milestones1 | self.product_delivery_milestones2).write({
            'service_tracking': 'task_global_project',
        })
        self.product_delivery_milestones1.project_id = self.project
        self.product_delivery_milestones2.project_id = False

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({'product_id': p.id, 'product_uom_qty': 10})
                          for p in [self.product_delivery_milestones1, self.product_delivery_milestones2]],
        })
        sale_order.action_confirm()

        for sol in sale_order.order_line:
            self.assertEqual(sol.task_id.milestone_id.sale_line_ids, sol)

    def test_milestone_not_overridden_when_task_template_has_milestone(self):
        """Test that task template milestone is preserved."""
        task_template = self.env['project.task'].create({
            'name': 'Task Template',
            'project_id': self.project.id,
            'is_template': True,
            'milestone_id': self.milestone1.id,
        })
        self.product_delivery_milestones1.write({
            'service_tracking': 'task_global_project',
            'project_id': self.project.id,
            'task_template_id': task_template.id,
        })

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({'product_id': self.product_delivery_milestones1.id, 'product_uom_qty': 10})],
        })
        sale_order.action_confirm()

        self.assertEqual(sale_order.order_line.task_id.milestone_id, self.milestone1)

    def _create_template_products(self, count, milestone_count=0):
        """ Create `count` milestone products generating their project from the
            same template, which has `milestone_count` milestones. """
        template = self.env['project.project'].create({
            'name': 'Milestone Template',
            'allow_billable': True,
            'allow_milestones': True,
            'milestone_ids': [Command.create({'name': f'Template Milestone {i}'}) for i in range(milestone_count)],
        })
        return self.env['product.product'].create([{
            'name': f'Template Product {i}',
            'type': 'service',
            'invoice_policy': 'delivery',
            'service_type': 'milestones',
            'service_tracking': 'task_in_project',
            'project_template_id': template.id,
        } for i in range(count)])

    def _create_confirmed_order(self, *lines):
        order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create(line) for line in lines],
        })
        order.action_confirm()
        return order

    def test_separate_order_lines_not_share_milestone(self):
        """Tests that two SOLs using the same project template do not share a milestone if they are in separate Sales Orders.
        """
        product1, product2 = self._create_template_products(2, milestone_count=2)
        order1 = self._create_confirmed_order({'product_id': product1.id, 'product_uom_qty': 10})
        project = order1.order_line.project_id
        order2 = self._create_confirmed_order({'product_id': product2.id, 'product_uom_qty': 5, 'project_id': project.id})

        milestones1, milestones2 = [
            self.env['project.milestone'].search([('sale_line_ids', 'in', order.order_line.ids)])
            for order in (order1, order2)
        ]
        self.assertEqual(len(milestones1), 2)
        self.assertEqual(len(milestones2), 1)
        self.assertEqual(milestones2.project_id, project)
        self.assertFalse(milestones1 & milestones2, "SOLs using the same template must not share a milestone if they belong to different Sales Orders")

    def test_shared_milestone_delivers_each_sale_line(self):
        """ Reaching a milestone delivers its percentage of each of its SOLs. """
        product1, product2 = self._create_template_products(2, milestone_count=2)
        order = self._create_confirmed_order(
            {'product_id': product1.id, 'product_uom_qty': 10},
            {'product_id': product2.id, 'product_uom_qty': 50},
        )
        milestones = order.order_line.project_id.milestone_ids
        self.assertEqual(milestones.mapped('quantity_percentage'), [0.5, 0.5])
        for milestone in milestones:
            self.assertEqual(milestone.sale_line_ids, order.order_line)

        milestones[0].is_reached = True
        self.assertEqual(order.order_line.mapped('qty_delivered'), [5, 25])

    def test_single_shared_milestone_set_on_each_task(self):
        """ The task of every SOL sharing a single milestone is linked to it. """
        product1, product2 = self._create_template_products(2)
        order = self._create_confirmed_order(
            {'product_id': product1.id, 'product_uom_qty': 10},
            {'product_id': product2.id, 'product_uom_qty': 50},
        )
        milestone = order.order_line.project_id.milestone_ids
        self.assertEqual(len(milestone), 1)
        self.assertEqual(len(order.order_line.task_id), 2)
        for line in order.order_line:
            self.assertEqual(line.task_id.milestone_id, milestone)

    def test_new_sale_line_joins_reached_milestone(self):
        """ A SOL added to a confirmed order joins the milestones of its sibling
            without changing their percentage nor using unrelated milestones. """
        product1, product2 = self._create_template_products(2)
        order = self._create_confirmed_order({'product_id': product1.id, 'product_uom_qty': 10})
        line1 = order.order_line
        milestone = line1.project_id.milestone_ids
        milestone.is_reached = True
        self.assertEqual(line1.qty_delivered, 10)
        extra_milestone = self.env['project.milestone'].create({
            'name': 'Extra Milestone',
            'project_id': line1.project_id.id,
            'sale_line_ids': False,
        })

        order.order_line = [Command.create({'product_id': product2.id, 'product_uom_qty': 50})]
        line2 = order.order_line - line1
        self.assertEqual(milestone.sale_line_ids, line1 | line2)
        self.assertEqual(milestone.quantity_percentage, 1)
        self.assertFalse(extra_milestone.sale_line_ids)
        self.assertEqual(line1.qty_delivered, 10)
        self.assertEqual(line2.qty_delivered, 50)

    def test_increase_quantity_from_zero_as_salesperson(self):
        """ The milestone of a SOL is generated even when the project has
            milestones of orders the salesperson can't access. """
        project = self.env['project.project'].create({
            'name': 'Global Project',
            'allow_billable': True,
            'allow_milestones': True,
        })
        self.product_delivery_milestones1.write({
            'service_tracking': 'task_global_project',
            'project_id': project.id,
        })
        self._create_confirmed_order({'product_id': self.product_delivery_milestones1.id, 'product_uom_qty': 10})
        other_milestone = project.milestone_ids
        salesperson = new_test_user(
            self.env, login='milestone_salesperson', groups='sales_team.group_sale_salesman,project.group_project_user',
        )
        order = self._create_confirmed_order({'product_id': self.product_delivery_milestones1.id, 'product_uom_qty': 0})
        order.user_id = salesperson
        self.env.invalidate_all()

        order.order_line.with_user(salesperson).product_uom_qty = 5
        self.assertEqual((project.milestone_ids - other_milestone).sale_line_ids, order.order_line)
        self.assertNotIn(order.order_line, other_milestone.sale_line_ids)

    def _create_project_manager(self, *groups):
        return new_test_user(
            self.env, login='milestone_project_manager',
            groups=','.join(['project.group_project_manager', 'project.group_project_milestone', *groups]),
        )

    def test_create_milestone_without_sales_rights(self):
        """ Users without sales rights can create milestones, which are linked to
            the same SOLs as if they were created by a salesperson. """
        user = self._create_project_manager()
        self.assertFalse(self.sol1.with_user(user).has_access('read'))
        Milestone = self.env['project.milestone'].with_user(user)
        project = self.env['project.project'].create({'name': 'Project without order', 'allow_milestones': True})
        self.project.sale_line_id = self.sol1
        self.env.invalidate_all()

        for description, context, milestone_project, expected_lines in [
            ("no context", {}, project, self.env['sale.order.line']),
            ("project without order", {'default_project_id': project.id}, project, self.env['sale.order.line']),
            ("project with order", {'default_project_id': self.project.id}, self.project, self.sol1 | self.sol2),
            ("task", {'default_project_id': self.project.id, 'default_sale_line_ids': self.sol2.ids}, self.project, self.sol2),
            ("task without SOL", {'default_project_id': self.project.id, 'default_sale_line_ids': []}, self.project, self.env['sale.order.line']),
        ]:
            with self.subTest(description):
                milestone = Milestone.with_context(**context).create({'name': 'Milestone', 'project_id': milestone_project.id})
                self.assertEqual(milestone.sudo().sale_line_ids, expected_lines)

        with Form(Milestone.with_context(default_project_id=self.project.id)) as milestone_form:
            milestone_form.name = 'Milestone from form'
        self.assertEqual(milestone_form.record.sudo().sale_line_ids, self.sol1 | self.sol2)

    def test_create_milestone_for_order_of_other_salesperson(self):
        """ The SOLs are also linked for salespeople who can't access the order. """
        user = self._create_project_manager('sales_team.group_sale_salesman')
        self.sale_order.user_id = self.env.user
        self.env.invalidate_all()
        self.assertFalse(self.sol2.with_user(user).has_access('read'))
        milestone = self.env['project.milestone'].with_user(user).with_context(
            default_project_id=self.project.id, default_sale_line_ids=self.sol2.ids,
        ).create({'name': 'Milestone'})
        self.assertEqual(milestone.sudo().sale_line_ids, self.sol2)

    def test_create_milestone_cannot_link_unrelated_order(self):
        """ Users without sales rights can't link the SOLs of an order unrelated
            to the project. """
        user = self._create_project_manager()
        other_order = self._create_confirmed_order({'product_id': self.product_delivery_milestones1.id, 'product_uom_qty': 5})
        self.env.invalidate_all()
        Milestone = self.env['project.milestone'].with_user(user)
        milestone = Milestone.with_context(default_sale_line_ids=other_order.order_line.ids).create({
            'name': 'Milestone',
            'project_id': self.project.id,
        })
        self.assertFalse(milestone.sudo().sale_line_ids)
        with self.assertRaises(AccessError):
            Milestone.create({
                'name': 'Milestone',
                'project_id': self.project.id,
                'sale_line_ids': [Command.link(other_order.order_line.id)],
            })

    def test_copy_milestone_keeps_sale_lines(self):
        """ A copied milestone keeps its SOLs, whoever copies it. """
        self.milestone1.sale_line_ids = self.sol1 | self.sol2
        unlinked_milestone = self.env['project.milestone'].create({
            'name': 'Unlinked Milestone',
            'project_id': self.project.id,
            'sale_line_ids': False,
        })
        for user in (self.env.user, self._create_project_manager()):
            with self.subTest(user=user.login):
                self.env.invalidate_all()
                milestones = (self.milestone1 | unlinked_milestone).with_user(user).with_context(default_project_id=self.project.id)
                copy1, copy2 = milestones.copy().sudo()
                self.assertEqual(copy1.sale_line_ids, self.sol1 | self.sol2)
                self.assertEqual(copy1.quantity_percentage, 0.5)
                self.assertFalse(copy2.sale_line_ids)

                project_copy = self.project.with_user(user).copy().sudo()
                self.assertEqual(
                    project_copy.milestone_ids.filtered(lambda milestone: milestone.name == self.milestone1.name).sale_line_ids,
                    self.sol1 | self.sol2,
                )
