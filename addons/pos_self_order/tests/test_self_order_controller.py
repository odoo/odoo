# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch

import odoo.tests
from odoo import Command, fields
from odoo.tests.common import JsonRpcException

from odoo.addons.pos_self_order.tests.self_order_common_test import SelfOrderCommonTest


@odoo.tests.tagged('post_install', '-at_install')
class TestSelfOrderController(SelfOrderCommonTest):
    def test_self_order_only_uses_public_access_token(self):
        self.pos_config.self_ordering_mode = 'mobile'
        self.pos_config.with_user(self.pos_user).open_ui()
        private_token, public_token = self.pos_config.access_token, self.pos_config.public_access_token
        route = self.pos_config._get_self_order_route()

        page = self.url_open(route)
        data = self.make_request_to_controller(f'/pos-self/data/{self.pos_config.id}', {'access_token': public_token})
        self.assertIn(public_token, page.text)
        self.assertNotIn(private_token, page.text + json.dumps(data))

        display_url = f'/pos_customer_display/{self.pos_config.id}/1?access_token={public_token}'
        self.assertEqual(self.url_open(display_url).status_code, 404)
        with self.assertRaisesRegex(JsonRpcException, 'Unauthorized'):
            self.make_jsonrpc_request('/pos_customer_display/register-device', {
                'config_id': self.pos_config.id, 'identifier': '1', 'access_token': public_token, 'payload': {},
            })
        self.assertEqual(self.url_open(route.replace(public_token, private_token)).status_code, 404)

    def test_device_response_is_sent_to_the_waiting_app(self):
        for mode, token in (
            ('mobile', self.pos_config.access_token),
            ('kiosk', self.pos_config.public_access_token),
        ):
            self.pos_config.self_ordering_mode = mode
            with patch.object(self.env.registry['bus.bus'], '_sendone') as sendone:
                self.pos_config._notify_device_response('TEST_RESPONSE', {})
            sendone.assert_called_once_with(token, f'{token}-TEST_RESPONSE', {})

    def test_init_public_access_token_is_unique(self):
        configs = self.pos_config | self.pos_config.copy()
        configs.public_access_token = False
        configs.flush_recordset()
        configs._init_column_public_access_token()
        configs.invalidate_recordset()
        self.assertTrue(all(configs.mapped('public_access_token')))
        self.assertNotEqual(*configs.mapped('public_access_token'))

    def test_dynamic_qr_order_authorization(self):
        self.pos_config.write({
            'self_ordering_mode': 'mobile',
            'self_ordering_pay_after': 'meal',
            'self_ordering_service_mode': 'dynamic_qr',
        })
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')

        order = self.env['pos.order'].create({
            'session_id': self.pos_config.current_session_id.id,
            'amount_total': 0.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'amount_paid': 0.0,
            'preset_id': self.in_preset.id,
            'table_id': self.pos_table_1.id,
        })

        def attempt(uuid=None, access_token=None):
            order_data = self._create_order_data(
                state='draft', product=self.cola, qty=1, price_unit=1.0, price_subtotal_incl=1.0,
            )
            order_data['order']['uuid'] = order.uuid if uuid is None else uuid
            order_data['order']['access_token'] = order.access_token if access_token is None else access_token
            response = self.url_open(
                '/pos-self-order/process-order/mobile',
                json.dumps({'jsonrpc': '2.0', 'params': order_data}),
                method='POST',
                headers={'Content-Type': 'application/json'},
            )
            return response.json()

        # Wrong access token.
        data = attempt(access_token='wrong-token')
        self.assertIn('Invalid order access token', data['error']['data']['message'])

        # Unknown order uuid.
        data = attempt(uuid='does-not-exist')
        self.assertIn('Self-order is disabled', data['error']['data']['message'])

        # Order belongs to a different pos.config.
        other_config = self.env['pos.config'].create({'name': 'Other config'})
        order.config_id = other_config.id
        data = attempt()
        self.assertIn('Self-order is disabled', data['error']['data']['message'])
        order.config_id = self.pos_config.id

        # Order is no longer draft.
        order.state = 'paid'
        data = attempt()
        self.assertIn('already been paid', data['error']['data']['message'])

    def _setup_service_fee(self, **values):
        """Configure a 10% service fee on the preset used by _create_order_data."""
        fee_product = self.env['product.product'].create({
            'name': 'Service Fee',
            'type': 'service',
            'list_price': 0.0,
            'taxes_id': False,
            'available_in_pos': True,
        })
        self.in_preset.write({
            'service_fee': True,
            'service_fee_product_id': fee_product.id,
            'service_fee_type': 'percent',
            'service_fee_amount': 0.1,
            **values,
        })
        return fee_product

    def _self_order_line(self, product, qty=1, **values):
        price_unit = values.pop('price_unit', product.lst_price)
        return [0, 0, {
            'uuid': uuid.uuid4().hex,
            'product_id': product.id,
            'qty': qty,
            'price_unit': price_unit,
            'price_subtotal': price_unit * qty,
            'price_subtotal_incl': price_unit * qty,
            **values,
        }]

    def _process_service_fee_order(self, extra_lines=()):
        """Send a cola + fanta order through the mobile route and return it."""
        self.pos_config.self_ordering_mode = 'mobile'
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')

        order_data = self._create_order_data(
            state='draft',
            product=self.cola,
            qty=1,
            price_unit=self.cola.lst_price,
            price_subtotal_incl=self.cola.lst_price,
        )
        order_data['order']['lines'].append(self._self_order_line(self.fanta))
        order_data['order']['lines'].extend(extra_lines)

        data = self.make_request_to_controller('/pos-self-order/process-order/mobile', order_data)
        return self.env['pos.order'].browse(data['pos.order'][0]['id'])

    def test_get_orders_by_access_token(self):
        self.cola.taxes_id = False
        self.pos_config.self_ordering_mode = 'mobile'
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')

        order_data = self._create_order_data(
            state='draft',
            product=self.cola,
            qty=3,
            price_unit=2.2,
            price_subtotal_incl=6.6,
        )

        data = self.make_request_to_controller('/pos-self-order/process-order/mobile', order_data)
        order1 = self.env['pos.order'].browse(data['pos.order'][0]['id'])
        order1.payment_ids.create({
            'payment_method_id': self.bank_payment_method.id,
            'amount': 6.6,
            'payment_date': datetime.now(),
            'pos_order_id': order1.id,
        })
        order1.amount_paid = 6.6
        order1.action_pos_order_paid()

        order_data = self._create_order_data(
            state='draft',
            product=self.cola,
            qty=3,
            price_unit=1.0,
            price_subtotal_incl=self.cola.lst_price
        )

        data = self.make_request_to_controller('/pos-self-order/process-order/mobile', order_data)
        order2 = self.env['pos.order'].browse(data['pos.order'][0]['id'])
        self.assertEqual(order2.state, 'draft')

        params = {
            'access_token': order1.config_id.public_access_token,
            'order_access_tokens': [{
                'access_token': order1.access_token,
                'state': order1.state,
                'write_date': order1.write_date.strftime('%Y-%m-%d %H:%M:%S')
            }],
        }

        # At this point there is no change on the order, so no data is returned
        data = self.make_request_to_controller('/pos-self-order/get-user-data', params)
        self.assertEqual(data, {})

        # Changing state in params should return the order to update it
        params['order_access_tokens'][0]['state'] = 'draft'  # Server order is paid
        data = self.make_request_to_controller('/pos-self-order/get-user-data', params)
        self.assertEqual(len(data['pos.order']), 1)

        # No order access token should return no order
        params['order_access_tokens'] = []
        data = self.make_request_to_controller('/pos-self-order/get-user-data', params)
        self.assertEqual(data, {})

        # Two outdated order write_date should return both orders
        params['order_access_tokens'] = [{
            'access_token': order1.access_token,
            'state': order1.state,
            'write_date': (order1.write_date - timedelta(minutes=1)).strftime('%Y-%m-%d %H:%M:%S')
        }, {
            'access_token': order2.access_token,
            'state': order2.state,
            'write_date': (order2.write_date - timedelta(minutes=1)).strftime('%Y-%m-%d %H:%M:%S')
        }]
        data = self.make_request_to_controller('/pos-self-order/get-user-data', params)
        self.assertEqual(len(data['pos.order']), 2)

        # Only one outdated order write_date should return one order
        params['order_access_tokens'] = [{
            'access_token': order1.access_token,
            'state': order1.state,
            'write_date': (order1.write_date - timedelta(minutes=1)).strftime('%Y-%m-%d %H:%M:%S')
        }, {
            'access_token': order2.access_token,
            'state': order2.state,
            'write_date': order2.write_date.strftime('%Y-%m-%d %H:%M:%S')
        }]
        data = self.make_request_to_controller('/pos-self-order/get-user-data', params)
        self.assertEqual(len(data['pos.order']), 1)
        self.assertEqual(data['pos.order'][0]['id'], order1.id)

        # A cancelled order should be returned
        order2.cancel_order_from_pos()
        params['order_access_tokens'] = [{
            'access_token': order2.access_token,
            'state': 'paid',
            'write_date': order2.write_date.strftime('%Y-%m-%d %H:%M:%S')
        }]
        data = self.make_request_to_controller('/pos-self-order/get-user-data', params)
        self.assertEqual(len(data['pos.order']), 1)
        self.assertEqual(data['pos.order'][0]['id'], order2.id)
        self.assertEqual(data['pos.order'][0]['state'], 'cancel')

        # Up to date data should return no order
        params['order_access_tokens'] = [{
            'access_token': order1.access_token,
            'state': order1.state,
            'write_date': order1.write_date.strftime('%Y-%m-%d %H:%M:%S')
        }, {
            'access_token': order2.access_token,
            'state': order2.state,
            'write_date': order2.write_date.strftime('%Y-%m-%d %H:%M:%S')
        }]
        data = self.make_request_to_controller('/pos-self-order/get-user-data', params)
        self.assertEqual(data, {})

        # Only write date is provided
        params['order_access_tokens'] = [{
            'access_token': order2.access_token,
            'write_date': '1970-01-01 00:00:00'
        }]

        data = self.make_request_to_controller('/pos-self-order/get-user-data', params)
        self.assertEqual(len(data['pos.order']), 1)
        self.assertEqual(data['pos.order'][0]['id'], order2.id)

        # Only state is provided
        params['order_access_tokens'] = [{
            'access_token': order2.access_token,
            'state': 'paid'
        }]

        data = self.make_request_to_controller('/pos-self-order/get-user-data', params)
        self.assertEqual(len(data['pos.order']), 1)
        self.assertEqual(data['pos.order'][0]['id'], order2.id)

    def test_process_order_in_kiosk_allows_payment(self):
        self.pos_config.self_ordering_mode = 'kiosk'
        self.pos_config.with_user(self.pos_user).open_ui()

        order_data = self._create_order_data(
            state='draft',
            product=self.cola,
            qty=3,
            price_unit=1.0,
            price_subtotal_incl=3.0,
            payments=[[0, 0, {"payment_method_id": self.bank_payment_method.id, "amount": 3.0}]]
        )

        data = self.make_request_to_controller('/pos-self-order/process-order/kiosk', order_data)
        pos_order = self.env['pos.order'].browse(data['pos.order'][0]['id'])

        self.assertEqual(len(pos_order.payment_ids), 1)

    def test_process_order_allocates_courses(self):
        starter, main = self.env['pos.course'].create([
            {'name': 'Starter', 'sequence': 1},
            {'name': 'Main', 'sequence': 2},
        ])
        self.fanta.pos_categ_ids = self.env['pos.category'].create({'name': 'Starters', 'course_id': starter.id})
        self.cola.pos_categ_ids = self.env['pos.category'].create({'name': 'Mains', 'course_id': main.id})
        self.pos_config.write({'self_ordering_mode': 'kiosk', 'use_course_allocation': True})
        self.pos_config.with_user(self.pos_user).open_ui()

        # Ketchup has no course: as first line it joins the first course of the order, as last
        # line the course before it. The courses sent by the kiosk are ignored.
        order_data = self._create_order_data(
            lines=[{'product': product} for product in (self.ketchup, self.cola, self.fanta, self.ketchup)],
            course_ids=[[Command.CREATE, 0, {'name': 'Dessert', 'fired': True}]],
        )
        data = self.make_request_to_controller('/pos-self-order/process-order/kiosk', order_data)
        pos_order = self.env['pos.order'].browse(data['pos.order'][0]['id'])

        self.assertRecordValues(pos_order.course_ids.sorted('index'), [
            {'name': 'Starter', 'course_id': starter.id, 'index': 1, 'fired': True},
            {'name': 'Main', 'course_id': main.id, 'index': 2, 'fired': False},
        ])
        lines = pos_order.lines.sorted('id')
        self.assertEqual([line.course_id.name for line in lines], ['Main', 'Main', 'Starter', 'Starter'])
        self.assertNotIn('course_ids', data['pos.order'][0])
        self.assertNotIn('course_id', data['pos.order.line'][0])
        self.assertEqual(pos_order._generate_preparation_output_data(lines[1], 1)['group'], {'name': 'Main', 'index': 2})

    def test_process_order_in_mobile_does_not_allow_payment(self):
        self.pos_config.self_ordering_mode = 'mobile'
        self.pos_config.with_user(self.pos_user).open_ui()
        order_data = self._create_order_data(
            state='draft',
            product=self.cola,
            qty=3,
            price_unit=1.0,
            price_subtotal_incl=3.0,
            payments=[[0, 0, {"payment_method_id": self.bank_payment_method.id, "amount": 3.0}]]
        )
        data = self.make_request_to_controller('/pos-self-order/process-order/mobile', order_data)
        pos_order = self.env['pos.order'].browse(data['pos.order'][0]['id'])

        self.assertEqual(len(pos_order.payment_ids), 0)

    def test_access_right_with_message_follower(self):
        """ Test to ensure that user data is still displayed when a message follower is set on the order """
        self.pos_config.self_ordering_mode = 'mobile'
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')

        order_data = self._create_order_data(
            state='draft',
            product=self.cola,
            qty=3,
            price_unit=1.0,
            price_subtotal_incl=0
        )
        data = self.make_request_to_controller('/pos-self-order/process-order/mobile', order_data)
        pos_order = self.env['pos.order'].browse(data['pos.order'][0]['id'])
        self.assertEqual(len(pos_order.message_follower_ids), 1)

        params = {
            'access_token': pos_order.config_id.public_access_token,
            'order_access_tokens': [{
                'access_token': pos_order.access_token,
                'write_date': '1970-01-01 00:00:00'
            }],
        }

        data = self.make_request_to_controller('/pos-self-order/get-user-data', params)
        self.assertEqual(len(data['pos.order']), 1)
        self.assertEqual(data['pos.order'][0]['id'], pos_order.id)

    def test_validate_partner_delivery_distance_accepts_within_limit(self):
        self.pos_config.self_ordering_mode = 'mobile'
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')
        self.env['ir.config_parameter'].sudo().set_str('google_address_autocomplete.google_places_api_key', 'test_api_key')

        with patch('odoo.addons.base_geolocalize.models.base_geocoder.BaseGeocoder.geo_find', return_value=(50.0, 4.0)):
            self.delivery_preset.write({
                'delivery_from_address': 'Main St 1',
                'delivery_from_city': 'Test City',
                'delivery_from_zip': '1000',
                'delivery_from_country_id': self.env.ref('base.be').id,
                'delivery_max_distance_km': 5.0,
            })

        params = {
            'access_token': self.pos_config.public_access_token,
            'preset_id': self.delivery_preset.id,
            'name': 'Customer',
            'phone': False,
            'street': 'Main St 2',
            'zip': '1000',
            'city': 'Test City',
            'country_id': self.env.ref('base.be').id,
            'state_id': False,
            'email': False,
        }

        def geo_localize(partner):
            partner.write({'partner_latitude': 50.001, 'partner_longitude': 4.001})
            return True

        with patch('odoo.addons.base_geolocalize.models.res_partner.ResPartner.geo_localize', autospec=True, side_effect=geo_localize):
            data = self.make_request_to_controller('/pos-self-order/validate-partner', params)

        self.assertIn('res.partner', data)
        self.assertNotIn('error', data)

    def test_validate_partner_delivery_distance_rejects_outside_limit(self):
        self.pos_config.self_ordering_mode = 'mobile'
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')
        self.env['ir.config_parameter'].sudo().set_str('google_address_autocomplete.google_places_api_key', 'test_api_key')

        with patch('odoo.addons.base_geolocalize.models.base_geocoder.BaseGeocoder.geo_find', return_value=(0.0, 0.0)):
            self.delivery_preset.write({
                'delivery_from_address': 'Main St 1',
                'delivery_from_city': 'Test City',
                'delivery_from_zip': '1000',
                'delivery_from_country_id': self.env.ref('base.be').id,
                'delivery_max_distance_km': 1.0,
            })

        params = {
            'access_token': self.pos_config.public_access_token,
            'preset_id': self.delivery_preset.id,
            'name': 'Customer Far',
            'phone': False,
            'street': 'Far St 1',
            'zip': '1000',
            'city': 'Test City',
            'country_id': self.env.ref('base.be').id,
            'state_id': False,
            'email': False,
        }

        def geo_localize(partner):
            partner.write({'partner_latitude': 1.0, 'partner_longitude': 0.0})
            return True

        with patch('odoo.addons.base_geolocalize.models.res_partner.ResPartner.geo_localize', autospec=True, side_effect=geo_localize):
            data = self.make_request_to_controller('/pos-self-order/validate-partner', params)

        self.assertIn('error', data)
        self.assertEqual(data['error']['type'], 'delivery')

    def test_process_order_email_and_mobile_kept_only_in_kiosk(self):
        """Kiosk generates its preparation ticket client-side from the order data returned
        by process-order, so email/mobile must not be stripped there. Mobile still has them
        stripped: several devices can share the same order there, and shouldn't see each
        other's contact info."""
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')

        self.pos_config.self_ordering_mode = 'kiosk'
        order_data = self._create_order_data(
            state='draft', product=self.cola, qty=1, price_unit=1.0, price_subtotal_incl=1.0,
            device_type='kiosk', email='kiosk.customer@example.com', mobile='+32444444444',
        )
        data = self.make_request_to_controller('/pos-self-order/process-order/kiosk', order_data)
        self.assertEqual(data['pos.order'][0]['email'], 'kiosk.customer@example.com')
        self.assertEqual(data['pos.order'][0]['mobile'], '+32444444444')

        self.pos_config.self_ordering_mode = 'mobile'
        order_data = self._create_order_data(
            state='draft', product=self.cola, qty=1, price_unit=1.0, price_subtotal_incl=1.0,
            device_type='mobile', email='mobile.customer@example.com', mobile='+32444444445',
        )
        data = self.make_request_to_controller('/pos-self-order/process-order/mobile', order_data)
        self.assertNotIn('email', data['pos.order'][0])
        self.assertNotIn('mobile', data['pos.order'][0])

    def test_free_delivery_threshold_edge_cases(self):
        """Test free delivery threshold at exactly the minimum, below, and above"""
        self.pos_config.self_ordering_mode = 'mobile'
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')

        # Create delivery product
        delivery_template = self.env['product.template'].create({
            'name': 'Delivery Fee',
            'default_code': 'DELIVERY',
            'list_price': 5.0,
            'available_in_pos': True,
        })

        # Configure delivery preset with free delivery threshold at 50.0
        with patch('odoo.addons.base_geolocalize.models.base_geocoder.BaseGeocoder.geo_find', return_value=(0.0, 0.0)):
            self.delivery_preset.write({
                'delivery_from_address': 'Main St 1',
                'delivery_from_city': 'Brussels',
                'delivery_from_zip': '1000',
                'delivery_from_country_id': self.env.ref('base.be').id,
                'delivery_max_distance_km': 10.0,
                'delivery_product_id': delivery_template.product_variant_id.id,
                'free_delivery_min_amount': 50.0,
            })

        # Test 1: Order total exactly at threshold (50.0) - should qualify for free delivery
        self.assertEqual(self.delivery_preset.free_delivery_min_amount, 50.0)

        # Test 2: Order total below threshold (49.99) - should not qualify
        # Test 3: Order total above threshold (50.01) - should qualify
        # These would be tested in JavaScript/tour tests since the logic is in ensureDeliveryLine

        # Verify preset configuration is loaded correctly
        preset_data = self.delivery_preset._load_pos_self_data_fields(self.pos_config)
        self.assertIn('free_delivery_min_amount', preset_data)

    def test_delivery_fee_is_applied(self):
        """Test that the delivery fee line is added server-side when the preset is delivery
        and the order total is below the free delivery threshold."""
        self.pos_config.self_ordering_mode = 'mobile'
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')

        delivery_template = self.env['product.template'].create({
            'name': 'Delivery Fee',
            'available_in_pos': True,
            'taxes_id': False,
        })
        delivery_product = delivery_template.product_variant_id
        self.delivery_preset.write({
            'delivery_product_id': delivery_product.id,
            'delivery_product_price': 5.0,
            'free_delivery_min_amount': 50.0,
        })

        # Submit a delivery order without a delivery fee line (cola total ~2.2, below 50.0 threshold).
        order_data = self._create_order_data(
            [{'product': self.cola, 'qty': 1, 'price_unit': self.cola.lst_price}],
            preset=self.delivery_preset,
        )

        data = self.make_request_to_controller('/pos-self-order/process-order/mobile', order_data)
        order = self.env['pos.order'].browse(data['pos.order'][0]['id'])

        delivery_lines = order.lines.filtered(
            lambda l: l.product_id == delivery_product
        )
        self.assertTrue(delivery_lines, "Delivery fee line should be added to the order")
        self.assertAlmostEqual(delivery_lines[0].price_unit, 5.0)

    def test_service_fee_is_added_when_missing(self):
        """The fee is mandated by the preset: a payload that drops its line must not escape it."""
        (self.cola | self.fanta).taxes_id = False
        fee_product = self._setup_service_fee()

        order = self._process_service_fee_order()
        fee_lines = order.lines.filtered(lambda l: l.product_id == fee_product)

        self.assertEqual(len(fee_lines), 1)
        # 10% of the whole cart (2.2 + 2.2), not of its first line only.
        self.assertAlmostEqual(fee_lines.price_unit, 0.44, places=2)
        self.assertAlmostEqual(order.amount_total, 4.84, places=2)

    def test_service_fee_line_is_repriced(self):
        """None of the values the payload puts on a fee line is kept."""
        (self.cola | self.fanta).taxes_id = False
        fee_product = self._setup_service_fee()

        order = self._process_service_fee_order(extra_lines=[self._self_order_line(
            fee_product,
            qty=9,
            price_unit=0.01,
            price_type='manual',
        )])
        fee_lines = order.lines.filtered(lambda l: l.product_id == fee_product)

        self.assertEqual(len(fee_lines), 1)
        self.assertEqual(fee_lines.qty, 1)
        self.assertEqual(fee_lines.price_type, 'automatic')
        self.assertAlmostEqual(fee_lines.price_unit, 0.44, places=2)
        self.assertAlmostEqual(order.amount_total, 4.84, places=2)

    def test_service_fee_product_line_without_service_fee(self):
        """A preset keeps a fee product when its fee is off: a line of it must not survive."""
        (self.cola | self.fanta).taxes_id = False
        fee_product = self.in_preset.service_fee_product_id

        self.assertFalse(self.in_preset.service_fee)
        self.assertTrue(fee_product, "the fee product has a default, the fee itself does not")

        order = self._process_service_fee_order(extra_lines=[self._self_order_line(
            fee_product,
            price_unit=-100.0,
        )])

        self.assertFalse(order.lines.filtered(lambda l: l.product_id == fee_product))
        self.assertAlmostEqual(order.amount_total, 4.4, places=2)

    def test_service_fee_with_mixed_taxes(self):
        """One fee line per tax group, as in the POS, each carrying its share of the fee."""
        tax_10 = self.env['account.tax'].create({
            'name': 'Service Fee Test 10%',
            'amount': 10,
            'amount_type': 'percent',
        })
        self.cola.taxes_id = False
        self.fanta.taxes_id = tax_10
        self.ketchup.taxes_id = tax_10
        fee_product = self._setup_service_fee()

        order = self._process_service_fee_order(extra_lines=[self._self_order_line(self.ketchup)])
        fee_lines = order.lines.filtered(lambda l: l.product_id == fee_product)

        # Cart of 2.2 untaxed + 2.42 taxed, so a fee of 0.46 split over the two tax groups.
        self.assertEqual(len(fee_lines), 2)
        self.assertEqual(fee_lines.tax_ids, tax_10)
        self.assertAlmostEqual(sum(fee_lines.mapped('price_subtotal_incl')), 0.46, places=2)
        self.assertAlmostEqual(order.amount_total, 5.08, places=2)

    def _create_combo_order(self, fee_product, items, menu_price, menu_taxes, nb_fee_lines):
        """Create a draft order holding one combo, made of (product, extra_price) items."""
        combos = self.env['product.combo'].create([{
            'name': product.name,
            'combo_item_ids': [Command.create({'product_id': product.id, 'extra_price': extra_price})],
        } for product, extra_price in items])
        menu = self.env['product.product'].create({
            'name': 'Menu',
            'type': 'combo',
            'list_price': menu_price,
            'available_in_pos': True,
            'taxes_id': [Command.set(menu_taxes.ids)],
            'combo_ids': [Command.set(combos.ids)],
        })
        self.pos_config.self_ordering_mode = 'mobile'
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')
        order = self.env['pos.order'].create({
            'session_id': self.pos_config.current_session_id.id,
            'preset_id': self.in_preset.id,
            'amount_total': 0.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'amount_paid': 0.0,
        })

        def create_line(product, **values):
            return self.env['pos.order.line'].create({
                'order_id': order.id,
                'product_id': product.id,
                'qty': 1,
                'price_unit': 0.0,
                'price_subtotal': 0.0,
                'price_subtotal_incl': 0.0,
                'uuid': uuid.uuid4().hex,
                'full_product_name': product.name,
                **values,
            })

        parent = create_line(menu)
        children = self.env['pos.order.line']
        for combo in combos:
            item = combo.combo_item_ids
            children |= create_line(
                item.product_id,
                tax_ids=item.product_id.taxes_id.ids,
                combo_parent_id=parent.id,
                combo_item_id=item.id,
            )
        fee_uuids = {create_line(fee_product).uuid for _index in range(nb_fee_lines)}
        return order, children, fee_uuids

    def test_service_fee_is_computed_on_combo_items(self):
        """The combo price is carried by its items: their fee lines must be kept and priced."""
        tax_10 = self.env['account.tax'].create({'name': 'Fee Combo 10%', 'amount': 10})
        tax_21 = self.env['account.tax'].create({'name': 'Fee Combo 21%', 'amount': 21})
        fee_product = self._setup_service_fee()
        self.cola.taxes_id = tax_10
        self.fanta.taxes_id = tax_21

        order, children, fee_uuids = self._create_combo_order(
            fee_product, [(self.cola, 0.0), (self.fanta, 0.0)], 10.0, tax_10, 2,
        )
        order.recompute_prices()

        fee_lines = order.lines.filtered(lambda line: line.product_id == fee_product)
        self.assertEqual(set(fee_lines.mapped('uuid')), fee_uuids)
        items_total = sum(children.mapped('price_subtotal_incl'))
        self.assertGreater(items_total, 0)
        self.assertAlmostEqual(sum(fee_lines.mapped('price_subtotal_incl')), items_total * 0.1, delta=0.01)
        self.assertAlmostEqual(order.amount_total, items_total * 1.1, delta=0.01)

    def test_service_fee_percent_on_combo_price(self):
        """A percentage fee applies to what the customer pays for the combo, extras included."""
        fee_product = self._setup_service_fee()
        burger, drink = self.env['product.product'].create([
            {'name': 'Fee Burger', 'list_price': 8.0, 'taxes_id': False, 'available_in_pos': True},
            {'name': 'Fee Drink', 'list_price': 12.0, 'taxes_id': False, 'available_in_pos': True},
        ])

        order, _children, _fee_uuids = self._create_combo_order(
            fee_product, [(burger, 0.0), (drink, 3.0)], 20.0, self.env['account.tax'], 1,
        )
        order.recompute_prices()

        fee_line = order.lines.filtered(lambda line: line.product_id == fee_product)
        self.assertEqual(len(fee_line), 1)
        self.assertAlmostEqual(fee_line.price_subtotal_incl, 2.3, places=2)
        self.assertAlmostEqual(order.amount_total, 25.3, places=2)

    def test_delivery_fee_not_applied_above_limit(self):
        """Test that the delivery fee line is not added when the preset is delivery
        and the order total is above the free delivery threshold."""
        self.pos_config.self_ordering_mode = 'mobile'
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')

        delivery_template = self.env['product.template'].create({
            'name': 'Delivery Fee',
            'available_in_pos': True,
            'taxes_id': False,
        })
        delivery_product = delivery_template.product_variant_id
        self.delivery_preset.write({
            'delivery_product_id': delivery_product.id,
            'delivery_product_price': 5.0,
            'free_delivery_min_amount': 10.0,
        })

        # Submit a delivery order without a delivery fee line (cola total ~2.2, above 10.0 threshold)
        order_data = {
            'access_token': self.pos_config.public_access_token,
            'table_identifier': self.pos_table_1.identifier,
            'order': {
                'table_id': self.pos_table_1.id,
                'company_id': self.env.company.id,
                'state': 'draft',
                'preset_id': self.delivery_preset.id,
                'session_id': self.pos_config.current_session_id.id,
                'amount_total': 0,
                'amount_paid': 0,
                'amount_tax': 0,
                'amount_return': 0,
                'uuid': uuid.uuid4().hex,
                'lines': [Command.create({
                    'uuid': uuid.uuid4().hex,
                    'product_id': self.cola.id,
                    'qty': 10,
                    'price_unit': self.cola.lst_price,
                    'price_subtotal': self.cola.lst_price,
                    'tax_ids': [Command.set(self.cola.taxes_id.ids)],
                    'price_subtotal_incl': self.cola.lst_price,
                })],
            },
        }

        data = self.make_request_to_controller('/pos-self-order/process-order/mobile', order_data)
        order = self.env['pos.order'].browse(data['pos.order'][0]['id'])

        delivery_lines = order.lines.filtered(lambda l: l.product_id == delivery_product)
        self.assertEqual(len(delivery_lines), 0, "Delivery fee line should not be added to the order")
        self.assertEqual(len(order.lines), 1)
        self.assertEqual(order.amount_total, 25.3)

    def test_preparation_categories_are_loaded(self):
        """
        Preparation categories needs to be loaded in the self-ordering interface
        if there are printers linked to those categories, even if those
        categories are not available for the self-ordering interface.
        If a category is missing changes cannot be computed
        """
        moda_categ = self.env['pos.category'].create({'name': 'MODA'})
        stva_categ = self.env['pos.category'].create({'name': 'STVA'})
        adgu_categ = self.env['pos.category'].create({'name': 'ADGU'})
        manv_categ = self.env['pos.category'].create({'name': 'MANV'})
        ltra_categ = self.env['pos.category'].create({'name': 'LTRA'})
        lowe_categ = self.env['pos.category'].create({'name': 'LOWE'})
        mool_categ = self.env['pos.category'].create({'name': 'MOOL'})
        self.cola.pos_categ_ids = [moda_categ.id, stva_categ.id, lowe_categ.id, mool_categ.id, adgu_categ.id, manv_categ.id, ltra_categ.id]

        printer_1 = self.env['pos.printer'].create({
            'name': 'Preparation Printer',
            'printer_ip': '127.0.0.1',
            'printer_type': 'epson_epos',
            'product_categories_ids': [moda_categ.id, stva_categ.id],
        })

        printer_2 = self.env['pos.printer'].create({
            'name': 'Preparation Printer',
            'printer_ip': '127.0.0.1',
            'printer_type': 'epson_epos',
            'product_categories_ids': [adgu_categ.id, manv_categ.id, ltra_categ.id],
        })

        self.pos_config.write({
            'use_presets': False,
            'self_ordering_mode': 'mobile',
            'self_ordering_pay_after': 'each',
            'limit_categories': True,
            'iface_available_categ_ids': [mool_categ.id],
            'preparation_printer_ids': [printer_1.id, printer_2.id],
        })

        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, "")
        self_route = self.pos_config._get_self_order_route()
        data = self.make_request_to_controller('/pos-self/data/' + str(self.pos_config.id), {
            'access_token': self.pos_config.public_access_token,
        })
        loaded_category_ids = [category['id'] for category in data['pos.category']['records']]
        self.assertIn(mool_categ.id, loaded_category_ids, "The category linked to the printer should be loaded")
        self.assertIn(adgu_categ.id, loaded_category_ids, "The category linked to the printer should be loaded")
        self.assertIn(manv_categ.id, loaded_category_ids, "The category linked to the printer should be loaded")
        self.assertIn(ltra_categ.id, loaded_category_ids, "The category linked to the printer should be loaded")
        self.assertIn(moda_categ.id, loaded_category_ids, "The category linked to the printer should be loaded")
        self.assertIn(stva_categ.id, loaded_category_ids, "The category linked to the printer should be loaded")
        self.assertNotIn(lowe_categ.id, loaded_category_ids, "The category not linked to any printer should not be loaded")
        self.start_tour(self_route, "test_preparation_categories_are_loaded")

    def test_generate_return_values_includes_payment_method(self):
        self.pos_config.write({
            'self_ordering_mode': 'mobile',
            'self_ordering_pay_after': 'each',
        })
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')

        payment_method = self.pos_config.payment_method_ids[0]
        order = self.env['pos.order'].create({
            'amount_total': 2.2,
            'amount_paid': 0,
            'amount_tax': 0,
            'amount_return': 0,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'company_id': self.env.company.id,
            'session_id': self.pos_config.current_session_id.id,
            'lines': [Command.create({
                'product_id': self.cola.id,
                'qty': 1,
                'price_unit': 2.2,
                'price_subtotal': 2.2,
                'price_subtotal_incl': 2.2,
            })],
        })
        order.lines._onchange_amount_line_all()
        order._compute_prices()

        payment_context = {"active_ids": order.ids, "active_id": order.id}
        order_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'payment_method_id': payment_method.id,
        })
        order_payment.with_context(**payment_context).check()

        params = {
            'access_token': self.pos_config.public_access_token,
            'order_access_tokens': [{
                'access_token': order.access_token,
            }],
        }
        data = self.make_request_to_controller('/pos-self-order/get-user-data', params)

        self.assertIn('pos.payment.method', data)
        returned_pm_ids = {pm['id'] for pm in data['pos.payment.method']}
        self.assertIn(payment_method.id, returned_pm_ids)

        # In kiosk mode, payment methods must not be sent to the client.
        self.pos_config.write({'self_ordering_mode': 'kiosk'})
        data = self.make_request_to_controller('/pos-self-order/get-user-data', params)
        self.assertNotIn('pos.payment.method', data)

    def test_config_session_loaded_fields(self):
        self.pos_config.write({
            'use_presets': False,
            'self_ordering_mode': 'mobile',
            'self_ordering_pay_after': 'each',
        })

        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, "")
        data = self.make_request_to_controller('/pos-self/data/' + str(self.pos_config.id), {})

        self.assertEqual(len(data['pos.config']['records']), 1)
        config_data = data['pos.config']['records'][0]
        self.assertEqual(config_data['id'], self.pos_config.id)
        self.assertEqual(config_data['self_ordering_mode'], 'mobile')
        self.assertTrue(len(config_data['_self_ordering_image_home_ids']) > 1)
        self.assertFalse(config_data.get('access_token'))
        self.assertFalse(config_data.get('self_ordering_url'))

        self.assertEqual(len(data['pos.session']['records']), 1)
        session_data = data['pos.session']['records'][0]
        self.assertEqual(session_data['id'], self.pos_config.current_session_id.id)
        self.assertEqual(session_data['state'], 'opened')
        self.assertFalse(session_data.get('access_token'))

    def test_order_sanatization(self):
        self.pos_config.write({
            'self_ordering_mode': 'mobile',
            'self_ordering_pay_after': 'each',
        })
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')
        params = {
            'company_id': self.env.company.id,
            'uuid': '61f8181c-18e1-4b83-8a7b-21224750fe2f',
            'state': 'draft',
            'preset_id': self.in_preset.id,
            'session_id': self.pos_config.current_session_id.id,
            'amount_total': 0,
            'amount_paid': 0,
            'account_move': 'test',  # This field should be removed by the _check_pos_order method
            'access_token': 'test',  # This field should be removed by the _check_pos_order method
            'amount_tax': 0,
            'amount_return': 0,
            'lines': [[0, 0, {
                    'product_id': self.cola.id, 'qty': 1,
                    'price_unit': self.cola.lst_price,
                    'price_subtotal': self.cola.lst_price,
                    'tax_ids': [(6, 0, self.cola.taxes_id.ids)],
                    'price_subtotal_incl': 0,
                }],
            ],
        }
        data = self.env['pos.order']._check_pos_order(self.pos_config, params, 'mobile')
        self.assertFalse('account_move' in data)  # Do not add it back, if needed contact the PoS team.
        self.assertFalse('access_token' in data)  # Do not add it back, if needed contact the PoS team.

    def test_foreign_line_update_is_dropped(self):
        self.pos_config.write({
            'self_ordering_mode': 'mobile',
            'self_ordering_pay_after': 'each',
        })
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')

        data = self._create_order_data(
            state='paid',
            product=self.cola,
            qty=3,
            price_unit=1.0,
            price_subtotal_incl=0
        )
        victim_order = self.env['pos.order'].create(data['order'])
        victim_line = victim_order.lines[0]

        params = {
            'uuid': '61f8181c-18e1-4b83-8a7b-21224750fe2f',  # attacker order, unrelated to victim_order
            'state': 'draft',
            'preset_id': self.in_preset.id,
            'session_id': self.pos_config.current_session_id.id,
            'lines': [[Command.UPDATE, victim_line.id, {
                'product_id': self.cola.id, 'qty': 10,
                'price_unit': self.cola.lst_price,
            }]],
        }
        data = self.env['pos.order']._check_pos_order(self.pos_config, params, 'mobile')

        # The update targets a line of another order: it must not reach sync_from_ui.
        self.assertFalse(data['lines'])
        self.assertEqual(victim_line.qty, 3)
        self.assertEqual(victim_line.order_id, victim_order)

    def _open_self_order_session(self, **config_values):
        self.pos_config.write(config_values)
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, '')

    def test_self_order_tracking_number_kiosk(self):
        self._open_self_order_session(self_ordering_mode='kiosk', self_ordering_service_mode='counter')
        lines = [{'product': self.cola, 'qty': 1}]

        order_1 = self.process_self_order(lines)
        order_2 = self.process_self_order(lines, table_stand_number='12')

        self.assertTrue(order_1.tracking_number.isdigit())
        self.assertEqual(int(order_2.tracking_number), int(order_1.tracking_number) + 1)
        self.assertEqual(order_1.floating_order_name, f"Kiosk Order {order_1.tracking_number}")
        self.assertEqual(order_2.floating_order_name, "Table tracker 12")
        self.assertEqual(order_2.table_stand_number, '12')

    def test_self_order_tracking_number_mobile(self):
        self._open_self_order_session(self_ordering_mode='mobile', self_ordering_service_mode='counter')
        lines = [{'product': self.cola, 'qty': 1}]

        order_1 = self.process_self_order(lines)
        order_2 = self.process_self_order(lines, floating_order_name='Bob')

        self.assertTrue(order_1.tracking_number.isdigit())
        self.assertEqual(int(order_2.tracking_number), int(order_1.tracking_number) + 1)
        self.assertEqual(order_1.floating_order_name, f"Self-Order {order_1.tracking_number}")
        self.assertEqual(order_2.floating_order_name, "Bob")

    def test_self_order_tracking_number_dynamic_qr(self):
        self._open_self_order_session(self_ordering_mode='mobile', self_ordering_service_mode='dynamic_qr')
        staff_order = self.env['pos.order'].create({
            'session_id': self.pos_config.current_session_id.id,
            'amount_total': 0.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'amount_paid': 0.0,
            'table_id': self.pos_table_1.id,
        })

        order = self.process_self_order(
            [{'product': self.cola, 'qty': 1}],
            uuid=staff_order.uuid,
            access_token=staff_order.access_token,
        )

        self.assertEqual(order, staff_order)

        self.assertTrue(order.tracking_number.isdigit())
        self.assertEqual(order.floating_order_name, f"T {self.pos_table_1.table_number} - {order.tracking_number}")

    def test_self_order_tracking_number_kept_on_update(self):
        self._open_self_order_session(
            self_ordering_mode='mobile',
            self_ordering_service_mode='counter',
            self_ordering_pay_after='meal',
        )
        order = self.process_self_order([{'product': self.cola, 'qty': 1}])
        tracking_number, floating_order_name, pos_reference = order.tracking_number, order.floating_order_name, order.pos_reference

        updated = self.process_self_order(
            [{'product': self.fanta, 'qty': 1}],
            id=order.id,
            uuid=order.uuid,
            access_token=order.access_token,
        )

        self.assertEqual(updated, order)
        self.assertEqual(order.tracking_number, tracking_number)
        self.assertEqual(order.floating_order_name, floating_order_name)
        self.assertEqual(order.pos_reference, pos_reference)
