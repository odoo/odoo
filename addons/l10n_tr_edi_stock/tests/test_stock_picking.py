from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.l10n_tr_edi_stock.tests.common import TestL10nTrEdiStockCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nTrEdiStockPicking(TestL10nTrEdiStockCommon):

    def _create_edispatch_delivery(self, **values):
        self.env.company.write({
            'vat': '1234567890',
            'country_id': self.tr_country_id,
            'account_fiscal_country_id': self.tr_country_id,
        })
        warehouse = self.env.user._get_default_warehouse_id()
        picking = self.env['stock.picking'].create({
            'picking_type_id': warehouse.out_type_id.id,
            'location_id': warehouse.lot_stock_id.id,
            'location_dest_id': self.env.ref('stock.stock_location_customers').id,
            'partner_id': self.receipt_partner.id,
            'move_ids': [Command.create({
                'product_id': self.move_product.id,
                'product_uom_qty': 1,
            })],
            **values,
        })
        picking.action_confirm()
        picking.button_validate()
        return picking

    def test_select_received_dispatch(self):
        """ A stock user can put a received e-Dispatch on a receipt, among those of the company not on a transfer yet. """
        def receive_dispatch(company):
            return self.env['stock.picking'].with_company(company)._l10n_tr_edi_store_received_dispatch(b'<DespatchAdvice/>', False)

        def get_free_dispatches():
            return self.env['l10n_tr_edi.document'].with_user(stock_user).search([
                ('document_type', '=', 'edispatch'), ('picking_id', '=', False), ('attachment_id', '!=', False),
            ])

        other_company = self.env['res.company'].create({'name': 'Other Company'})
        dispatch_1, dispatch_2, other_company_dispatch = (receive_dispatch(company) for company in (self.env.company, self.env.company, other_company))
        stock_user = new_test_user(self.env, 'tr_stock_user', groups='stock.group_stock_user')
        warehouse = self.env.user._get_default_warehouse_id()
        picking = self.env['stock.picking'].with_user(stock_user).create({
            'picking_type_id': warehouse.in_type_id.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': warehouse.lot_stock_id.id,
        })
        other_picking = picking.copy()
        self.assertEqual(get_free_dispatches(), dispatch_1 | dispatch_2)

        picking.l10n_tr_edi_received_dispatch_id = dispatch_1
        self.assertEqual(picking.l10n_tr_edi_edispatch_xml_file.attachment_id, dispatch_1.attachment_id.id)
        self.assertEqual(get_free_dispatches(), dispatch_2)

        # putting another e-Dispatch makes the previous one available again
        picking.l10n_tr_edi_received_dispatch_id = dispatch_2
        self.assertEqual(picking.l10n_tr_edi_edispatch_xml_file.attachment_id, dispatch_2.attachment_id.id)
        self.assertEqual(get_free_dispatches(), dispatch_1)

        with self.assertRaisesRegex(UserError, "not on another transfer"):
            other_picking.l10n_tr_edi_received_dispatch_id = dispatch_2
        with self.assertRaisesRegex(AccessError, r"\(l10n_tr_edi\.document\)"):
            picking.l10n_tr_edi_received_dispatch_id = other_company_dispatch
        stock_user.company_ids += other_company
        multi_company_picking = picking.with_context(allowed_company_ids=(picking.company_id + other_company).ids)
        with self.assertRaisesRegex(UserError, "belongs to another company"):
            multi_company_picking.l10n_tr_edi_received_dispatch_id = other_company_dispatch

    def test_regenerating_edispatch_keeps_previous_xml(self):
        (self.receipt_partner | self.driver_partner).write({
            'state_id': self.env.ref('base.state_tr_01').id,
            'city': 'Adana',
            'zip': '321123',
            'street': '12th dec. street',
        })
        vehicle_plate = self.env['l10n_tr_edi.vehicle.plate'].create({'name': '34ABC001', 'plate_number_type': 'vehicle'})
        picking = self._create_edispatch_delivery(l10n_tr_edi_carrier_id=self.driver_partner.id, l10n_tr_vehicle_plate=vehicle_plate.id)
        picking.action_l10n_tr_edi_generate_edispatch_xml()
        first_xml = picking.l10n_tr_edi_edispatch_xml_file
        picking.action_l10n_tr_edi_generate_edispatch_xml()
        # regenerating keeps the previous version on the picking, as a regular attachment
        self.assertRecordValues(self.env['ir.attachment'].browse(first_xml.attachment_id), [
            {'res_model': 'stock.picking', 'res_id': picking.id, 'res_field': False},
        ])
        self.assertNotEqual(picking.l10n_tr_edi_edispatch_xml_file.attachment_id, first_xml.attachment_id)

    def test_edispatch_carrier_address_required(self):
        address = {
            'state_id': self.env.ref('base.state_tr_01').id,
            'city': 'Adana',
            'zip': '321123',
            'street': '12th dec. street',
        }
        self.receipt_partner.write(address)
        vehicle_plate = self.env['l10n_tr_edi.vehicle.plate'].create({'name': '34ABC001', 'plate_number_type': 'vehicle'})
        picking = self._create_edispatch_delivery(l10n_tr_edi_carrier_id=self.driver_partner.id, l10n_tr_vehicle_plate=vehicle_plate.id)

        self.assertIn(f'invalid_partner_{self.driver_partner.id}', picking.l10n_tr_edi_edispatch_warnings)

        self.driver_partner.write(address)
        picking.invalidate_recordset(['l10n_tr_edi_edispatch_warnings'])

        self.assertFalse(picking.l10n_tr_edi_edispatch_warnings)

    def test_edispatch_transport_details_warning(self):
        """A vehicle plate is required with a carrier as with a driver: the e-Dispatch XML always carries one."""
        vehicle_plate = self.env['l10n_tr_edi.vehicle.plate'].create({'name': '34ABC001', 'plate_number_type': 'vehicle'})
        picking = self._create_edispatch_delivery()

        no_partner = self.env['res.partner']
        no_plate = self.env['l10n_tr_edi.vehicle.plate']
        for carrier, driver, plate, expect_warning in (
            (self.receipt_partner, no_partner, no_plate, True),
            (self.receipt_partner, no_partner, vehicle_plate, False),
            (no_partner, self.driver_partner, no_plate, True),
            (no_partner, self.driver_partner, vehicle_plate, False),
            (no_partner, no_partner, vehicle_plate, True),
        ):
            with self.subTest(carrier=carrier.name, driver=driver.name, plate=plate.name):
                picking.write({
                    'l10n_tr_edi_carrier_id': carrier.id,
                    'l10n_tr_edi_driver_ids': [Command.set(driver.ids)],
                    'l10n_tr_vehicle_plate': plate.id,
                })
                self.assertEqual(
                    'required_transport_details' in (picking.l10n_tr_edi_edispatch_warnings or {}),
                    expect_warning,
                )
