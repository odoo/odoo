# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
from datetime import timedelta

from odoo import exceptions, fields
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import Form, HttpCase, freeze_time, new_test_user
from odoo.tools import float_compare, float_repr, float_round, format_date

from odoo.addons.mrp.tests.common import TestMrpCommon


@freeze_time(fields.Date.today())
class TestBoM(TestMrpCommon):

    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'mrp.group_mrp_manager',
        'mrp.group_mrp_routings',  # view visibility (duration/workorder fields) granted to cls.env.user in Common
        'mrp.group_mrp_byproducts',  # view visibility (byproducts) granted to mrp users in Common
        'stock.group_stock_manager',  # setup: warehouse/route/rule/orderpoint/location/picking_type config in test bodies
        'uom.group_uom',  # view visibility (uom_id) granted to cls.env.user in Common
    )

    _test_user_name = 'Test Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.group_user.write({'implied_ids': [
            Command.link(cls.group_product_variant.id),
            Command.link(cls.group_mrp_routings.id),
        ]})

    @classmethod
    def make_prods(cls, n):
        return cls.env['product.product'].create([
            {'name': f"p{k + 1}", 'is_storable': True}
            for k in range(n)
        ])

    @classmethod
    def _get_component_line(cls, bom, product, qty=1.0):
        """Helper to fetch component line from BoM overview for given qty."""
        data = cls.env['report.mrp.report_bom_structure']._get_report_data(bom.id, searchQty=qty)['lines']
        return next(c for c in data['components'] if c['product_id'] == product.id)

    def test_01_explode(self):
        boms, lines = self.bom_1.explode(self.product_4, 3)
        self.assertEqual(set([bom[0].id for bom in boms]), set(self.bom_1.ids))
        self.assertEqual(set([line[0].id for line in lines]), set(self.bom_1.bom_line_ids.ids))

        boms, lines = self.bom_3.explode(self.product_6, 3)
        self.assertEqual(set([bom[0].id for bom in boms]), set((self.bom_2 | self.bom_3).ids))
        self.assertEqual(
            set([line[0].id for line in lines]),
            set((self.bom_2 | self.bom_3).mapped('bom_line_ids').filtered(lambda line: not line.child_bom_id or line.child_bom_id.type != 'phantom').ids))

    def test_02_explode_rounding(self):
        fns, cmp1, cmp2 = self.env['product.product'].create([{'name': 'FNS'}, {'name': 'CMP1'}, {'name': 'CMP2'}])
        self.env['decimal.precision'].sudo().search([('name', '=', 'Product Unit')]).digits = 2

        fns_bom = self.env['mrp.bom'].create({
            'product_tmpl_id': fns.product_tmpl_id.id,
            'product_qty': 1,
            'type': 'phantom',
            'bom_line_ids': [Command.create({'product_id': cmp1.id, 'product_qty': 10})],
        })
        self.env['mrp.bom'].create({
            'product_tmpl_id': cmp1.product_tmpl_id.id,
            'product_qty': 5000,
            'type': 'phantom',
            'bom_line_ids': [Command.create({'product_id': cmp2.id, 'product_qty': 50})],
        })

        # FNS BoM Structure:
        # 1 Unit of FNS:
        #  - 10 Units of CMP1:
        #    - 0.10 Units of CMP2  (50 / 5000 * 10)

        _, lines = fns_bom.explode(fns, 1)
        self.assertEqual(lines[0][1]['qty'], 0.10)

    def test_10_variants(self):
        test_bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_7_template.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 4.0,
            'type': 'normal',
            'operation_ids': [
                Command.create({
                    'name': 'Cutting Machine',
                    'workcenter_id': self.workcenter_1.id,
                    'time_cycle': 12,
                    'sequence': 1
                }),
                Command.create({
                    'name': 'Weld Machine',
                    'workcenter_id': self.workcenter_1.id,
                    'time_cycle': 18,
                    'sequence': 2,
                    'bom_product_template_attribute_value_ids': [Command.link(self.product_7_attr1_v1.id)]
                }),
                Command.create({
                    'name': 'Taking a coffee',
                    'workcenter_id': self.workcenter_1.id,
                    'time_cycle': 5,
                    'sequence': 3,
                    'bom_product_template_attribute_value_ids': [Command.link(self.product_7_attr1_v2.id)]
                })
            ],
            'byproduct_ids': [
                Command.create({
                    'product_id': self.product_1.id,
                    'uom_id': self.product_1.uom_id.id,
                    'product_qty': 1,
                }),
                Command.create({
                    'product_id': self.product_2.id,
                    'uom_id': self.product_2.uom_id.id,
                    'product_qty': 1,
                    'bom_product_template_attribute_value_ids': [Command.link(self.product_7_attr1_v1.id)]
                }),
                Command.create({
                    'product_id': self.product_3.id,
                    'uom_id': self.product_3.uom_id.id,
                    'product_qty': 1,
                    'bom_product_template_attribute_value_ids': [Command.link(self.product_7_attr1_v2.id)]
                }),
            ],
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_2.id,
                    'product_qty': 2,
                }),
                Command.create({
                    'product_id': self.product_3.id,
                    'product_qty': 2,
                    'bom_product_template_attribute_value_ids': [Command.link(self.product_7_attr1_v1.id)],
                }),
                Command.create({
                    'product_id': self.product_4.id,
                    'product_qty': 2,
                    'bom_product_template_attribute_value_ids': [Command.link(self.product_7_attr1_v2.id)],
                }),
            ]
        })
        test_bom_l1, test_bom_l2, test_bom_l3 = test_bom.bom_line_ids
        boms, lines = test_bom.explode(self.product_7_3, 4)
        self.assertIn(test_bom, [b[0]for b in boms])
        self.assertIn(test_bom_l1, [l[0] for l in lines])
        self.assertNotIn(test_bom_l2, [l[0] for l in lines])
        self.assertNotIn(test_bom_l3, [l[0] for l in lines])

        boms, lines = test_bom.explode(self.product_7_1, 4)
        self.assertIn(test_bom, [b[0]for b in boms])
        self.assertIn(test_bom_l1, [l[0] for l in lines])
        self.assertIn(test_bom_l2, [l[0] for l in lines])
        self.assertNotIn(test_bom_l3, [l[0] for l in lines])

        boms, lines = test_bom.explode(self.product_7_2, 4)
        self.assertIn(test_bom, [b[0]for b in boms])
        self.assertIn(test_bom_l1, [l[0] for l in lines])
        self.assertNotIn(test_bom_l2, [l[0] for l in lines])
        self.assertIn(test_bom_l3, [l[0] for l in lines])

        mrp_order_form = Form(self.env['mrp.production'])
        mrp_order_form.product_id = self.product_7_3
        mrp_order = mrp_order_form.save()
        self.assertEqual(mrp_order.bom_id, test_bom)
        self.assertEqual(mrp_order.bom_id.operation_ids[0].time_total, 165)
        self.assertEqual(len(mrp_order.workorder_ids), 1)
        self.assertEqual(mrp_order.workorder_ids.operation_id, test_bom.operation_ids[0])
        self.assertEqual(len(mrp_order.move_byproduct_ids), 1)
        self.assertEqual(mrp_order.move_byproduct_ids.product_id, self.product_1)

        mrp_order_form = Form(self.env['mrp.production'])
        mrp_order_form.product_id = self.product_7_1
        mrp_order_form.product_id = self.env['product.product']  # Check form
        mrp_order_form.product_id = self.product_7_1
        mrp_order_form.bom_id = self.env['mrp.bom']  # Check form
        mrp_order_form.bom_id = test_bom
        mrp_order = mrp_order_form.save()
        self.assertEqual(mrp_order.bom_id, test_bom)
        self.assertEqual(len(mrp_order.workorder_ids), 2)
        self.assertEqual(mrp_order.workorder_ids.operation_id, test_bom.operation_ids[:2])
        self.assertEqual(len(mrp_order.move_byproduct_ids), 2)
        self.assertEqual(mrp_order.move_byproduct_ids.product_id, self.product_1 | self.product_2)

        mrp_order_form = Form(self.env['mrp.production'])
        mrp_order_form.product_id = self.product_7_2
        mrp_order = mrp_order_form.save()
        self.assertEqual(mrp_order.bom_id, test_bom)
        self.assertEqual(len(mrp_order.workorder_ids), 2)
        self.assertEqual(mrp_order.workorder_ids.operation_id, test_bom.operation_ids[0] | test_bom.operation_ids[2])
        self.assertEqual(len(mrp_order.move_byproduct_ids), 2)
        self.assertEqual(mrp_order.move_byproduct_ids.product_id, self.product_1 | self.product_3)

    def test_11_multi_level_variants(self):
        # setup: creating a picking type writes ir.sequence via the sequence_code related inverse
        tmp_picking_type = self.env['stock.picking.type'].sudo().create({
            'name': 'Manufacturing',
            'code': 'mrp_operation',
            'sequence_code': 'TMP',
            'sequence_id': self.env['ir.sequence'].sudo().create({
                'code': 'mrp.production',
                'name': 'tmp_production_sequence',
            }).id,
        })
        test_bom_1 = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_5.product_tmpl_id.id,
            'uom_id': self.product_5.uom_id.id,
            'product_qty': 1.0,
            'type': 'phantom'
        })
        test_bom_1.write({
            'operation_ids': [Command.create({
                'name': 'Gift Wrap Maching',
                'workcenter_id': self.workcenter_1.id,
                'time_cycle': 15,
                'sequence': 1,
            })]
        })
        test_bom_1.bom_line_ids = [Command.create({
            'product_id': self.product_3.id,
            'product_qty': 3,
        })]

        test_bom_2 = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_7_template.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 4.0,
            'type': 'normal',
        })
        test_bom_2.write({
            'operation_ids': [
                Command.create({'name': 'Cutting Machine', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 12, 'sequence': 1}),
                Command.create({'name': 'Weld Machine', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 18, 'sequence': 2}),
            ]
        })
        test_bom_2.bom_line_ids = [Command.create({
            'product_id': self.product_2.id,
            'product_qty': 2,
        })]
        test_bom_2.bom_line_ids = [Command.create({
            'product_id': self.product_5.id,
            'product_qty': 2,
            'bom_product_template_attribute_value_ids': [Command.link(self.product_7_attr1_v1.id)],
        })]
        test_bom_2.bom_line_ids = [Command.create({
            'product_id': self.product_5.id,
            'product_qty': 2,
            'bom_product_template_attribute_value_ids': [Command.link(self.product_7_attr1_v2.id)],
        })]
        test_bom_2.bom_line_ids = [Command.create({
            'product_id': self.product_4.id,
            'product_qty': 2,
        })]
        test_bom_2_l1, _test_bom_2_l2, _test_bom_2_l3, test_bom_2_l4 = test_bom_2.bom_line_ids

        # check product > product_tmpl
        boms, lines = test_bom_2.explode(self.product_7_1, 4)
        self.assertEqual(set((test_bom_2 | self.bom_2).ids), set([b[0].id for b in boms]))
        self.assertEqual(set((test_bom_2_l1 | test_bom_2_l4 | self.bom_2.bom_line_ids).ids), set([l[0].id for l in lines]))

        # check sequence priority
        test_bom_1.write({'sequence': 1})
        boms, lines = test_bom_2.explode(self.product_7_1, 4)
        self.assertEqual(set((test_bom_2 | test_bom_1).ids), set([b[0].id for b in boms]))
        self.assertEqual(set((test_bom_2_l1 | test_bom_2_l4 | test_bom_1.bom_line_ids).ids), set([l[0].id for l in lines]))

        # check with another picking_type
        test_bom_1.write({'picking_type_id': self.picking_type_manu.id})
        self.bom_2.write({'picking_type_id': tmp_picking_type.id})
        test_bom_2.write({'picking_type_id': tmp_picking_type.id})
        boms, lines = test_bom_2.explode(self.product_7_1, 4)
        self.assertEqual(set((test_bom_2 | self.bom_2).ids), set([b[0].id for b in boms]))
        self.assertEqual(set((test_bom_2_l1 | test_bom_2_l4 | self.bom_2.bom_line_ids).ids), set([l[0].id for l in lines]))

        self.product_9, self.product_10 = self.env['product.product'].create([{
            'name': 'Paper',  # product_9
        }, {
            'name': 'Stone',  # product_10
        }])

        #check recursion
        test_bom_3 = self.env['mrp.bom'].create({
            'product_id': self.product_9.id,
            'product_tmpl_id': self.product_9.product_tmpl_id.id,
            'uom_id': self.product_9.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal'
        })
        test_bom_4 = self.env['mrp.bom'].create({
            'product_id': self.product_10.id,
            'product_tmpl_id': self.product_10.product_tmpl_id.id,
            'uom_id': self.product_10.uom_id.id,
            'product_qty': 1.0,
            'type': 'phantom'
        })
        test_bom_3.bom_line_ids = [Command.create({
            'product_id': self.product_10.id,
            'product_qty': 1.0,
        })]
        with self.assertRaises(exceptions.UserError):
            test_bom_4.bom_line_ids = [Command.create({
                'product_id': self.product_9.id,
                'product_qty': 1.0,
            })]

    def test_12_multi_level_variants2(self):
        """Test skip bom line with same attribute values in bom lines."""

        Product = self.env['product.product']
        ProductAttribute = self.env['product.attribute']
        ProductAttributeValue = self.env['product.attribute.value']

        # Product Attribute
        att_color = ProductAttribute.create({'name': 'Color', 'sequence': 1})
        att_size = ProductAttribute.create({'name': 'size', 'sequence': 2})

        # Product Attribute color Value
        att_color_red = ProductAttributeValue.create({'name': 'red', 'attribute_id': att_color.id, 'sequence': 1})
        att_color_blue = ProductAttributeValue.create({'name': 'blue', 'attribute_id': att_color.id, 'sequence': 2})
        # Product Attribute size Value
        att_size_big = ProductAttributeValue.create({'name': 'big', 'attribute_id': att_size.id, 'sequence': 1})
        att_size_medium = ProductAttributeValue.create({'name': 'medium', 'attribute_id': att_size.id, 'sequence': 2})

        # Create Template Product
        product_template = self.env['product.template'].create({
            'name': 'Sofa',
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': att_color.id,
                    'value_ids': [(6, 0, [att_color_red.id, att_color_blue.id])]
                }),
                Command.create({
                    'attribute_id': att_size.id,
                    'value_ids': [(6, 0, [att_size_big.id, att_size_medium.id])]
                })
            ]
        })

        sofa_red = product_template.attribute_line_ids[0].product_template_value_ids[0]
        sofa_blue = product_template.attribute_line_ids[0].product_template_value_ids[1]

        sofa_big = product_template.attribute_line_ids[1].product_template_value_ids[0]
        sofa_medium = product_template.attribute_line_ids[1].product_template_value_ids[1]

        # Create components Of BOM
        product_A = Product.create({
            'name': 'Wood'})
        product_B = Product.create({
            'name': 'Clothes'})

        # Create BOM
        self.env['mrp.bom'].create({
            'product_tmpl_id': product_template.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({
                    'product_id': product_A.id,
                    'product_qty': 1,
                    'bom_product_template_attribute_value_ids': [
                        Command.link(sofa_red.id),
                        Command.link(sofa_blue.id),
                        Command.link(sofa_big.id),
                    ],
                }),
                Command.create({
                    'product_id': product_B.id,
                    'product_qty': 1,
                    'bom_product_template_attribute_value_ids': [
                        Command.link(sofa_red.id),
                        Command.link(sofa_blue.id),
                    ]
                }),
            ]
        })

        dict_consumed_products = {
            sofa_red + sofa_big: product_A + product_B,
            sofa_red + sofa_medium: product_B,
            sofa_blue + sofa_big: product_A + product_B,
            sofa_blue + sofa_medium: product_B,
        }

        # Create production order for all variants.
        for combination, consumed_products in dict_consumed_products.items():
            product = product_template.product_variant_ids.filtered(lambda p: p.product_template_attribute_value_ids == combination)
            mrp_order_form = Form(self.env['mrp.production'])
            mrp_order_form.product_id = product
            mrp_order = mrp_order_form.save()

            # Check consumed materials in production order.
            self.assertEqual(mrp_order.move_raw_ids.product_id, consumed_products)

    def test_13_bom_kit_qty(self):
        self.env['mrp.bom'].create({
            'product_id': self.product_7_3.id,
            'product_tmpl_id': self.product_7_template.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 4.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_2.id,
                    'product_qty': 2,
                }),
                Command.create({
                    'product_id': self.product_3.id,
                    'product_qty': 2,
                }),
            ]
        })
        self.env['stock.quant']._update_available_quantity(self.product_2, self.stock_location, 4.0)
        self.env['stock.quant']._update_available_quantity(self.product_3, self.stock_location, 8.0)
        # Force the kit product available qty to be computed at the same time than its component quantities
        # Because `qty_available` of a bom kit "recurse" on `qty_available` of its component,
        # and this is a tricky thing for the ORM:
        # `qty_available` gets called for `product_7_3`, `product_2` and `product_3`
        # which then recurse on calling `qty_available` for `product_2` and `product_3` to compute the quantity of
        # the kit `product_7_3`. `product_2` and `product_3` gets protected at the first call of the compute method,
        # ending the recurse call to not call the compute method and just left the Falsy value `0.0`
        # for the components available qty.
        kit_product_qty, _, _ = (self.product_7_3 + self.product_2 + self.product_3).with_company(self.stock_location.company_id).mapped("qty_available")
        self.assertEqual(kit_product_qty, 8)

    def test_14_bom_kit_qty_multi_uom(self):
        product_unit = self.env['product.product'].create({
            'name': 'Test units',
            'type': 'consu',
            'is_storable': True,
            'uom_id': self.uom_unit.id,
        })
        product_dozens = self.env['product.product'].create({
            'name': 'Test dozens',
            'type': 'consu',
            'is_storable': True,
            'uom_id': self.uom_dozen.id,
        })

        self.env['mrp.bom'].create({
            'product_tmpl_id': product_unit.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({
                    'product_id': product_dozens.id,
                    'product_qty': 1,
                    'uom_id': self.uom_unit.id,
                }),
            ]
        })
        self.env['stock.quant']._update_available_quantity(product_dozens, self.stock_location, 1.0)
        self.assertEqual(product_unit.qty_available, 12.0)

    def test_13_negative_on_hand_qty(self):
        # We set the Product Unit digits to 5.
        # Because float_round(-384.0, 5) = -384.00000000000006
        # And float_round(-384.0, 2) = -384.0
        precision = self.env.ref('uom.decimal_product_uom').sudo()
        precision.digits = 5

        _ = self.env['mrp.bom'].create({
            'product_id': self.product_2.id,
            'product_tmpl_id': self.product_2.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.00,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_3.id,
                    'product_qty': 1.000,
                }),
            ]
        })

        self.env['stock.quant']._update_available_quantity(self.product_3, self.stock_location, -384.0)

        kit_product_qty = self.product_2.qty_available  # Without product_3 in the prefetch
        # Use the float_repr to remove extra small decimal (and represent the front-end behavior)
        self.assertEqual(float_repr(float_round(kit_product_qty, precision_digits=precision.digits), precision_digits=precision.digits), '-384.00000')

        self.product_2.invalidate_recordset(['qty_available'])
        kit_product_qty, _ = (self.product_2 + self.product_3).mapped("qty_available")  # With product_3 in the prefetch
        self.assertEqual(float_repr(float_round(kit_product_qty, precision_digits=precision.digits), precision_digits=precision.digits), '-384.00000')

    def test_19_bom_kit_field_is_kits_bom_with_product_id(self):
        kit_products = self.env['product.product'].create({
            'name': 'No Kit',
            'is_storable': True,
            'uom_id': self.uom_unit.id,
        })
        self.env['mrp.bom'].create({
            'product_id': kit_products.id,
            'product_tmpl_id': kit_products.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 4.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_2.id,
                    'product_qty': 2,
                }),
                Command.create({
                    'product_id': self.product_3.id,
                    'product_qty': 2,
                }),
            ]
        })
        self.assertTrue(kit_products.is_kits)
        self.assertTrue(kit_products.product_tmpl_id.is_kits)

        no_kit_products = self.env['product.product'].create({
            'name': 'No Kit',
            'is_storable': True,
            'uom_id': self.uom_unit.id,
        })
        self.assertFalse(no_kit_products.is_kits)
        self.assertFalse(no_kit_products.product_tmpl_id.is_kits)

        product_with_kit = self.env['product.product'].search(
            [('is_kits', '=', True)])
        product_tmpl_with_kit = self.env['product.template'].search(
            [('is_kits', '=', True)])
        self.assertIn(kit_products, product_with_kit)
        self.assertIn(kit_products.product_tmpl_id, product_tmpl_with_kit)
        self.assertNotIn(no_kit_products, product_with_kit)
        self.assertNotIn(no_kit_products.product_tmpl_id,
                         product_tmpl_with_kit)

        product_without_kit = self.env['product.product'].search(
            [('is_kits', '=', False)])
        product_tmpl_without_kit = self.env['product.template'].search(
            [('is_kits', '=', False)])
        self.assertIn(no_kit_products, product_without_kit)
        self.assertIn(no_kit_products.product_tmpl_id,
                      product_tmpl_without_kit)
        self.assertNotIn(kit_products, product_without_kit)
        self.assertNotIn(kit_products.product_tmpl_id,
                         product_tmpl_without_kit)

    def test_19_bom_kit_field_is_kits_bom_without_product_id(self):
        kit_products = self.env['product.product'].create({
            'name': 'No Kit',
            'is_storable': True,
            'uom_id': self.uom_unit.id,
        })
        self.env['mrp.bom'].create({
            'product_tmpl_id': kit_products.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 4.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_2.id,
                    'product_qty': 2,
                }),
                Command.create({
                    'product_id': self.product_3.id,
                    'product_qty': 2,
                }),
            ]
        })
        self.assertTrue(kit_products.is_kits)
        self.assertTrue(kit_products.product_tmpl_id.is_kits)

        no_kit_products = self.env['product.product'].create({
            'name': 'No Kit',
            'is_storable': True,
            'uom_id': self.uom_unit.id,
        })
        self.assertFalse(no_kit_products.is_kits)
        self.assertFalse(no_kit_products.product_tmpl_id.is_kits)

        product_with_kit = self.env['product.product'].search(
            [('is_kits', '=', True)])
        product_tmpl_with_kit = self.env['product.template'].search(
            [('is_kits', '=', True)])
        self.assertIn(kit_products, product_with_kit)
        self.assertIn(kit_products.product_tmpl_id, product_tmpl_with_kit)
        self.assertNotIn(no_kit_products, product_with_kit)
        self.assertNotIn(no_kit_products.product_tmpl_id,
                         product_tmpl_with_kit)

        product_without_kit = self.env['product.product'].search(
            [('is_kits', '=', False)])
        product_tmpl_without_kit = self.env['product.template'].search(
            [('is_kits', '=', False)])
        self.assertIn(no_kit_products, product_without_kit)
        self.assertIn(no_kit_products.product_tmpl_id,
                      product_tmpl_without_kit)
        self.assertNotIn(kit_products, product_without_kit)
        self.assertNotIn(kit_products.product_tmpl_id,
                         product_tmpl_without_kit)

    def test_20_bom_report(self):
        """ Simulate a crumble receipt with mrp and open the bom structure
        report and check that data insde are correct.
        """
        uom_kg = self.env.ref('uom.product_uom_kgm')
        uom_litre = self.env.ref('uom.product_uom_litre')
        crumble = self.env['product.product'].create({
            'name': 'Crumble',
            'is_storable': True,
            'uom_id': uom_kg.id,
        })
        butter = self.env['product.product'].create({
            'name': 'Butter',
            'is_storable': True,
            'uom_id': uom_kg.id,
            'standard_price': 7.01
        })
        biscuit = self.env['product.product'].create({
            'name': 'Biscuit',
            'is_storable': True,
            'uom_id': uom_kg.id,
            'standard_price': 1.5
        })
        bom_form_crumble = Form(self.env['mrp.bom'])
        bom_form_crumble.product_tmpl_id = crumble.product_tmpl_id
        bom_form_crumble.product_qty = 11
        bom_form_crumble.uom_id = uom_kg
        bom_crumble = bom_form_crumble.save()

        workcenter = self.env['mrp.workcenter'].create({
            'costs_hour': 10,
            'name': 'Deserts Table'
        })

        bom_crumble.write({
            'bom_line_ids': [
                Command.create({
                    'product_id': butter.id,
                    'uom_id': uom_kg.id,
                    'product_qty': 5,
                }),
                Command.create({
                    'product_id': biscuit.id,
                    'uom_id': uom_kg.id,
                    'product_qty': 6,
            })],
            'operation_ids': [
                Command.create({
                    'workcenter_id': workcenter.id,
                    'name': 'Prepare biscuits',
                    'time_cycle_manual': 5 * bom_crumble.product_qty,
                }),
                Command.create({
                    'workcenter_id': workcenter.id,
                    'name': 'Prepare butter',
                    'time_cycle_manual': 3 * bom_crumble.product_qty,
                }),
                Command.create({
                    'workcenter_id': workcenter.id,
                    'name': 'Mix manually',
                    'time_cycle_manual': 5 * bom_crumble.product_qty,
            })]
        })

        # TEST BOM STRUCTURE VALUE WITH BOM QUANTITY
        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_crumble.id, searchQty=11, searchVariant=False)
        # 5 min 'Prepare biscuits' + 3 min 'Prepare butter' + 5 min 'Mix manually' = 13 minutes for 1 biscuits so 13 * 11 = 143 minutes
        self.assertEqual(report_values['lines']['operations_time'], 143.0, 'Operation time should be the same for 1 unit or for the batch')
        # Operation cost is the sum of operation line.
        self.assertEqual(float_compare(report_values['lines']['operations_cost'], 23.84, precision_digits=2), 0, '143 minute for 10$/hours -> 23.84')

        for component_line in report_values['lines']['components']:
            # standard price * bom line quantity * current quantity / bom finished product quantity
            if component_line['product'].id == butter.id:
                # 5 kg of butter at 7.01$ for 11kg of crumble -> 35.05$
                self.assertEqual(float_compare(component_line['bom_cost'], (7.01 * 5), precision_digits=2), 0)
            if component_line['product'].id == biscuit.id:
                # 6 kg of biscuits at 1.50$ for 11kg of crumble -> 9$
                self.assertEqual(float_compare(component_line['bom_cost'], (1.5 * 6), precision_digits=2), 0)
        # total price = 35.05 + 9 + operation_cost(23.84) = 67.89
        self.assertEqual(float_compare(report_values['lines']['bom_cost'], 67.89, precision_digits=2), 0, 'Product Bom Price is not correct')
        self.assertEqual(float_compare(report_values['lines']['bom_cost'] / 11.0, 6.17, precision_digits=2), 0, 'Product Unit Bom Price is not correct')

        # TEST BOM STRUCTURE VALUE BY UNIT
        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_crumble.id, searchQty=1, searchVariant=False)
        # 5 min 'Prepare biscuits' + 3 min 'Prepare butter' + 5 min 'Mix manually' = 13 minutes
        self.assertEqual(report_values['lines']['operations_time'], 143.0, 'Operation time should be the same for 1 unit or for the batch')
        # Operation cost is the sum of operation line.
        operation_cost = float_round(bom_crumble.product_qty * 5 / 60 * 10, precision_digits=2) * 2 + float_round(bom_crumble.product_qty * 3 / 60 * 10, precision_digits=2)
        self.assertEqual(float_compare(report_values['lines']['operations_cost'], operation_cost, precision_digits=2), 0, '13 minute for 10$/hours -> 2.16')

        for component_line in report_values['lines']['components']:
            # standard price * bom line quantity * current quantity / bom finished product quantity
            if component_line['product'].id == butter.id:
                # 5 kg of butter at 7.01$ for 11kg of crumble -> / 11 for price per unit (3.19)
                self.assertEqual(float_compare(component_line['bom_cost'], (7.01 * 5) * (1 / 11), precision_digits=2), 0)
            if component_line['product'].id == biscuit.id:
                # 6 kg of biscuits at 1.50$ for 11kg of crumble -> / 11 for price per unit (0.82)
                self.assertEqual(float_compare(component_line['bom_cost'], (1.5 * 6) * (1 / 11), precision_digits=2), 0)
        # total price = 3.19 + 0.82 + operation_cost(23.84) = 27.85
        self.assertEqual(float_compare(report_values['lines']['bom_cost'], 27.85, precision_digits=2), 0, 'Bom Price is not correct')

        # TEST OPERATION COST WHEN PRODUCED QTY > BOM QUANTITY
        report_values_12 = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_crumble.id, searchQty=12, searchVariant=False)
        report_values_22 = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_crumble.id, searchQty=22, searchVariant=False)

        #Operation cost = 47.66 € = 256 (min) * 10€/h
        self.assertEqual(float_compare(report_values_22['lines']['operations_cost'], 47.66, precision_digits=2), 0, 'Operation cost is not correct')

        # Create a more complex BoM with a sub product
        cheese_cake = self.env['product.product'].create({
            'name': 'Cheese Cake 300g',
            'is_storable': True,
        })
        cream = self.env['product.product'].create({
            'name': 'cream',
            'is_storable': True,
            'uom_id': uom_litre.id,
            'standard_price': 5.17,
        })
        bom_form_cheese_cake = Form(self.env['mrp.bom'])
        bom_form_cheese_cake.product_tmpl_id = cheese_cake.product_tmpl_id
        bom_form_cheese_cake.product_qty = 60
        bom_form_cheese_cake.uom_id = self.uom_unit
        bom_cheese_cake = bom_form_cheese_cake.save()

        workcenter_2 = self.env['mrp.workcenter'].create({
            'name': 'cake mounting',
            'costs_hour': 20,
            'time_start': 10,
            'time_stop': 15
        })

        self.env['mrp.workcenter.capacity'].create({
            'workcenter_id': workcenter_2.id,
            'product_id': cheese_cake.id,
            'uom_id': cheese_cake.uom_id.id,
            'capacity': bom_cheese_cake.product_qty,
            'time_start': 12,
            'time_stop': 16,
        })

        bom_cheese_cake.write({
            'bom_line_ids': [
                Command.create({
                    'product_id': cream.id,
                    'uom_id': uom_litre.id,
                    'product_qty': 3,
                }),
                Command.create({
                    'product_id': crumble.id,
                    'uom_id': uom_kg.id,
                    'product_qty': 5.4,
            })],
            'operation_ids': [
                Command.create({
                    'workcenter_id': workcenter.id,
                    'name': 'Mix cheese and crumble',
                    'time_cycle_manual': 10 * bom_cheese_cake.product_qty,
                }),
                Command.create({
                    'workcenter_id': workcenter_2.id,
                    'name': 'Cake mounting',
                    'time_cycle_manual': 5 * bom_cheese_cake.product_qty,
            })]
        })

        # TEST CHEESE BOM STRUCTURE VALUE WITH BOM QUANTITY
        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_cheese_cake.id, searchQty=60, searchVariant=False)
        # Operation time = 15 min * 60 + capacity_time_start + capacity_time_stop = 928
        self.assertEqual(report_values['lines']['operations_time'], 928.0, 'Operation time should be the same for 1 unit or for the batch')
        # Operation cost is the sum of operation line : (60 * 10)/60 * 10€ + (10 + 15 + 60 * 5)/60 * 20€ + (1 + 2)/60 * 20€ = 209,33€
        self.assertEqual(float_compare(report_values['lines']['operations_cost'], 209.33, precision_digits=2), 0)

        for component_line in report_values['lines']['components']:
            # standard price * bom line quantity * current quantity / bom finished product quantity
            if component_line['product'].id == cream.id:
                # 3 liter of cream at 5.17$ for 60 unit of cheese cake -> 15.51$
                self.assertEqual(float_compare(component_line['bom_cost'], (3 * 5.17), precision_digits=2), 0)
            if component_line['product'].id == crumble.id:
                # 5.4 kg of crumble at the cost of a batch.
                crumble_cost = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_crumble.id, searchQty=5.4, searchVariant=False)['lines']['bom_cost']
                self.assertEqual(float_compare(component_line['bom_cost'], crumble_cost, precision_digits=2), 0)
        # total price = Cream (15.51€) + crumble_cost (45.47 €) + operation_cost(209,33) = 270.31€
        self.assertEqual(float_compare(report_values['lines']['bom_cost'], 270.31, precision_digits=2), 0, 'Product Bom Price is not correct')

        # test operation time with a capacity below 0.5
        self.env['mrp.workcenter.capacity'].create({
            'workcenter_id': workcenter.id,
            'product_id': crumble.id,
            'capacity': 0.4,
        })
        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_crumble.id, searchQty=2, searchVariant=False)
        # 2 kg of crumble with a capacity of 0.4 kg is 5 cycles of 143 minutes
        self.assertEqual(report_values['lines']['operations_time'], 715.0, 'A capacity below 0.5 should be used')

    def test_bom_report_dozens(self):
        """ Simulate a drawer bom with dozens as bom units
        """
        drawer = self.env['product.product'].create({
            'name': 'drawer',
            'is_storable': True,
            'uom_id': self.uom_unit.id,
        })
        screw = self.env['product.product'].create({
            'name': 'screw',
            'is_storable': True,
            'uom_id': self.uom_unit.id,
            'standard_price': 7.01
        })

        bom_form_drawer = Form(self.env['mrp.bom'])
        bom_form_drawer.product_tmpl_id = drawer.product_tmpl_id
        bom_form_drawer.product_qty = 11
        bom_form_drawer.uom_id = self.uom_dozen
        bom_drawer = bom_form_drawer.save()

        workcenter = self.env['mrp.workcenter'].create({
            'costs_hour': 10,
            'name': 'Deserts Table'
        })
        self.env['mrp.workcenter.capacity'].create({
            'workcenter_id': workcenter.id,
            'product_id': drawer.id,
            'uom_id': drawer.uom_id.id,
            'capacity': bom_drawer.product_qty,
        })
        bom_drawer.write({
            'bom_line_ids': [Command.create({
                'product_id': screw.id,
                'uom_id': self.uom_unit.id,
                'product_qty': 5,
            })],
            'operation_ids': [Command.create({
                'workcenter_id': workcenter.id,
                'name': 'Screw drawer',
                'time_cycle_manual': 5 * bom_drawer.product_qty,
            })]
        })

        # TEST BOM STRUCTURE VALUE WITH BOM QUANTITY
        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_drawer.id, searchQty=11, searchVariant=False)
        # 5 min 'Prepare biscuits' + 3 min 'Prepare butter' + 5 min 'Mix manually' = 13 minutes
        self.assertEqual(report_values['lines']['operations_time'], 660.0, 'Operation time should be the same for 1 unit or for the batch')

    def test_bom_report_planning_with_producible_qty(self):
        """ Simulate a BoM of a pickaxe, and test that the BoM structure report
            respects the hardcoded limit of 700 planning days (mocked as 28 days).
        """
        # Workcenter is working 24/7
        self.full_availability()
        pickaxe = self.env['product.product'].create({
            'name': 'Iron Pickaxe',
            'is_storable': True,
        })
        stick = self.env['product.product'].create({
            'name': 'Stick',
            'is_storable': True,
        })
        iron = self.env['product.product'].create({
            'name': 'Iron Ingot',
            'is_storable': True,
        })

        bom_form_pickaxe = Form(self.env['mrp.bom'])
        bom_form_pickaxe.product_tmpl_id = pickaxe.product_tmpl_id
        bom_form_pickaxe.product_qty = 1
        bom_pickaxe = bom_form_pickaxe.save()

        workcenter = self.env['mrp.workcenter'].create({
            'costs_hour': 10,
            'name': 'Crafting Table'
        })

        # Required to display `operation_ids` in the form view
        self.env.user.group_ids += self.env.ref("mrp.group_mrp_routings")
        bom_pickaxe.write({
            "bom_line_ids": [
                Command.create({"product_id": stick.id, "product_qty": 2}),
                Command.create({"product_id": iron.id, "product_qty": 3}),
            ],
            "operation_ids": [
                Command.create({"workcenter_id": workcenter.id, "name": "Place items", "time_cycle_manual": 10}),
                Command.create({"workcenter_id": workcenter.id, "name": "Craft items", "time_cycle_manual": 5}),
            ]
        })

        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_pickaxe.id, searchQty=1, searchVariant=False)
        # 10 min 'Place items' + 5 min 'Craft items' = 15 minutes for 1 pickaxe
        self.assertEqual(report_values['lines']['operations_time'], 15.0)
        self.assertEqual(report_values['lines']['producible_qty'], 0)

        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_pickaxe.id, searchQty=2, searchVariant=False)
        # 10 min 'Place items' + 5 min 'Craft items' = 30 minutes for 2 pickaxes
        self.assertEqual(report_values['lines']['operations_time'], 30.0)
        self.assertEqual(report_values['lines']['producible_qty'], 0)

        # Limit the planning to two fortnights, and fill it almost completely while keeping
        # 15 minutes available, so that we can still plan a single operation.
        self.env['ir.config_parameter'].sudo().set_int('mrp.workcenter_max_planning_iterations', 2)
        date_start = fields.Datetime.today() + timedelta(days=14 * 2 - 1)
        end_of_day = date_start + timedelta(days=1)

        # Populate the workcenter's planning
        self.env['resource.calendar.leaves'].create({
            'name': 'Game update',
            'date_from': fields.Date.today(),
            'date_to': end_of_day - timedelta(minutes=15),
            'resource_id': workcenter.resource_id.id,
            'count_as': 'working_time',
        })

        # Check that we still have one available slot of 15 minutes
        self.assertEqual(
            workcenter._get_first_available_slot(date_start, 15),
            (end_of_day - timedelta(minutes=15), end_of_day),
        )

        # 1 quantity should still work
        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_pickaxe.id, searchQty=1, searchVariant=False)
        self.assertEqual(report_values['lines']['operations_time'], 15.0)
        self.assertEqual(report_values['lines']['producible_qty'], 0)

        # 2 quantities should be over the limit
        with self.assertRaises(exceptions.UserError):
            report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_pickaxe.id, searchQty=2, searchVariant=False)
            # should raise above; test the operations time for easier debugging
            self.assertEqual(report_values['lines']['operations_time'], 15.0)
            self.assertEqual(report_values['lines']['producible_qty'], 0)

        # Add quantities on hand to increase the 'producible_qty'
        self.env['stock.quant']._update_available_quantity(stick, self.stock_location, 2.0)
        self.env['stock.quant']._update_available_quantity(iron, self.stock_location, 3.0)
        (stick | iron).invalidate_recordset(['free_qty'])
        self.assertEqual(stick.free_qty, 2)
        self.assertEqual(iron.free_qty, 3)

        # 1 quantity should work too
        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_pickaxe.id, searchQty=1, searchVariant=False)
        self.assertEqual(report_values['lines']['operations_time'], 15.0)
        self.assertEqual(report_values['lines']['producible_qty'], 1)

        # Add a second procucible quantity
        self.env['stock.quant']._update_available_quantity(stick, self.stock_location, 2.0)
        self.env['stock.quant']._update_available_quantity(iron, self.stock_location, 3.0)
        (stick | iron).invalidate_recordset(['free_qty'])
        self.assertEqual(stick.free_qty, 4)
        self.assertEqual(iron.free_qty, 6)

        # If we have 2 producible quantity, it should still work, as we requested 1 quantity
        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_pickaxe.id, searchQty=1, searchVariant=False)
        self.assertEqual(report_values['lines']['operations_time'], 15.0)
        self.assertEqual(report_values['lines']['producible_qty'], 2)

        with self.assertRaises(exceptions.UserError):
            # but 2 won't, as expected
            report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_pickaxe.id, searchQty=2, searchVariant=False)
            # should raise above
            self.assertEqual(report_values['lines']['operations_time'], 15.0)
            self.assertEqual(report_values['lines']['producible_qty'], 2)

    def test_21_bom_report_variant(self):
        """ Test a sub BoM process with multiple variants.
        BOM 1:
        product template = car
        quantity = 5 units
        - red paint 50l -> red car (product.product)
        - blue paint 50l -> blue car
        - red dashboard with gps -> red car with GPS
        - red dashboard w/h gps -> red w/h GPS
        - blue dashboard with gps -> blue car with GPS
        - blue dashboard w/h gps -> blue w/h GPS

        BOM 2:
        product_tmpl = dashboard
        quantity = 2
        - red paint 1l -> red dashboard (product.product)
        - blue paint 1l -> blue dashboard
        - gps -> dashboard with gps

        Check the Price for a Blue Car with GPS -> 910$:
        10l of blue paint -> 200$
        1 blue dashboard GPS -> 710$:
            - 0.5l of blue paint -> 10$
            - GPS -> 700$

        Check the price for a red car -> 10.5l of red paint -> 210$
        """
        # Create a product template car with attributes gps(yes, no), color(red, blue)
        self.car = self.env['product.template'].create({
            'name': 'Car',
        })
        self.gps_attribute = self.env['product.attribute'].create({'name': 'GPS', 'sequence': 1})
        self.gps_yes = self.env['product.attribute.value'].create({
            'name': 'Yes',
            'attribute_id': self.gps_attribute.id,
            'sequence': 1,
        })
        self.gps_no = self.env['product.attribute.value'].create({
            'name': 'No',
            'attribute_id': self.gps_attribute.id,
            'sequence': 2,
        })

        self.car_gps_attribute_line = self.env['product.template.attribute.line'].create({
            'product_tmpl_id': self.car.id,
            'attribute_id': self.gps_attribute.id,
            'value_ids': [(6, 0, [self.gps_yes.id, self.gps_no.id])],
        })
        self.car_gps_yes = self.car_gps_attribute_line.product_template_value_ids[0]
        self.car_gps_no = self.car_gps_attribute_line.product_template_value_ids[1]

        self.color_attribute = self.env['product.attribute'].create({'name': 'Color', 'sequence': 1})
        self.color_red = self.env['product.attribute.value'].create({
            'name': 'Red',
            'attribute_id': self.color_attribute.id,
            'sequence': 1,
        })
        self.color_blue = self.env['product.attribute.value'].create({
            'name': 'Blue',
            'attribute_id': self.color_attribute.id,
            'sequence': 2,
        })

        self.car_color_attribute_line = self.env['product.template.attribute.line'].create({
            'product_tmpl_id': self.car.id,
            'attribute_id': self.color_attribute.id,
            'value_ids': [(6, 0, [self.color_red.id, self.color_blue.id])],
        })
        self.car_color_red = self.car_color_attribute_line.product_template_value_ids[0]
        self.car_color_blue = self.car_color_attribute_line.product_template_value_ids[1]

        # Blue and red paint
        uom_litre = self.env.ref('uom.product_uom_litre')
        self.paint = self.env['product.template'].create({
            'name': 'Paint',
            'uom_id': uom_litre.id
        })
        self.paint_color_attribute_line = self.env['product.template.attribute.line'].create({
            'product_tmpl_id': self.paint.id,
            'attribute_id': self.color_attribute.id,
            'value_ids': [(6, 0, [self.color_red.id, self.color_blue.id])],
        })
        self.paint_color_red = self.paint_color_attribute_line.product_template_value_ids[0]
        self.paint_color_blue = self.paint_color_attribute_line.product_template_value_ids[1]

        self.paint.product_variant_ids.write({'standard_price': 20})

        self.dashboard = self.env['product.template'].create({
            'name': 'Dashboard',
            'standard_price': 1000,
        })

        self.dashboard_gps_attribute_line = self.env['product.template.attribute.line'].create({
            'product_tmpl_id': self.dashboard.id,
            'attribute_id': self.gps_attribute.id,
            'value_ids': [(6, 0, [self.gps_yes.id, self.gps_no.id])],
        })
        self.dashboard_gps_yes = self.dashboard_gps_attribute_line.product_template_value_ids[0]
        self.dashboard_gps_no = self.dashboard_gps_attribute_line.product_template_value_ids[1]

        self.dashboard_color_attribute_line = self.env['product.template.attribute.line'].create({
            'product_tmpl_id': self.dashboard.id,
            'attribute_id': self.color_attribute.id,
            'value_ids': [(6, 0, [self.color_red.id, self.color_blue.id])],
        })
        self.dashboard_color_red = self.dashboard_color_attribute_line.product_template_value_ids[0]
        self.dashboard_color_blue = self.dashboard_color_attribute_line.product_template_value_ids[1]

        self.gps = self.env['product.product'].create({
            'name': 'GPS',
            'standard_price': 700,
        })

        bom_form_car = Form(self.env['mrp.bom'])
        bom_form_car.product_tmpl_id = self.car
        bom_form_car.product_qty = 5
        with bom_form_car.bom_line_ids.new() as line:
            line.product_id = self.paint._get_variant_for_combination(self.paint_color_red)
            line.uom_id = uom_litre
            line.product_qty = 50
            line.bom_product_template_attribute_value_ids.add(self.car_color_red)
        with bom_form_car.bom_line_ids.new() as line:
            line.product_id = self.paint._get_variant_for_combination(self.paint_color_blue)
            line.uom_id = uom_litre
            line.product_qty = 50
            line.bom_product_template_attribute_value_ids.add(self.car_color_blue)
        with bom_form_car.bom_line_ids.new() as line:
            line.product_id = self.dashboard._get_variant_for_combination(self.dashboard_gps_yes + self.dashboard_color_red)
            line.product_qty = 5
            line.bom_product_template_attribute_value_ids.add(self.car_gps_yes)
            line.bom_product_template_attribute_value_ids.add(self.car_color_red)
        with bom_form_car.bom_line_ids.new() as line:
            line.product_id = self.dashboard._get_variant_for_combination(self.dashboard_gps_yes + self.dashboard_color_blue)
            line.product_qty = 5
            line.bom_product_template_attribute_value_ids.add(self.car_gps_yes)
            line.bom_product_template_attribute_value_ids.add(self.car_color_blue)
        with bom_form_car.bom_line_ids.new() as line:
            line.product_id = self.dashboard._get_variant_for_combination(self.dashboard_gps_no + self.dashboard_color_red)
            line.product_qty = 5
            line.bom_product_template_attribute_value_ids.add(self.car_gps_no)
            line.bom_product_template_attribute_value_ids.add(self.car_color_red)
        with bom_form_car.bom_line_ids.new() as line:
            line.product_id = self.dashboard._get_variant_for_combination(self.dashboard_gps_no + self.dashboard_color_blue)
            line.product_qty = 5
            line.bom_product_template_attribute_value_ids.add(self.car_gps_no)
            line.bom_product_template_attribute_value_ids.add(self.car_color_blue)
        bom_car = bom_form_car.save()

        bom_dashboard = Form(self.env['mrp.bom'])
        bom_dashboard.product_tmpl_id = self.dashboard
        bom_dashboard.product_qty = 2
        with bom_dashboard.bom_line_ids.new() as line:
            line.product_id = self.paint._get_variant_for_combination(self.paint_color_red)
            line.uom_id = uom_litre
            line.product_qty = 1
            line.bom_product_template_attribute_value_ids.add(self.dashboard_color_red)
        with bom_dashboard.bom_line_ids.new() as line:
            line.product_id = self.paint._get_variant_for_combination(self.paint_color_blue)
            line.uom_id = uom_litre
            line.product_qty = 1
            line.bom_product_template_attribute_value_ids.add(self.dashboard_color_blue)
        with bom_dashboard.bom_line_ids.new() as line:
            line.product_id = self.gps
            line.product_qty = 2
            line.bom_product_template_attribute_value_ids.add(self.dashboard_gps_yes)
        bom_dashboard = bom_dashboard.save()

        blue_car_with_gps = self.car._get_variant_for_combination(self.car_color_blue + self.car_gps_yes)

        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_car.id, searchQty=1, searchVariant=blue_car_with_gps.id)
        # Two lines. blue dashboard with gps and blue paint.
        self.assertEqual(len(report_values['lines']['components']), 2)

        # 10l of blue paint
        blue_paint = self.paint._get_variant_for_combination(self.paint_color_blue)
        self.assertEqual(blue_paint.id, report_values['lines']['components'][0]['product'].id)
        self.assertEqual(report_values['lines']['components'][0]['quantity'], 10)
        # 1 blue dashboard with GPS
        blue_dashboard_gps = self.dashboard._get_variant_for_combination(self.dashboard_color_blue + self.dashboard_gps_yes)
        self.assertEqual(blue_dashboard_gps.id, report_values['lines']['components'][1]['product'].id)
        self.assertEqual(report_values['lines']['components'][1]['quantity'], 1)
        report_values_dashboad = report_values['lines']['components'][1]

        self.assertEqual(len(report_values_dashboad['components']), 2)
        self.assertEqual(blue_paint.id, report_values_dashboad['components'][0]['product'].id)
        self.assertEqual(self.gps.id, report_values_dashboad['components'][1]['product'].id)

        # 0.5l of paint at price of 20$/litre -> 10$
        self.assertEqual(report_values_dashboad['components'][0]['bom_cost'], 10)
        # GPS 700$
        self.assertEqual(report_values_dashboad['components'][1]['bom_cost'], 700)

        # Dashboard blue with GPS should have a BoM cost of 710$
        self.assertEqual(report_values['lines']['components'][1]['bom_cost'], 710)
        # 10l of paint at price of 20$/litre -> 200$
        self.assertEqual(report_values['lines']['components'][0]['bom_cost'], 200)

        # Total cost of blue car with GPS: 10 + 700 + 200 = 910
        self.assertEqual(report_values['lines']['bom_cost'], 910)

        red_car_without_gps = self.car._get_variant_for_combination(self.car_color_red + self.car_gps_no)

        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_car.id, searchQty=1, searchVariant=red_car_without_gps.id)
        # Same math than before but without GPS
        self.assertEqual(report_values['lines']['bom_cost'], 210)

    def test_22_bom_report_recursive_bom(self):
        """ Test report with recursive BoM and different quantities.
        BoM 1:
        product = Finished (units)
        quantity = 100 units
        - Semi-Finished 5 kg

        BoM 2:
        product = Semi-Finished (kg)
        quantity = 11 kg
        - Assembly 2 dozens

        BoM 3:
        product = Assembly (dozens)
        quantity = 5 dozens
        - Raw Material 4 litres (product.product 5$/litre)

        Check the Price for 80 units of Finished -> 2.92$:
        """
        # Create a products templates
        uom_litre = self.env.ref('uom.product_uom_litre')

        finished = self.env['product.product'].create({
            'name': 'Finished',
            'is_storable': True,
            'uom_id': self.uom_unit.id,
        })

        semi_finished = self.env['product.product'].create({
            'name': 'Semi-Finished',
            'is_storable': True,
            'uom_id': self.uom_kg.id,
        })

        assembly = self.env['product.product'].create({
            'name': 'Assembly',
            'is_storable': True,
            'uom_id': self.uom_dozen.id,
        })

        raw_material = self.env['product.product'].create({
            'name': 'Raw Material',
            'is_storable': True,
            'uom_id': uom_litre.id,
            'standard_price': 5,
        })

        #Create bom
        bom_finished = Form(self.env['mrp.bom'])
        bom_finished.product_tmpl_id = finished.product_tmpl_id
        bom_finished.product_qty = 100
        with bom_finished.bom_line_ids.new() as line:
            line.product_id = semi_finished
            line.uom_id = self.uom_kg
            line.product_qty = 5
        bom_finished = bom_finished.save()

        bom_semi_finished = Form(self.env['mrp.bom'])
        bom_semi_finished.product_tmpl_id = semi_finished.product_tmpl_id
        bom_semi_finished.product_qty = 11
        with bom_semi_finished.bom_line_ids.new() as line:
            line.product_id = assembly
            line.uom_id = self.uom_dozen
            line.product_qty = 2
        bom_semi_finished = bom_semi_finished.save()

        bom_assembly = Form(self.env['mrp.bom'])
        bom_assembly.product_tmpl_id = assembly.product_tmpl_id
        bom_assembly.product_qty = 5
        with bom_assembly.bom_line_ids.new() as line:
            line.product_id = raw_material
            line.uom_id = uom_litre
            line.product_qty = 4
        bom_assembly = bom_assembly.save()

        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom_finished.id, searchQty=80)

        self.assertAlmostEqual(report_values['lines']['bom_cost'], 2.92)

    def test_bom_report_capacity_with_quantity_of_0(self):
        target = self.env['product.product'].create({
            'name': 'Target',
            'is_storable': True,
        })

        product_one = self.env['product.product'].create({
            'name': 'Component one',
            'is_storable': True,
        })
        self.env['stock.quant']._update_available_quantity(product_one, self.stock_location, 3.0)

        product_two = self.env['product.product'].create({
            'name': 'Component two',
            'is_storable': True,
        })
        self.env['stock.quant']._update_available_quantity(product_two, self.stock_location, 4.0)

        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': target.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({
                    'product_id': product_one.id,
                    'product_qty': 0,
                    'uom_id': self.uom_unit.id,
                }),
                Command.create({
                    'product_id': product_two.id,
                    'product_qty': 0.1,
                    'uom_id': self.uom_unit.id,
                })
            ]
        })

        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom.id)

        # The first product shouldn't affect the producible quantity because the target needs none of it
        # So with 4 of the second product available, we can produce 40 items
        self.assertEqual(report_values["lines"]["producible_qty"], 40)

    def test_bom_report_capacity_with_duplicate_components(self):
        self.env['stock.quant']._update_available_quantity(self.product_2, self.stock_location, 2.0)
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_3.product_tmpl_id.id,
            'product_qty': 1,
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_2.id,
                    'product_qty': 2,
                }),
                Command.create({
                    'product_id': self.product_2.id,
                    'product_qty': 2,
                })
            ]
        })

        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom.id)
        # Total quantity of components is 4, so shouldn't be able to produce a single one.
        self.assertEqual(report_values['lines']['producible_qty'], 0)

    def test_bom_report_same_component(self):
        """ Test report bom structure with duplicated components.
        """
        final_product_tmpl = self.env['product.template'].create({'name': 'Final Product', 'is_storable': True})
        component_product = self.env['product.product'].create({'name': 'Compo 1', 'is_storable': True})

        self.env['stock.quant']._update_available_quantity(component_product, self.stock_location, 3.0)

        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': final_product_tmpl.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({
                    'product_id': component_product.id,
                    'product_qty': 3,
                    'uom_id': self.uom_unit.id,
                }),
                Command.create({
                    'product_id': component_product.id,
                    'product_qty': 3,
                    'uom_id': self.uom_unit.id,
                })
            ]
        })

        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=bom.id)
        line_values = report_values['lines']['components'][0]
        self.assertEqual(line_values['availability_state'], 'unavailable', 'The merged components should be unavailable')

    def test_report_data_bom_with_0_qty(self):
        """
        Test that a bom with a child-bom set with a zero qty will still have have 0 qty for the child-bom on the report.
        """
        self.bom_4.bom_line_ids = [Command.create({
            'product_id': self.bom_2.product_id.id,
            'product_qty': 1.0,
        })]
        self.bom_4.bom_line_ids.product_qty = 0
        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom_id=self.bom_4.id, searchQty=1, searchVariant=False)

        self.assertEqual(sum([value['quantity'] for value in report_values['lines']['components'][:2]]), 0, 'The quantity should be set to 0 for all components of the bom.')

    def test_validate_no_bom_line_with_same_product(self):
        """
        Cannot set a BOM line on a BOM with the same product as the BOM itself
        """
        finished = self.env['product.product'].create({
            'name': 'Finished',
            'is_storable': True,
            'uom_id': self.uom_unit.id,
        })
        bom_finished = Form(self.env['mrp.bom'])
        bom_finished.product_tmpl_id = finished.product_tmpl_id
        bom_finished.product_qty = 100
        with bom_finished.bom_line_ids.new() as line:
            line.product_id = finished
            line.uom_id = self.uom_unit
            line.product_qty = 5
        with self.assertRaises(exceptions.ValidationError):
            bom_finished = bom_finished.save()

    def test_validate_no_bom_line_with_same_product_variant(self):
        """
        Cannot set a BOM line on a BOM with the same product variant as the BOM itself
        """
        bom_finished = Form(self.env['mrp.bom'])
        bom_finished.product_tmpl_id = self.product_7_template
        bom_finished.product_id = self.product_7_3
        bom_finished.product_qty = 100
        with bom_finished.bom_line_ids.new() as line:
            line.product_id = self.product_7_3
            line.uom_id = self.uom_unit
            line.product_qty = 5
        with self.assertRaises(exceptions.ValidationError):
            bom_finished = bom_finished.save()

    def test_validate_bom_line_with_different_product_variant(self):
        """
        Can set a BOM line on a BOM with a different product variant as the BOM itself (same product)
        Usecase for example A black T-shirt made  from a white T-shirt and
        black color.
        """
        bom_finished = Form(self.env['mrp.bom'])
        bom_finished.product_tmpl_id = self.product_7_template
        bom_finished.product_id = self.product_7_3
        bom_finished.product_qty = 100
        with bom_finished.bom_line_ids.new() as line:
            line.product_id = self.product_7_2
            line.uom_id = self.uom_unit
            line.product_qty = 5
        bom_finished = bom_finished.save()

    def test_validate_bom_line_with_variant_of_bom_product(self):
        """
        Can set a BOM line on a BOM with a product variant when the BOM has no variant selected
        """
        bom_finished = Form(self.env['mrp.bom'])
        bom_finished.product_tmpl_id = self.product_6.product_tmpl_id
        # no product_id
        bom_finished.product_qty = 100
        with bom_finished.bom_line_ids.new() as line:
            line.product_id = self.product_7_2
            line.uom_id = self.uom_unit
            line.product_qty = 5
        bom_finished = bom_finished.save()

    def test_replenishment(self):
        """ Tests the auto generation of manual orderpoints.
            The multiple quantity of the orderpoint should be the
            quantity of the BoM in the UoM of the product.
        """

        product_gram = self.env['product.product'].create({
            'name': 'Product sold in grams',
            'is_storable': True,
            'uom_id': self.uom_gm.id,
        })
        # We create a BoM that manufactures 2kg of product
        self.env['mrp.bom'].create({
            'product_id': product_gram.id,
            'product_tmpl_id': product_gram.product_tmpl_id.id,
            'uom_id': self.uom_kg.id,
            'product_qty': 2.0,
            'type': 'normal',
        })
        # We create a delivery order of 2300 grams
        picking_form = Form(self.env['stock.picking'])
        picking_form.picking_type_id = self.picking_type_out
        with picking_form.move_ids.new() as move:
            move.product_id = product_gram
            move.product_uom_qty = 2300.0
        customer_picking = picking_form.save()
        customer_picking.action_confirm()

        # We check the created orderpoint
        self.env.flush_all()
        self.env['stock.warehouse.orderpoint']._get_orderpoint_action()
        orderpoint = self.env['stock.warehouse.orderpoint'].search([('product_id', '=', product_gram.id)])
        orderpoint.replenishment_uom_id = self.uom_kg
        # No route is set by default
        self.assertEqual(orderpoint.route_id.id, False)
        self.assertEqual(orderpoint.qty_to_order, 3000.0)

    def test_bom_generated_from_mo(self):
        """ Creates a Manufacturing Order without BoM, then uses it to generate a new BoM.
        Checks the generated BoM has the expected BoM lines, by-products and operations.
        """
        # Creates some products.
        common_vals = {'is_storable': True}
        finished_product = self.env['product.product'].create(dict(common_vals, name="Monster in Jar"))
        component_1 = self.env['product.product'].create(dict(common_vals, name="Monster"))
        component_2 = self.env['product.product'].create(dict(common_vals, name="Jar"))
        by_product = self.env['product.product'].create(dict(common_vals, name="Monster's Tears"))

        def create_mo(qty_to_produce=1):
            # Creates a MO using some components.
            mo_form = Form(self.env['mrp.production'])
            mo_form.product_id = finished_product
            mo_form.product_qty = qty_to_produce
            for component in [component_1, component_2]:
                with mo_form.move_raw_ids.new() as raw_move:
                    raw_move.product_id = component
                    raw_move.product_uom_qty = qty_to_produce
            return mo_form.save()

        def generate_bom_from_mo(mo):
            action_generate_new_bom = mo.action_generate_bom()
            return Form(self.env['mrp.bom'].with_context(action_generate_new_bom['context'])).save()

        # Generates a BoM from a draft MO.
        mo_1 = create_mo()
        bom_from_mo_1 = generate_bom_from_mo(mo_1)
        # Checks the MO's data.
        self.assertEqual(mo_1.bom_id, bom_from_mo_1, "New BoM was assigned to the draft MO")
        self.assertEqual(len(mo_1.move_raw_ids), 2)
        self.assertEqual(mo_1.move_raw_ids[0].bom_line_id, bom_from_mo_1.bom_line_ids[0])
        self.assertEqual(mo_1.move_raw_ids[1].bom_line_id, bom_from_mo_1.bom_line_ids[1])
        # Checks the BoM's data.
        self.assertEqual(bom_from_mo_1.product_id, finished_product)
        self.assertRecordValues(bom_from_mo_1.bom_line_ids, [
            {'product_id': component_1.id, 'product_qty': 1},
            {'product_id': component_2.id, 'product_qty': 1},
        ])
        bom_from_mo_1.active = False  # Archives the created BoM to avoid to use it for the next MOs

        # Generates a BoM from a done MO.
        mo_2 = create_mo()
        mo_2.action_confirm()
        mo_2.button_mark_done()
        move_ids = mo_2.move_raw_ids.ids
        bom_from_mo_2 = generate_bom_from_mo(mo_2)
        bom_lines = bom_from_mo_2.bom_line_ids
        # Checks the MO's data.
        self.assertEqual(mo_2.bom_id, bom_from_mo_2, "New BoM should be assigned to the done MO")
        # The move lines weren't linked to the BoM lines since the MO is done.
        self.assertRecordValues(mo_2.move_raw_ids, [
            {'bom_line_id': False, 'id': move_ids[0], 'product_id': bom_lines[0].product_id.id},
            {'bom_line_id': False, 'id': move_ids[1], 'product_id': bom_lines[1].product_id.id},
        ])
        # Checks the BoM's data.
        self.assertEqual(bom_from_mo_2.product_id, finished_product)
        self.assertRecordValues(bom_from_mo_2.bom_line_ids, [
            {'product_id': component_1.id, 'product_qty': 1},
            {'product_id': component_2.id, 'product_qty': 1},
        ])
        bom_from_mo_2.active = False  # Archives the created BoM to avoid to use it for the next MOs

        # Generates a BoM from a confirmed MO using operations and by-products.
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_byproducts')  # Enables by-products.
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')  # Enables workorders.
        # Produces 3 qties to check if the operations' duration will be correctly divided by 3.
        mo_3 = create_mo(3)
        mo_3.action_confirm()
        mo_form = Form(mo_3)
        with mo_form.workorder_ids.new() as operation:
            operation.name = "Kiss the Monster on its Forehead 😘"
            operation.workcenter_id = self.workcenter_1
            operation.duration_expected = 60
        with mo_form.workorder_ids.new() as operation:
            operation.name = "Put the Monster in the Jar!"
            operation.workcenter_id = self.workcenter_2
            operation.duration_expected = 480
        with mo_form.move_byproduct_ids.new() as by_product_line:
            by_product_line.product_id = by_product
            by_product_line.quantity = 6
        mo_3 = mo_form.save()
        bom_from_mo_3 = generate_bom_from_mo(mo_3)
        # Checks the MO's data.
        self.assertEqual(mo_3.bom_id, bom_from_mo_3, "New BoM was assigned to the confirmed MO")
        self.assertEqual(mo_3.move_raw_ids[0].bom_line_id, bom_from_mo_3.bom_line_ids[0])
        self.assertEqual(mo_3.move_raw_ids[1].bom_line_id, bom_from_mo_3.bom_line_ids[1])
        self.assertEqual(mo_3.workorder_ids[0].operation_id, bom_from_mo_3.operation_ids[0])
        self.assertEqual(mo_3.workorder_ids[1].operation_id, bom_from_mo_3.operation_ids[1])
        self.assertEqual(mo_3.move_byproduct_ids.byproduct_id, bom_from_mo_3.byproduct_ids)
        # Checks the BoM's data.
        self.assertEqual(mo_3.bom_id, bom_from_mo_3)
        self.assertEqual(bom_from_mo_3.product_id, finished_product)
        self.assertEqual(bom_from_mo_3.product_qty, 3)
        self.assertRecordValues(bom_from_mo_3.bom_line_ids, [
            {'product_id': component_1.id, 'product_qty': 3},
            {'product_id': component_2.id, 'product_qty': 3},
        ])
        # Durations should be divided by 3 (op1: 60 / 3 = 20; op2: 480 / 3 : 160).
        self.assertRecordValues(bom_from_mo_3.operation_ids, [
            {'name': "Kiss the Monster on its Forehead 😘", 'workcenter_id': self.workcenter_1.id, 'time_cycle': 20},
            {'name': "Put the Monster in the Jar!", 'workcenter_id': self.workcenter_2.id, 'time_cycle': 160},
        ])
        self.assertEqual(bom_from_mo_3.byproduct_ids.product_id, by_product)
        self.assertEqual(bom_from_mo_3.byproduct_ids.product_qty, 6)

    def test_bom_generated_from_mo_with_different_uom(self):
        """ Creates a Manufacturing Order without BoM and using different UoM for its raw moves,
        then to generate a new BoM from this MO.
        Checks the generated BoM has the expected BoM lines UoM and quantity.
        """
        self.env.user.group_ids += self.env.ref('uom.group_uom')
        # Creates some products.
        common_vals = {'is_storable': True}
        finished_product = self.env['product.product'].create(dict(common_vals, name="CO² Molecule"))
        component_1 = self.env['product.product'].create(dict(common_vals, name="Carbon Molecule"))
        component_2 = self.env['product.product'].create(dict(common_vals, name="Oxygen Molecule"))
        # Creates a MO.
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = finished_product
        mo_form.product_qty = 1
        mo_form.uom_id = self.uom_dozen
        with mo_form.move_raw_ids.new() as raw_move:
            raw_move.product_id = component_1
            raw_move.product_uom_qty = 12
            raw_move.uom_id = self.uom_unit
        with mo_form.move_raw_ids.new() as raw_move:
            raw_move.product_id = component_2
            raw_move.product_uom_qty = 2
            raw_move.uom_id = self.uom_dozen
        mo = mo_form.save()
        mo.action_confirm()
        # Generates a BoM from the MO and checks its values.
        action_generate_new_bom = mo.action_generate_bom()
        bom_form = Form(self.env['mrp.bom'].with_context(action_generate_new_bom['context']))
        bom_from_mo = bom_form.save()
        self.assertEqual(bom_from_mo.uom_id, self.uom_dozen)
        self.assertEqual(bom_from_mo.product_qty, 1)
        self.assertRecordValues(bom_from_mo.bom_line_ids, [
            {'product_id': component_1.id, 'product_qty': 12, 'uom_id': self.uom_unit.id},
            {'product_id': component_2.id, 'product_qty': 2, 'uom_id': self.uom_dozen.id},
        ])

    def test_bom_generated_from_mo_with_byproducts(self):
        """ Creates a Manufacturing Order without BoM then to generate a new BoM from this MO and
        modifies by-products values.
        """
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_byproducts')  # Enables by-products.
        # Creates some products.
        common_vals = {'is_storable': True}
        finished_product = self.env['product.product'].create(dict(common_vals, name="Banana Bread"))
        component_1 = self.env['product.product'].create(dict(common_vals, name="Banana"))
        component_2 = self.env['product.product'].create(dict(common_vals, name="Sugar, Spice and Everything Nice"))
        by_product = self.env['product.product'].create(dict(common_vals, name="Banana Peels"))
        # Creates a MO.
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = finished_product
        mo_form.product_qty = 1
        with mo_form.move_raw_ids.new() as raw_move:
            raw_move.product_id = component_1
            raw_move.product_uom_qty = 1
        with mo_form.move_raw_ids.new() as raw_move:
            raw_move.product_id = component_2
            raw_move.product_uom_qty = 1
        with mo_form.move_byproduct_ids.new() as by_product_move:
            by_product_move.product_id = by_product
            by_product_move.product_uom_qty = 1
            by_product_move.cost_share = 50
        mo = mo_form.save()
        mo.action_confirm()
        self.assertEqual(mo.move_byproduct_ids.cost_share, 50)
        # Generates a BoM from the MO and checks its values.
        action_generate_new_bom = mo.action_generate_bom()
        bom_form = Form(self.env['mrp.bom'].with_context(action_generate_new_bom['context']))
        with bom_form.bom_line_ids.edit(0) as bom_line:
            bom_line.product_qty = 3
        with bom_form.byproduct_ids.edit(0) as bom_by_product:
            bom_by_product.product_qty = 3
            bom_by_product.cost_share = 10
        bom_from_mo = bom_form.save()
        self.assertEqual(mo.bom_id, bom_from_mo)
        self.assertEqual(mo.move_raw_ids[0].product_uom_qty, 3)
        self.assertEqual(mo.move_raw_ids[1].product_uom_qty, 1)
        self.assertEqual(mo.move_byproduct_ids.cost_share, 10)
        self.assertEqual(mo.move_byproduct_ids.product_uom_qty, 3)

    def test_bom_kit_with_sub_kit(self):
        p1, p2, p3, p4, p5, p6 = self.make_prods(6)
        prod1, prod2 = self.make_prods(2)
        self.make_bom(p1, p2, p3)
        self.make_bom(p2, p3, p4)
        bom = self.make_bom(p5, p6)
        bom.bom_line_ids[0].product_qty = 0.1
        bom = self.make_bom(prod1, prod2)
        bom.product_qty = 100

        self.env["stock.quant"]._update_available_quantity(p3, self.stock_location, 10)
        self.env["stock.quant"]._update_available_quantity(p4, self.stock_location, 10)
        self.env["stock.quant"]._update_available_quantity(p6, self.stock_location, 5.5)
        self.env["stock.quant"]._update_available_quantity(p6, self.stock_location, -4.8)
        self.env["stock.quant"]._update_available_quantity(prod2, self.stock_location, 5.57)
        self.env["stock.quant"]._update_available_quantity(prod2, self.stock_location, -5)

        self.assertEqual(p1.qty_available, 5.0)
        self.assertEqual(p2.qty_available, 10.0)
        self.assertEqual(p3.qty_available, 10.0)
        self.assertEqual(p5.qty_available, 7.0)
        self.assertEqual(prod1.qty_available, 57.0)

    def test_bom_updates_mo(self):
        """ Creates a Manufacturing Order using a BoM, then modifies the BoM.
        Checks the BoM will be marked as updated in the right situation, and checks the "Update BoM"
        action update the MO accordingly to the changes done in the BoM.
        """
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_byproducts')
        # Creates a BoM.
        common_vals = {'is_storable': True}
        finished_product = self.env['product.product'].create(dict(common_vals, name="Monster in Jar"))
        component_1 = self.env['product.product'].create(dict(common_vals, name="Monster"))
        component_2 = self.env['product.product'].create(dict(common_vals, name="Jar"))
        component_3 = self.env['product.product'].create(dict(common_vals, name="Bottle"))
        by_product = self.env['product.product'].create(dict(common_vals, name="Monster's Tears"))
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': finished_product.product_tmpl_id.id,
            'product_qty': 1.0,
            'bom_line_ids': [Command.create({'product_id': p.id, 'product_qty': 1}) for p in [component_1, component_2, component_3]],
            'operation_ids': [Command.create({
                'name': "Operation to delete",
                'workcenter_id': self.workcenter_1.id,
            })]
        })

        # Creates a MO.
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = bom
        mo_form.product_qty = 10
        mo_1 = mo_form.save()
        self.assertEqual(mo_1.move_raw_ids[0].product_uom_qty, 10)
        self.assertEqual(mo_1.is_outdated_bom, False)
        # Update MO's component quantity.
        mo_form = Form(mo_1)
        with mo_form.move_raw_ids.edit(0) as raw_move:
            raw_move.product_uom_qty = 123
        mo_1 = mo_form.save()
        initial_move_raws = mo_1.move_raw_ids
        inital_workorder_ids = mo_1.workorder_ids
        self.assertEqual(mo_1.move_raw_ids[0].product_uom_qty, 123)
        self.assertEqual(mo_1.is_outdated_bom, False,
            "Making a modification in the MO shouldn't mark the BoM as updated")

        # Updates the BoM by adding another component.
        bom.bom_line_ids = [Command.create({'product_id': self.product_1.id, 'product_qty': 1})]
        self.assertEqual(mo_1.is_outdated_bom, True,
            "new component was added to the BoM, it should be marked as updated")
        mo_1.action_update_bom()
        self.assertEqual(mo_1.product_qty, 10,
            "MO's quantity should be kept")
        self.assertEqual(mo_1.is_outdated_bom, False,
            "After 'Update BoM' action, MO's BoM should no longer be marked as updated")
        self.assertEqual(mo_1.workorder_ids.operation_id.id, bom.operation_ids.id)
        self.assertEqual(mo_1.move_raw_ids.bom_line_id, bom.bom_line_ids)
        self.assertFalse((initial_move_raws - mo_1.move_raw_ids).exists())
        self.assertFalse((inital_workorder_ids - mo_1.workorder_ids).exists())
        bom.bom_line_ids = bom.bom_line_ids[:-1]
        # Call "Update BoM" action, it should reset the MO as defined by the BoM.
        mo_1.action_update_bom()

        # Now, adds an operation and a by-product in the BoM.
        bom.byproduct_ids = [Command.create({'product_id': by_product.id, 'product_qty': 2})]
        bom_byproduct = bom.byproduct_ids
        bom.operation_ids = [Command.clear(), Command.create({
            'name': "Gently insert the Monster in the Jar",
            'workcenter_id': self.workcenter_1.id,
        })]
        operation = bom.operation_ids

        self.assertEqual(mo_1.is_outdated_bom, True,
            "By-Product and Operation were added to the BoM, it should be marked as updated")
        bom.bom_line_ids = bom.bom_line_ids[:-1]
        # Call "Update BoM" action, it should reset the MO as defined by the BoM.
        mo_1.action_update_bom()
        self.assertEqual(mo_1.product_qty, 10,
            "MO's quantity should be kept")
        self.assertEqual(mo_1.is_outdated_bom, False,
            "After 'Update BoM' action, MO's BoM should no longer be marked as updated")
        self.assertEqual(mo_1.workorder_ids.operation_id.id, operation.id)
        self.assertEqual(mo_1.move_byproduct_ids.byproduct_id.id, bom_byproduct.id)
        # Check that the deleted move_raws were unlinked
        self.assertTrue(initial_move_raws - mo_1.move_raw_ids)
        self.assertFalse((initial_move_raws - mo_1.move_raw_ids).exists())
        self.assertTrue(inital_workorder_ids - mo_1.workorder_ids)
        self.assertFalse((inital_workorder_ids - mo_1.workorder_ids).exists())

        # Now, checks the update works also with confirmed MO.
        mo_1.action_confirm()
        self.assertEqual(mo_1.is_outdated_bom, False,
            "After 'Update BoM' action, MO's BoM should no longer be marked as updated")
        # Updates the BoM again (increase first component quantity).
        bom_form = Form(bom)
        with bom_form.bom_line_ids.edit(0) as bom_line:
            bom_line.product_qty += 1
        bom = bom_form.save()
        self.assertEqual(mo_1.is_outdated_bom, True,
            "BoM line's quantity was update, the BoM should be marked as updated")
        mo_1.action_update_bom()
        self.assertEqual(mo_1.is_outdated_bom, False,
            "After 'Update BoM' action, MO's BoM should no longer be marked as updated")
        self.assertRecordValues(mo_1.move_raw_ids, [
            {'bom_line_id': bom.bom_line_ids[0].id, 'product_uom_qty': bom.bom_line_ids[0].product_qty * 10},
            {'bom_line_id': bom.bom_line_ids[1].id, 'product_uom_qty': bom.bom_line_ids[1].product_qty * 10},
        ])
        # Updates the BoM again (replace a component by another product).
        bom_form = Form(bom)
        with bom_form.bom_line_ids.edit(1) as bom_line:
            bom_line.product_id = component_3
        bom = bom_form.save()
        self.assertEqual(mo_1.is_outdated_bom, True,
            "A component was changed, BoM should be marked as updated")
        mo_1.action_update_bom()
        self.assertEqual(mo_1.is_outdated_bom, False,
            "There should be no difference between the MO and BoM")
        self.assertRecordValues(mo_1.move_raw_ids, [
            {'bom_line_id': bom.bom_line_ids[0].id, 'product_id': component_1.id},
            {'bom_line_id': bom.bom_line_ids[1].id, 'product_id': component_3.id},
        ])

        # Updates the BoM again (delete a BoM line).
        bom_form = Form(bom)
        bom_form.bom_line_ids.remove(1)
        bom = bom_form.save()
        self.assertEqual(mo_1.is_outdated_bom, True,
            "A component was changed, BoM should be marked as updated")
        mo_1.action_update_bom()
        self.assertEqual(mo_1.is_outdated_bom, False,
            "There should be no difference between the MO and BoM")
        self.assertEqual(len(mo_1.move_raw_ids), 1)

        # Updates the BoM again (increase by-product qty).
        with bom_form.byproduct_ids.edit(0) as byproduct_line:
            byproduct_line.product_qty += 1
        bom = bom_form.save()
        self.assertEqual(mo_1.is_outdated_bom, True,
            "BoM byproduct's quantity was update, BoM should be marked as updated")
        mo_1.action_update_bom()
        self.assertEqual(mo_1.is_outdated_bom, False,
            "There should be no difference between the MO and BoM")
        self.assertEqual(mo_1.move_byproduct_ids.product_uom_qty, bom.byproduct_ids.product_qty * 10)

        # Updates the BoM again (add a component consumed in the operation).
        bom.bom_line_ids = [Command.create({'product_id': component_2.id, 'product_qty': 1, 'operation_id': operation.id})]
        mo_1.action_update_bom()
        self.assertRecordValues(mo_1.move_raw_ids, [
            {'product_id': component_1.id, 'operation_id': False, 'workorder_id': False},
            {'product_id': component_2.id, 'operation_id': operation.id, 'workorder_id': mo_1.workorder_ids.id},
        ])

        # Updates the BoM by multiplying all its quantities by 3.
        bom.product_qty *= 3
        bom.bom_line_ids[0].product_qty *= 3
        bom.byproduct_ids.product_qty *= 3
        self.assertEqual(mo_1.is_outdated_bom, True,
            "Even if the BoM's changes don't imply actual changes for the MO, it should be marked as updated.")

        # Updates the BoM again (change product template after marking it as outdated)
        bom.product_tmpl_id = self.product_4.product_tmpl_id
        self.assertEqual(mo_1.is_outdated_bom, False,
            "if the BoM's product template changes MO's BoM should not be marked as outdated")
        # Test with a new product (Sofa) and a new MO for that product.
        bom.product_tmpl_id = self.product_7_template.id
        mo_2 = self.env['mrp.production'].create({
            'product_id': self.product_7_1.id,
            'product_qty': 1.0,
        })
        self.assertEqual(mo_2.bom_id, bom)
        mo_2.action_confirm()
        # Mark BoM as outdated by modifying quantity on the BoM
        bom.product_qty *= 2
        self.assertTrue(mo_2.is_outdated_bom)
        # Change the sofa variant to be specific to Blue on the BoM
        bom.product_id = self.product_7_2
        self.assertFalse(mo_2.is_outdated_bom,
            "MO's BoM should no longer be outdated because this BoM is no longer for the Red Sofa.")

    def test_bom_updates_mo_with_different_uom(self):
        """ Creates a Manufacturing Order using a BoM and produces 1 dozen of the finished product,
        then modifies the BoM's component's quantity and update the MO.
        Checks the MO's raw moves' quantities are correctly updated.
        """
        self.env.user.group_ids += self.env.ref('uom.group_uom')
        # Creates a BoM.
        common_vals = {'is_storable': True}
        finished_product = self.env['product.product'].create(dict(common_vals, name="Monster in Jar"))
        component_1 = self.env['product.product'].create(dict(common_vals, name="Monster"))
        component_2 = self.env['product.product'].create(dict(common_vals, name="Jar"))
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': finished_product.product_tmpl_id.id,
            'product_qty': 2.0,
            'bom_line_ids': [Command.create({'product_id': p.id, 'product_qty': 1}) for p in [component_1, component_2]],
        })

        # Creates a MO.
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = bom
        mo_form.product_qty = 4
        mo_form.uom_id = self.uom_dozen
        mo_1 = mo_form.save()
        self.assertRecordValues(mo_1.move_raw_ids, [{
            'product_id': component_1.id, 'product_uom_qty': 24, 'uom_id': self.uom_unit.id,
        }, {
            'product_id': component_2.id, 'product_uom_qty': 24, 'uom_id': self.uom_unit.id,
        }])

        ### Test draft MO ###
        # Updates BOM's quantity to 1 unit
        bom.product_qty = 1
        self.assertEqual(mo_1.is_outdated_bom, True,
            "BoM changed, it should be marked as updated.")
        mo_1.action_update_bom()
        self.assertRecordValues(mo_1,
            [{'product_qty': 4, 'uom_id': self.uom_dozen.id}])
        self.assertRecordValues(mo_1.move_raw_ids, [{
            'product_id': component_1.id, 'product_uom_qty': 48, 'uom_id': self.uom_unit.id,
        }, {
            'product_id': component_2.id, 'product_uom_qty': 48, 'uom_id': self.uom_unit.id,
        }])

        ### Test confirmed MO ###
        mo_1.product_qty = 1
        self.assertRecordValues(mo_1.move_raw_ids, [{
            'product_id': component_1.id, 'product_uom_qty': 12, 'uom_id': self.uom_unit.id,
        }, {
            'product_id': component_2.id, 'product_uom_qty': 12, 'uom_id': self.uom_unit.id,
        }])
        mo_1.action_confirm()
        # Updates the BoM by set the first BoM line's quantity to 2.
        bom_form = Form(bom)
        with bom_form.bom_line_ids.edit(0) as bom_line:
            bom_line.product_qty = 2
        bom = bom_form.save()
        self.assertEqual(mo_1.is_outdated_bom, True)

        # Call "Update BoM" action, it should update the MO raw moves' quantity accordingly.
        mo_1.action_update_bom()
        self.assertEqual(mo_1.is_outdated_bom, False)
        self.assertRecordValues(mo_1.move_raw_ids, [{
            'product_id': component_1.id, 'product_uom_qty': 24, 'uom_id': self.uom_unit.id,
        }, {
            'product_id': component_2.id, 'product_uom_qty': 12, 'uom_id': self.uom_unit.id,
        }])

        # Do the same but while changing the raw moves' UoM too.
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = bom
        mo_form.uom_id = self.uom_dozen
        with mo_form.move_raw_ids.edit(0) as move_raw:
            move_raw.product_uom_qty = 2
            move_raw.uom_id = self.uom_dozen
        with mo_form.move_raw_ids.edit(1) as move_raw:
            move_raw.product_uom_qty = 1
            move_raw.uom_id = self.uom_dozen
        mo_2 = mo_form.save()
        self.assertEqual(mo_2.state, 'draft')
        mo_2.action_confirm()
        self.assertEqual(mo_2.state, 'confirmed')
        self.assertRecordValues(mo_2.move_raw_ids, [
            {'product_id': component_1.id, 'product_uom_qty': 2, 'uom_id': self.uom_dozen.id},
            {'product_id': component_2.id, 'product_uom_qty': 1, 'uom_id': self.uom_dozen.id}
        ])
        mo_form = Form(mo_2)
        with mo_form.move_raw_ids.edit(0) as move_raw:
            move_raw.quantity = 5
        with mo_form.move_raw_ids.edit(1) as move_raw:
            move_raw.quantity = 5
        mo_2 = mo_form.save()

        # Updates the BoM by set the second BoM line's quantity to 2.
        bom_form = Form(bom)
        with bom_form.bom_line_ids.edit(1) as bom_line:
            bom_line.product_qty = 2
        bom = bom_form.save()
        # A progress MO is now also flagged when its BoM changes (Update BoM is available in progress).
        self.assertEqual(mo_2.is_outdated_bom, True)

    def test_bom_updates_mo_after_updating_operations(self):
        """ Creates a Manufacturing Order using a BoM with operations and checks the raw moves are
        correctly linked to the right operation/workorder. Then modifies the BoM and updates the MO
        and checks the moves' operation/workorder are correctly updated too.
        """
        # Creates a BoM.
        common_vals = {'is_storable': True}
        finished_product = self.env['product.product'].create(dict(common_vals, name="Monster in Jar"))
        component_1 = self.env['product.product'].create(dict(common_vals, name="Monster"))
        component_2 = self.env['product.product'].create(dict(common_vals, name="Jar"))
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': finished_product.product_tmpl_id.id,
            'product_qty': 1.0,
            'bom_line_ids': [Command.create({'product_id': p.id, 'product_qty': 1}) for p in [component_1, component_2]],
            'operation_ids': [
                Command.create({'name': 'OP1', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 10, 'sequence': 1, 'cost_mode': 'estimated'}),
                Command.create({'name': 'OP2', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 15, 'sequence': 2}),
            ],
        })
        bom.bom_line_ids[0].operation_id = bom.operation_ids[0].id
        bom.bom_line_ids[1].operation_id = bom.operation_ids[1].id
        # Creates a MO and confirms it.
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = bom
        mo_1 = mo_form.save()
        mo_1.action_confirm()
        self.assertRecordValues(mo_1.move_raw_ids, [
            {'operation_id': bom.operation_ids[0].id, 'workorder_id': mo_1.workorder_ids[0].id},
            {'operation_id': bom.operation_ids[1].id, 'workorder_id': mo_1.workorder_ids[1].id},
        ])

        # Adds a new operation and links BoM's lines to other operations.
        self.env['mrp.routing.workcenter'].create({
            'name': 'OP3', 'bom_id': bom.id, 'workcenter_id': self.workcenter_1.id
        })
        bom_form = Form(bom)
        with bom_form.bom_line_ids.edit(0) as bom_line:
            bom_line.operation_id = bom.operation_ids[2]
        with bom_form.bom_line_ids.edit(1) as bom_line:
            bom_line.operation_id = bom.operation_ids[0]
        bom = bom_form.save()
        self.assertEqual(mo_1.is_outdated_bom, True)
        # Updates the MO's BoM, its raw moves' operations/workorders should be updated too.
        mo_1.action_update_bom()
        self.assertEqual(mo_1.is_outdated_bom, False)
        self.assertRecordValues(mo_1.move_raw_ids, [
            {'operation_id': bom.operation_ids[2].id, 'workorder_id': mo_1.workorder_ids[2].id},
            {'operation_id': bom.operation_ids[0].id, 'workorder_id': mo_1.workorder_ids[0].id},
        ])
        self.assertEqual(mo_1.workorder_ids[0].cost_mode, 'estimated',
            "The recreated workorder should keep the cost mode of its operation.")

        # Modifies the BoM's operations again.
        bom_form = Form(bom)
        with bom_form.bom_line_ids.edit(0) as bom_line:
            bom_line.operation_id = self.env['mrp.routing.workcenter']
        with bom_form.bom_line_ids.edit(1) as bom_line:
            bom_line.operation_id = self.env['mrp.routing.workcenter']
        bom = bom_form.save()
        self.assertEqual(mo_1.is_outdated_bom, True)
        # Updates the MO's BoM, its raw moves' operations/workorders should be correctly linked.
        mo_1.action_update_bom()
        self.assertEqual(mo_1.is_outdated_bom, False)
        self.assertRecordValues(mo_1.move_raw_ids, [
            {'operation_id': False, 'workorder_id': False},
            {'operation_id': False, 'workorder_id': False},
        ])

    def test_bom_updates_mo_with_pre_prod_picking(self):
        """ With a 2-steps config, creates a MO, then updates its BoM by
        replacing one of its BoM line's product. Updates the MO and checks a new
        move for this product was created in the MO's picking.
        """
        self.env.user.group_ids += self.env.ref('stock.group_adv_location')
        self.warehouse_1.manufacture_steps = 'pbm'

        # Creates a MO.
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_1
        mo_form.picking_type_id = self.picking_type_manu
        mo_1 = mo_form.save()
        # setup: copying a picking type writes ir.sequence via the sequence_code related inverse
        picking_type_manu_clone = self.picking_type_manu.sudo().copy({'sequence_code': 'NEW_CODE'})
        mo_1.picking_type_id = picking_type_manu_clone
        mo_1.action_confirm()
        picking = mo_1.picking_ids
        self.assertEqual(picking.origin, mo_1.name)
        self.assertRecordValues(picking.move_ids, [
            {'product_id': self.product_2.id, 'product_uom_qty': 2},
            {'product_id': self.product_1.id, 'product_uom_qty': 4},
        ])

        # Updates the BoM, then updates the MO.
        bom_form = Form(self.bom_1)
        with bom_form.bom_line_ids.edit(0) as bom_line:
            bom_line.product_id = self.product_3
        bom_form.save()
        self.assertEqual(mo_1.is_outdated_bom, True)
        mo_1.action_update_bom()
        self.assertRecordValues(picking.move_ids, [
            {'product_id': self.product_2.id, 'product_uom_qty': 0},  # Ideally, this move should have been deleted but this isn't handled for now (updated to 0 demand instead of removing).
            {'product_id': self.product_1.id, 'product_uom_qty': 4},
            {'product_id': self.product_3.id, 'product_uom_qty': 2},
        ])

    def test_operation_blocked_by_another_operation(self):
        """ Test that an operation is not blocked by another operation if the variant is different
            Product with 4 variants (red big, red medium, blue big, blue medium)
            BoM:
                - OP1 (apply on Red)
                - OP2 (blocked by OP1)
            Create a MO for Red big, OP1 is started, OP2 should be blocked
            Create a Mo for Blue big, OP1 is not applied, OP2 should not be blocked
        """
        ProductAttribute = self.env['product.attribute']
        ProductAttributeValue = self.env['product.attribute.value']

        # Product Attribute
        att_color = ProductAttribute.create({'name': 'Color', 'sequence': 1})
        att_size = ProductAttribute.create({'name': 'size', 'sequence': 2})

        # Product Attribute color Value
        att_color_red = ProductAttributeValue.create({'name': 'red', 'attribute_id': att_color.id, 'sequence': 1})
        att_color_blue = ProductAttributeValue.create({'name': 'blue', 'attribute_id': att_color.id, 'sequence': 2})
        # Product Attribute size Value
        att_size_big = ProductAttributeValue.create({'name': 'big', 'attribute_id': att_size.id, 'sequence': 1})
        att_size_medium = ProductAttributeValue.create({'name': 'medium', 'attribute_id': att_size.id, 'sequence': 2})

        # Create create a product with 4 variants
        product_template = self.env['product.template'].create({
            'name': 'Sofa',
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': att_color.id,
                    'value_ids': [(6, 0, [att_color_red.id, att_color_blue.id])]
                }),
                Command.create({
                    'attribute_id': att_size.id,
                    'value_ids': [(6, 0, [att_size_big.id, att_size_medium.id])]
                }),
            ]
        })
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': product_template.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.0,
            'allow_operation_dependencies': True,
            'operation_ids': [
                Command.create({
                    'name': 'op1',
                    'workcenter_id': self.workcenter_1.id,
                    'time_cycle': 1.0,
                    'bom_product_template_attribute_value_ids': [
                        Command.link(att_color_blue.pav_attribute_line_ids.product_template_value_ids[0].id),
                    ]
                }),
                Command.create({'name': 'op2', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 1.0}),
            ],
        })
        # Make 1st workorder depend on 2nd
        bom.operation_ids[1].blocked_by_operation_ids = [Command.link(bom.operation_ids[0].id)]

        # Make MO for red big
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product_template.product_variant_ids[0]
        mo_form.bom_id = bom
        mo_form.product_qty = 1.0
        mo = mo_form.save()
        mo.action_confirm()
        self.assertEqual(mo.state, 'confirmed')
        # Make MO for blue big
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product_template.product_variant_ids[2]
        mo_form.bom_id = bom
        mo_form.product_qty = 1.0
        mo = mo_form.save()
        mo.action_confirm()
        self.assertEqual(mo.state, 'confirmed')
        mo.qty_producing = 1.0
        mo.action_assign()
        mo.button_plan()
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')

    def test_cycle_on_line_creation(self):
        bom_1_finished_product = self.bom_1.product_id
        bom_2_finished_product = self.bom_2.product_id
        with self.assertRaises(exceptions.ValidationError):
            # finished product is one of the components:
            self.bom_1.bom_line_ids = [Command.create({'product_id': bom_1_finished_product.id, 'product_qty': 1.0})]
        with self.assertRaises(exceptions.ValidationError):
            # cycle:
            self.bom_1.bom_line_ids = [Command.create({'product_id': bom_2_finished_product.id, 'product_qty': 1.0})]

    def test_cycle_on_line_update(self):
        lines = self.bom_1.bom_line_ids
        bom_2_finished_product = self.bom_2.product_id
        with self.assertRaises(exceptions.ValidationError):
            self.bom_1.bom_line_ids = [(1, lines[0].id, {'product_id': bom_2_finished_product.id})]

    def test_bom_constraints_on_catalog_line_creation(self):
        finished_product = self.bom_1.product_id
        with self.assertRaises(exceptions.ValidationError):
            self.bom_1._update_order_line_info(finished_product, 1, finished_product.uom_id, child_field='bom_line_ids')
        with self.assertRaises(exceptions.ValidationError):
            self.bom_1._update_order_line_info(finished_product, 1, finished_product.uom_id, child_field='byproduct_ids')

    def test_cycle_on_bom_unarchive(self):
        finished_product = self.bom_1.product_id
        component = self.bom_1.bom_line_ids.product_id[0]
        self.bom_1.active = False
        self.env['mrp.bom'].create({
            'product_id': component.id,
            'product_tmpl_id': component.product_tmpl_id.id,
            'uom_id': component.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': finished_product.id, 'product_qty': 1.0}),
            ],
        })
        with self.assertRaises(exceptions.ValidationError):
            self.bom_1.active = True

    def test_search_archived_bom_by_archived_product_name(self):
        """An archived BoM must still be found when searching by the name of its
        (also archived) product
        """
        self.product_4.action_archive()
        self.assertFalse(self.bom_1.active, "archiving the product should cascade-archive its BoM")

        found = self.env['mrp.bom'].search([
            ('active', '=', False),
            ('product_tmpl_id', 'ilike', self.product_4.name),
        ])
        self.assertIn(self.bom_1.id, found.ids)

        still_hidden = self.env['product.template'].search([
            ('display_name', 'ilike', self.product_4.name),
        ])
        self.assertFalse(still_hidden)

    def test_cycle_on_bom_creation(self):
        finished_product = self.bom_4.product_id
        component = self.bom_4.bom_line_ids.product_id
        with self.assertRaises(exceptions.ValidationError):
            self.env['mrp.bom'].create({
                'product_id': component.id,
                'product_tmpl_id': component.product_tmpl_id.id,
                'uom_id': component.uom_id.id,
                'product_qty': 1.0,
                'type': 'normal',
                'bom_line_ids': [
                    Command.create({'product_id': finished_product.id, 'product_qty': 1.0}),
                ],
            })

    def test_indirect_cycle_on_bom_creation(self):
        """
        Three BoMs:
            A -> D
            A -> B
            B -> C
        Create a new BoM C -> A. At first glance, this new BoM is ok because it
        does nat have a cycle (C -> A -> D). But there is an indirect cycle:
        A -> B -> C -> A
        Hence this new BoM should raise an error.
        """
        product_A, product_B, product_C, product_D = self.env['product.product'].create([{
            'name': '%s' % i
        } for i in range(4)])
        self.env['mrp.bom'].create([{
            'product_id': finished.id,
            'product_tmpl_id': finished.product_tmpl_id.id,
            'uom_id': finished.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': compo.id, 'product_qty': 1.0}),
            ],
        } for finished, compo, in [
            (product_A, product_D),
            (product_A, product_B),
            (product_B, product_C),
        ]])
        with self.assertRaises(exceptions.ValidationError):
            self.env['mrp.bom'].create({
                'product_id': product_C.id,
                'product_tmpl_id': product_C.product_tmpl_id.id,
                'uom_id': product_C.uom_id.id,
                'product_qty': 1.0,
                'type': 'normal',
                'bom_line_ids': [
                    Command.create({'product_id': product_A.id, 'product_qty': 1.0}),
                ],
            })

    def test_cycle_on_bom_sequencing(self):
        """
        Six BoMs:
            A -> D
            A -> B
            C -> D
            C -> E
            B -> C
            C -> A
        First new sequence: we reverse C->D and C->E, this is ok as it does not
        create any cycle. Change the sequence again and set C->A before C->D: it
        should raise an error because C->A becomes the main BoM of C, and this
        will create a cycle: A -> B -> C -> A
        """
        product_A, product_B, product_C, product_D, product_E = self.env['product.product'].create([{
            'name': '%s' % i
        } for i in range(5)])
        boms = self.env['mrp.bom'].create([{
            'product_id': finished.id,
            'product_tmpl_id': finished.product_tmpl_id.id,
            'uom_id': finished.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': compo.id, 'product_qty': 1.0}),
            ],
        } for finished, compo, in [
            (product_A, product_D),
            (product_A, product_B),
            (product_C, product_D),
            (product_C, product_E),
            (product_B, product_C),
            (product_C, product_A),
        ]])

        # simulate resequence from UI (reverse C->D and C->E)
        # (see odoo/addons/web/controllers/main.py:1352)
        boms.invalidate_recordset()
        # hack warning: the sequence check depends on the prefetching order!
        for i, record in enumerate(boms.browse(boms.ids[i] for i in [0, 1, 3, 2, 4, 5])):
            record.write({'sequence': i})

        # simulate a second resequencing (set C->A before C->D)
        with self.assertRaises(exceptions.ValidationError):
            for i, record in enumerate(boms.browse(boms.ids[i] for i in [0, 1, 5, 3, 2, 4])):
                record.write({'sequence': i})

    def test_cycle_on_legit_apply_variants(self):
        """ Should not raise anything """
        self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_7_template.id,
            'uom_id': self.product_7_template.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_1.id,
                    'product_qty': 1.0,
                }),
                Command.create({
                    'product_id': self.product_2.id,
                    'product_qty': 1.0,
                    'bom_product_template_attribute_value_ids': [Command.link(self.product_7_attr1_v2.id)],
                }),
            ],
        })

        self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_2.product_tmpl_id.id,
            'uom_id': self.product_2.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': self.product_7_1.id, 'product_qty': 1.0}),
            ],
        })

    def test_component_when_bom_change(self):
        """
        Checks that the component of the previous BoM is removed when another BoM is set on the MO:
            - Create a product with 2 BoMs:
                BoM 1: compoennt 1
                BoM 2: component 2
            - Create a MO for the product with BoM 1
            - check that the component 1 is set
            - change the BoM on the MO to BoM 2
            - come back to BoM 1
            - check that the component 2 is removed and replaced by the component 1
        """
        # Create BoM 1 with component 1
        bom_1 = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_7_template.id,
            'uom_id': self.product_7_template.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [Command.create({
                'product_id': self.product_1.id,
                'product_qty': 1.0,
            })],
        })
        # Create BoM 2 with component 2
        bom_2 = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_7_template.id,
            'uom_id': self.product_7_template.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [Command.create({
                'product_id': self.product_2.id,
                'product_qty': 1.0,
            })],
        })
        # Create a MO with BoM 1
        mo = self.env['mrp.production'].create({
            'product_qty': 1.0,
            'bom_id': bom_1.id,
        })
        # Check that component 1 is set
        self.assertEqual(mo.move_raw_ids.product_id, self.product_1)
        # Change BoM in the MO to BoM 2
        mo_form = Form(mo)
        mo_form.bom_id = bom_2
        # Check that component 2 is set
        self.assertEqual(mo_form.move_raw_ids._records[0]['product_id'], self.product_2.id)
        self.assertEqual(len(mo_form.move_raw_ids._records), 1)
        # Revert back to BoM 1
        mo_form.bom_id = bom_1
        # Check that component 1 is set again and component 2 is removed
        self.assertEqual(mo_form.move_raw_ids._records[0]['product_id'], self.product_1.id)
        self.assertEqual(len(mo_form.move_raw_ids._records), 1)

    def test_update_operations(self):
        """Update the operations in BoM which reflects the changes in Manufacturing Order"""

        # consume the first component in the operation
        self.bom_2.bom_line_ids[0].operation_id = self.bom_2.operation_ids.id
        mo_form = Form(self.env['mrp.production'].with_user(self.user_mrp_user))
        mo_form.product_id = self.product_7_1
        mo_form.product_qty = 1.0
        mo_form.bom_id = self.bom_2
        mo = mo_form.save()
        mo.action_confirm()

        self.bom_2.write({
            'bom_line_ids': [
                Command.update(self.bom_2.bom_line_ids[0].id, {'operation_id': self.env['mrp.routing.workcenter'].id}),
            ]
        })
        self.assertTrue(mo.is_outdated_bom)
        mo.action_update_bom()

        self.bom_2.operation_ids.write({
            'name': 'Painting',
            'workcenter_id': self.workcenter_2.id
        })
        self.assertTrue(mo.is_outdated_bom)

        mo.action_update_bom()
        self.assertEqual(self.bom_2.operation_ids.name, mo.workorder_ids.name)
        self.assertEqual(self.bom_2.operation_ids.workcenter_id, mo.workorder_ids.workcenter_id)

    def test_archive_operations(self):
        """Archive the operation in BoM and update the BoM in MO
        Unarchive the operation which will reflect in BoM and MO"""

        mo_form = Form(self.env['mrp.production'].with_user(self.user_mrp_user))

        mo_form.product_id = self.product_7_1
        mo_form.product_qty = 1.0
        mo_form.bom_id = self.bom_2
        mo_order = mo_form.save()
        mo_order.action_confirm()

        operation_ids = self.bom_2.operation_ids.ids
        self.bom_2.operation_ids.action_archive()
        self.assertTrue(mo_order.is_outdated_bom)

        mo_order.action_update_bom()
        self.assertEqual(len(mo_order.workorder_ids), 0)

        self.env['mrp.routing.workcenter'].browse(operation_ids).action_unarchive()
        self.assertTrue(mo_order.is_outdated_bom)
        mo_order.action_update_bom()
        self.assertEqual(len(mo_order.workorder_ids), 1)

    def test_update_bom_in_routing_workcenter(self):
        """
        This test checks the behaviour of updating the BoM associated with a routing workcenter,
        It verifies that the link between the BOM lines and the operation is correctly deleted.
        """
        mrp_workcenter_1 = self.env['mrp.workcenter'].create({
            'name': 'Drill Station 1',
        })
        p1, c1, c2, byproduct = self.make_prods(4)
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': p1.product_tmpl_id.id,
            'product_qty': 1.0,
            'bom_line_ids': [
                Command.create({'product_id': c1.id, 'product_qty': 1.0}),
                Command.create({'product_id': c2.id, 'product_qty': 1.0})
                ],
            'byproduct_ids': [
                Command.create({
                    'product_id': byproduct.id, 'uom_id': byproduct.uom_id.id, 'product_qty': 1.0,
                })]
        })
        operation_1, operation_2 = self.env['mrp.routing.workcenter'].create([
            {
                'name': 'Operation 1',
                'workcenter_id': mrp_workcenter_1.id,
                'bom_id': bom.id,
            },
            {
                'name': 'Operation 2',
                'workcenter_id': mrp_workcenter_1.id,
                'bom_id': bom.id,
            }
        ])
        bom.bom_line_ids.operation_id = operation_1
        bom.byproduct_ids.operation_id = operation_1
        operation_2.blocked_by_operation_ids = operation_1
        self.assertEqual(operation_1.bom_id, bom)
        operation_1.bom_id = self.bom_1
        self.assertEqual(operation_1.bom_id, self.bom_1)
        self.assertFalse(bom.bom_line_ids.operation_id)
        self.assertFalse(bom.byproduct_ids.operation_id)
        self.assertFalse(operation_2.blocked_by_operation_ids)

    def test_compute_json_popover_from_mo_if_unavailable(self):
        """Test to ensure that the popover shows the correct information when at least one component can not be resupplied.
        """
        bom = self.bom_1
        popover_data = json.loads(bom.json_popover)
        # The popover displays "Not Available: Missing route info for components." because the delay is not set on the BoM.
        self.assertNotIn('delay', popover_data)
        self.assertEqual(popover_data.get('bom_id'), bom._origin.id)

    def test_bom_never_attribute(self):
        # We create 4 bom lines, 4 operations and 4 byproducts, each with:
        # one without any attribute values, two with one value and one with two values
        # Create a MO with, modify its never_product_template_attribute_value_ids and check if the moves/workorders created are correct

        product_attribute_radio = self.env['product.attribute'].create({
            'name': 'PA',
            'display_type': 'radio',
            'create_variant': 'no_variant',
        })
        product, bp1, bp2, bp3, bp4 = self.env['product.product'].create([{
            'name': name,
        } for name in ['test1', 'bp1', 'bp2', 'bp3', 'bp4']])
        self.env['product.attribute.value'].create([{
            'name': 'radio_PAV' + str(i),
            'attribute_id': product_attribute_radio.id
        } for i in range(3)])

        tmpl_attr_line_radio = self.env['product.template.attribute.line'].create({
            'attribute_id': product_attribute_radio.id,
            'product_tmpl_id': self.product_1.product_tmpl_id.id,
            'value_ids': [(6, 0, product_attribute_radio.value_ids.ids)],
        })

        self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_1.product_tmpl_id.id,
            'uom_id': self.product_1.product_tmpl_id.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_2.id,
                    'product_qty': 1,
                }),
                Command.create({
                    'product_id': self.product_3.id,
                    'product_qty': 2,
                    'bom_product_template_attribute_value_ids': [Command.link(tmpl_attr_line_radio.product_template_value_ids[0].id)]
                }),
                Command.create({
                    'product_id': product.id,
                    'product_qty': 1,
                    'bom_product_template_attribute_value_ids': [Command.link(tmpl_attr_line_radio.product_template_value_ids[1].id)]
                }),
                Command.create({
                    'product_id': self.product_8.id,
                    'product_qty': 10,
                    'bom_product_template_attribute_value_ids': [Command.link(tmpl_attr_line_radio.product_template_value_ids[1].id), Command.link(tmpl_attr_line_radio.product_template_value_ids[2].id)]
                }),
            ],
            'operation_ids': [
                Command.create({
                    'name': 'OPE_ALL',
                    'workcenter_id': self.workcenter_1.id,
                }),
                Command.create({
                    'name': 'OPE_VAR_1',
                    'workcenter_id': self.workcenter_1.id,
                    'bom_product_template_attribute_value_ids': [Command.link(tmpl_attr_line_radio.product_template_value_ids[0].id)],
                }),
                Command.create({
                    'name': 'OPE_VAR_2',
                    'workcenter_id': self.workcenter_1.id,
                    'bom_product_template_attribute_value_ids': [Command.link(tmpl_attr_line_radio.product_template_value_ids[1].id)],
                }),
                Command.create({
                    'name': 'OPE_VAR_2_3',
                    'workcenter_id': self.workcenter_1.id,
                    'bom_product_template_attribute_value_ids': [Command.link(tmpl_attr_line_radio.product_template_value_ids[1].id), Command.link(tmpl_attr_line_radio.product_template_value_ids[2].id)],
                }),
            ],
            'byproduct_ids': [
                Command.create({
                    'product_id': bp1.id,
                    'product_qty': 1.0,
                }),
                Command.create({
                    'product_id': bp2.id,
                    'product_qty': 1.0,
                    'bom_product_template_attribute_value_ids': [Command.link(tmpl_attr_line_radio.product_template_value_ids[0].id)],
                }),
                Command.create({
                    'product_id': bp3.id,
                    'product_qty': 1.0,
                    'bom_product_template_attribute_value_ids': [Command.link(tmpl_attr_line_radio.product_template_value_ids[1].id)],
                }),
                Command.create({
                    'product_id': bp4.id,
                    'product_qty': 1.0,
                    'bom_product_template_attribute_value_ids': [Command.link(tmpl_attr_line_radio.product_template_value_ids[1].id), Command.link(tmpl_attr_line_radio.product_template_value_ids[2].id)],
                }),
            ],
        })

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product_1
        mo_order = mo_form.save()

        # no never values, so only the first bom line should be used
        self.assertEqual(len(mo_order.move_raw_ids), 1, "Only one move with no never_product_template_attribute_value_ids should be created")
        self.assertEqual(mo_order.move_raw_ids.product_id, self.product_2)
        self.assertEqual(len(mo_order.workorder_ids), 1)
        self.assertEqual(mo_order.workorder_ids.name, 'OPE_ALL')
        self.assertEqual(len(mo_order.move_byproduct_ids), 1)
        self.assertEqual(mo_order.move_byproduct_ids.product_id, bp1)

        # one never values, the two first bom line should match
        mo_order.never_product_template_attribute_value_ids = tmpl_attr_line_radio.product_template_value_ids[0]
        self.assertEqual(len(mo_order.move_raw_ids), 2)
        self.assertEqual(mo_order.move_raw_ids.product_id, self.product_2 + self.product_3)
        self.assertEqual(len(mo_order.workorder_ids), 2)
        self.assertListEqual(mo_order.workorder_ids.mapped('name'), ['OPE_ALL', 'OPE_VAR_1'])
        self.assertEqual(len(mo_order.move_byproduct_ids), 2)
        self.assertEqual(mo_order.move_byproduct_ids.product_id, bp1 + bp2)

        # two never values, the first and fourth bom line should match
        mo_order.never_product_template_attribute_value_ids = tmpl_attr_line_radio.product_template_value_ids[1] + tmpl_attr_line_radio.product_template_value_ids[2]
        self.assertEqual(len(mo_order.move_raw_ids), 3)
        self.assertEqual(mo_order.move_raw_ids.product_id, self.product_2 + product + self.product_8)
        self.assertEqual(len(mo_order.workorder_ids), 3)
        self.assertListEqual(mo_order.workorder_ids.mapped('name'), ['OPE_ALL', 'OPE_VAR_2', 'OPE_VAR_2_3'])
        self.assertEqual(len(mo_order.move_byproduct_ids), 3)
        self.assertEqual(mo_order.move_byproduct_ids.product_id, bp1 + bp3 + bp4)

    def test_bom_never_attribute_mix(self):
        """ For a product that has two 'no_variant' attributes but only one used in its bom,
            check that it computes properly which line to get when using the other attribute.
            Additionally check that to match a bom line, a product must have at least one
            matching value for every attribute specified on the bom line.
        """
        color, size = self.env['product.attribute'].create([{
            'name': name,
            'display_type': 'multi',
            'create_variant': 'no_variant',
        } for name in ['color', 'size']])

        self.env['product.attribute.value'].create([{
            'name': name,
            'attribute_id': attribute.id,
        } for name, attribute in [("Meh", color), ("Noice", color), ("Meh", size)]])

        tmpl_attr_line_color, tmpl_attr_line_size = self.env['product.template.attribute.line'].create([{
            'attribute_id': attribute.id,
            'product_tmpl_id': self.product_1.product_tmpl_id.id,
            'value_ids': [Command.set(attribute.value_ids.ids)],
        } for attribute in [color, size]])

        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_1.product_tmpl_id.id,
            'uom_id': self.product_1.product_tmpl_id.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_2.id,
                    'product_qty': 1,
                    'bom_product_template_attribute_value_ids': [
                        Command.link(tmpl_attr_line_color.product_template_value_ids[0].id),
                    ],
                }),
            ],
        })
        order = self.env['mrp.production'].create({
            'product_id': self.product_1.id,
            'bom_id': bom.id,
            'never_product_template_attribute_value_ids': [
                Command.link(tmpl_attr_line_size.product_template_value_ids[0].id),
            ],
        })
        self.assertEqual(len(order.move_raw_ids), 0, "No component should be selected")

        bom.write({
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_4.id,
                    'product_qty': 1,
                    'bom_product_template_attribute_value_ids': [
                        Command.link(tmpl_attr_line_color.product_template_value_ids[0].id), Command.link(tmpl_attr_line_color.product_template_value_ids[1].id),
                    ],
                }),
                Command.create({
                    'product_id': self.product_3.id,
                    'product_qty': 1,
                    'bom_product_template_attribute_value_ids': [
                        Command.link(tmpl_attr_line_color.product_template_value_ids[0].id), Command.link(tmpl_attr_line_size.product_template_value_ids[0].id),
                    ],
                }),
            ],
        })
        order2 = self.env['mrp.production'].create({
            'product_id': self.product_1.id,
            'bom_id': bom.id,
            'never_product_template_attribute_value_ids': [
                Command.link(tmpl_attr_line_color.product_template_value_ids[0].id),
            ],
        })
        self.assertRecordValues(order2.move_raw_ids, [
            {'product_id': self.product_2.id, 'product_uom_qty': 1.0},
            {'product_id': self.product_4.id, 'product_uom_qty': 1.0},
            ])

        # any onchange on the draft MO recomputes the moves on a new record
        mo_form = Form(order2)
        mo_form.bom_id = bom
        mo_form.save()
        self.assertRecordValues(order2.move_raw_ids, [
            {'product_id': self.product_2.id, 'product_uom_qty': 1.0},
            {'product_id': self.product_4.id, 'product_uom_qty': 1.0},
            ])

    def test_workorders_on_bom_changes(self):
        """
        Check that the workorders of the MO are changed according to the bom
        and that bom free workorders are not reset on bom changes.
        """
        product = self.product_4
        bom_1, bom_2, bom_3 = self.env['mrp.bom'].create([
            {
                'product_tmpl_id': product.product_tmpl_id.id,
                'product_qty': 1.0,
                'operation_ids': [
                    Command.create({'name': 'op1', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 1.0}),
                    Command.create({'name': 'op2', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 1.0}),
                ],
            },
            {
                'product_tmpl_id': product.product_tmpl_id.id,
                'product_qty': 1.0,
                'operation_ids': [
                    Command.create({'name': 'op3', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 1.0}),
                    Command.create({'name': 'op4', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 1.0}),
                ],
            },
            {
                'product_tmpl_id': product.product_tmpl_id.id,
                'product_qty': 1.0,
                'operation_ids': [
                    Command.create({'name': 'op5', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 1.0}),
                    Command.create({'name': 'op6', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 1.0}),
                ],
            },
        ])
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product
        mo_form.product_qty = 1.0
        mo_form.bom_id = bom_1
        mo = mo_form.save()
        self.assertEqual(mo.workorder_ids.mapped('name'), ['op1', 'op2'])
        # test simple on change
        with Form(mo) as mo_form:
            mo_form.bom_id = bom_2
        self.assertEqual(mo.workorder_ids.mapped('name'), ['op3', 'op4'])
        # test double onchange
        with Form(mo) as mo_form:
            mo_form.bom_id = bom_1
            mo_form.bom_id = bom_3
        self.assertEqual(mo.workorder_ids.mapped('name'), ['op5', 'op6'])
        # add a new operation and check that it is not removed on bom change
        with Form(mo) as mo_form:
            with mo_form.workorder_ids.new() as wo_form:
                wo_form.name = 'new op'
                wo_form.workcenter_id = self.workcenter_2
        self.assertEqual(mo.workorder_ids.mapped('name'), ['op5', 'op6', 'new op'])
        with Form(mo) as mo_form:
            mo_form.bom_id = bom_2
        self.assertEqual(set(mo.workorder_ids.mapped('name')), {'op3', 'op4', 'new op'})

    def test_archive_operation(self):
        """ Checks that archiving an operation having both a bom line and a byproduct line linked to it properly unlinks them.
        """
        final, comp1, comp2, bp1, bp2 = self.make_prods(5)
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': final.product_tmpl_id.id,
            'product_qty': 1.0,
            'bom_line_ids': [
                Command.create({'product_id': comp1.id, 'product_qty': 1.0}),
                Command.create({'product_id': comp2.id, 'product_qty': 1.0}),
            ],
            'byproduct_ids': [
                Command.create({'product_id': bp1.id, 'product_qty': 1.0}),
                Command.create({'product_id': bp2.id, 'product_qty': 1.0}),
            ],
            'operation_ids': [
                Command.create({'name': 'OPE_1', 'workcenter_id': self.workcenter_1.id}),
                Command.create({'name': 'OPE_2', 'workcenter_id': self.workcenter_1.id}),
            ],
        })
        # Assign operation to each bom/byproduct line
        ope_1, ope_2 = bom.operation_ids
        bom.bom_line_ids[0].operation_id = ope_1
        bom.byproduct_ids[0].operation_id = ope_1
        bom.bom_line_ids[1].operation_id = ope_2
        bom.byproduct_ids[1].operation_id = ope_2

        # Archive first operation
        ope_1.action_archive()
        self.assertFalse(bom.bom_line_ids[0].operation_id)
        self.assertFalse(bom.byproduct_ids[0].operation_id)
        self.assertEqual(bom.bom_line_ids[1].operation_id, ope_2)
        self.assertEqual(bom.byproduct_ids[1].operation_id, ope_2)

    def test_bom_overview_for_product_template_with_dynamic_variants(self):
        """
        This test checks if the bom overview report is generated when we have a product with dynamic create variants
        meaning the product variants are only created on adding them to a sales order
        """
        dynamic_attribute = self.env['product.attribute'].create({
            'name': 'Dynamic',
            'create_variant': 'dynamic',
            'value_ids': [
                Command.create({'name': 'red', 'sequence': 1}),
            ]
        })
        attr_val = dynamic_attribute['value_ids'][0]
        product_with_dynamic_variant = self.env['product.template'].create({
            'name': 'John Cutter',
            'attribute_line_ids': [Command.create({
                'attribute_id': dynamic_attribute.id,
                'value_ids': [attr_val.id]
            })],
        })
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': product_with_dynamic_variant.id,
            'operation_ids': [
                Command.create({'name': 'Rub it gently with a cloth two at once', 'workcenter_id': self.workcenter_3.id}),
            ],
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_1.id,
                })
            ],
            'byproduct_ids': [
                Command.create({
                    'product_id': self.product_1.id
                }),
            ]
        })
        bom_overview = self.env['report.mrp.report_bom_structure']._get_report_data(bom.id)['lines']
        self.assertTrue(bom_overview['byproducts'])
        self.assertFalse(bom_overview['product'])
        self.assertTrue(bom_overview['components'])

    def test_copy_bom_with_operations(self):
        """
        Check that copying a bom with operations reassign the component and by
        product lines to the appropirate operations.
        """
        bom = self.bom_2
        bom.bom_line_ids.operation_id = bom.operation_ids
        bom.byproduct_ids = [Command.create({
            'product_id': self.product_2.id,
            'product_qty': 1,
            'operation_id': bom.operation_ids.id,
        })]
        copied_bom = bom.copy()
        # check that a new operation was created and linked to th copied lines
        copied_operation = copied_bom.operation_ids
        self.assertEqual(len(copied_operation), 1)
        self.assertNotEqual(bom.operation_ids, copied_operation)
        self.assertEqual(copied_bom.bom_line_ids.operation_id, copied_operation)
        self.assertEqual(copied_bom.byproduct_ids.operation_id, copied_operation)
        # Archive the operation of the copied bom and check that the operation linked are removed
        copied_operation.action_archive()
        self.assertFalse(copied_bom.bom_line_ids.operation_id | copied_bom.byproduct_ids.operation_id)

    def test_bom_overview_forecasted_component_status(self):
        """This test case is for verifying that BoM overview availability respects forecasted stock and future
        replenishments, and ensures that when the availability state is 'expected', the status column shows "Expected + date".
        """
        main_bom = self.make_bom(self.productA, self.productB)
        self.env['mrp.production'].create({
            'product_id': self.productA.id,
            'product_qty': 1.0,
            'bom_id': main_bom.id,
            'date_start': fields.Datetime.now() + timedelta(days=10)
        }).action_confirm()
        self.env['mrp.production'].create({'product_id': self.productB.id, 'product_qty': 2.0}).action_confirm()

        comp_line = self._get_component_line(main_bom, self.productB)
        self.assertEqual(comp_line['availability_state'], 'expected')
        expected_date = f"Expected {format_date(self.env, fields.Date.today() + timedelta(days=comp_line['availability_delay']))}"
        self.assertEqual(comp_line.get('status'), expected_date)  # Status = "Expected" + today's date + delay

        comp_line = self._get_component_line(main_bom, self.productB, qty=2)
        self.assertEqual(comp_line['availability_state'], 'unavailable')  # Reserved for the MO
        self.assertEqual(comp_line.get('status'), 'Not Available')

    def test_bom_with_operations_for_kit_variant(self):
        """
        Create a bom for a product P using a kit product as compnent. Check that the operations
        defined on the kit bom for specific variant values influence the MO of P.
        """
        kit_product_template = self.product_7_template
        red, blue = kit_product_template.product_variant_ids[:2].product_template_attribute_value_ids
        blue_sofa = kit_product_template.product_variant_ids.filtered(lambda p: p.product_template_attribute_value_ids == blue)
        kit_bom, test_bom = self.env['mrp.bom'].create([
            {
                'product_tmpl_id': kit_product_template.id,
                'uom_id': kit_product_template.uom_id.id,
                'product_qty': 1.0,
                'type': 'phantom',
                'operation_ids': [
                    Command.create({
                        'name': 'Paint it Red',
                        'workcenter_id': self.workcenter_1.id,
                        'bom_product_template_attribute_value_ids': [Command.link(red.id)],
                    }),
                    Command.create({
                        'name': 'Paint it Blue',
                        'workcenter_id': self.workcenter_1.id,
                        'bom_product_template_attribute_value_ids': [Command.link(blue.id)],
                    }),
                ],
            },
            {
                'product_tmpl_id': self.product.product_tmpl_id.id,
                'uom_id': self.product.product_tmpl_id.uom_id.id,
                'product_qty': 1.0,
                'type': 'normal',
                'bom_line_ids': [
                    Command.create({
                        'product_id': blue_sofa.id,
                        'product_qty': 2,
                    }),
                ],
            },
        ])
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product
        mo_form.product_qty = 1.0
        mo_form.bom_id = test_bom
        mo = mo_form.save()
        self.assertEqual(mo.workorder_ids.operation_id, kit_bom.operation_ids.filtered(lambda op: op.bom_product_template_attribute_value_ids == blue))

    def test_correct_bom_final_product_unit(self):
        """
        Checks if the Final product (tracked by lot) is manufactured with the correct unit.
        """
        final_product = self.env['product.product'].create(dict({'is_storable': True}, name="Product to manufacture"))
        final_product.tracking = 'lot'
        # Create MO.with a different UOM
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = final_product
        mo_form.product_qty = 1
        mo_form.uom_id = self.uom_dozen
        mo = mo_form.save()
        mo.action_confirm()
        mo.button_mark_done()
        self.assertEqual(mo.finished_move_line_ids.uom_id, self.uom_dozen)

    def test_bom_overview_with_decimal_quantity(self):
        """
        Checks that the times for a bom with a decimal quantity
        are correctly computed in the bom overview
        """
        product_in_square_meter = self.env['product.template'].create({
            'name': 'test',
            'uom_id': self.env.ref('uom.product_uom_square_meter').id,
        })
        workcenter = self.env['mrp.workcenter'].create({
            'name': 'workcenter',
        })
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': product_in_square_meter.id,
            'product_qty': 1.5,
            'operation_ids': [
                Command.create({'name': 'operation', 'workcenter_id': workcenter.id, 'time_cycle_manual': 16}),
            ],
        })
        bom_overview = self.env['report.mrp.report_bom_structure']._get_report_data(bom.id, 1.4)['lines']
        self.assertEqual(bom_overview['operations_time'], 16)
        bom_overview = self.env['report.mrp.report_bom_structure']._get_report_data(bom.id, 1.5)['lines']
        self.assertEqual(bom_overview['operations_time'], 16)
        bom_overview = self.env['report.mrp.report_bom_structure']._get_report_data(bom.id, 1.6)['lines']
        self.assertEqual(bom_overview['operations_time'], 32)

    def test_copy_existing_operations_button_visible_even_for_first_operation(self):
        """
        Test that the 'Copy Existing Operations' button is visible
        once at least one operation exists even on an empty BoM.
        """
        self.assertFalse(self.bom_1.operation_ids)
        self.assertTrue(self.bom_1.show_copy_operations_button, "The copy operations button should be visible even if the current BoM is empty.")

        # Delete all existing operations, the copy operations buttons shouldn't be visible if there is none.
        self.env['mrp.routing.workcenter'].search([]).unlink()
        self.env.invalidate_all()  # no depends on show_copy_operations_button
        self.assertFalse(self.bom_1.show_copy_operations_button, "The copy operations button should be visible even if the current BoM is empty.")

    def test_exploded_bom_lines_hierarchy_order(self):
        """Ensure that exploded BoM list should keep the specific hierarchy order and not the default sequence order.

        BoM structure:
       ╒════════════╤═════════════════════╤═════════════════════╤═════════════════════╤═════════════╕
       │  level 1   │       level 2       │       level 3       │       level 4       │   leval 5   │
       ╘════════════╧═════════════════════╧═════════════════════╧═════════════════════╧═════════════╛
        p1 ─────────┬── p3
                    ├── Product 4 (bom) ──┬── Product 2
                    │                     └── Product 1
                    ├── Product 5 (kit) ──┬── Product 4 (bom) ──┬── Product 2
                    │                     └── Product 3         └── Product 1
                    └── p2 (bom) ─────────┬── p4
                                          └── Product 5 (kit) ──┬── Product 4 (bom) ──┬── Product 2
                                                                └── Product 3         └── Product 1
        """

        p1, p2, p3, p4 = self.make_prods(4)
        p1_bom, p2_bom = self.env['mrp.bom'].create([
            {
                'product_tmpl_id': p1.product_tmpl_id.id,
                'bom_line_ids': [
                    Command.create({'product_id': p3.id}),
                    Command.create({'product_id': self.product_4.id}),
                    Command.create({'product_id': self.product_5.id}),
                    Command.create({'product_id': p2.id}),
                ],
            }, {
                'product_tmpl_id': p2.product_tmpl_id.id,
                'bom_line_ids': [
                    Command.create({'product_id': p4.id}),
                    Command.create({'product_id': self.product_5.id}),
                ],
            },
        ])

        # Check that the exploded BoM lines are in the specific hierarchy order.
        action = p1_bom.action_open_exploded_bom_lines()
        exploded_line_ids = self.env['mrp.bom.line'].with_context(action['context']).search(action['domain']).ids
        expected_line_ids = [
            p1_bom.bom_line_ids[0].id,
            p1_bom.bom_line_ids[1].id,
            self.bom_1.bom_line_ids[0].id,
            self.bom_1.bom_line_ids[1].id,
            p1_bom.bom_line_ids[2].id,
            self.bom_2.bom_line_ids[0].id,
            self.bom_1.bom_line_ids[0].id,
            self.bom_1.bom_line_ids[1].id,
            self.bom_2.bom_line_ids[1].id,
            p1_bom.bom_line_ids[3].id,
            p2_bom.bom_line_ids[0].id,
            p2_bom.bom_line_ids[1].id,
            self.bom_2.bom_line_ids[0].id,
            self.bom_1.bom_line_ids[0].id,
            self.bom_1.bom_line_ids[1].id,
            self.bom_2.bom_line_ids[1].id,
        ]
        self.assertEqual(
            exploded_line_ids,
            expected_line_ids,
            "The exploded BoM lines should follow the hierarchy order, not the default sequence order.",
        )

        # Check that the search filter returns the expected exploded lines.
        matching_line_ids = self.env['mrp.bom.line'].with_context(action['context']).search([('product_id', '=', self.product_5.id)]).ids
        self.assertEqual(
            matching_line_ids,
            [p1_bom.bom_line_ids[2].id, p2_bom.bom_line_ids[1].id],
            "Filtering the exploded BoM list should return only the matching BoM line.",
        )

    def test_bom_cycle_on_component_change(self):
        """
        Test that changing a BoM component to a product that creates a BoM cycle
        raises a ValidationError when saving the BoM.
        """
        # bom_2 is already created in setUp for product_5 with product_4 as component
        bom_form = Form(self.bom_1)
        with self.assertRaises(exceptions.ValidationError):
            with bom_form.bom_line_ids.edit(0) as bom_line:
                bom_line.product_id = self.product_5
            bom_form.save()

    def test_exploded_bom_lines_apply_on_variants(self):
        """
        Check that the exploded BoM lines and the sub-BoM count follow, for each component,
        only the lines that apply to its variant.
        """
        # Sofa BoM
        # ├── product_1 (applies on red)          has a BoM (product_1 BoM)
        # │   └── Sofa (blue)                     has a BoM (Sofa BoM)
        # │       └── product_2 (applies on blue) no BoM
        # └── product_2 (applies on blue)         no BoM
        bom_sofa, bom_product_1 = self.env['mrp.bom'].create([{
            'product_tmpl_id': self.product_template_sofa.id,
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_1.id,
                    'bom_product_template_attribute_value_ids': [Command.set(self.product_sofa_red.product_template_attribute_value_ids.ids)]}),
                Command.create({
                    'product_id': self.product_2.id,
                    'bom_product_template_attribute_value_ids': [Command.set(self.product_sofa_blue.product_template_attribute_value_ids.ids)]}),
            ],
        }, {
            'product_tmpl_id': self.product_1.product_tmpl_id.id,
            'bom_line_ids': [Command.create({'product_id': self.product_sofa_blue.id})],
        }])

        action = bom_sofa.action_open_exploded_bom_lines()
        exploded_lines = self.env['mrp.bom.line'].with_context(action['context']).search(action['domain'])
        self.assertRecordValues(exploded_lines, [
            {'product_id': self.product_1.id},
            {'product_id': self.product_sofa_blue.id},
            {'product_id': self.product_2.id},
            {'product_id': self.product_2.id},
        ])
        self.assertEqual(bom_sofa.subassembly_count, 2)

        action = bom_product_1.action_open_exploded_bom_lines()
        exploded_lines = self.env['mrp.bom.line'].with_context(action['context']).search(action['domain'])
        self.assertRecordValues(exploded_lines, [
            {'product_id': self.product_sofa_blue.id},
            {'product_id': self.product_2.id},
        ])
        self.assertEqual(bom_product_1.subassembly_count, 1)

    def test_archive_product_without_bom_access(self):
        """ A user who may edit products but not read the BoMs can archive them: the BoMs
        of an archived product follow it, and archiving a component still warns that it is
        used in an active BoM. """
        user = new_test_user(self.env, login='product_editor', groups='base.group_user,base.group_system')
        for component in (self.product_2.product_tmpl_id, self.product_1):
            res = component.with_user(user).action_archive()
            self.assertFalse(component.active)
            self.assertEqual(res['params']['type'], 'warning')

        self.product_4.product_tmpl_id.with_user(user).action_archive()
        self.product_5.with_user(user).action_archive()
        self.assertFalse(self.bom_1.active)
        self.assertFalse(self.bom_2.active)

    def test_bom_add_section_at_the_end(self):
        """ "Add a Section" (a control of the components list, called on its saved lines)
        adds a new section after the existing sections and components, even if there is no
        component yet. """
        bom = self.env['mrp.bom'].create({'product_tmpl_id': self.product_4.product_tmpl_id.id})
        add_section = self.env['mrp.bom.line'].with_context(parent_id=bom.id).action_add_section

        add_section()
        bom.stock_section_display_ids.sequence = 5
        add_section()
        self.assertRecordValues(bom.stock_section_display_ids, [
            {'name': False, 'sequence': 5},
            {'name': False, 'sequence': 6},
        ])

        bom.bom_line_ids = [Command.create({'product_id': self.product_2.id, 'sequence': 10})]
        add_section()
        self.assertEqual(bom.stock_section_display_ids[-1].sequence, 11)
        self.assertEqual(bom.bom_line_ids.stock_section_display_id, bom.stock_section_display_ids[1])

    def test_bom_line_section_from_sequence(self):
        """ Sections and components share the same sequences: a component belongs to the
        last section whose sequence is lower or equal to its own. """
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_4.product_tmpl_id.id,
            'bom_line_ids': [
                Command.create({'product_id': self.product_2.id, 'sequence': 1}),
                Command.create({'product_id': self.product_3.id, 'sequence': 2}),
                Command.create({'product_id': self.product_1.id, 'sequence': 4}),
            ],
            'stock_section_display_ids': [
                Command.create({'name': 'S1', 'sequence': 2}),
                Command.create({'name': 'S2', 'sequence': 3}),
            ],
        })
        line_1, line_2, line_3 = bom.bom_line_ids
        s1, s2 = bom.stock_section_display_ids
        self.assertFalse(line_1.stock_section_display_id)
        self.assertEqual(line_2.stock_section_display_id, s1, "at equal sequence, the section comes first")
        self.assertEqual(line_3.stock_section_display_id, s2)

        # a component moved below another section
        line_2.sequence = 5
        self.assertEqual(line_2.stock_section_display_id, s2)
        # a section moved: it takes the components below it
        s1.sequence = 0
        self.assertEqual(line_1.stock_section_display_id, s1)
        # a section removed: its components go to the section above them
        s2.unlink()
        self.assertEqual((line_2 + line_3).stock_section_display_id, s1)

    def test_production_sections_from_bom(self):
        """ A manufacturing order gets the sections of its bill of materials, with the
        components in the same sections; they are replaced when the bill of materials changes. """
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_4.product_tmpl_id.id,
            'bom_line_ids': [
                Command.create({'product_id': self.product_1.id, 'sequence': 1}),
                Command.create({'product_id': self.product_2.id, 'sequence': 3}),
                Command.create({'product_id': self.product_3.id, 'sequence': 5}),
            ],
            'stock_section_display_ids': [
                Command.create({'name': 'Frame', 'sequence': 2, 'section_qty': 2}),
                Command.create({'name': 'Wheels', 'sequence': 4}),
            ],
        })
        production = self.env['mrp.production'].create({'product_id': self.product_4.id, 'bom_id': bom.id})
        self.assertRecordValues(production.stock_section_display_ids, [
            {'name': 'Frame', 'sequence': 2, 'section_qty': 2},
            {'name': 'Wheels', 'sequence': 4, 'section_qty': 1},
        ])
        self.assertFalse(production.stock_section_display_ids & bom.stock_section_display_ids)
        frame, wheels = production.stock_section_display_ids
        moves = production.move_raw_ids.sorted('sequence')
        self.assertEqual(moves.stock_section_display_id.mapped('name'), ['Frame', 'Wheels'])
        self.assertFalse(moves[0].stock_section_display_id)
        self.assertEqual(moves[1].stock_section_display_id, frame)
        self.assertEqual(moves[2].stock_section_display_id, wheels)

        production.bom_id = self.env['mrp.bom'].create({'product_tmpl_id': self.product_4.product_tmpl_id.id})
        self.assertFalse(production.stock_section_display_ids)
        self.assertFalse(frame.exists())

    def test_bom_section_save_as_template(self):
        """ Saving a section creates a template with its components, as they are in the
        bill of materials, and links the section to it. """
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_4.product_tmpl_id.id,
            'bom_line_ids': [
                Command.create({'product_id': self.product_1.id, 'sequence': 1, 'product_qty': 5}),
                Command.create({'product_id': self.product_3.id, 'sequence': 4, 'product_qty': 3}),
                Command.create({'product_id': self.product_2.id, 'sequence': 3, 'product_qty': 2, 'uom_id': self.uom_dozen.id}),
                Command.create({'product_id': self.product_1.id, 'sequence': 6, 'product_qty': 1}),
            ],
            'stock_section_display_ids': [
                Command.create({'name': 'Frame', 'sequence': 2, 'section_qty': 2.5}),
                Command.create({'name': 'Wheels', 'sequence': 5}),
            ],
        })
        frame = bom.stock_section_display_ids[0]

        template = self.env['stock.section.template'].browse(frame.action_save_as_template())
        self.assertEqual(frame.template_id, template)
        self.assertRecordValues(template, [{
            'name': 'Frame',
            'product_qty': 2.5,
            'company_id': bom.company_id.id,
        }])
        self.assertRecordValues(template.line_ids, [
            {'product_id': self.product_2.id, 'product_qty': 2, 'uom_id': self.uom_dozen.id, 'sequence': 3},
            {'product_id': self.product_3.id, 'product_qty': 3, 'uom_id': self.product_3.uom_id.id, 'sequence': 4},
        ])

    def test_section_template_qty_scales_components(self):
        """ Changing the quantity of a saved section scales its components, in the form
        (without compounding the successive changes) as in a write, where the quantities
        written on the components prevail. """
        template = self.env['stock.section.template'].create({
            'name': 'Frame',
            'product_qty': 2,
            'line_ids': [
                Command.create({'product_id': self.product_1.id, 'product_qty': 4}),
                Command.create({'product_id': self.product_2.id, 'product_qty': 1}),
            ],
        })
        line_1, line_2 = template.line_ids

        with Form(template) as template_form:
            template_form.product_qty = 4
            self.assertEqual(template_form.line_ids.edit(0).product_qty, 8)
            template_form.product_qty = 1
            with template_form.line_ids.edit(1) as line_form:
                self.assertEqual(line_form.product_qty, 0.5)
        self.assertRecordValues(template.line_ids, [{'product_qty': 2}, {'product_qty': 0.5}])

        template.product_qty = 3
        self.assertRecordValues(template.line_ids, [{'product_qty': 6}, {'product_qty': 1.5}])

        template.write({'product_qty': 6, 'line_ids': [Command.update(line_2.id, {'product_qty': 7})]})
        self.assertRecordValues(line_1 | line_2, [{'product_qty': 12}, {'product_qty': 7}])

        # Without a quantity, there is no ratio to apply: the components keep their quantities,
        # expressed for the last quantity of the section.
        template.product_qty = 0
        self.assertRecordValues(line_1 | line_2, [{'product_qty': 12}, {'product_qty': 7}])
        template.product_qty = 3
        self.assertRecordValues(line_1 | line_2, [{'product_qty': 6}, {'product_qty': 3.5}])

    def test_add_section_from_template(self):
        """ "Add a Section" with a saved section adds it after the existing sections and
        components, with the quantity of the template, and its components below it. """
        template = self.env['stock.section.template'].create({
            'name': 'Frame',
            'product_qty': 2,
            'line_ids': [
                Command.create({'product_id': self.product_1.id, 'product_qty': 4, 'sequence': 2}),
                Command.create({'product_id': self.product_2.id, 'product_qty': 1, 'sequence': 1, 'uom_id': self.uom_dozen.id}),
            ],
        })
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_4.product_tmpl_id.id,
            'bom_line_ids': [Command.create({'product_id': self.product_3.id, 'sequence': 4})],
        })
        self.env['mrp.bom.line'].with_context(parent_id=bom.id, section_template_id=template.id).action_add_section()
        section = bom.stock_section_display_ids
        self.assertRecordValues(section, [{'name': 'Frame', 'sequence': 5, 'section_qty': 2, 'template_id': template.id}])
        self.assertRecordValues(bom.bom_line_ids, [
            {'product_id': self.product_3.id, 'product_qty': 1, 'uom_id': self.product_3.uom_id.id, 'sequence': 4, 'stock_section_display_id': False},
            {'product_id': self.product_2.id, 'product_qty': 1, 'uom_id': self.uom_dozen.id, 'sequence': 6, 'stock_section_display_id': section.id},
            {'product_id': self.product_1.id, 'product_qty': 4, 'uom_id': self.product_1.uom_id.id, 'sequence': 7, 'stock_section_display_id': section.id},
        ])

        # in a confirmed manufacturing order, the components are confirmed, without being merged
        # with the same components of another section
        production = self.env['mrp.production'].create({'product_id': self.product_4.id, 'bom_id': bom.id})
        self.assertEqual(len(production.stock_section_display_ids), 1)
        production.action_confirm()
        self.env['stock.move'].with_context(parent_id=production.id, section_template_id=template.id).action_add_section()
        section = production.stock_section_display_ids[-1]
        self.assertRecordValues(section, [{'name': 'Frame', 'sequence': 8, 'section_qty': 2, 'template_id': template.id}])
        self.assertEqual(len(production.move_raw_ids), 5)
        new_moves = production.move_raw_ids.filtered(lambda m: m.sequence > 7).sorted('sequence')
        self.assertRecordValues(new_moves, [
            {'product_id': self.product_2.id, 'product_uom_qty': 1, 'uom_id': self.uom_dozen.id, 'sequence': 9, 'stock_section_display_id': section.id},
            {'product_id': self.product_1.id, 'product_uom_qty': 4, 'uom_id': self.product_1.uom_id.id, 'sequence': 10, 'stock_section_display_id': section.id},
        ])
        self.assertNotIn('draft', new_moves.mapped('state'))


