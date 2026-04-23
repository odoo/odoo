# Part of Odoo. See LICENSE file for full copyright and licensing details.
import datetime
from freezegun import freeze_time

from odoo.addons.sale_mrp.tests import test_sale_mrp_flow
from odoo.fields import Command
from odoo.tests import common, Form


@common.tagged('post_install', '-at_install')
class TestSaleMrpMargin(test_sale_mrp_flow.TestSaleMrpFlowCommon):

    _test_user_groups = None  # FIXME list needed groups

    def test_kit_cost_calculation(self):
        """ Check that the average cost price is computed correctly after SO confirmation:
            BOM 1:
                - 1 unit of “super kit”:
                    - 2 units of “component a”
            BOM 2:
                - 1 unit of “component a”:
                    - 3 units of "component b"
            1 unit of "component b" = $10
            1 unit of "super kit" = 2 * 3 * $10 = *$60
        """
        super_kit = self._cls_create_product('Super Kit', self.uom_unit)
        (super_kit + self.component_a + self.component_b).categ_id.property_cost_method = 'average'
        self.env['mrp.bom'].create({
            'product_tmpl_id': self.component_a.product_tmpl_id.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [(0, 0, {
                'product_id': self.component_b.id,
                'product_qty': 3.0,
            })]
        })
        self.env['mrp.bom'].create({
            'product_tmpl_id': super_kit.product_tmpl_id.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [(0, 0, {
                'product_id': self.component_a.id,
                'product_qty': 2.0,
            })]
        })
        self.component_b.standard_price = 10
        self.component_a.button_bom_cost()
        super_kit.button_bom_cost()
        so_form = Form(self.env['sale.order'])
        so_form.partner_id = self.partner_a
        with so_form.order_line.new() as line:
            line.product_id = super_kit
        so = so_form.save()
        self.assertEqual(so.order_line.purchase_price, 60)
        so.action_confirm()
        self.assertEqual(so.order_line.purchase_price, 60)

    def test_kit_cost_calculation_2(self):
        """ Check that the average cost price is computed correctly after receipt validation:
            Lovely KIT BOM for 10:
                - 1O unit of Kit $50
                - 10 units of “component b” $10
            -> $60 per Lovely Kit
            SUB KIT BOM:
                - 1 units of “component a” 1 x $30 = $30
                - 2 units of “component b” 2 x $10 = $20
            -> $50 per SUB Kit
        """
        sub_kit, kit = self._cls_create_product('Sub Kit', self.uom_unit), self._cls_create_product('Lovely Kit', self.uom_ten)
        kit.uom_ids = [Command.set([self.uom_unit.id, self.uom_ten.id])]
        self.product_category.property_cost_method = 'average'
        self.product_category.property_valuation = 'real_time'
        (kit + sub_kit + self.component_a + self.component_b).categ_id = self.product_category
        self.env['mrp.bom'].create([
            {
                'product_tmpl_id': sub_kit.product_tmpl_id.id,
                'product_qty': 1.0,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({
                        'product_id': self.component_a.id,
                        'product_qty': 1.0,
                    }),
                    Command.create({
                        'product_id': self.component_b.id,
                        'product_qty': 2.0,
                    }),
                ],
            },
            {
                'product_tmpl_id': kit.product_tmpl_id.id,
                'uom_id': kit.uom_id.id,
                'product_qty': 1.0,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({
                        'product_id': sub_kit.id,
                        'product_qty': 10.0,
                    }),
                    Command.create({
                        'product_id': self.component_b.id,
                        'product_qty': 10.0,
                    }),
                ],
            },
        ])
        self.component_a.standard_price = 30
        self.component_b.standard_price = 10
        sub_kit.action_bom_cost()
        kit.action_bom_cost()
        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': kit.id,
                'product_uom_qty': 3,
                'product_uom_id': self.uom_ten.id
            })]
        })
        self.assertEqual(so.order_line.purchase_price, 600)
        so.action_confirm()
        self.assertEqual(so.order_line.purchase_price, 600)
        for move in so.picking_ids.move_ids:
            move.quantity = move.product_uom_qty
        self.assertRecordValues(so.order_line, [{'purchase_price': 600, 'qty_delivered': 0.0}])
        so.picking_ids.button_validate()
        self.assertEqual(so.picking_ids.state, 'done')
        self.assertRecordValues(so.order_line, [{'purchase_price': 600, 'qty_delivered': 3.0}])
        self.assertEqual(so.order_line.purchase_price, 600)
        # create an invoice to check that the cost price on the invoice line is correct
        inv_1 = so._create_invoices()
        inv_1.action_post()
        self.assertEqual(inv_1.state, 'posted', 'invoice should be in posted state')
        # The cost price on the invoice line should be 600 * 3 = 1800
        self.assertRecordValues(inv_1.line_ids, [
            {'debit': 0.0, 'credit': 3.0},
            {'debit': 0.0, 'credit': 0.45},
            {'debit': 3.45, 'credit': 0.0},
            {'debit': 0.0, 'credit': 1800},
            {'debit': 1800, 'credit': 0.0},
        ])

    def test_kit_cost_calculation_3(self):
        """ Check that the average cost price is correct with different UoM in BoM:
            Product A UoM is pack of ten
            Lovely KIT BOM for 1:
                - 1 unit of Product A
        """
        kit = self._cls_create_product('Lovely Kit', self.uom_unit)
        self.product_category.property_cost_method = 'average'
        self.product_category.property_valuation = 'real_time'
        self.component_a.uom_id = self.uom_ten
        (kit + self.component_a).categ_id = self.product_category
        self.env['mrp.bom'].create([
            {
                'product_tmpl_id': kit.product_tmpl_id.id,
                'product_qty': 1.0,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({
                        'product_id': self.component_a.id,
                        'product_qty': 1.0,
                        'uom_id': self.uom_unit.id,
                    }),
                ],
            }
        ])
        self.component_a.standard_price = 10
        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': kit.id,
                'product_uom_qty': 1,
            })]
        })
        so.action_confirm()
        for move in so.picking_ids.move_ids:
            move.quantity = move.product_uom_qty
        so.picking_ids.button_validate()
        # create an invoice to check that the cost price on the invoice line is correct
        inv_1 = so._create_invoices()
        inv_1.action_post()
        self.assertEqual(inv_1.state, 'posted', 'invoice should be in posted state')
        self.assertRecordValues(inv_1.line_ids, [
            {'debit': 0.0, 'credit': 1.0},
            {'debit': 0.0, 'credit': 0.15},
            {'debit': 1.15, 'credit': 0.0},
            {'debit': 0.0, 'credit': 1.0},
            {'debit': 1.0, 'credit': 0.0}
        ])

    def test_kit_cost_calculation_multi_qty_bom(self):
        """ Check that the average cost price is correctly normalized by bom.product_qty.

            BOM: 12 units of "Kit X" = 12 x Comp A + 12 x Comp B
            Comp A cost = $10, Comp B cost = $20
            Per-unit cost of Kit X = (12*10 + 12*20) / 12 = $30

            Without normalization the cost would incorrectly be 12*10 + 12*20 = $360.
        """
        kit_x = self._cls_create_product('Kit X', self.uom_unit)
        (kit_x + self.component_a + self.component_b).categ_id.property_cost_method = 'average'
        self.env['mrp.bom'].create({
            'product_tmpl_id': kit_x.product_tmpl_id.id,
            'product_qty': 12.0,
            'type': 'phantom',
            'bom_line_ids': [
                (0, 0, {'product_id': self.component_a.id, 'product_qty': 12.0}),
                (0, 0, {'product_id': self.component_b.id, 'product_qty': 12.0}),
            ],
        })
        self.component_a.standard_price = 10
        self.component_b.standard_price = 20
        kit_x.button_bom_cost()

        stock_location = self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)], limit=1,
        ).lot_stock_id
        self.env['stock.quant']._update_available_quantity(self.component_a, stock_location, 100)
        self.env['stock.quant']._update_available_quantity(self.component_b, stock_location, 100)

        so_form = Form(self.env['sale.order'])
        so_form.partner_id = self.partner_a
        with so_form.order_line.new() as line:
            line.product_id = kit_x
        so = so_form.save()
        so.action_confirm()
        self.assertEqual(so.order_line.purchase_price, 30)

    def test_avco_mto_manufacture_delivery_keeps_cost_stable(self):
        """ Ensures that manufacturing moves are ignored when computing the sales order cost,
            and only the outgoing delivery move is taken into account

            MO move: unit value $5
            SO move: unit value $7.5

            The cost should be $7.5 and not $(7.5 + 5)/2
        """
        # need to freezetime due to test being too fast resulting in inconsistent AVCO calculation for in/out moves having the same exact validation date
        with freeze_time() as freeze:
            warehouse = self.company_data['default_warehouse']
            route_mto = warehouse.mto_pull_id.route_id

            self.product_category.property_cost_method = 'average'
            component = self.component_a
            component.categ_id = self.product_category
            component.standard_price = 5.0
            self.env['stock.quant']._update_available_quantity(component, warehouse.lot_stock_id, 10.0)

            product_a = self._cls_create_product('Product A', self.uom_unit, routes=[route_mto])
            product_a.categ_id = self.product_category
            product_a.standard_price = 10.0
            self.env['stock.quant']._update_available_quantity(product_a, warehouse.lot_stock_id, 1.0)

            self.env['mrp.bom'].create({
                'product_tmpl_id': product_a.product_tmpl_id.id,
                'product_qty': 1.0,
                'bom_line_ids': [Command.create({'product_id': component.id, 'product_qty': 1.0})],
            })
            freeze.tick(delta=datetime.timedelta(seconds=2))
            so = self.env['sale.order'].create({
                'partner_id': self.partner_a.id,
                'order_line': [Command.create({
                    'product_id': product_a.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 100.0,
                })],
            })
            so.action_confirm()

            mo = so.mrp_production_ids
            mo.button_mark_done()
            self.assertEqual(mo.state, 'done')
            self.assertEqual(product_a.standard_price, 7.5)
            self.assertEqual(so.order_line.purchase_price, 7.5)

            delivery = so.picking_ids
            delivery.button_validate()
            self.assertEqual(delivery.state, 'done')
            self.assertEqual(product_a.standard_price, 7.5)
            self.assertEqual(so.order_line.purchase_price, 7.5)
