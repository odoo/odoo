# Part of Odoo. See LICENSE file for full copyright and licensing details.

from freezegun import freeze_time

from odoo.tests import Form, HttpCase, tagged

from odoo import Command
from odoo.addons.base.tests.common import BaseCommon


@tagged('post_install', '-at_install')
class TestSaleMrpKitBom(BaseCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref('base.user_admin').write({
            'email': 'mitchell.admin@example.com',
        })
        cls.env.user.group_ids += cls.quick_ref('product.group_product_variant')
        cls.company_2 = cls.env['res.company'].create({'name': 'Company 2'})
        cls.customer_1 = cls.env['res.partner'].create({'name': 'Customer 1'})

    def _create_product(self, name, storable, price):
        return self.env['product.product'].create({
            'name': name,
            'is_storable': storable,
            'standard_price': price,
        })

    def test_reset_avco_kit(self):
        """
        Test a specific use case : One product with 2 variant, each variant has its own BoM with either component_1 or
        component_2. Create a SO for one of the variant, confirm, cancel, reset to draft and then change the product of
        the SO -> There should be no traceback
        """
        component_1 = self.env['product.product'].create({'name': 'compo 1'})
        component_2 = self.env['product.product'].create({'name': 'compo 2'})

        product_category = self.env['product.category'].create({
            'name': 'test avco kit',
            'property_cost_method': 'average'
        })
        attributes = self.env['product.attribute'].create({'name': 'Legs'})
        steel_legs = self.env['product.attribute.value'].create({'attribute_id': attributes.id, 'name': 'Steel'})
        aluminium_legs = self.env['product.attribute.value'].create(
            {'attribute_id': attributes.id, 'name': 'Aluminium'})

        product_template = self.env['product.template'].create({
            'name': 'test product',
            'categ_id': product_category.id,
            'attribute_line_ids': [(0, 0, {
                'attribute_id': attributes.id,
                'value_ids': [(6, 0, [steel_legs.id, aluminium_legs.id])]
            })]
        })
        product_variant_ids = product_template.product_variant_ids
        # BoM 1 with component_1
        self.env['mrp.bom'].create({
            'product_id': product_variant_ids[0].id,
            'product_tmpl_id': product_variant_ids[0].product_tmpl_id.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [(0, 0, {'product_id': component_1.id, 'product_qty': 1})]
        })
        # BoM 2 with component_2
        self.env['mrp.bom'].create({
            'product_id': product_variant_ids[1].id,
            'product_tmpl_id': product_variant_ids[1].product_tmpl_id.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [(0, 0, {'product_id': component_2.id, 'product_qty': 1})]
        })
        partner = self.env['res.partner'].create({'name': 'Testing Man'})
        so = self.env['sale.order'].create({
            'partner_id': partner.id,
        })
        # Create the order line
        self.env['sale.order.line'].create({
            'name': "Order line",
            'product_id': product_variant_ids[0].id,
            'order_id': so.id,
        })
        so.action_confirm()
        so._action_cancel()
        so.action_draft()
        with Form(so) as so_form:
            with so_form.order_line.edit(0) as order_line_change:
                # The actual test, there should be no traceback here
                order_line_change.product_id = product_variant_ids[1]

    def test_sale_mrp_kit_cost(self):
        """
         Check the total cost of a KIT:
            # BoM of Kit A:
                # - BoM Type: Kit
                # - Quantity: 1
                # - Components:
                # * 1 x Component A (Cost: $ 6, QTY: 1, UOM: Dozens)
                # * 1 x Component B (Cost: $ 10, QTY: 2, UOM: Unit)
            # cost of Kit A = (6 * 1 * 12) + (10 * 2) = $ 92
        """
        self.customer = self.env['res.partner'].create({
            'name': 'customer'
        })

        self.kit_product = self._create_product('Kit Product', True, 1.00)
        # Creating components
        self.component_a = self._create_product('Component A', True, 1.00)
        self.component_a.product_tmpl_id.standard_price = 6
        self.component_b = self._create_product('Component B', True, 1.00)
        self.component_b.product_tmpl_id.standard_price = 10

        cat = self.env['product.category'].create({
            'name': 'fifo',
            'property_cost_method': 'fifo'
        })
        self.kit_product.product_tmpl_id.categ_id = cat
        self.component_a.product_tmpl_id.categ_id = cat
        self.component_b.product_tmpl_id.categ_id = cat

        self.bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.kit_product.product_tmpl_id.id,
            'product_qty': 1.0,
            'type': 'phantom'
        })

        self.env['mrp.bom.line'].create({
                'product_id': self.component_a.id,
                'product_qty': 1.0,
                'bom_id': self.bom.id,
                'uom_id': self.env.ref('uom.product_uom_dozen').id,
        })
        self.env['mrp.bom.line'].create({
                'product_id': self.component_b.id,
                'product_qty': 2.0,
                'bom_id': self.bom.id,
                'uom_id': self.env.ref('uom.product_uom_unit').id,
        })

        # Create a SO with one unit of the kit product
        so = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                (0, 0, {
                    'name': self.kit_product.name,
                    'product_id': self.kit_product.id,
                    'product_uom_qty': 1.0,
                })],
        })
        so.action_confirm()
        line = so.order_line
        self.assertEqual(line.move_ids.mapped('description_picking'), ['Kit Product - 1/2', 'Kit Product - 2/2'])
        self.kit_product.button_bom_cost()
        self.assertEqual(self.kit_product.standard_price, 92, "The cost of the kit must be the total cost of the components multiplied by their unit of measure")

    def test_qty_delivered_with_bom(self):
        """Check the quantity delivered, when a bom line has a non integer quantity"""

        self.env.ref('uom.decimal_product_uom').digits = 5

        self.kit = self._create_product('Kit', True, 0.00)
        self.comp = self._create_product('Component', True, 0.00)

        # Create BoM for Kit
        bom_product_form = Form(self.env['mrp.bom'])
        bom_product_form.product_tmpl_id = self.kit.product_tmpl_id
        bom_product_form.product_qty = 1.0
        bom_product_form.type = 'phantom'
        with bom_product_form.bom_line_ids.new() as bom_line:
            bom_line.product_id = self.comp
            bom_line.product_qty = 0.08600
        self.bom = bom_product_form.save()


        self.customer = self.env['res.partner'].create({
            'name': 'customer',
        })

        so = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                (0, 0, {
                    'name': self.kit.name,
                    'product_id': self.kit.id,
                    'product_uom_qty': 10.0,
                    'price_unit': 1,
                    'tax_ids': False,
                })],
        })
        so.action_confirm()

        self.assertTrue(so.picking_ids)
        self.assertEqual(so.order_line.qty_delivered, 0)

        picking = so.picking_ids
        picking.move_ids.write({'quantity': 0.86000, 'picked': True})
        picking.button_validate()

        # Checks the delivery amount (must be 10).
        self.assertEqual(so.order_line.qty_delivered, 10)

    def test_qty_delivered_with_bom_using_kit(self):
        """Check the quantity delivered, when one product is a kit
        and his bom uses another product that is also a kit"""

        self.kitA = self._create_product('Kit A', False, 0.00)
        self.kitB = self._create_product('Kit B', False, 0.00)
        self.compA = self._create_product('ComponentA', False, 0.00)
        self.compB = self._create_product('ComponentB', False, 0.00)

        # Create BoM for KitB
        bom_product_formA = Form(self.env['mrp.bom'])
        bom_product_formA.product_tmpl_id = self.kitB.product_tmpl_id
        bom_product_formA.product_qty = 1.0
        bom_product_formA.type = 'phantom'
        with bom_product_formA.bom_line_ids.new() as bom_line:
            bom_line.product_id = self.compA
            bom_line.product_qty = 1
        with bom_product_formA.bom_line_ids.new() as bom_line:
            bom_line.product_id = self.compB
            bom_line.product_qty = 1
        self.bomA = bom_product_formA.save()

        # Create BoM for KitA
        bom_product_formB = Form(self.env['mrp.bom'])
        bom_product_formB.product_tmpl_id = self.kitA.product_tmpl_id
        bom_product_formB.product_qty = 1.0
        bom_product_formB.type = 'phantom'
        with bom_product_formB.bom_line_ids.new() as bom_line:
            bom_line.product_id = self.compA
            bom_line.product_qty = 1
        with bom_product_formB.bom_line_ids.new() as bom_line:
            bom_line.product_id = self.kitB
            bom_line.product_qty = 1
        self.bomB = bom_product_formB.save()

        self.customer = self.env['res.partner'].create({
            'name': 'customer',
        })

        so = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                (0, 0, {
                    'name': self.kitA.name,
                    'product_id': self.kitA.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 1,
                    'tax_ids': False,
                })],
        })
        so.action_confirm()

        self.assertTrue(so.picking_ids)
        self.assertEqual(so.order_line.qty_delivered, 0)

        picking = so.picking_ids
        picking.button_validate()

        # Checks the delivery amount (must be 1).
        self.assertEqual(so.order_line.qty_delivered, 1)

    def test_display_qty_widget_kit_of_kit(self):
        """ Check that the QtyAtDateWidget is not displayed
        for a kit containing another kit.
        """
        bulk_kit = self._create_product('Bulk Kit Product', True, 1.00)
        useful_kit = self._create_product('Useful Kit Product', False, 1.00)
        component_a = self._create_product('Component A', False, 1.00)
        self.env['mrp.bom'].create([
            {
            'product_tmpl_id': kit.product_tmpl_id.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({
                    'product_id': component.id,
                    'product_qty': 10.0,
                }),
            ],
            } for component, kit in [(component_a, useful_kit), (useful_kit, bulk_kit)]
        ])
        so = self.env['sale.order'].with_company(self.company_2).create({
            'partner_id': self.customer_1.id,
            'order_line': [
                Command.create({
                    'name': bulk_kit.name,
                    'product_id': bulk_kit.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 1,
                    'tax_ids': False,
                })],
            'company_id': self.env.company.id,
        })
        self.assertFalse(so.order_line.display_qty_widget)

        so.action_confirm()
        self.assertFalse(so.order_line.display_qty_widget)

    def test_sale_kit_show_kit_in_delivery(self):
        """Create a kit with 2 product and activate 2 steps
            delivery and check that every stock move contains
            a bom_line_id
        """

        wh = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        wh.write({'delivery_steps': 'pick_ship'})

        kitA = self._create_product('Kit Product', True, 0.00)
        compA = self._create_product('ComponentA', True, 0.00)
        compB = self._create_product('ComponentB', True, 0.00)

        # Create BoM for KitB
        bom_product_formA = Form(self.env['mrp.bom'])
        bom_product_formA.product_tmpl_id = kitA.product_tmpl_id
        bom_product_formA.product_qty = 1.0
        bom_product_formA.type = 'phantom'
        with bom_product_formA.bom_line_ids.new() as bom_line:
            bom_line.product_id = compA
            bom_line.product_qty = 1
        with bom_product_formA.bom_line_ids.new() as bom_line:
            bom_line.product_id = compB
            bom_line.product_qty = 1
        bom_product_formA.save()

        customer = self.env['res.partner'].create({
            'name': 'customer',
        })

        so = self.env['sale.order'].create({
            'partner_id': customer.id,
            'order_line': [
                (0, 0, {
                    'name': kitA.name,
                    'product_id': kitA.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 1,
                    'tax_ids': False,
                })]
        })
        so.action_confirm()

        pick = so.picking_ids[0]
        self.assertTrue(pick.move_ids[0].bom_line_id, "All component from kits should have a bom line")
        self.assertTrue(pick.move_ids[1].bom_line_id, "All component from kits should have a bom line")
        pick.move_ids.write({'quantity': 1, 'picked': True})
        pick.button_validate()

        ship = so.picking_ids[1]
        self.assertTrue(ship.move_ids[0].bom_line_id, "All component from kits should have a bom line")
        self.assertTrue(ship.move_ids[1].bom_line_id, "All component from kits should have a bom line")

    def test_qty_delivered_with_bom_using_kit2(self):
        """Create 2 kits products that have common components and activate 2 steps delivery
           Then create a sale order with these 2 products, and put everything in a pack in
           the first step of the delivery. After the shipping is done, check the done quantity
           is correct for each products.
        """

        wh = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        wh.write({'delivery_steps': 'pick_ship'})

        kitAB = self._create_product('Kit AB', True, 0.00)
        kitABC = self._create_product('Kit ABC', True, 0.00)
        compA = self._create_product('ComponentA', True, 0.00)
        compB = self._create_product('ComponentB', True, 0.00)
        compC = self._create_product('ComponentC', True, 0.00)

        # Create BoM for KitB
        bom_product_formA = Form(self.env['mrp.bom'])
        bom_product_formA.product_tmpl_id = kitAB.product_tmpl_id
        bom_product_formA.product_qty = 1.0
        bom_product_formA.type = 'phantom'
        with bom_product_formA.bom_line_ids.new() as bom_line:
            bom_line.product_id = compA
            bom_line.product_qty = 1
        with bom_product_formA.bom_line_ids.new() as bom_line:
            bom_line.product_id = compB
            bom_line.product_qty = 1
        bom_product_formA.save()

        # Create BoM for KitA
        bom_product_formB = Form(self.env['mrp.bom'])
        bom_product_formB.product_tmpl_id = kitABC.product_tmpl_id
        bom_product_formB.product_qty = 1.0
        bom_product_formB.type = 'phantom'
        with bom_product_formB.bom_line_ids.new() as bom_line:
            bom_line.product_id = compA
            bom_line.product_qty = 1
        with bom_product_formB.bom_line_ids.new() as bom_line:
            bom_line.product_id = compB
            bom_line.product_qty = 1
        with bom_product_formB.bom_line_ids.new() as bom_line:
            bom_line.product_id = compC
            bom_line.product_qty = 1
        bom_product_formB.save()

        customer = self.env['res.partner'].create({
            'name': 'customer',
        })

        so = self.env['sale.order'].create({
            'partner_id': customer.id,
            'order_line': [
                (0, 0, {
                    'name': kitAB.name,
                    'product_id': kitAB.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 1,
                    'tax_ids': False,
                }),
                (0, 0, {
                    'name': kitABC.name,
                    'product_id': kitABC.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 1,
                    'tax_ids': False,
                })],
        })
        so.action_confirm()

        pick = so.picking_ids[0]
        for move in pick.move_ids:
            move.write({'quantity': 1, 'picked': True})

        pick.action_put_in_pack()
        pick.button_validate()

        ship = so.picking_ids[1]

        for move_line in ship.move_line_ids:
            self.assertEqual(move_line.move_id.product_uom_qty, move_line.quantity, "Quantity done should be equal to the quantity reserved in the move line")

    def test_kit_in_delivery_slip(self):
        """
        Suppose this structure:
        Sale order:
            - Kit 1 with a sales description("test"):
                |- Compo 1
            - Product 1
            - Kit 2
                * Variant 1
                    - Compo 1
                * Variant 2
                    - Compo 1
            - Kit 4:
                - Compo 1
            - Kit 5
                - Kit 4
                - Compo 1

        This test ensures that, when delivering a Kit product with a sales description,
        the delivery report is correctly printed with all the products.
        """
        kit_1, component_1, product_1, kit_3, kit_4 = self.env['product.product'].create([{
            'name': n,
            'is_storable': True,
        } for n in ['Kit 1', 'Compo 1', 'Product 1', 'Kit 3', 'Kit 4']])
        kit_1.description_sale = "test"

        self.env['mrp.bom'].create([{
            'product_tmpl_id': kit_1.product_tmpl_id.id,
            'product_qty': 1,
            'type': 'phantom',
            'bom_line_ids': [
                (0, 0, {'product_id': component_1.id, 'product_qty': 1}),
            ],
        }])
        colors = ['red', 'blue']
        prod_attr = self.env['product.attribute'].create({'name': 'Color', 'create_variant': 'always'})
        prod_attr_values = self.env['product.attribute.value'].create([{'name': color, 'attribute_id': prod_attr.id, 'sequence': 1} for color in colors])
        kit_2 = self.env['product.template'].create({
            'name': 'Kit 2',
            'attribute_line_ids': [(0, 0, {
                'attribute_id': prod_attr.id,
                'value_ids': [(6, 0, prod_attr_values.ids)]
            })]
        })
        self.env['mrp.bom'].create([{
            'product_tmpl_id': kit_2.id,
            'product_id': kit_2.product_variant_ids[0].id,
            'product_qty': 1,
            'type': 'phantom',
            'bom_line_ids': [
                (0, 0, {'product_id': component_1.id, 'product_qty': 1}),
            ],
        }])
        self.env['mrp.bom'].create([{
            'product_tmpl_id': kit_2.id,
            'product_id': kit_2.product_variant_ids[1].id,
            'product_qty': 1,
            'type': 'phantom',
            'bom_line_ids': [
                (0, 0, {'product_id': component_1.id, 'product_qty': 1}),
            ],
        }])
        self.env['mrp.bom'].create([{
            'product_tmpl_id': kit_3.product_tmpl_id.id,
            'product_qty': 1,
            'type': 'phantom',
            'bom_line_ids': [
                (0, 0, {'product_id': component_1.id, 'product_qty': 1}),
            ],
        }])
        self.env['mrp.bom'].create([{
            'product_tmpl_id': kit_4.product_tmpl_id.id,
            'product_qty': 1,
            'type': 'phantom',
            'bom_line_ids': [
                (0, 0, {'product_id': component_1.id, 'product_qty': 1}),
                (0, 0, {'product_id': kit_3.id, 'product_qty': 1}),
            ],
        }])
        customer = self.env['res.partner'].create({
            'name': 'customer',
        })
        so = self.env['sale.order'].create({
            'partner_id': customer.id,
            'order_line': [
                (0, 0, {
                    'product_id': kit_1.id,
                    'product_uom_qty': 1.0,
                }),
                (0, 0, {
                    'product_id': product_1.id,
                    'product_uom_qty': 1.0,
                }),
                (0, 0, {
                    'product_id': kit_2.product_variant_ids[0].id,
                    'product_uom_qty': 1.0,
                }),
                (0, 0, {
                    'product_id': kit_2.product_variant_ids[1].id,
                    'product_uom_qty': 1.0,
                }),
                (0, 0, {
                    'product_id': kit_3.id,
                    'product_uom_qty': 1.0,
                }),
                (0, 0, {
                    'product_id': kit_4.id,
                    'product_uom_qty': 1.0,
                })],
        })
        so.action_confirm()
        picking = so.picking_ids
        self.assertEqual(len(so.picking_ids.move_ids), 7)
        picking.move_ids.write({'quantity': 1, 'picked': True})
        picking.button_validate()
        self.assertEqual(picking.state, 'done')

        html_report = self.env['ir.actions.report']._render_qweb_html('stock.report_deliveryslip', picking.ids)[0].decode('utf-8').split('\n')
        keys = [
            "Kit 1", "Compo 1", "Kit 2 (red)", "Compo 1", "Kit 2 (blue)", "Compo 1",
            "Kit 3", "Compo 1", "Kit 4", "Compo 1",
            "Products not associated with a kit", "Product 1",
        ]
        for line in html_report:
            if not keys:
                break
            if keys[0] in line:
                keys = keys[1:]
        self.assertFalse(keys, "All keys should be in the report with the defined order")

    def test_sale_multistep_kit_qty_change(self):
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        warehouse.write({'delivery_steps': 'pick_ship'})
        self.partner = self.env['res.partner'].create({'name': 'Test Partner'})

        kit_prod = self._create_product('kit_prod', 'product', 0.00)
        sub_kit = self._create_product('sub_kit', 'product', 0.00)
        component = self._create_product('component', 'product', 0.00)
        component.uom_id = self.env.ref('uom.product_uom_dozen')
        self.env['stock.quant']._update_available_quantity(component, warehouse.lot_stock_id, 30)
        # 6 kit_prod == 5 component
        self.env['mrp.bom'].create([{  # 2 kit_prod == 5 sub_kit
            'product_tmpl_id': kit_prod.product_tmpl_id.id,
            'product_qty': 2.0,
            'type': 'phantom',
            'bom_line_ids': [(0, 0, {
                'product_id': sub_kit.id,
                'product_qty': 5,
            })],
        }, {  # 3 sub_kit == 1 component
            'product_tmpl_id': sub_kit.product_tmpl_id.id,
            'product_qty': 3.0,
            'type': 'phantom',
            'bom_line_ids': [(0, 0, {
                'product_id': component.id,
                'product_qty': 1,
            })],
        }])

        so = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {
                'name': kit_prod.name,
                'product_id': kit_prod.id,
                'product_uom_qty': 30,
            })],
        })
        # Validate the SO
        so.action_confirm()
        picking_pick = so.picking_ids[0]
        picking_pick.picking_type_id.create_backorder = 'never'

        # Check the component qty in the created picking should be 25
        self.assertEqual(picking_pick.move_ids.product_qty, 30 * 5 / 6)

        # Update the kit quantity in the SO
        so.order_line[0].product_uom_qty = 60
        # Check the component qty after the update should be 50
        self.assertEqual(picking_pick.move_ids.product_qty, 60 * 5 / 6)

        # Deliver half the quantity 25 component == 30 kit_prod
        picking_pick.move_ids.quantity = 25
        picking_pick.button_validate()

        picking_ship = so.picking_ids[1]
        picking_ship.picking_type_id.create_backorder = 'never'
        picking_ship.move_ids.quantity = 25
        picking_ship.button_validate()
        self.assertEqual(so.order_line.qty_delivered, 25 / 5 * 6)

        # Return 10 components
        return_pick = picking_ship._create_return()
        return_pick.move_ids.product_uom_qty = 10
        return_pick.action_assign()

        # Process all components and validate the return
        return_pick.button_validate()
        self.assertEqual(so.order_line.qty_delivered, 15 / 5 * 6)

        # Resend 5 components
        return_pick_2 = return_pick._create_return()
        return_pick_2.move_ids.product_uom_qty = 5
        return_pick_2.action_assign()

        # Validate the return
        return_pick_2.button_validate()
        self.assertEqual(so.order_line.qty_delivered, 20 / 5 * 6)

    def test_sale_kit_qty_change(self):

        # Create access rule preventing access to all records (but not to the model)
        mrp_bom_model = self.env['ir.model']._get('mrp.bom')
        self.env['ir.access'].search([('model_id', '=', mrp_bom_model.id)]).unlink()
        self.env['ir.access'].create({
            'name': "No one allowed to access BoMs",
            'model_id': mrp_bom_model.id,
            'operation': 'crud',
            'domain': "[('id', '=', 0)]",
        })

        # Create BoM
        kit_product = self._create_product('Kit Product', 'product', 1)
        component_a = self._create_product('Component A', 'product', 1)
        self.env['mrp.bom'].create({
            'product_id': kit_product.id,
            'product_tmpl_id': kit_product.product_tmpl_id.id,
            'product_qty': 1,
            'type': 'phantom',
            'bom_line_ids': [(0, 0, {'product_id': component_a.id, 'product_qty': 1})]
        })

        # Create sale order
        partner = self.env['res.partner'].create({'name': 'Testing Man'})
        so = self.env['sale.order'].create({
            'partner_id': partner.id,
        })
        sol = self.env['sale.order.line'].create({
            'name': "Order line",
            'product_id': kit_product.id,
            'order_id': so.id,
        })
        so.action_confirm()

        user_admin = self.env['res.users'].search([('login', '=', 'admin')])
        sol.with_user(user_admin).write({'product_uom_qty': 5})

        self.assertEqual(sum(sol.move_ids.mapped('product_uom_qty')), 5)

    def test_sale_kit_with_mto_components_qty_change(self):
        """
        Check that updating the demand on a sale order line for a kit product
        updates the associated deliveries accordingly
        """
        partner = self.env['res.partner'].create({'name': 'Test Partner'})
        warehouse = self.env.ref('stock.warehouse0')
        mto_route = warehouse.mto_pull_id.route_id
        mto_route.action_unarchive()
        kit_product, comp, mto_comp, subcomp = self.env['product.product'].create([
            {
                'name': 'kit_product',
                'is_storable': True,
                'route_ids': [],
            },
            {
                'name': 'component',
                'is_storable': True,
                'route_ids': [],
            },
            {
                'name': 'mto_component',
                'is_storable': True,
                'route_ids': [Command.set([mto_route.id])],
            },
            {
                'name': 'subcomponent',
                'is_storable': True,
                'route_ids': [],
            },
        ])
        self.env['stock.quant']._update_available_quantity(comp, warehouse.lot_stock_id, 30.0)
        self.env['mrp.bom'].create([
            {  # 2 kit_prod -> 5 comp and 3 mto_comp
                'product_tmpl_id': kit_product.product_tmpl_id.id,
                'product_qty': 2.0,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({'product_id': comp.id, 'product_qty': 5}),
                    Command.create({'product_id': mto_comp.id, 'product_qty': 3}),
                ],
            },
            {  # bom to manufacture mto_comp
                'product_tmpl_id': mto_comp.product_tmpl_id.id,
                'product_qty': 1.0,
                'bom_line_ids': [
                    Command.create({'product_id': subcomp.id, 'product_qty': 1}),
                ],
            }
        ])

        so = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [
                Command.create({
                    'name': kit_product.name,
                    'product_id': kit_product.id,
                    'product_uom_qty': 4,
            })],
        })
        # confirm the SO and check the delivery
        so.action_confirm()
        self.assertRecordValues(so.picking_ids.move_ids.sorted('product_uom_qty'), [
            {'product_id': mto_comp.id, 'product_uom_qty': 6.0},
            {'product_id': comp.id, 'product_uom_qty': 10.0},
        ])
        with Form(so) as so_form:
            with so_form.order_line.edit(0) as line_form:
                line_form.product_uom_qty = 10
        # the moves assocaited to the mto component are expected to be separated as
        # the are linked to a different MO
        self.assertRecordValues(so.picking_ids.move_ids.sorted('product_uom_qty'), [
            {'product_id': mto_comp.id, 'product_uom_qty': 6.0},
            {'product_id': mto_comp.id, 'product_uom_qty': 9.0},
            {'product_id': comp.id, 'product_uom_qty': 25.0},
        ])

    def test_sale_kit_duplicated_component_qty_change(self):
        """
        Check that repeatedly increasing the ordered quantity of a kit that lists the same
        component on two of its BoM lines updates each component demand proportionally.
        """
        partner = self.env['res.partner'].create({'name': 'Test Partner'})
        kit_product = self._create_product('Kit', True, 1)
        comp = self._create_product('Component', True, 1)
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': kit_product.product_tmpl_id.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': comp.id, 'product_qty': 1}),
                Command.create({'product_id': comp.id, 'product_qty': 2}),
            ],
        })
        so = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [
                Command.create({
                    'name': kit_product.name,
                    'product_id': kit_product.id,
                    'product_uom_qty': 1,
                }),
            ],
        })
        so.action_confirm()
        self.assertRecordValues(so.picking_ids.move_ids.sorted(lambda m: m.bom_line_id.id), [
            {'product_id': comp.id, 'bom_line_id': bom.bom_line_ids[0].id, 'product_uom_qty': 1.0},
            {'product_id': comp.id, 'bom_line_id': bom.bom_line_ids[1].id, 'product_uom_qty': 2.0},
        ])

        so.order_line.product_uom_qty = 2
        self.assertRecordValues(so.picking_ids.move_ids.sorted(lambda m: m.bom_line_id.id), [
            {'product_id': comp.id, 'bom_line_id': bom.bom_line_ids[0].id, 'product_uom_qty': 2.0},
            {'product_id': comp.id, 'bom_line_id': bom.bom_line_ids[1].id, 'product_uom_qty': 4.0},
        ])

        so.order_line.product_uom_qty = 3
        self.assertRecordValues(so.picking_ids.move_ids.sorted(lambda m: m.bom_line_id.id), [
            {'product_id': comp.id, 'bom_line_id': bom.bom_line_ids[0].id, 'product_uom_qty': 3.0},
            {'product_id': comp.id, 'bom_line_id': bom.bom_line_ids[1].id, 'product_uom_qty': 6.0},
        ])

    def test_inter_company_qty_delivered_with_kit(self):
        """
        Test that the delivered quantity is updated on a sale order line when selling a kit
        through an inter-company transaction.
        """
        self.env.user.write({'group_ids': [(4, self.env.ref('base.group_multi_company').id)]})
        # Create the kit product and BoM
        kit_product = self._create_product('Kit', 'product', 1)
        component_product = self._create_product('Component', 'product', 1)
        self.env['mrp.bom'].create({
            'product_id': kit_product.id,
            'product_tmpl_id': kit_product.product_tmpl_id.id,
            'product_qty': 1,
            'type': 'phantom',
            'bom_line_ids': [(0, 0, {'product_id': component_product.id, 'product_qty': 1})]
        })

        # Create the sale order with a partner that uses the inter company location
        inter_comp_location = self.env.ref('stock.stock_location_inter_company')
        partner = self.env['res.partner'].create({'name': 'Testing Partner'})
        partner.property_stock_customer = inter_comp_location
        partner.property_stock_supplier = inter_comp_location
        so = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [
                (0, 0, {
                    'name': kit_product.name,
                    'product_id': kit_product.id,
                    'product_uom_qty': 1.0,
                })
            ]
        })
        so.action_confirm()

        self.assertTrue(so.picking_ids)
        self.assertEqual(so.order_line.qty_delivered, 0)

        picking = so.picking_ids
        picking.move_ids.write({'quantity': 1, 'picked': True})
        picking.button_validate()

        self.assertEqual(so.order_line.qty_delivered, 1)

    def test_inter_company_resupply_qty_delivered_with_kit(self):
        """Check that the shipment and the receipt resupplying the components of a kit sold by another company
        through the inter-company transit do not count on the delivered quantity of the sale order line."""
        company_a, company_b = self.env.company, self.company_2
        wh_a = self.env['stock.warehouse'].search([('company_id', '=', company_a.id)], limit=1)
        wh_b = self.env['stock.warehouse'].search([('company_id', '=', company_b.id)], limit=1)
        interco_location = self.env.ref('stock.stock_location_inter_company')
        customer_location = self.env.ref('stock.stock_location_customers')

        kit = self._create_product('Kit', False, 1)
        component = self._create_product('Component', True, 1)
        self.env['mrp.bom'].create({
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'company_id': False,
            'bom_line_ids': [Command.create({'product_id': component.id, 'product_qty': 2})],
        })
        self.env['stock.quant']._update_available_quantity(component, wh_a.lot_stock_id, 10.0)
        component.route_ids = self.env['stock.route'].create({
            'name': 'Resupply B from A via Interco',
            'company_id': False,
            'rule_ids': [
                Command.create({
                    'name': 'Co B to Customer',
                    'action': 'pull',
                    'location_src_id': wh_b.lot_stock_id.id,
                    'location_dest_id': customer_location.id,
                    'picking_type_id': wh_b.out_type_id.id,
                    'procure_method': 'make_to_order',
                    'company_id': company_b.id,
                }),
                Command.create({
                    'name': 'Interco to Co B',
                    'action': 'pull',
                    'location_src_id': interco_location.id,
                    'location_dest_id': wh_b.lot_stock_id.id,
                    'picking_type_id': wh_b.in_type_id.id,
                    'procure_method': 'make_to_order',
                    'company_id': company_b.id,
                }),
                Command.create({
                    'name': 'Co A to Interco',
                    'action': 'pull',
                    'location_src_id': wh_a.lot_stock_id.id,
                    'location_dest_id': interco_location.id,
                    'picking_type_id': wh_a.out_type_id.id,
                    'procure_method': 'make_to_stock',
                    'company_id': company_a.id,
                    'location_dest_from_rule': True,
                }),
            ],
        })

        so = self.env['sale.order'].with_company(company_b).create({
            'partner_id': self.customer_1.id,
            'company_id': company_b.id,
            'warehouse_id': wh_b.id,
            'order_line': [Command.create({'product_id': kit.id, 'product_uom_qty': 5.0})],
        })
        so.action_confirm()

        moves = self.env['stock.move'].search([('product_id', '=', component.id)], order='id')
        self.assertRecordValues(moves, [
            {'location_id': wh_b.lot_stock_id.id, 'location_dest_id': customer_location.id, 'company_id': company_b.id, 'sale_line_id': so.order_line.id},
            {'location_id': interco_location.id, 'location_dest_id': wh_b.lot_stock_id.id, 'company_id': company_b.id, 'sale_line_id': so.order_line.id},
            {'location_id': wh_a.lot_stock_id.id, 'location_dest_id': interco_location.id, 'company_id': company_a.id, 'sale_line_id': so.order_line.id},
        ])
        delivery = so.picking_ids.filtered(lambda p: p.picking_type_id == wh_b.out_type_id)
        receipt_b = so.picking_ids.filtered(lambda p: p.picking_type_id == wh_b.in_type_id)
        shipment_a = so.picking_ids.filtered(lambda p: p.picking_type_id == wh_a.out_type_id)
        shipment_a.move_ids.quantity = 10.0
        shipment_a.with_company(company_a).button_validate()
        self.assertEqual(so.order_line.qty_delivered, 0.0)

        receipt_b.move_ids.quantity = 10.0
        receipt_b.with_company(company_b).button_validate()
        self.assertEqual(so.order_line.qty_delivered, 0.0)

        delivery.move_ids.quantity = 10.0
        delivery.with_company(company_b).button_validate()
        self.assertEqual(so.order_line.qty_delivered, 5.0)

    def test_kit_component_packaging_uom_not_converted_so(self):
        """ The delivery move of a kit component must keep the component's own
        UoM as packaging UoM."""
        uom_unit = self.env.ref('uom.product_uom_unit')
        uom_kg = self.env.ref('uom.product_uom_kgm')
        kit, component = self.env['product.product'].create([
            {'name': 'Kit UoM', 'uom_id': uom_unit.id},
            {'name': 'Comp Kg', 'is_storable': True, 'uom_id': uom_kg.id},
        ])
        self.env['mrp.bom'].create({
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [Command.create({'product_id': component.id, 'product_qty': 1.0})],
        })
        so = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [Command.create({'product_id': kit.id, 'product_uom_qty': 1.0})],
        })
        so.action_confirm()
        component_move = so.picking_ids.move_ids
        self.assertEqual(component_move.uom_id, uom_kg)
        self.assertEqual(component_move.packaging_uom_id, uom_kg)

    @freeze_time('2020-01-15')
    def test_qty_delivered_at_date_with_bom(self):
        """Check the quantity delivered at date is correct for a sale order with a kit"""

        self.kit = self._create_product('Kit', True, 0.00)
        self.comp = self._create_product('Component', True, 0.00)

        # Create BoM for Kit
        bom_product_form = Form(self.env['mrp.bom'])
        bom_product_form.product_tmpl_id = self.kit.product_tmpl_id
        bom_product_form.product_qty = 1.0
        bom_product_form.type = 'phantom'
        with bom_product_form.bom_line_ids.new() as bom_line:
            bom_line.product_id = self.comp
            bom_line.product_qty = 1
        self.bom = bom_product_form.save()

        self.customer = self.env['res.partner'].create({
            'name': 'customer',
        })

        so = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                Command.create({
                    'name': self.kit.name,
                    'product_id': self.kit.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 1,
                    'tax_ids': False,
                })],
        })
        so.action_confirm()
        picking = so.picking_ids
        picking.move_ids.write({'quantity': 1, 'picked': True})
        picking.button_validate()

        self.assertEqual(so.with_context({'accrual_entry_date': '2020-01-15'}).order_line.qty_delivered_at_date, 1)
        self.assertEqual(so.with_context({'accrual_entry_date': '2020-01-10'}).order_line.qty_delivered_at_date, 0)


