# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from freezegun import freeze_time

from odoo.addons.stock.tests.common import TestStockCommon
from odoo.tests import tagged, Form
from odoo import Command, fields


class TestStockReplenish(TestStockCommon):

    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'stock.group_stock_manager',
    )

    _test_user_name = 'Test Product Manager'

    def test_base_delay(self):
        """Open the replenish view and check if delay is taken into account
            in the base date computation
        """
        push_location = self.env['stock.location'].create({
            'location_id': self.stock_location.location_id.id,
            'name': 'push location',
        })

        route_no_delay = self.env['stock.route'].create({
            'name': 'new route',
            'rule_ids': [Command.create({
                'name': 'create a move to push location',
                'location_src_id': self.stock_location.id,
                'location_dest_id': push_location.id,
                'company_id': self.env.company.id,
                'action': 'push',
                'auto': 'manual',
                'picking_type_id': self.picking_type_in.id,
                'delay': 0,
            })],
        })

        route_delay = self.env['stock.route'].create({
            'name': 'new route',
            'rule_ids': [Command.create({
                'name': 'create a move to push location',
                'location_src_id': self.stock_location.id,
                'location_dest_id': push_location.id,
                'company_id': self.env.company.id,
                'action': 'push',
                'auto': 'manual',
                'picking_type_id': self.picking_type_in.id,
                'delay': 2,
            }),
            (0, False, {
                'name': 'create a move to push location',
                'location_src_id': push_location.id,
                'location_dest_id': self.stock_location.id,
                'company_id': self.env.company.id,
                'action': 'push',
                'auto': 'manual',
                'picking_type_id': self.picking_type_in.id,
                'delay': 4,
            })],
        })

        with freeze_time("2023-01-01"):
            wizard = Form(self.env['product.replenish'])
            wizard.route_id = route_no_delay
            self.assertEqual(fields.Datetime.from_string('2023-01-01 00:00:00'), wizard._values['date_planned'])
            wizard.route_id = route_delay
            self.assertEqual(fields.Datetime.from_string('2023-01-07 00:00:00'), wizard._values['date_planned'])

    def test_replenish_no_routes(self):
        product = self.env['product.template'].create({
        'name': 'Brand new product',
        'is_storable': True,
    })
        self.assertEqual(len(product.route_ids), 0)
        wizard = Form(self.env['product.replenish'].with_context(default_product_tmpl_id=product.id))
        self.assertEqual(wizard._values['quantity'], 1)

    def test_replenish_route_from_another_company(self):
        company = self.env['res.company'].sudo().create({'name': 'Company 2'})
        self.env.user.sudo().company_ids += company
        self.env = self.env(context=dict(self.env.context, allowed_company_ids=[self.env.company.id, company.id]))
        self.productA = self.productA.with_env(self.env)
        route = self.env['stock.route'].create({
            'name': 'Test Route',
            'company_id': company.id,
        })
        self.productA.write({'route_ids': [Command.link(route.id)]})
        wizard = Form(self.env['product.replenish'].with_context(default_product_tmpl_id=self.productA.product_tmpl_id.id))
        self.assertFalse(wizard._values['route_id'])

    def test_replenish_route_from_product_category(self):
        """ Open the replenish view and verify that the routes from the product
        category are available.
        """
        route = self.env['stock.route'].create({
            'name': 'Product category route',
            'product_categ_selectable': True
        })
        product_categoryA = self.env["product.category"].create({
            "name": "TestA",
            "route_ids": [Command.link(route.id)]})
        self.productA.write({"categ_id": product_categoryA.id, 'is_storable': True})
        wizard = Form(self.env['product.replenish'].with_context(default_product_tmpl_id=self.productA.product_tmpl_id.id))
        self.assertIn(route.id, wizard._values['allowed_route_ids'])

    def test_replenish_route_follows_warehouse(self):
        """ The allowed routes of the replenish wizard must follow
        the selected warehouse: a route without any rule for the
        warehouse must neither be proposed nor selected.
        """
        warehouse_2 = self.env['stock.warehouse'].sudo().create({
            'name': 'Warehouse 2',
            'code': 'WH2',
            'resupply_wh_ids': [Command.set(self.warehouse_1.ids)],
        })
        self.warehouse_1.resupply_wh_ids = [Command.set(warehouse_2.ids)]
        route_wh1 = self.warehouse_1.resupply_route_ids
        route_wh2 = warehouse_2.resupply_route_ids
        warehouse_3 = self.env['stock.warehouse'].sudo().create({'name': 'Warehouse 3', 'code': 'WH3'})
        self.productA.write({'is_storable': True, 'route_ids': [Command.set((route_wh1 | route_wh2).ids)]})
        wizard = Form(self.env['product.replenish'].with_context(
            default_product_tmpl_id=self.productA.product_tmpl_id.id,
            default_warehouse_id=self.warehouse_1.id,
        ))
        self.assertEqual(wizard.route_id, route_wh1)

        wizard.warehouse_id = warehouse_2
        self.assertEqual(wizard.route_id, route_wh2)

        # No route can resupply the third warehouse
        wizard.warehouse_id = warehouse_3
        self.assertFalse(wizard.route_id)