<<<<<<< ad1b5696e9e58684ed84439a8eabc6431db7c7c3:addons/sale_mrp/tests/test_margin.py

    def test_fifo_kit_return_and_redelivery_purchase_price(self):
        """ A FIFO kit of 2 components is delivered with components at 100, returned, then the return
        is returned to the customer and consumes the components received at 1. The cost of the
        delivered kit is the one of the second delivery: 2 x 1 = 2.
        """
        warehouse = self.company_data['default_warehouse']
        kit = self._cls_create_product('Kit', self.uom_unit)
        (kit + self.component_a).categ_id = self.stock_account_product_categ
        self.env['mrp.bom'].create({
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [Command.create({'product_id': self.component_a.id, 'product_qty': 2.0})],
        })
        for price_unit in (100.0, 1.0):
            receipt_move = self.env['stock.move'].create({
                'product_id': self.component_a.id,
                'product_uom_qty': 2.0,
                'location_id': self.env.ref('stock.stock_location_suppliers').id,
                'location_dest_id': warehouse.lot_stock_id.id,
                'picking_type_id': warehouse.in_type_id.id,
                'price_unit': price_unit,
                'value_manual': 2.0 * price_unit,
            })
            receipt_move._action_confirm()
            receipt_move.picked = True
            receipt_move._action_done()

        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({'product_id': kit.id, 'product_uom_qty': 1.0})],
        })
        so.action_confirm()
        picking = so.picking_ids
        picking.button_validate()
        for _ in range(2):
            picking = picking._create_return()
            picking.move_ids.product_uom_qty = 2.0
            picking.action_confirm()
            picking.action_assign()
            picking.button_validate()
        self.assertRecordValues(so.order_line, [{'qty_delivered': 1.0, 'purchase_price': 2.0}])

    def test_kit_with_dropshipped_component_purchase_price(self):
        """ A FIFO kit of 1 dropshipped component bought at 10 and 2 components from stock at 20
        is delivered. The cost of the kit is 1 x 10 + 2 x 20 = 50.
        """
        try:
            dropship_route = self.env.ref('stock_dropshipping.route_drop_shipping')
        except ValueError:
            self.skipTest('This test requires the following module: stock_dropshipping')

        kit = self._cls_create_product('Kit', self.uom_unit)
        (kit + self.component_a + self.component_b).categ_id = self.stock_account_product_categ
        self.component_a.write({
            'route_ids': [Command.link(dropship_route.id)],
            'seller_ids': [Command.create({'partner_id': self.partner_b.id, 'price': 10})],
        })
        self.component_b.standard_price = 20
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.component_b.id,
            'location_id': self.company_data['default_warehouse'].lot_stock_id.id,
            'inventory_quantity': 2,
        }).action_apply_inventory()
        self.env['mrp.bom'].create({
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': self.component_a.id, 'product_qty': 1}),
                Command.create({'product_id': self.component_b.id, 'product_qty': 2}),
            ],
        })
        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({'product_id': kit.id})],
        })
        so.action_confirm()

        self.env['purchase.order'].search([('origin', '=', so.name)]).button_confirm()  # noqa: OLS03001
        so.picking_ids.button_validate()
        self.assertRecordValues(so.order_line, [{'qty_delivered': 1, 'purchase_price': 50}])

    def test_avco_kit_partial_exchange_purchase_price(self):
        """ An AVCO kit of 1 component A at 300 and 1 component B at 600 is delivered, then only A
        is returned for exchange and delivered again. The cost of the kit stays 300 + 600 = 900.
        """
        self.product_category.property_cost_method = 'average'
        kit = self._cls_create_product('Kit', self.uom_unit)
        (kit + self.component_a + self.component_b).categ_id = self.product_category
        self.component_a.standard_price = 300
        self.component_b.standard_price = 600
        self.env['stock.quant'].with_context(inventory_mode=True).create([{
            'product_id': component.id,
            'location_id': self.company_data['default_warehouse'].lot_stock_id.id,
            'inventory_quantity': 1,
        } for component in (self.component_a, self.component_b)]).action_apply_inventory()
        self.env['mrp.bom'].create({
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': self.component_a.id, 'product_qty': 1}),
                Command.create({'product_id': self.component_b.id, 'product_qty': 1}),
            ],
        })
        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({'product_id': kit.id})],
        })
        so.action_confirm()
        delivery = so.picking_ids
        delivery.button_validate()

        return_picking = delivery._create_return()
        return_picking.move_ids.filtered(lambda m: m.product_id == self.component_a).product_uom_qty = 1
        return_picking.action_assign()
        return_picking.button_validate()
        return_picking.action_exchange()
        (so.picking_ids - delivery - return_picking).button_validate()
        self.assertRecordValues(so.order_line, [{'qty_delivered': 1, 'purchase_price': 900}])
