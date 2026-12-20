# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.addons.stock.tests.common import TestStockCommon
from odoo.tests import Form, new_test_user
from odoo.exceptions import ValidationError


class TestLotSerial(TestStockCommon):
    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'stock.group_stock_manager',
    )

    _test_user_name = 'Test Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.locationA = cls.env['stock.location'].create({
            'name': 'Location A',
            'usage': 'internal',
        })
        cls.locationB = cls.env['stock.location'].create({
            'name': 'Location B',
            'usage': 'internal',
        })
        cls.locationC = cls.env['stock.location'].create({
            'name': 'Location C',
            'usage': 'internal',
        })
        cls.productA.tracking = 'lot'
        cls.lot_p_a = cls.LotObj.create({
            'name': 'lot_product_a',
            'product_id': cls.productA.id,
        })
        cls.StockQuantObj.create({
            'product_id': cls.productA.id,
            'location_id': cls.locationA.id,
            'quantity': 10.0,
            'lot_id': cls.lot_p_a.id
        })

        cls.productB.tracking = 'serial'
        cls.lot_p_b = cls.LotObj.create({
            'name': 'lot_product_b',
            'product_id': cls.productB.id,
        })
        cls.env['stock.quant']._update_available_quantity(
            cls.productB,
            cls.locationA,
            1.0,
            lot_id=cls.lot_p_b,
        )

    def test_single_location(self):
        self.assertEqual(self.lot_p_a.location_id, self.locationA)
        self.assertEqual(self.lot_p_b.location_id, self.locationA)

        # testing changing the location from the lot form
        lot_b_form = Form(self.lot_p_b)
        lot_b_form.location_id = self.locationB
        lot_b_form.save()
        self.assertEqual(self.lot_p_b.quant_ids.filtered(lambda q: q.quantity > 0).location_id, self.locationB)

        # testing changing the location from the quant
        self.lot_p_b.quant_ids.move_quants(location_dest_id=self.locationC, message='test_quant_move')
        self.assertEqual(self.lot_p_b.location_id, self.locationC)

        # testing having the lot in multiple locations
        self.StockQuantObj.create({
            'product_id': self.productA.id,
            'location_id': self.locationC.id,
            'quantity': 10.0,
            'lot_id': self.lot_p_a.id
        })
        self.assertEqual(self.lot_p_a.location_id.id, False)

        # testing having the lot back in a single location
        self.lot_p_a.quant_ids.filtered(lambda q: q.location_id == self.locationA).move_quants(location_dest_id=self.locationC)
        self.StockQuantObj.invalidate_model()
        self.StockQuantObj._unlink_zero_quants()
        self.assertEqual(self.lot_p_a.location_id, self.locationC)

    def test_import_lots(self):
        vals = self.MoveObj.action_generate_lot_line_vals({
            'default_tracking': 'lot',
            'default_product_id': self.productA.id,
            'default_location_dest_id': self.locationC.id,
        }, "import", "", 0, "aze;2\nqsd;4\nwxc")

        self.assertEqual(len(vals), 3)
        self.assertEqual(vals[0]['lot_name'], 'aze')
        self.assertEqual(vals[0]['quantity'], 2)
        self.assertEqual(vals[1]['lot_name'], 'qsd')
        self.assertEqual(vals[1]['quantity'], 4)
        self.assertEqual(vals[2]['lot_name'], 'wxc')
        self.assertEqual(vals[2]['quantity'], 1, "default lot qty")

    def test_generate_lots_quantity_split(self):
        """ The quantity should be split into full lots, plus one lot for the remainder
        if there is one, without float errors adding an empty lot. """
        context = {
            'default_tracking': 'lot',
            'default_product_id': self.productA.id,
            'default_location_dest_id': self.locationC.id,
        }
        for quantity, qty_per_lot, expected in [
            (3.0, 0.3, [0.3] * 10),
            (5.4, 1.8, [1.8] * 3),
            (7.0, 2.0, [2.0, 2.0, 2.0, 1.0]),
        ]:
            with self.subTest(quantity=quantity, qty_per_lot=qty_per_lot):
                vals = self.MoveObj.action_generate_lot_line_vals(
                    {**context, 'default_quantity': quantity}, "generate", "LOT001", qty_per_lot, False,
                )
                self.assertEqual(len(vals), len(expected))
                for val, qty in zip(vals, expected):
                    self.assertAlmostEqual(val['quantity'], qty)

    def test_lot_no_company(self):
        """ check the lot created in a receipt should not have a company if the product is not
        linked to a company"""
        picking1 = self.env['stock.picking'].create({
            'name': 'Picking 1',
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'move_ids': [Command.create({
                'location_id': self.supplier_location.id,
                'location_dest_id': self.stock_location.id,
                'product_id': self.productB.id,
                'product_uom_qty': 1.0,
            })]
        })
        picking1.action_confirm()
        move = picking1.move_ids
        move.move_line_ids.lot_name = 'sn_test'
        move.picked = True
        picking1._action_done()
        self.assertEqual(move.state, 'done')
        # there is a lot but without a company
        self.assertTrue(move.move_line_ids.lot_id)
        self.assertFalse(move.move_line_ids.lot_id.company_id)

    def test_lot_uniqueness(self):
        """ Checks that the same lot name cannot be inserted twice for the same company or 'no-company'.
        """
        lot_1 = self.env['stock.lot'].create({
            'name': 'unique',
            'product_id': self.productB.id,
            'company_id': False,
        })
        self.assertTrue(lot_1)
        # Now try to insert the same one without company
        with self.assertRaises(ValidationError):
            self.env['stock.lot'].create({
                'name': 'unique',
                'product_id': self.productB.id,
                'company_id': False,
            })
        # Same thing should happen when creating it from a company now
        with self.assertRaises(ValidationError):
            self.env['stock.lot'].create({
                'name': 'unique',
                'product_id': self.productB.id,
                'company_id': self.env.company.id,
            })

        lot_2 = self.env['stock.lot'].create({
            'name': 'also_unique',
            'product_id': self.productB.id,
            'company_id': self.env.company.id,
        })
        self.assertTrue(lot_2)
        # Now try to insert the same one without company
        with self.assertRaises(ValidationError):
            self.env['stock.lot'].create({
                'name': 'also_unique',
                'product_id': self.productB.id,
                'company_id': False,
            })
        # Same thing should happen when creating it from a company now
        with self.assertRaises(ValidationError):
            self.env['stock.lot'].create({
                'name': 'also_unique',
                'product_id': self.productB.id,
                'company_id': self.env.company.id,
            })

    def test_archived_lot_uniqueness(self):
        lot = self.LotObj.create({
            'name': 'archived_unique',
            'product_id': self.productB.id,
        })
        lot.action_archive()

        other_lot, same_lot = self.LotObj.create([{
            'name': 'other_lot',
            'product_id': self.productB.id,
        }, {
            'name': 'archived_unique',
            'product_id': self.productB.id,
        }])
        self.assertEqual(same_lot, lot, "Creating an archived lot should unarchive it instead")
        self.assertTrue(lot.active)
        self.assertNotEqual(other_lot, lot)

        lot.action_archive()
        with self.assertRaises(ValidationError):
            other_lot.name = 'archived_unique'

    def test_archived_lot_reused_only_with_same_company(self):
        lot = self.LotObj.create({
            'name': 'archived_company',
            'product_id': self.productB.id,
            'company_id': self.env.company.id,
        })
        lot.action_archive()

        same_lot = self.LotObj.create({
            'name': 'archived_company',
            'product_id': self.productB.id,
            'company_id': self.env.company.id,
        })
        self.assertEqual(same_lot, lot, "An archived lot should be reused when product, name and company match")
        self.assertTrue(lot.active)

        lot.action_archive()
        with self.assertRaises(ValidationError):
            self.LotObj.create({
                'name': 'archived_company',
                'product_id': self.productB.id,
                'company_id': False,
            })

    def test_archived_lot_product_qty(self):
        lot = self.LotObj.create({
            'name': 'archive_lot_qty_test',
            'product_id': self.productA.id,
        })
        self.StockQuantObj.create({
            'product_id': self.productA.id,
            'location_id': self.stock_location.id,
            'quantity': 5.0,
            'lot_id': lot.id,
        })

        self.assertEqual(lot.product_qty, 5.0)

        lot.action_archive()
        self.assertFalse(lot.active)
        self.assertEqual(lot.product_qty, 5.0)
        self.assertIn(lot, self.LotObj.with_context(active_test=False).search([('product_qty', '>', 0)]))

    def test_bypass_reservation(self):
        """
        Check that the reservation of is bypassed when a stock move is added after the picking is done
        """
        customer = self.PartnerObj.sudo().create({'name': 'bob'})
        delivery_picking = self.env['stock.picking'].create({
            'partner_id': customer.id,
            'picking_type_id': self.picking_type_out.id,
            'move_ids': [Command.create({
                'product_id': self.productC.id,
                'product_uom_qty': 5,
                'quantity': 5,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customer_location.id,
            })]
        })
        additional_product = self.productA
        lot = self.lot_p_a
        lot.location_id = self.stock_location
        quant = additional_product.stock_quant_ids.filtered(lambda q: q.location_id == self.stock_location)
        self.assertRecordValues(quant, [{'quantity': 10.0, 'reserved_quantity': 0.0}])
        delivery_picking.button_validate()
        delivery_picking.is_locked = False
        self.env['stock.move.line'].create({
            'product_id': additional_product.id,
            'uom_id': additional_product.uom_id.id,
            'picking_id': delivery_picking.id,
            'quantity': 3,
            'lot_id': lot.id,
            'quant_id': quant.id
        })
        self.assertRecordValues(delivery_picking.move_ids, [{'state': 'done', 'quantity': 5.0, 'picked': True}, {'state': 'done', 'quantity': 3.0, 'picked': True}])
        self.assertRecordValues(quant, [{'quantity': 7.0, 'reserved_quantity': 0.0}])

    def test_scrap_lot_without_quantity_on_hand(self):
        """Check that a lot without any quantity on hand can be scrapped from its form view."""
        lot = self.LotObj.create({
            'name': 'lot_product_a_no_qty',
            'product_id': self.productA.id,
        })
        self.assertFalse(lot.location_id)
        scrap_move = Form.from_action(self.env, lot.action_scrap()).save()
        self.assertRecordValues(scrap_move, [{
            'product_id': self.productA.id,
            'lot_ids': lot.ids,
            'quantity': 1.0,
            'location_id': self.env.company.default_stock_location_id.id,
            'location_dest_id': self.env.company.scrap_location_id.id,
            'is_scrap': True,
            'state': 'assigned',
        }])
        # nothing on hand to scrap, the user has to confirm through the insufficient quantity warning
        Form.from_action(self.env, scrap_move.action_scrap()).save().action_done()
        self.assertRecordValues(scrap_move, [{'state': 'done', 'quantity': 1.0, 'picked': True}])
        self.assertRecordValues(lot.quant_ids, [
            {'location_id': self.env.company.default_stock_location_id.id, 'quantity': -1.0},
            {'location_id': self.env.company.scrap_location_id.id, 'quantity': 1.0},
        ])
        self.assertTrue(lot.is_scrap)

    def test_location_lot_id_update_quant_qty(self):
        """
        Test that the location of a lot is updated when its linked quants change
        """
        # check that the serial number linked to productB is in location A
        self.assertEqual(self.lot_p_b.location_id, self.locationA)
        # Make a delivery move
        starting_quant = self.lot_p_b.quant_ids
        self.assertEqual(starting_quant.quantity, 1)
        move = self.env["stock.move"].create({
            'location_id': self.locationA.id,
            'location_dest_id': self.customer_location.id,
            'product_id': self.productB.id,
            'product_uom_qty': 1.0,
        })
        move._action_confirm()
        self.assertEqual(move.state, 'confirmed')
        move._action_assign()
        move.picked = True
        move._action_done()
        self.assertEqual(move.state, 'done')
        # check that the quantity of starting quant is moved to a new quant
        self.assertEqual(starting_quant.quantity, 0)
        # check that the sn is in customer location
        self.assertEqual(self.lot_p_b.location_id.id, self.customer_location.id)
        # create a return
        move = self.env['stock.move'].create({
            'location_id': self.customer_location.id,
            'location_dest_id': self.locationA.id,
            'product_id': self.productB.id,
            'lot_ids': self.lot_p_b,
            'product_uom_qty': 1.0,
        })
        move._action_confirm()
        move.picked = True
        move._action_done()
        self.assertEqual(move.state, 'done')
        self.assertEqual(starting_quant.quantity, 1)
        self.assertEqual(self.lot_p_b.location_id, self.locationA)

    def test_lot_id_with_branch_company(self):
        """Test that a lot can be created in branch company when
        the product is limited to the parent company"""
        branch_a = self.env['res.company'].sudo().create({
            'name': 'Branch X',
            'country_id': self.env.company.country_id.id,
            'parent_id': self.env.company.id,
        })
        self.env.user.sudo().company_ids += branch_a
        self.env = self.env(context=dict(self.env.context, allowed_company_ids=[self.env.company.id, branch_a.id]))
        self.assertEqual(self.productB.tracking, 'serial')
        self.productB.company_id = self.env.company
        branch_a_warehouse = self.env['stock.warehouse'].search([('company_id', '=', branch_a.id)])
        branch_receipt_type = self.env['stock.picking.type'].search([('company_id', '=', branch_a.id), ('code', '=', 'incoming')], limit=1)
        # create a receipt and confirm it
        picking1 = self.env['stock.picking'].create({
            'name': 'Picking 1',
            'location_id': self.supplier_location.id,
            'location_dest_id': branch_a_warehouse.lot_stock_id.id,
            'picking_type_id': branch_receipt_type.id,
        })
        move = self.env["stock.move"].with_company(branch_a).create({
            'location_id': self.supplier_location.id,
            'location_dest_id': branch_a_warehouse.lot_stock_id.id,
            'product_id': self.productB.id,
            'product_uom_qty': 1.0,
            'picking_id': picking1.id,
        })
        picking1.with_company(branch_a).action_confirm()
        move.move_line_ids.lot_name =  'sn_test'
        move.picked = True
        picking1.with_company(branch_a)._action_done()
        self.assertTrue(move.move_line_ids.lot_id)
        self.assertEqual(move.state, 'done')
        sn_form = Form(self.env['stock.lot'].with_context(allowed_company_ids=branch_a.ids))
        sn_form.name = 'sn_test_2'
        sn_form.product_id = self.productB
        sn = sn_form.save()
        self.assertEqual(sn.company_id, branch_a)

    def test_lot_search_partner_ids(self):
        """Test that the correct lots show when doing searches based on partner_ids"""
        # create everything from scratch to avoid test failures due to demo data/test setup changes
        lot_location = self.env['stock.location'].create({
            'name': 'Test Lots Only',
            'usage': 'internal',
        })
        product_lot_a, product_lot_b = self.env['product.product'].create([
            {'name': 'product_lot_a', 'is_storable': True, 'tracking': 'lot'},
            {'name': 'product_lot_b', 'is_storable': True, 'tracking': 'serial'},
        ])
        lot_a, lot_b = self.env['stock.lot'].create([
            {'name': 'test_lot_product_a', 'product_id': product_lot_a.id},
            {'name': 'test_lot_product_b', 'product_id': product_lot_b.id},
        ])
        self.env['stock.quant']._update_available_quantity(
            product_lot_a,
            lot_location,
            1.0,
            lot_id=lot_a,
        )
        self.env['stock.quant']._update_available_quantity(
            product_lot_b,
            lot_location,
            1.0,
            lot_id=lot_b,
        )

        customer = self.PartnerObj.sudo().create({'name': 'bob uniquename person to avoid conflicts with demo data'})
        picking1 = self.env['stock.picking'].create({
            'name': 'Picking 1',
            'partner_id': customer.id,
            'location_id': lot_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'move_ids': [Command.create({
                'location_id': lot_location.id,
                'location_dest_id': self.customer_location.id,
                'product_id': product_lot_a.id,
                'product_uom_qty': 1.0,
                'quantity': 1.0,
            })]
        })
        picking1.move_ids.move_line_ids.lot_id = lot_a
        picking1.action_confirm()
        picking1.button_validate()
        # note that domains unfortuntaely have to include additional fields to avoid returning demo data lots
        lot_id = self.env['stock.lot'].search([('partner_ids', '!=', False), ('product_id', 'in', (product_lot_a | product_lot_b).ids)])
        self.assertEqual(len(lot_id), 1)
        self.assertEqual(lot_id, lot_a)
        lot_id = self.env['stock.lot'].search([('partner_ids', '=', False), ('location_id', '=', lot_location.id)])
        self.assertEqual(len(lot_id), 1)
        self.assertEqual(lot_id, lot_b)
        lot_id = self.env['stock.lot'].search([('partner_ids.name', 'ilike', 'bob uniquename person to avoid conflicts')])
        self.assertEqual(len(lot_id), 1)
        self.assertEqual(lot_id, lot_a)

    def test_partner_company_change_without_stock_rights(self):
        """A contact manager without inventory rights can change the company of
        a partner linked to lots, and the partner is unlinked from the lots of
        another company."""
        other_company = self.env['res.company'].sudo().create({'name': 'Other Company'})
        partner = self.PartnerObj.sudo().create({'name': 'Lot Customer'})
        lot_same_company, lot_no_company, lot_other_company = self.LotObj.sudo().create([{
            'name': name,
            'product_id': self.productA.id,
            'company_id': company.id,
            'partner_ids': [Command.link(partner.id)],
        } for name, company in [
            ('lot_same_company', self.company),
            ('lot_no_company', self.env['res.company']),
            ('lot_other_company', other_company),
        ]])
        contact_manager = new_test_user(
            self.env,
            login='contact_manager',
            groups='base.group_user,base.group_partner_manager',
            company_id=self.company.id,
            company_ids=[Command.set(self.company.ids)],
        )
        partner.with_user(contact_manager).company_id = self.company
        self.assertEqual(lot_same_company.partner_ids, partner)
        self.assertEqual(lot_no_company.partner_ids, partner)
        self.assertFalse(lot_other_company.sudo().partner_ids)

    def test_default_lot_sequence(self):
        """Test that the default lot sequence is used when the product is created with a null prefix"""
        product_a = self.env['product.product'].create({
            'name': 'Test Product A',
            'tracking': 'lot',
            'serial_prefix_format': False,
        })
        default_lot_sequence = self.env.ref('stock.sequence_production_lots')
        product_a.invalidate_recordset()
        self.assertEqual(product_a.lot_sequence_id, default_lot_sequence)
