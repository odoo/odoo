# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestReportCmr(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.env.company.partner_id.write({
            'street': 'Hlavná 1', 'zip': '81101', 'city': 'Bratislava',
            'state_id': False, 'country_id': cls.env.ref('base.sk').id,
        })
        cls.consignee = cls.env['res.partner'].create({
            'name': 'Consignee', 'street': '1 Main St', 'zip': '94043', 'city': 'Mountain View',
            'state_id': cls.env.ref('base.state_us_5').id, 'country_id': cls.env.ref('base.us').id,
        })
        cls.product = cls.env['product.product'].create({'name': 'Bolts', 'is_storable': True})
        cls.env['stock.quant']._update_available_quantity(cls.product, cls.warehouse.lot_stock_id, 10)

    def _create_delivery(self):
        picking_form = Form(self.env['stock.picking'].with_context(default_picking_type_id=self.warehouse.out_type_id.id))
        picking_form.partner_id = self.consignee
        with picking_form.move_ids.new() as move:
            move.product_id = self.product
            move.product_uom_qty = 1
        picking = picking_form.save()
        picking.action_confirm()
        return picking

    def _render(self, picking):
        return self.env['ir.actions.report']._render_qweb_html('stock_fleet.action_report_cmr', picking.ids)[0].decode()

    def test_cmr_address_without_state(self):
        """An address without a state, common in many countries, must not print an empty ', ,' segment."""
        html = self._render(self._create_delivery())
        self.assertNotIn(', ,', html)
        self.assertIn('81101 Bratislava, Slovakia', html)
        self.assertIn('94043 Mountain View, California, United States', html)

    def test_cmr_carrier_address(self):
        """The carrier block prints the carrier's company address; delivery.carrier has no state_id."""
        if 'carrier_id' not in self.env['stock.picking']._fields:
            self.skipTest("Requires stock_delivery")
        carrier = self.env['delivery.carrier'].create({
            'name': 'Trucking',
            'delivery_type': 'fixed',
            'product_id': self.env['product.product'].create({
                'name': 'Road freight', 'type': 'service', 'company_id': self.env.company.id,
            }).id,
        })
        self.assertEqual(carrier.company_id, self.env.company)
        picking = self._create_delivery()
        picking.carrier_id = carrier
        html = self._render(picking)
        self.assertIn('Trucking', html)
        self.assertIn('81101 Bratislava, Slovakia', html)
