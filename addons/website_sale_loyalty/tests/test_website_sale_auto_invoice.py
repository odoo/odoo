# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged("post_install", "-at_install")
class TestWebsiteSaleAutoInvoice(WebsiteSaleCommon):
    _test_user_groups = (
        "base.group_user",
        "product.group_product_manager",
        "sales_team.group_sale_manager",  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = "Test Sales & Product Manager"

    def test_automatic_invoice_on_zero_amount(self):
        # Set automatic invoice
        self.env.company.sudo().sale_automatic_invoice = True

        # Set a website-specific invoice template
        template = (
            self
            .env["mail.template"]
            .sudo()
            .create({
                "name": "Website Zero-Total Invoice",
                "model_id": self.env.ref("account.model_account_move").id,
            })
        )
        self.website.sudo().invoice_mail_template_id = template

        Controller = WebsiteSale()

        # Create a discount code
        program = (
            self
            .env["loyalty.program"]
            .sudo()
            .create({
                "name": "100discount",
                "program_type": "promo_code",
                "rule_ids": [Command.create({"code": "100code", "minimum_amount": 0})],
                "reward_ids": [Command.create({"discount": 100})],
            })
        )

        self.cart._set_delivery_method(self.free_delivery)
        self.cart.partner_id.write(self.dummy_partner_address_values)

        # Apply discount
        self.cart._try_apply_code("100code")
        self.cart._apply_program_reward(program.reward_ids, program.coupon_ids)

        AccountMoveSend = self.env.registry["account.move.send"]
        with (
            patch.object(
                AccountMoveSend,
                "_generate_and_send_invoices_post_commit",
                autospec=True,
                side_effect=AccountMoveSend._generate_and_send_invoices_post_commit,
            ) as send_mock,
            self.mock_request(sale_order_id=self.cart.id, path="/shop/payment/validate"),
        ):
            Controller.shop_payment_validate()

        self.assertTrue(
            self.cart.invoice_ids, "Invoices should be generated for orders with zero total amount"
        )
        send_mock.assert_called_once()
        self.assertEqual(send_mock.call_args.kwargs["mail_template"], template)