class TestTourBoM(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env['product.product'].create({
            'name': 'test1',
            'is_storable': True,
        })
        cls.bom = cls.env['mrp.bom'].create({
            'product_id': cls.product.id,
            'product_tmpl_id': cls.product.product_tmpl_id.id,
            'product_qty': 1,
            'type': 'normal',
        })
        # This product is not directly used in py tests but needed to run tours without demo data.
        cls.component = cls.env['product.product'].create({
            'name': 'compo test',
            'is_storable': True,
        })

    def test_mrp_bom_product_catalog(self):
        grp_uom = self.env.ref('uom.group_uom')
        group_user = self.env.ref('base.group_user')
        group_user.write({'implied_ids': [Command.link(grp_uom.id)]})
        self.env.user.write({'group_ids': [Command.link(grp_uom.id)]})
        self.assertEqual(len(self.bom.bom_line_ids), 0)

        url = f'/odoo/action-mrp.mrp_bom_form_action/{self.bom.id}'

        self.start_tour(url, 'test_mrp_bom_product_catalog', login='admin')
        self.assertEqual(len(self.bom.bom_line_ids), 1)

    def test_manufacture_from_bom(self):
        """
        Create a new MO by pressing the "Manufacture" button in BoM Overview
        """
        url = '/odoo/action-mrp.mrp_bom_form_action'
        self.start_tour(url, 'test_manufacture_from_bom', login='admin', timeout=100)

    def test_bom_kit_rounding(self):
        """ Checks that the available quantity is rounded down for kit products to not over-promise availability
        """
        integer_unit = self.env['uom.uom'].create({
            'name': 'unit_int',
        })
        self.env['decimal.precision'].search([('name', '=', 'Product Unit')]).digits = 0
        prod, comp = self.env["product.product"].create([{
            "name": name,
            "uom_id": integer_unit.id
        } for name in ["prod", "comp"]])
        comp.is_storable = True

        self.env['mrp.bom'].create({
            'product_tmpl_id': prod.product_tmpl_id.id,
            'uom_id': integer_unit.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [Command.create({
                'product_id': comp.id,
                'product_qty': 2.0,
            })],
        })

        location = self.env.ref('stock.stock_location_stock')
        self.env['stock.quant']._update_available_quantity(comp, location, 3.0)
        # With 3 components on hand, 1.5 products could be created, rounded down to 1.0 due to the integer uom
        self.assertEqual(prod.qty_available, 1.0)

    def test_byproduct_bom_cost_share_constraint_with_variants(self):
        """
        Check that the cost share constraint is well behaved with respect to product attribute values:
        the sum of the cost share's of the bom of any product variant should can not exceed 100%
        """
        attributes = self.env['product.attribute'].create([
            {'name': name} for name in ('Size', 'Color')
        ])
        attributes_values = ((attributes[0], ('S', 'M')), (attributes[1], ('Blue', 'Red')))
        self.env['product.attribute.value'].create([{
            'name': name,
            'attribute_id': attribute.id
        } for attribute, names in attributes_values for name in names])
        product_template = self.env['product.template'].create({
            'name': "lovely product",
            'is_storable': True,
        })
        size_attribute_lines, color_attribute_lines = self.env['product.template.attribute.line'].create([{
            'product_tmpl_id': product_template.id,
            'attribute_id': attribute.id,
            'value_ids': [Command.set(attribute.value_ids.ids)]
        } for attribute in attributes])
        self.assertEqual(product_template.product_variant_count, 4)
        c1, c2, c3 = self.env['product.product'].create([
            {'name': f'Comp {i}'} for i in range(1, 4)
        ])

        # Check that optional lines (with a product_qty of 0) are ignored -> Valid
        self.env['mrp.bom'].create({
            'product_tmpl_id': product_template.id,
            'uom_id': product_template.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'byproduct_ids': [
                Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 100}),
                Command.create({'product_id': c2.id, 'product_qty': 0, 'cost_share': 100}),
            ],
        })

        # All possible variant combination sum up to 100 cost_share -> Valid
        self.env['mrp.bom'].create({
            'product_tmpl_id': product_template.id,
            'uom_id': product_template.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'byproduct_ids': [
                Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 30, 'bom_product_template_attribute_value_ids': [
                    Command.link(size_attribute_lines.product_template_value_ids[0].id)
                ]}),  # S
                Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 15, 'bom_product_template_attribute_value_ids': [
                    Command.link(size_attribute_lines.product_template_value_ids[1].id)
                ]}),  # M
                Command.create({'product_id': c2.id, 'product_qty': 1, 'cost_share': 15, 'bom_product_template_attribute_value_ids': [
                    Command.link(size_attribute_lines.product_template_value_ids[1].id)
                ]}),  # M
                Command.create({'product_id': c2.id, 'product_qty': 1, 'cost_share': 70}),  # All attributes
            ],
        })

        # Set up fails for M, Blue only (total cost_share of 130) -> only valid if this variants do not exist
        with self.assertRaises(UserError):
            self.env['mrp.bom'].create({
                'product_tmpl_id': product_template.id,
                'uom_id': product_template.uom_id.id,
                'product_qty': 1.0,
                'type': 'normal',
                'byproduct_ids': [
                    Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 30, 'bom_product_template_attribute_value_ids': [
                        Command.link(size_attribute_lines.product_template_value_ids[1].id),
                    ]}),  # M
                    Command.create({'product_id': c2.id, 'product_qty': 1, 'cost_share': 30, 'bom_product_template_attribute_value_ids': [
                        Command.link(color_attribute_lines.product_template_value_ids[0].id),
                    ]}),  # Blue
                    Command.create({'product_id': c3.id, 'product_qty': 1, 'cost_share': 70}),  # All attributes
                ],
            })
        # Keep only the S Blue and the M Red variant
        product_template.product_variant_ids[1:3].action_archive()
        self.assertEqual(product_template.product_variant_count, 2)
        self.env['mrp.bom'].create({
            'product_tmpl_id': product_template.id,
            'uom_id': product_template.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'byproduct_ids': [
                    Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 30, 'bom_product_template_attribute_value_ids': [
                        Command.link(size_attribute_lines.product_template_value_ids[1].id),
                    ]}),  # M
                    Command.create({'product_id': c2.id, 'product_qty': 1, 'cost_share': 30, 'bom_product_template_attribute_value_ids': [
                        Command.link(color_attribute_lines.product_template_value_ids[0].id),
                    ]}),  # Blue
                    Command.create({'product_id': c3.id, 'product_qty': 1, 'cost_share': 70}),  # All attributes
            ],
        })


