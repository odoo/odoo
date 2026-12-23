# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import Form, HttpCase, tagged

from odoo.addons.delivery.tests.common import DeliveryCommon


@tagged("post_install", "-at_install")
class TestChooseDeliveryCarrier(DeliveryCommon, HttpCase):
    _test_user_groups = ("product.group_product_manager", "sales_team.group_sale_salesman")

    _test_user_name = "Test Sales & Product Manager"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls._enable_uom()

        cls.env.company.country_id = cls.env.ref("base.us").id

        cls.product.weight = 1.0
        cls.product_delivery_normal = cls._prepare_carrier_product(
            name="Normal Delivery Charges", list_price=10.0
        )
        cls.normal_delivery = cls._prepare_carrier(
            product=cls.product_delivery_normal,
            name="Normal Delivery Charges",
            delivery_type="in_house",
            fixed_price=10.0,
        )
        cls.weight_delivery = cls._prepare_carrier(
            product=cls._prepare_carrier_product(name="Delivery by Weight"),
            name="Delivery by Weight",
            delivery_type="in_house",
            price_rule_ids=[
                Command.create({
                    "variable": "weight",
                    "operator": ">=",
                    "max_value": 0,
                    "list_base_price": 0,
                    "list_price": 2,
                    "variable_factor": "weight",
                })
            ],
        )

    def _open_wizard(self, carrier):
        action = self.sale_order.action_open_delivery_wizard()
        wizard_form = Form(self.env[action["res_model"]].with_context(action["context"]))
        wizard_form.carrier_id = carrier
        return wizard_form.save()

    def test_selecting_carrier_after_loading_rates_reuses_cached_rate(self):
        wizard = self._open_wizard(self.normal_delivery)
        for carrier in wizard.available_carrier_ids:
            wizard.load_carrier_rate(carrier.id)

        DeliveryCarrier = self.registry["delivery.carrier"]
        with (
            patch.object(
                DeliveryCarrier,
                "rate_shipment",
                autospec=True,
                side_effect=DeliveryCarrier.rate_shipment,
            ) as rate_shipment_mock,
            Form(wizard) as wizard_form,
        ):
            wizard_form.carrier_id = self.weight_delivery
        self.assertEqual(rate_shipment_mock.call_count, 0)

    def test_weight_change_ignores_rate_cached_for_previous_weight(self):
        wizard = self._open_wizard(self.weight_delivery)
        wizard.load_carrier_rate(self.weight_delivery.id)

        with Form(wizard) as wizard_form:
            wizard_form.total_weight = 15.0
            self.assertEqual(wizard_form.display_price, 30.0)

    def test_selecting_carrier_with_failed_rate_raises_error(self):
        wizard = self._open_wizard(self.normal_delivery)
        with patch.object(
            self.registry["delivery.carrier"],
            "rate_shipment",
            return_value={
                "success": False,
                "price": 0.0,
                "error_message": "The carrier service is unreachable.",
                "warning_message": False,
            },
        ):
            wizard.load_carrier_rate(self.weight_delivery.id)

        wizard_form = Form(wizard)
        with self.assertRaises(UserError):
            wizard_form.carrier_id = self.weight_delivery

    def test_get_all_rates(self):
        self.start_tour(f"/odoo/sales/{self.sale_order.id}", "test_get_all_rates", login="admin")

        line = self.sale_order.order_line.filtered("is_delivery")
        self.assertEqual(len(line), 1, "Delivery cost is not Added")