@tagged('post_install', '-at_install')
class TestSaleMrpKitPortalReturn(BaseCommon, HttpCase):

    _test_user_groups = None  # FIXME list needed groups

    def test_portal_return_data_kit_components(self):
        """ The portal return dialog should show the delivered components of a kit, not the kit """
        self.env.company.allow_spontaneous_returns = True
        portal_user = self._create_new_portal_user()
        component_1, component_2 = self.env['product.product'].create([
            {'name': 'Kit Component 1', 'is_storable': True},
            {'name': 'Kit Component 2', 'is_storable': True},
        ])
        kit = self.env['product.product'].create({'name': 'Kit Product'})
        self.env['mrp.bom'].create({
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': component_1.id, 'product_qty': 4}),
                Command.create({'product_id': component_2.id, 'product_qty': 1}),
            ],
        })
        so = self.env['sale.order'].create({
            'partner_id': portal_user.partner_id.id,
            'order_line': [Command.create({'product_id': kit.id, 'product_uom_qty': 2})],
        })
        so.action_confirm()
        for move in so.picking_ids.move_ids:
            move.write({'quantity': move.product_uom_qty, 'picked': True})
        so.picking_ids.button_validate()
        so._portal_ensure_token()

        self.authenticate(portal_user.login, portal_user.login)
        result = self.url_open('/my/order/return_data', json={
            'params': {'order_id': so.id, 'access_token': so.access_token},
        }).json()['result']
        self.assertEqual(
            [(line['product_id'], line['name'], line['remaining_delivered_qty']) for line in result['returnable_lines']],
            [(component_1.id, 'Kit Component 1', 8), (component_2.id, 'Kit Component 2', 2)],
        )