||||||| 88c25a8a115e237a47921786d9ebd374f58b25a9:addons/sale_mrp_margin/tests/test_sale_mrp_flow.py
=======

    def test_dropshipped_kit_margin(self):
        """Test cost price computation for dropshipped kits after receipt validation.

        Case 1: Dropshipped kits without BOM-line cost share.
        Case 2: Dropshipped kits with BOM-line cost share.

        In both cases, supplier purchase prices should be used since dropshipped
        kit components are exploded into individual PO lines.
        """
        try:
            dropship_route = self.env.ref('stock_dropshipping.route_drop_shipping')
        except ValueError:
            self.skipTest('This test requires the following module: stock_dropshipping')

        categ_goods = self.env.ref('product.product_category_goods')
        kit_1_components = self.kit_1.bom_ids.bom_line_ids.product_id  # components_{a,b,c}
        kit_3_components = self.kit_3.bom_ids.bom_line_ids.product_id  # components_{f,g}
        categ_goods.property_cost_method = 'fifo'
        (self.kit_1 | self.kit_3 | kit_1_components | kit_3_components).write({
            'categ_id': categ_goods.id,
            'route_ids': [Command.link(dropship_route.id)],
        })
        (self.kit_1 | kit_1_components).write({
            'seller_ids': [Command.create({'partner_id': self.partner_b.id, 'price': 30})],
        })
        kit_3_components.write({
            'seller_ids': [Command.create({'partner_id': self.partner_b.id, 'price': 80})],
        })
        self.kit_3.bom_ids.bom_line_ids[0].cost_share = 80
        self.kit_3.bom_ids.bom_line_ids[1].cost_share = 20
        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [
                Command.create({'product_id': self.kit_1.id, 'product_uom_qty': 1.0}),
                Command.create({'product_id': self.kit_3.id, 'product_uom_qty': 1.0}),
            ],
        })
        so.action_confirm()
        po = so.order_line.purchase_line_ids.order_id  # noqa: OLS03028
        po.button_confirm()
        self.assertRecordValues(so.order_line, [
            {'product_id': self.kit_1.id, 'purchase_price': self.kit_1.standard_price},
            {'product_id': self.kit_3.id, 'purchase_price': self.kit_3.standard_price},
        ])
        so.picking_ids.button_validate()
        self.assertRecordValues(po.order_line, [
            {'product_id': self.component_a.id, 'product_uom_qty': 2, 'price_unit': 30.0},
            {'product_id': self.component_b.id, 'product_uom_qty': 1, 'price_unit': 30.0},
            {'product_id': self.component_c.id, 'product_uom_qty': 3, 'price_unit': 30.0},
            {'product_id': self.component_f.id, 'product_uom_qty': 1, 'price_unit': 80.0},
            {'product_id': self.component_g.id, 'product_uom_qty': 2, 'price_unit': 80.0},
        ])
        self.assertRecordValues(so.order_line, [
            {'product_id': self.kit_1.id, 'purchase_price': 180},
            {'product_id': self.kit_3.id, 'purchase_price': 240},
        ])
>>>>>>> f5b0fed7645824d9b37fc8fca6a2aeb102358cc2:addons/sale_mrp_margin/tests/test_sale_mrp_flow.py
