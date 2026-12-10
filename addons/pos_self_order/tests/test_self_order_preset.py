from datetime import date, datetime, time, timedelta

import odoo.tests
from odoo import fields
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

    def test_slot_time_off(self):
        resource_calendar = self.env['resource.calendar'].create({'name': 'Takeaway'})
        self.preset_takeaway.write({
            'use_timing': True,
            'resource_calendar_id': resource_calendar.id,
        })
        employee = self.env['resource.resource'].create({
            'name': 'Employee',
            'calendar_id': resource_calendar.id,
        })
        tomorrow = datetime.combine(date.today() + timedelta(days=1), time())

        def interval(hour_from, hour_to):
            return (
                fields.Datetime.to_string(tomorrow.replace(hour=hour_from)),
                fields.Datetime.to_string(tomorrow.replace(hour=hour_to)),
            )

        self.env['resource.calendar.leaves'].create([
            {'name': 'Time Off', 'date_from': date_from, 'date_to': date_to, **vals}
            for (date_from, date_to), vals in [
                (interval(10, 12), {'calendar_id': resource_calendar.id}),
                (interval(14, 15), {}),
                (interval(16, 18), {'resource_id': employee.id}),
                (interval(18, 19), {'calendar_id': resource_calendar.id, 'count_as': 'working_time'}),
            ]
        ])

        leaves = self.preset_takeaway.get_available_slots()['leaves_utc']
        self.assertIn(interval(10, 12), leaves, "The calendar's time off should block the slots")
        self.assertIn(interval(14, 15), leaves, "Public holidays should block the slots")
        self.assertNotIn(interval(16, 18), leaves, "An employee's time off should not block the slots")
        self.assertNotIn(interval(18, 19), leaves, "Only time off entries should block the slots")
