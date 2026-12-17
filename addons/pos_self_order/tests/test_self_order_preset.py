import json
from datetime import timedelta

import odoo.tests
from odoo import fields
from odoo.tools import mute_logger
from odoo.addons.google_address_autocomplete.controllers.google_address_autocomplete import AutoCompleteController
from unittest.mock import patch
from odoo.addons.pos_self_order.tests.self_order_common_test import SelfOrderCommonTest


@odoo.tests.tagged('post_install', '-at_install')
class TestSelfOrderPreset(SelfOrderCommonTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.country_id = cls.env.ref('base.be')
        # Set up Google Places API key for address autocomplete tests
        cls.env["ir.config_parameter"].sudo().set_str(
            "google_address_autocomplete.google_places_api_key",
            "test_api_key_for_autocomplete"
        )
        cls.preset_dine_in = cls.env['pos.preset'].create({
            'name': 'Dine in',
            'available_in_self': True,
            'service_at': 'table',
        })
        cls.preset_takeaway = cls.env['pos.preset'].create({
            'name': 'Takeaway',
            'available_in_self': True,
            'service_at': 'counter',
            'identification': 'name',
        })
        cls.preset_delivery = cls.env['pos.preset'].create({
            'name': 'Delivery',
            'available_in_self': True,
            'service_at': 'delivery',
            'identification': 'address',
        })
        cls.pos_config.write({
            'self_ordering_mode': 'mobile',
            'use_presets': True,
            'default_preset_id': cls.preset_dine_in.id,
            'available_preset_ids': [(6, 0, [cls.preset_takeaway.id, cls.preset_delivery.id])],
        })

    def test_preset_takeaway_tour(self):
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, "")
        order = self.process_self_order(
            [{'product': self.cola, 'qty': 1, 'price_unit': self.cola.lst_price}],
            preset=self.preset_takeaway,
            floating_order_name='Dr Dre',
        )
        self.assertEqual("Dr Dre", order.floating_order_name)

    def test_preset_delivery_tour(self):
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, "")
        self_route = self.pos_config._get_self_order_route()

        with patch(
            "odoo.addons.pos_self_order.controllers.orders.PosSelfOrderController._check_delivery_address_for_partner",
            side_effect=[
                None,  # First call: address is valid
                {"type": "delivery", "message": "Delivery isn\u2019t available for this address."},  # Second call: too far
            ],
        ), patch.object(
            AutoCompleteController,
            '_perform_place_search',
            return_value={
                "results": [
                    {
                        "formatted_address": "Rue du Bronx 90, 9999 New York",
                        "google_place_id": "test_place_id",
                    }
                ],
                "session_id": "test_session",
            },
        ), patch.object(
            AutoCompleteController,
            '_perform_complete_place_search',
            return_value={
                "street": "Rue du Bronx",
                "number": "90",
                "formatted_street_number": "Rue du Bronx 90",
                "zip": "9999",
                "city": "New York",
                "country": [self.env.ref("base.be").id, "Belgium"],
                "state": False,
            },
        ):
            self.start_tour(self_route, "self_order_preset_delivery_tour")

        last_order = self.env["pos.order"].search([], limit=1, order="id desc")
        self.assertEqual(last_order.partner_id.name, 'Dr Dre')
        self.assertEqual(last_order.partner_id.email, 'dre@dr.com')
        self.assertEqual(last_order.partner_id.street, 'Rue du Bronx 90, 9999 New York')
        self.assertEqual(last_order.partner_id.zip, '9999')
        self.assertEqual(last_order.partner_id.city, 'New York')
        self.assertEqual(last_order.partner_id.phone, '+32490904390')

    def test_preset_with_slot_tour(self):
        resource_calendar = self.env['resource.calendar'].create({
            'name': 'Takeaway',
            'attendance_ids': [(0, 0, {
                'dayofweek': str(day),
                'hour_from': 0,
                'hour_to': 24,
            }) for day in range(0, 6)],
        })
        self.preset_takeaway.write({
            'use_timing': True,
            'resource_calendar_id': resource_calendar,
            'interval_time': 20,
        })
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, "")
        self_route = self.pos_config._get_self_order_route()
        self.start_tour(self_route, "self_order_preset_slot_tour")
        last_order = self.env["pos.order"].search([], limit=1, order="id desc")
        self.assertEqual(last_order.floating_order_name, 'Dr Dre')
        self.assertNotEqual(last_order.preset_time, False)
<<<<<<< 7570445491ed0639c95754a48e3dda78bd65d49b
||||||| 98780068d87f417aac5ec3519b840cf8d09e908a
        self.assertEqual(last_order.partner_id.state_id.id, florida_state.id)
=======
        self.assertEqual(last_order.partner_id.state_id.id, florida_state.id)

    def test_kiosk_full_timing_slot_refused(self):
        """ A kiosk order is refused when sent on a slot already full with other orders. """
        self.preset_takeaway.write({'use_timing': True, 'slots_per_interval': 1})
        self.pos_config.self_ordering_mode = 'kiosk'
        self.pos_config.with_user(self.pos_user).open_ui()
        preset_time = fields.Datetime.to_string(fields.Datetime.now().replace(second=0, microsecond=0) + timedelta(days=1))
        line = {'product': self.cola, 'qty': 1, 'price_unit': self.cola.lst_price}

        first_order = self.process_self_order([line], preset=self.preset_takeaway, device_type='kiosk', preset_time=preset_time)
        self.assertEqual(fields.Datetime.to_string(first_order.preset_time), preset_time)

        order_data = self._create_order_data([line], preset=self.preset_takeaway, device_type='kiosk', preset_time=preset_time)
        with mute_logger('odoo.http'):
            response = self.url_open(
                '/pos-self-order/process-order/kiosk',
                json.dumps({'jsonrpc': '2.0', 'params': order_data}),
                method='POST',
                headers={'Content-Type': 'application/json'},
            ).json()
        self.assertEqual(response['error']['data']['name'], 'odoo.exceptions.UserError')
        self.assertIn('Full capacity reached', response['error']['data']['message'])
        self.assertFalse(self.env['pos.order'].search_count([('uuid', '=', order_data['order']['uuid'])]))

    def test_kiosk_order_keeps_held_slot_when_sent_again(self):
        """ A kiosk order sent again on the slot it already holds is accepted, even if the slot was overfilled since. """
        self.preset_takeaway.write({'use_timing': True, 'slots_per_interval': 2})
        self.pos_config.self_ordering_mode = 'kiosk'
        self.pos_config.with_user(self.pos_user).open_ui()
        preset_time = fields.Datetime.to_string(fields.Datetime.now().replace(second=0, microsecond=0) + timedelta(days=1))
        line = {'product': self.cola, 'qty': 1, 'price_unit': self.cola.lst_price}

        first_order = self.process_self_order([line], preset=self.preset_takeaway, device_type='kiosk', preset_time=preset_time)
        self.process_self_order([line], preset=self.preset_takeaway, device_type='kiosk', preset_time=preset_time)
        # The slot is now overfilled with 2 orders for 1 place
        self.preset_takeaway.slots_per_interval = 1

        order_data = self._create_order_data(
            [line], preset=self.preset_takeaway, device_type='kiosk', preset_time=preset_time,
            id=first_order.id, uuid=first_order.uuid,
        )
        data = self.make_request_to_controller('/pos-self-order/process-order/kiosk', order_data)
        self.assertTrue(data, "The order sent again on its own slot must be accepted")
        self.assertEqual(data['pos.order'][0]['id'], first_order.id)
>>>>>>> 835726953a30b8e77523dc56e8b766011ddb9e2b