class TestMrpMobileTour(HttpCase):
    browser_size = '375x667'
    touch_enabled = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_mrp_user = new_test_user(
            cls.env,
            login='mrp_mobile',
            password='mrp_mobile',
            groups='mrp.group_mrp_user,mrp.group_mrp_routings',
        )
        cls.product, cls.component = cls.env['product.product'].create([
            {'name': 'final product', 'is_storable': True},
            {'name': 'component', 'is_storable': True},
        ])
        cls.stock_location = cls.env.ref('stock.warehouse0').lot_stock_id
        cls.workcenter = cls.env['mrp.workcenter'].create({'name': 'Assembly'})
        cls.bom = cls.env['mrp.bom'].create({
            'product_tmpl_id': cls.product.product_tmpl_id.id,
            'bom_line_ids': [Command.create({'product_id': cls.component.id, 'product_qty': 1})],
            'operation_ids': [Command.create({'name': 'Assemble', 'workcenter_id': cls.workcenter.id})],
        })

    def test_basic_mo_process_on_mobile(self):
        """ Check that a manufacturing order can be created, confirmed and produced on mobile. """
        self.env['stock.quant']._update_available_quantity(self.component, self.stock_location, 1)
        self.start_tour('/odoo/action-mrp.mrp_production_action/new', 'test_basic_mo_process_on_mobile', login=self.user_mrp_user.login)
        mo = self.env['mrp.production'].search([('product_id', '=', self.product.id)], limit=1)
        self.assertEqual(mo.state, 'done')
        self.assertRecordValues(mo.workorder_ids, [
            {'operation_id': self.bom.operation_ids.id, 'state': 'done'},
        ])
        self.assertRecordValues(mo.move_raw_ids, [
            {'product_id': self.component.id, 'quantity': 1, 'state': 'done'},
        ])
