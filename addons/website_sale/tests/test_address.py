# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from unittest.mock import patch

from werkzeug.exceptions import Forbidden

from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.addons.website_sale.models.website import CART_SESSION_CACHE_KEY
from odoo.addons.website_sale.tests.common import MockRequest, WebsiteSaleCommon


@tagged("post_install", "-at_install")
class TestCheckoutAddress(WebsiteSaleCommon):
    """Test the address management part of the checkout process:
    * address creation (/shop/address)
    * address update (/shop/address)
    * address choice (/shop/checkout).
    """

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.country_id = cls.country_be.id
        cls.user_portal = cls._create_new_portal_user()
        cls.user_internal = cls._create_new_internal_user()
        cls.user_internal.partner_id.company_id = cls.env.company

    def setUp(self):
        super().setUp()
        self.WebsiteSaleController = WebsiteSale()
        self.default_address_values = {
            "name": "a res.partner address",
            "email": "email@email.email",
            "street": "ooo",
            "city": "ooo",
            "zip": "1200",
            "country_id": self.country_id,
            "phone": "+333333333333333",
            "address_type": "delivery",
        }
        self.default_billing_address_values = dict(
            self.default_address_values, address_type="billing"
        )

    def _get_last_address(self, partner):  # noqa: PLR6301
        """Retrieve the last created address (shipping or billing)."""
        return partner.child_ids.sorted("id", reverse=True)[0]

    # TEST WEBSITE
    def test_01_create_shipping_address_specific_user_account(self):
        """Ensure `website_id` is correctly set (specific_user_account)."""
        p = self.env.user.partner_id
        p.active = True
        so = self._create_so(partner_id=p.id)

        with self.mock_request(sale_order_id=so.id) as req:
            req.httprequest.method = "POST"
            self.WebsiteSaleController.shop_address_submit(**self.default_address_values)
            self.assertFalse(
                self._get_last_address(p).website_id,
                "New shipping address should not have a website set on it"
                " (no specific_user_account).",
            )

            self.website.specific_user_account = True

            self.WebsiteSaleController.shop_address_submit(**self.default_address_values)
            self.assertEqual(
                self._get_last_address(p).website_id,
                self.website,
                "New shipping address should have a website set on it (specific_user_account).",
            )

    # TEST COMPANY
    def _set_up_multicompany_env(self):
        """Have 2 companies A & B.
        Have 1 website 1 which company is B.
        Have admin on company A.
        """
        self.company_a, self.company_b, self.company_c = (
            self
            .env["res.company"]
            .sudo()
            .create([{"name": "Company A"}, {"name": "Company B"}, {"name": "Company C"}])
        )
        self.env.user.sudo().company_ids |= self.company_a | self.company_b
        # sudo: assigning the website's company recomputes res.company.website_id
        # (res_company._compute_website_id writes res.company), which the restricted
        # test_user cannot modify — this is master-data setup.
        self.website.sudo().company_id = self.company_b
        self.env.user.sudo().company_id = self.company_a

        self.demo_user = self.user_internal
        self.demo_user.sudo().company_ids += self.company_b
        self.demo_user.sudo().company_id = self.company_b
        self.demo_partner = self.demo_user.partner_id

        self.portal_user = self.user_portal
        self.portal_partner = self.portal_user.partner_id

    def test_02_demo_address_and_company(self):
        """This test ensure that the company_id of the address (partner) is
        correctly set and also, is not wrongly changed.
        eg: new shipping should use the company of the website and not the
            one from the admin, and editing a billing should not change its
            company.
        """
        self._set_up_multicompany_env()
        so = self._create_so(partner_id=self.demo_partner.id)

        with self.mock_request(user=self.demo_user, sale_order_id=so.id) as req:
            req.httprequest.method = "POST"

            # 1. Logged in user, new shipping
            self.WebsiteSaleController.shop_address_submit(**self.default_address_values)
            new_shipping = self._get_last_address(self.demo_partner)
            self.assertTrue(
                new_shipping.company_id != self.env.user.company_id,
                "Logged in user new shipping should not get the company of the sudo() neither"
                " the one from it's partner..",
            )
            self.assertEqual(
                new_shipping.company_id, self.website.company_id, ".. but the one from the website."
            )

            # 2. Logged in user/internal user, should not edit name or email address of billing
            self.default_address_values["partner_id"] = self.demo_partner.id
            self.WebsiteSaleController.shop_address_submit(**self.default_billing_address_values)
            self.assertEqual(
                self.demo_partner.company_id,
                self.company_b,
                "Logged in user edited billing (the partner itself) shouldn't modify its company.",
            )
            self.assertNotEqual(
                self.demo_partner.name,
                self.default_address_values["name"],
                "Employee cannot change their name during the checkout process.",
            )
            self.assertNotEqual(
                self.demo_partner.email,
                self.default_address_values["email"],
                "Employee cannot change their email during the checkout process.",
            )

    def test_03_public_user_address_and_company(self):
        """Same as test_02 but with public user."""
        self._set_up_multicompany_env()
        so = self._create_so(partner_id=self.website.user_id.partner_id.id)

        with self.mock_request(sale_order_id=so.id) as req:
            req.httprequest.method = "POST"

            # 1. Public user, new billing
            self.default_address_values["partner_id"] = -1
            self.WebsiteSaleController.shop_address_submit(**self.default_address_values)
            new_partner = so.partner_id
            self.assertNotEqual(
                new_partner,
                self.website.user_id.partner_id,
                "New billing should have created a new partner and assign it on the SO",
            )
            self.assertEqual(
                new_partner.company_id,
                self.website.company_id,
                "The new partner should get the company of the website",
            )

            # 2. Public user, edit billing
            self.default_address_values["partner_id"] = new_partner.id
            self.WebsiteSaleController.shop_address_submit(**self.default_billing_address_values)
            self.assertEqual(
                new_partner.company_id,
                self.website.company_id,
                "Public user edited billing (the partner itself) shouldn't modify its company.",
            )

    def test_public_user_new_address_does_not_notify_salesperson(self):
        """The website salesperson is set on the new partner without being notified."""
        self.website.salesperson_id = self.user_internal
        so = self._create_so(partner_id=self.public_partner.id)

        with self.mock_request(sale_order_id=so.id) as req:
            req.httprequest.method = "POST"
            self.WebsiteSaleController.shop_address_submit(**self.default_address_values)

        self.assertEqual(so.partner_id.user_id, self.user_internal)
        self.assertFalse(
            self.env["mail.message"].search([
                ("model", "=", "res.partner"),
                ("res_id", "=", so.partner_id.id),
                ("message_type", "=", "user_notification"),
            ])
        )

    def test_03_carrier_rate_on_shipping_address_change(self):
        """Test that when a shipping address is changed the price of delivery is recalculated
        and updated on the order.
        """
        shipping_partner = self.env["res.partner"].create({
            "name": "dummy",
            "parent_id": self.partner.id,
            "type": "delivery",
        })
        self.cart.write({"carrier_id": self.carrier.id, "partner_shipping_id": shipping_partner.id})
        with (
            self.mock_request(sale_order_id=self.cart.id),
            patch(
                "odoo.addons.delivery.models.delivery_carrier.DeliveryCarrier.rate_shipment",
                return_value={
                    "success": True,
                    "price": 10,
                    "carrier_price": 10,
                    "warning_message": "",
                },
            ) as rate_shipment_mock,
        ):
            # Change a shipping address of the order in the checkout.
            shipping_partner2 = shipping_partner.copy()
            self.WebsiteSaleController.shop_update_address(
                partner_id=shipping_partner2.id, address_type="delivery"
            )
            self.assertGreaterEqual(
                rate_shipment_mock.call_count,
                1,
                msg="The carrier rate must be recalculated when shipping address is changed.",
            )
            self.assertEqual(
                self.cart.order_line.filtered("is_delivery")[0].price_unit,
                10,
                msg="The recalculated delivery price must be updated on the order.",
            )

    def test_04_apply_empty_pl(self):
        """Ensure empty pl code reset the applied pl."""
        self.pricelist = self._enable_pricelists()
        so = self._create_so(partner_id=self.public_partner.id)
        eur_pl = self.env["product.pricelist"].create({
            "name": "EUR_test",
            "website_id": self.website.id,
            "code": "EUR_test",
        })

        with self.mock_request(sale_order_id=so.id):
            self.WebsiteSaleController.apply_code("EUR_test")
            self.assertEqual(so.pricelist_id, eur_pl, "Ensure EUR_test is applied")

            self.WebsiteSaleController.apply_code("")
            self.assertNotEqual(
                so.pricelist_id, eur_pl, "Pricelist should be removed when sending an empty pl code"
            )

    def test_04_pl_reset_on_login(self):
        """Check that after login, the SO pricelist is correctly recomputed."""
        self.pricelist = self._enable_pricelists()
        test_user = (
            self
            .env["res.users"]
            .sudo()
            .create({
                "name": "Toto",
                "login": "long_enough_password",
                "password": "long_enough_password",
            })
        )
        pl_with_code = self.env["product.pricelist"].create({
            "name": "EUR_test",
            "website_id": self.website.id,
            "code": "EUR_test",
        })
        self.website.user_id.partner_id.property_product_pricelist = self.pricelist
        test_user.partner_id.property_product_pricelist = pl_with_code

        so = self._create_so(partner_id=self.public_partner.id)
        self.assertEqual(so.pricelist_id, self.pricelist)

        with self.mock_request(
            sale_order_id=so.id, website_sale_current_pl=so.pricelist_id.id
        ) as request:
            self.assertEqual(request.pricelist, self.pricelist)
            order = request.cart
            self.assertEqual(order, so)
            self.assertEqual(order.pricelist_id, self.pricelist)

            order_b = request.env.website.with_user(test_user)._get_and_cache_current_cart()
            self.assertEqual(order, order_b)
            self.assertEqual(order_b.pricelist_id, pl_with_code)

    # TEST WEBSITE & MULTI COMPANY

    def test_05_create_so_with_website_and_multi_company(self):
        """This test ensure that the company_id of the website set on the order
        is the same as the env company or the one set on the order.
        """
        self._set_up_multicompany_env()
        # No company on the SO
        so = self._create_so(partner_id=self.demo_partner.id)
        self.assertEqual(so.company_id, self.website.company_id)

        # Same company on the SO and the env user company but no website
        with self.assertRaises(
            ValueError,
            msg="Should not be able to create SO with company different than the website company",
        ):
            self._create_so(partner_id=self.demo_partner.id, company_id=self.company_a.id)

        # Same company on the SO and the website company
        so = self._create_so(partner_id=self.demo_partner.id, company_id=self.company_b.id)
        self.assertEqual(so.company_id, self.website.company_id)

        # Different company on the SO and the env user company
        with self.assertRaises(
            ValueError,
            msg="Should not be able to create SO with company different than the website company",
        ):
            self._create_so(partner_id=self.demo_partner.id, company_id=self.company_c.id)

    def test_06_portal_user_address_and_company(self):
        """Same as test_03 but with portal user."""
        self._set_up_multicompany_env()
        so = self._create_so(partner_id=self.portal_partner.id)

        with self.mock_request(user=self.portal_user, sale_order_id=so.id) as req:
            req.httprequest.method = "POST"

            # 1. Portal user, new shipping, same with the log in user
            self.WebsiteSaleController.shop_address_submit(**self.default_address_values)
            new_shipping = self._get_last_address(self.portal_partner)
            self.assertTrue(
                new_shipping.company_id != self.env.user.company_id,
                "Portal user new shipping should not get the company of the sudo() neither the one"
                " from it's partner..",
            )
            self.assertEqual(
                new_shipping.company_id, self.website.company_id, ".. but the one from the website."
            )

            # 2. Portal user, edit billing
            self.default_address_values["partner_id"] = self.portal_partner.id
            self.WebsiteSaleController.shop_address_submit(**self.default_billing_address_values)
            # Name cannot be changed if there are issued invoices
            self.assertNotEqual(
                self.portal_partner.name,
                self.default_address_values["name"],
                "Portal User should not be able to change the name if they have invoices under"
                " their name.",
            )

    def test_resync_partner_preserves_selected_addresses(self):
        """Re-syncing the cart customer must not discard the delivery/invoice addresses the
        customer already selected, when those addresses still belong to the customer's company.
        """
        company = self.env["res.partner"].create({
            "name": "B2B Company",
            "is_company": True,
            "type": "contact",
        })
        delivery_1, delivery_2 = self.env["res.partner"].create([
            {"name": "Branch 1", "parent_id": company.id, "type": "delivery"},
            {"name": "Branch 2", "parent_id": company.id, "type": "delivery"},
        ])
        invoice = self.env["res.partner"].create({
            "name": "Accounting",
            "parent_id": company.id,
            "type": "invoice",
        })
        user = self.env["res.users"].create({
            "name": "B2B Company",
            "login": "b2b_company",
            "password": "b2b_company_pwd",
            "partner_id": company.id,
            "group_ids": [Command.link(self.env.ref("base.group_portal").id)],
        })

        # The customer selected a branch and a billing contact that differ from the defaults
        # computed from the company.
        default_delivery = company.address_get(["delivery"])["delivery"]
        selected_delivery = (delivery_1 | delivery_2).filtered(lambda p: p.id != default_delivery)
        so = self._create_so(partner_id=company.id)
        so.partner_shipping_id = selected_delivery
        so.partner_invoice_id = invoice

        # No cart session key set => the cart is retrieved through the abandoned-cart branch,
        # which re-runs the customer sync on the order.
        with self.mock_request(user=user) as request:
            cart = request.env.website._get_and_cache_current_cart()

            self.assertEqual(cart, so)
            self.assertEqual(
                cart.partner_shipping_id,
                selected_delivery,
                "The delivery address selected by the customer must be preserved.",
            )
            self.assertEqual(
                cart.partner_invoice_id,
                invoice,
                "The invoice address selected by the customer must be preserved.",
            )

    def test_07_change_fiscal_position(self):
        """
        Check that the sale order is updated when you change fiscal position.
        Change fiscal position by modifying address during checkout process.
        """
        self.env.company.sudo().country_id = self.country_us
        be_address_POST, nl_address_POST = [
            {
                "name": "Test name",
                "email": "test@email.com",
                "street": "test",
                "phone": "+333333333333333",
                "city": "test",
                "zip": "3000",
                "country_id": self.env.ref("base.be").id,
                "submitted": 1,
                "partner_id": self.partner.id,
                "callback": "/shop/checkout",
            },
            {
                "name": "Test name",
                "email": "test@email.com",
                "street": "test",
                "phone": "+333333333333333",
                "city": "test",
                "zip": "3000",
                "country_id": self.env.ref("base.nl").id,
                "submitted": 1,
                "partner_id": self.partner.id,
                "callback": "/shop/checkout",
            },
        ]

        # sudo: fiscal positions are account master-data set up as fixtures here.
        fpos_be, fpos_nl = (
            self
            .env["account.fiscal.position"]
            .sudo()
            .create([
                {
                    "sequence": 1,
                    "name": "BE",
                    "auto_apply": True,
                    "country_id": self.env.ref("base.be").id,
                },
                {
                    "sequence": 2,
                    "name": "NL",
                    "auto_apply": True,
                    "country_id": self.env.ref("base.nl").id,
                },
            ])
        )
        # sudo: taxes are account master-data set up as fixtures here.
        tax_10_incl, tax_20_excl, tax_15_incl = (
            self
            .env["account.tax"]
            .sudo()
            .create([
                {"name": "Tax 10% incl", "amount": 10, "price_include_override": "tax_included"},
                {
                    "name": "Tax 20% excl",
                    "amount": 20,
                    "price_include_override": "tax_excluded",
                    "fiscal_position_ids": fpos_be,
                },
                {
                    "name": "Tax 15% incl",
                    "amount": 15,
                    "price_include_override": "tax_included",
                    "fiscal_position_ids": fpos_nl,
                },
            ])
        )
        (tax_20_excl | tax_15_incl).original_tax_ids = tax_10_incl

        product = self.env["product.product"].create({
            "name": "Product test",
            "list_price": 100,
            "website_published": True,
            "sale_ok": True,
            "taxes_id": [tax_10_incl.id],
        })
        so = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "website_id": self.website.id,
            "order_line": [Command.create({"product_id": product.id, "name": "Product test"})],
        })

        self.assertEqual([so.amount_untaxed, so.amount_tax, so.amount_total], [90.91, 9.09, 100.0])

        with self.mock_request(sale_order_id=so.id) as req:
            req.httprequest.method = "POST"

            self.WebsiteSaleController.shop_address_submit(**be_address_POST)
            self.assertEqual(so.fiscal_position_id, fpos_be)
            self.assertEqual(
                [so.amount_untaxed, so.amount_tax, so.amount_total],
                [90.91, 18.18, 109.09],  # (100 : (1 + 10%)) * (1 + 20%) = 109.09
            )

            self.WebsiteSaleController.shop_address_submit(**nl_address_POST)
            self.assertEqual(so.fiscal_position_id, fpos_nl)
            self.assertEqual(
                [so.amount_untaxed, so.amount_tax, so.amount_total],
                [90.91, 13.64, 104.55],  # (100 : (1 + 10%)) * (1 + 15%) = 104.55
            )

    def test_08_new_user_address_state(self):
        """Test the billing and shipping addresses creation values."""
        self._set_up_multicompany_env()
        so = self._create_so(partner_id=self.demo_partner.id)

        with self.mock_request(user=self.demo_user, sale_order_id=so.id) as req:
            req.httprequest.method = "POST"

            # check the default values
            self.assertEqual(self.demo_partner, so.partner_invoice_id)
            self.assertEqual(self.demo_partner, so.partner_shipping_id)

            # 1. Logged-in user, new shipping
            self.WebsiteSaleController.shop_address_submit(**self.default_address_values)
            new_shipping = self._get_last_address(self.demo_partner)
            msg = "New shipping address should have its type set as 'delivery'"
            self.assertTrue(new_shipping.type == "delivery", msg)

            # 2. Logged-in user, new billing
            self.WebsiteSaleController.shop_address_submit(**self.default_billing_address_values)
            new_billing = self._get_last_address(self.demo_partner)
            msg = "New billing should have its type set as 'invoice'"
            self.assertTrue(new_billing.type == "invoice", msg)
            self.assertNotEqual(new_billing, self.demo_partner)

            # 3. Check that invoice/shipping address of so changed
            self.assertEqual(new_billing, so.partner_invoice_id)
            self.assertEqual(new_shipping, so.partner_shipping_id)

            # 4. Logged-in user, new delivery, use delivery as billing
            use_delivery_as_billing = self.default_address_values | {
                "use_delivery_as_billing": "true"
            }
            self.WebsiteSaleController.shop_address_submit(**use_delivery_as_billing)
            new_delivery_use_same = self._get_last_address(self.demo_partner)
            msg = "New delivery use same should have its type set as 'other'"
            self.assertTrue(new_delivery_use_same.type == "other", msg)
            self.assertNotEqual(new_billing, self.demo_partner)

            # 5. Check that invoice/shipping address of so changed
            self.assertEqual(new_delivery_use_same, so.partner_invoice_id)
            self.assertEqual(new_delivery_use_same, so.partner_shipping_id)

            # 6. forbid address page opening with wrong partners:
            with self.assertRaises(Forbidden):
                self.WebsiteSaleController.shop_address_submit(
                    partner_id=self.env.user.partner_id.id, address_type="billing"
                )
            with self.assertRaises(Forbidden):
                self.WebsiteSaleController.shop_address_submit(
                    partner_id=self.env.user.partner_id.id, address_type="delivery"
                )

    def test_09_shop_update_address(self):
        self.env["ir.config_parameter"].sudo().set_int("auth_password_policy.minlength", 4)
        user = self.env.ref("base.test_user")
        user_partner = user.partner_id
        partner_company = (
            self.env["res.partner"].sudo().create({"name": "My company", "vat": "BE0477472701"})
        )
        # sudo: re-parenting user_partner triggers res.partner.write ->
        # internal_users.check_access('write') (base/models/res_partner.py) because
        # user_partner is linked to an internal user; this is fixture setup. Done as an
        # explicit write since .sudo() on the create above does not propagate to the
        # o2m child_ids link's inverse write.
        user_partner.sudo().parent_id = partner_company
        colleague = self.env["res.partner"].create({
            "parent_id": partner_company.id,
            "name": "whatever",
        })
        colleague_shipping = self.env["res.partner"].create({
            "parent_id": colleague.id,
            "name": "whatever",
            "type": "delivery",
        })

        self.assertEqual(partner_company.commercial_partner_id, partner_company)
        self.assertEqual(user_partner.commercial_partner_id, partner_company)

        invoicing, shipping, bad_invoicing, bad_shipping = self.env["res.partner"].create([
            {
                "name": "Invoicing",
                "street": "215 Vine St",
                "city": "Scranton",
                "zip": "18503",
                "country_id": self.country_us.id,
                "state_id": self.country_us_state_id,
                "phone": "+1 555-555-5555",
                "email": "admin@yourcompany.example.com",
                "type": "invoice",
                "parent_id": user_partner.id,
            },
            {
                "name": "Shipping",
                "street": "215 Vine St",
                "city": "Scranton",
                "zip": "18503",
                "country_id": self.country_us.id,
                "state_id": self.country_us_state_id,
                "phone": "+1 555-555-5555",
                "email": "admin@yourcompany.example.com",
                "type": "delivery",
                "parent_id": user_partner.id,
            },
            {
                "name": "Invalid billing",  # missing email
                "street": "215 Vine St",
                "city": "Scranton",
                "zip": "18503",
                "country_id": self.country_us.id,
                "state_id": self.country_us_state_id,
                "phone": "+1 555-555-5555",
                "type": "invoice",
                "parent_id": user_partner.id,
            },
            {"name": "Invalid Shipping", "type": "delivery", "parent_id": user_partner.id},
        ])

        so = self._create_so(partner_id=user_partner.id)
        self.assertNotEqual(so.partner_shipping_id, shipping)
        self.assertNotEqual(so.partner_invoice_id, invoicing)

        with self.mock_request(user=user, sale_order_id=so.id):
            self.assertFalse(colleague._can_be_edited_by_current_customer(order_sudo=so))
            # Invalid addresses unaccessible to current customer
            with self.assertRaises(Forbidden):
                # cannot use contact type addresses
                self.WebsiteSaleController.shop_update_address(partner_id=colleague.id)
            with self.assertRaises(Forbidden):
                # unrelated partner
                self.WebsiteSaleController.shop_update_address(
                    partner_id=self.env.user.partner_id.id
                )

            # Good addresses
            self.WebsiteSaleController.shop_update_address(
                partner_id=colleague_shipping.id, address_type="delivery"
            )
            self.assertEqual(so.partner_shipping_id, colleague_shipping)
            self.WebsiteSaleController.shop_update_address(
                partner_id=shipping.id, address_type="delivery"
            )
            self.assertEqual(so.partner_shipping_id, shipping)

            self.WebsiteSaleController.shop_update_address(
                partner_id=invoicing.id, address_type="billing"
            )
            self.assertEqual(so.partner_shipping_id, shipping)
            self.assertEqual(so.partner_invoice_id, invoicing)

            # Using invalid addresses --> change and the customer is forced to update the address
            self.WebsiteSaleController.shop_update_address(
                partner_id=bad_invoicing.id, address_type="billing"
            )
            self.assertEqual(so.partner_invoice_id, bad_invoicing)
            redirect = self.env["website.checkout.step"]._check_shop_address_completion(so)
            self.assertTrue(redirect is not None)
            self.assertEqual(
                redirect, f"/shop/address?partner_id={bad_invoicing.id}&address_type=billing"
            )

            # reset to valid one
            self.WebsiteSaleController.shop_update_address(
                partner_id=invoicing.id, address_type="billing"
            )

            self.WebsiteSaleController.shop_update_address(
                partner_id=bad_shipping.id, address_type="delivery"
            )
            self.assertEqual(so.partner_shipping_id, bad_shipping)
            redirect = self.env["website.checkout.step"]._check_shop_address_completion(so)
            self.assertTrue(redirect is not None)
            self.assertEqual(
                redirect, f"/shop/address?partner_id={bad_shipping.id}&address_type=delivery"
            )

            # reset to valid one
            self.WebsiteSaleController.shop_update_address(
                partner_id=shipping.id, address_type="delivery"
            )

            # Using commercial partner address
            self.WebsiteSaleController.shop_update_address(
                partner_id=partner_company.id, address_type="billing"
            )
            self.assertEqual(so.partner_invoice_id, partner_company)
            self.WebsiteSaleController.shop_update_address(
                partner_id=partner_company.id, address_type="delivery"
            )
            self.assertEqual(so.partner_shipping_id, partner_company)

    def test_10_addresses_updates(self):
        # TODO dispatch test to sale & account
        partner_company = self.env["res.partner"].create({
            "name": "My company",
            "vat": "BE0477472701",
            "child_ids": [
                Command.create({"name": "partner_1"}),
                Command.create({"name": "partner_2"}),
                Command.create({"name": "partner_3"}),
            ],
        })
        partner_1, _partner_2, _partner_3 = partner_company.child_ids
        self.assertTrue(partner_company._is_main_contact())
        self.assertTrue(partner_company._can_edit_country())
        self.assertTrue(all(not p._is_main_contact() for p in partner_company.child_ids))
        self.assertTrue(all(p._can_edit_country() for p in partner_company.child_ids))

        dumb_product = self.env["product.product"].create({"name": "test"})
        # SETUP: a posted invoice is needed to lock partner VAT/country editability.
        invoice = (
            self
            .env["account.move"]
            .sudo()
            .create({
                "move_type": "out_invoice",
                "partner_id": partner_company.id,
                "invoice_line_ids": [Command.create({"product_id": dumb_product.id})],
            })
        )
        invoice.action_post()

        self.assertEqual(invoice.state, "posted")
        self.assertTrue(partner_company._has_confirmed_documents())
        self.assertFalse(partner_company._can_edit_country())
        self.assertTrue(all(p._can_edit_country() for p in partner_company.child_ids))
        invoice = (
            self
            .env["account.move"]
            .sudo()
            .create({
                "move_type": "out_invoice",
                "partner_id": partner_1.id,
                "invoice_line_ids": [Command.create({"product_id": dumb_product.id})],
            })
        )
        invoice.action_post()
        self.assertFalse(partner_1._can_edit_country())

    def test_11_payment_term_when_address_change(self):
        """Make sure the expected payment terms are set on ecommerce orders."""
        self.portal_user = self.user_portal
        self.portal_partner = self.portal_user.partner_id
        self.assertFalse(self.portal_partner.property_payment_term_id)
        so = self._create_so(partner_id=self.portal_partner.id)
        self.assertTrue(
            so.payment_term_id, "A payment term should be set by default on the sale order"
        )

        with self.mock_request(user=self.portal_user) as req:
            req.httprequest.method = "POST"

            self.default_address_values["partner_id"] = self.portal_partner.id
            self.WebsiteSaleController.shop_address_submit(**self.default_billing_address_values)
            self.assertTrue(
                so.payment_term_id, "A payment term should still be set on the sale order"
            )

            so.website_id = False
            so._compute_payment_term_id()
            self.assertFalse(
                so.payment_term_id,
                "The website default payment term should not be set on a sale order not coming from"
                " the website",
            )

    def test_12_recompute_taxes_on_address_change(self):
        self.env.company.sudo().country_id = self.env.ref("base.us")
        fpos_be = (
            self
            .env["account.fiscal.position"]
            .sudo()
            .create({
                "name": "Fiscal Position BE",
                "auto_apply": True,
                "country_id": self.country_id,
            })
        )
        tax_15_incl, tax_0 = (
            self
            .env["account.tax"]
            .sudo()
            .create([
                {
                    "name": "15% excl",
                    "amount": 15,
                    "price_include_override": "tax_included",
                    "fiscal_position_ids": (
                        fpos_be | self.env.company.domestic_fiscal_position_id
                    ).ids,
                },
                {"name": "0%", "amount": 0, "fiscal_position_ids": fpos_be.ids},
            ])
        )
        tax_0.sudo().original_tax_ids = tax_15_incl
        self.product.taxes_id = [Command.set(tax_15_incl.ids)]
        self.partner.country_id = self.country_id

        cart = self._create_so(order_line=[Command.create({"product_id": self.product.id})])
        amount_untaxed = cart.amount_untaxed

        self.assertEqual(cart.fiscal_position_id, fpos_be)
        self.assertEqual(cart.order_line.tax_ids, tax_0)

        self.partner.country_id = self.env.company.country_id
        self.assertNotEqual(cart.fiscal_position_id, fpos_be)
        self.assertEqual(cart.order_line.tax_ids, tax_15_incl)
        self.assertEqual(cart.amount_untaxed, amount_untaxed, "Untaxed amount should not change")

        cart.action_confirm()
        self.partner.country_id = self.country_id
        self.assertEqual(
            cart.order_line.tax_ids,
            tax_15_incl,
            "Tax should no longer change after order confirmation",
        )

    def test_shop_update_address_with_use_delivery_as_billing(self):
        user = self.user_portal
        user_partner = user.partner_id

        so = self._create_so(partner_id=user_partner.id)

        user_address = self.env["res.partner"].create([
            {
                "name": "Test Address",
                "street": "215 Vine St",
                "city": "Scranton",
                "zip": "18503",
                "country_id": self.country_us.id,
                "state_id": self.country_us_state_id,
                "phone": "+1 555-555-5555",
                "email": "admin@yourcompany.example.com",
                "parent_id": user_partner.id,
                "type": "other",
            }
        ])

        with self.mock_request(user=user, sale_order_id=so.id):
            self.WebsiteSaleController.shop_update_address(
                partner_id=user_address.id, address_type="delivery", use_delivery_as_billing=True
            )
            self.assertEqual(so.partner_shipping_id, user_address)
            self.assertEqual(so.partner_invoice_id, user_address)

    def test_imported_user_with_trailing_name_can_checkout(self):
        """Ensure that an imported user with trailing spaces in their name can complete checkout
        without error."""
        imported_user = (
            self
            .env["res.users"]
            .sudo()
            .create({
                "name": "Imported User ",  # trailing space
                "login": "imported_user",
                "email": "imported@example.com",
            })
        )
        imported_partner = imported_user.partner_id
        so = self._create_so(partner_id=imported_partner.id)

        with self.mock_request(user=imported_user, sale_order_id=so.id) as req:
            req.httprequest.method = "POST"

            values = {
                "name": "Imported User",  # trimmed input
                "email": "imported@example.com",
                "street": "123 Some Street",
                "city": "Cityville",
                "zip": "12345",
                "country_id": self.country_id,
                "phone": "+33123456789",
                "partner_id": imported_partner.id,
                "address_type": "delivery",
                "use_delivery_as_billing": "true",
            }
            res = self.WebsiteSaleController.shop_address_submit(**values).data
            self.assertIsNotNone(
                json.loads(res).get("redirectUrl"), "We should get a 'redirectUrl' in the response"
            )

    def test_website_order_fiscal_position_is_based_on_shipping_address(self):
        self.env["account.fiscal.position"].create({
            "name": "Fiscal Position FR",
            "auto_apply": True,
            "country_id": self.env.ref("base.fr").id,
        })
        de_fp = self.env["account.fiscal.position"].create({
            "name": "Fiscal Position DE",
            "auto_apply": True,
            "country_id": self.env.ref("base.de").id,
        })
        partner_portal = self.user_portal.partner_id
        partner_portal.country_id = self.env.ref("base.fr")
        shipping_partner = self.env["res.partner"].create({
            "name": "Portal Delivery Address",
            "type": "delivery",
            "parent_id": partner_portal.id,
            "country_id": self.env.ref("base.de").id,
        })
        self.env["sale.order"].create({
            "partner_id": partner_portal.id,
            "partner_invoice_id": partner_portal.id,
            "partner_shipping_id": shipping_partner.id,
            "website_id": self.website.id,
        }).action_confirm()

        website = self.website.with_user(self.user_portal)
        with MockRequest(self.env(user=self.user_portal), website=website):
            so = website._create_cart()

        self.assertEqual(
            so.fiscal_position_id.country_id,
            de_fp.country_id,
            "The fiscal position should be based on the shipping address",
        )

    def test_shop_address_without_params_edits_cart_customer(self):
        so = self._create_so()
        website = self.website.with_user(self.public_user).with_context({})
        with MockRequest(website.env, website=website, sale_order_id=so.id) as req:
            rendering_values = {}
            req.render = lambda template, values: rendering_values.update(values) or ""
            self.WebsiteSaleController.shop_address()
        self.assertEqual(rendering_values["partner_id"], self.partner.id)
        self.assertEqual(rendering_values["address_type"], "billing")


@tagged("post_install", "-at_install")
class TestCheckoutAddressCountryInfo(WebsiteSaleCommon, HttpCase):
    def test_country_info_cart_without_address(self):
        self.env["ir.config_parameter"].sudo().set_bool(
            "website_sale.require_billing_details_for_services", False
        )
        cart = self._create_so(
            partner_id=self.public_partner.id,
            order_line=[Command.create({"product_id": self.service_product.id})],
        )
        self.assertFalse(cart._needs_customer_address())

        self.authenticate(None, None, session_extra={CART_SESSION_CACHE_KEY: cart.id})
        res = self.make_jsonrpc_request(
            f"/my/address/country_info/{self.country_us.id}", {"address_type": "billing"}
        )
        self.assertNotIn("street", res["required_fields"])
