from lxml import etree

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user


@tagged('post_install', '-at_install')
class TestSaleLandTransport(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        e = cls.env
        cls.dispatcher = new_test_user(e, login='sales_dispatch_preview',
            groups='sales_team.group_sale_salesman,mg_land_transport.group_transport_user')
        cls.seller = new_test_user(e, login='sales_only_preview', groups='sales_team.group_sale_salesman')
        cls.customer = e['res.partner'].create({'name': 'MG customer', 'street': 'Main Address'})
        cls.ship_to = e['res.partner'].create({
            'parent_id': cls.customer.id, 'name': 'Site address', 'type': 'delivery',
            'street': 'Warehouse Gate 8',
        })
        cls.product = e['product.product'].create({'name': 'Sale service', 'type': 'service', 'list_price': 100})
        p = e['mg.location']
        loc = p.create([{'name': n, 'code': n, 'country_id': e.ref('base.ye').id}
                        for n in ('MG-Bridge-A', 'MG-Bridge-B')])
        cls.route = e['mg.transport.route'].create({
            'name': 'Route A-B', 'origin_id': loc[0].id, 'destination_id': loc[1].id,
        })

    def _order(self, user=None, confirm=True):
        user = user or self.dispatcher
        sale = self.env['sale.order'].sudo().create({
            'partner_id': self.customer.id, 'partner_shipping_id': self.ship_to.id, 'user_id': user.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 1})],
        })
        if confirm:
            sale.action_confirm()
        return sale.with_user(user)

    def _wizard(self, sale, route=None):
        return self.env['mg.sale.land.transport.wizard'].with_user(sale.env.user).create({
            'sale_order_id': sale.id, 'route_id': (route or self.route).id,
        })

    def test_confirmed_sale_creates_one_draft_and_reopens(self):
        sale = self._order()
        stock = self.env['stock.picking'] if 'stock.picking' in self.env else None
        before_picks = stock.search_count([]) if stock is not None else 0
        before_moves = self.env['account.move'].search_count([])
        self.assertEqual(sale.action_mg_request_land_transport()['target'], 'new')
        w = self._wizard(sale)
        first = w.action_create_transport()['res_id']
        second = self._wizard(sale).action_create_transport()['res_id']
        order = self.env['mg.transport.order'].browse(first)
        self.assertEqual(first, second)
        self.assertEqual(first, sale.action_mg_request_land_transport()['res_id'])
        self.assertEqual(order.state, 'draft')
        self.assertEqual(order.partner_id, self.customer)
        self.assertEqual(order.mg_delivery_partner_id, self.ship_to)
        self.assertIn('Warehouse Gate 8', order.mg_delivery_address)
        self.assertFalse(order.invoice_id)
        self.assertEqual(self.env['account.move'].search_count([]), before_moves)
        if stock is not None:
            self.assertEqual(stock.search_count([]), before_picks)

    def test_unconfirmed_and_sales_only_are_rejected(self):
        with self.assertRaises(UserError):
            self._order(confirm=False).action_mg_request_land_transport()
        with self.assertRaises(AccessError):
            self._order(user=self.seller).action_mg_request_land_transport()

    def test_inactive_route_is_rejected(self):
        sale = self._order()
        self.route.active = False
        with self.assertRaises(ValidationError):
            self._wizard(sale).action_create_transport()

    def test_link_cannot_be_forged_edited_or_deleted(self):
        sale = self._order()
        model = self.env['mg.transport.order'].with_user(self.dispatcher)
        with self.assertRaises(AccessError):
            model.create({'mg_sale_order_id': sale.id})
        with self.assertRaises(AccessError):
            model.with_context(default_mg_sale_order_id=sale.id).create({})
        rec = model.browse(self._wizard(sale).action_create_transport()['res_id'])
        with self.assertRaises(AccessError):
            rec.write({'mg_sale_order_id': False})
        with self.assertRaises(UserError):
            rec.unlink()

    def test_missing_street_does_not_create_transport(self):
        sale = self._order()
        self.ship_to.street = False
        with self.assertRaises(ValidationError):
            self._wizard(sale).action_create_transport()
        self.assertFalse(self.env['mg.transport.order'].search([('mg_sale_order_id', '=', sale.id)]))

    def test_route_from_another_authorized_company_is_rejected(self):
        sale = self._order()
        env = self.env
        other = env['res.company'].create({'name': 'MG Bridge Other'})
        self.dispatcher.company_ids = [Command.link(other.id)]
        route_loc = env['mg.location'].create([
            {'name': code, 'code': code, 'country_id': env.ref('base.ye').id, 'company_id': other.id}
            for code in ('OTHER-A', 'OTHER-B')
        ])
        route = env['mg.transport.route'].create({
            'name': 'Other route', 'origin_id': route_loc[0].id, 'destination_id': route_loc[1].id,
            'company_id': other.id,
        })
        with self.assertRaises(ValidationError):
            self._wizard(sale.with_context(allowed_company_ids=[sale.company_id.id, other.id]), route).action_create_transport()

    def test_shipping_page_order_and_dispatcher_only_button(self):
        form_id = self.env.ref('sale.view_order_form').id
        model = self.env['sale.order']
        vp = etree.fromstring(model.with_user(self.dispatcher).get_view(form_id, 'form')['arch'].encode())
        page = vp.xpath("//page[@name='mg_shipping_delivery']")[0]
        self.assertEqual(page.getprevious().get('name'), 'other_information')
        self.assertEqual(page.get('string'), 'الشحن والتوصيل')
        self.assertTrue(page.xpath(".//field[@name='partner_shipping_id']"))
        self.assertTrue(page.xpath(".//field[@name='commitment_date']"))
        button = page.xpath(".//button[@name='action_mg_request_land_transport']")[0]
        self.assertEqual(button.get('invisible'), "state != 'sale'")
        sale_only = etree.fromstring(model.with_user(self.seller).get_view(form_id, 'form')['arch'].encode())
        self.assertTrue(sale_only.xpath("//page[@name='mg_shipping_delivery']"))
        self.assertFalse(sale_only.xpath("//button[@name='action_mg_request_land_transport']"))
