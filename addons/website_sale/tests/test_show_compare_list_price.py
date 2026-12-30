# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingHttpCommon


@tagged("post_install", "-at_install")
class WebsiteSaleShopPriceListCompareListPriceDispayTests(AccountTestInvoicingHttpCommon):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.pricelist = cls._enable_pricelists()
        ProductTemplate = cls.env["product.template"]
        Pricelist = cls.env["product.pricelist"]

        cls.env["website"].search([]).write({"sequence": 1000})
        website = cls.env["website"].create({
            "name": "Test website",
            "company_id": cls.env.company.id,
            "sequence": 1,
        })

        cls.test_product_default = ProductTemplate.create({
            "name": "test_product_default",
            "website_published": True,
            "list_price": 1000,
            "company_id": cls.env.company.id,
        })
        cls.test_product_with_compare_list_price = ProductTemplate.create({
            "name": "test_product_with_compare_list_price",
            "website_published": True,
            "list_price": 2000,
            "compare_list_price": 2500,
            "company_id": cls.env.company.id,
        })
        cls.test_product_with_pricelist = ProductTemplate.create({
            "name": "test_product_with_pricelist",
            "website_published": True,
            "list_price": 2000,
            "company_id": cls.env.company.id,
        })
        cls.test_product_with_pricelist_and_compare_list_price = ProductTemplate.create({
            "name": "test_product_with_pricelist_and_compare_list_price",
            "website_published": True,
            "list_price": 4000,
            "compare_list_price": 4500,
            "company_id": cls.env.company.id,
        })

        # Three pricelists
        Pricelist.search([]).write({"sequence": 1000})
        cls.pricelist_default = Pricelist.create({
            "name": "pricelist_default",
            "website_id": website.id,
            "company_id": cls.env.company.id,
            "selectable": True,
            "sequence": 1,
        })
        cls.pricelist_with_discount = Pricelist.create({
            "name": "pricelist_with_discount",
            "website_id": website.id,
            "company_id": cls.env.company.id,
            "selectable": True,
            "sequence": 2,
            "item_ids": [
                Command.create({
                    "applied_on": "1_product",
                    "product_tmpl_id": cls.test_product_with_pricelist.id,
                    "compute_price": "fixed",
                    "fixed_price": 1500,
                }),
                Command.create({
                    "applied_on": "1_product",
                    "product_tmpl_id": cls.test_product_with_pricelist_and_compare_list_price.id,
                    "compute_price": "discount",
                    "price_discount": 12.5,
                }),
            ],
        })
        cls.pricelist_without_discount = Pricelist.create({
            "name": "pricelist_without_discount",
            "website_id": website.id,
            "company_id": cls.env.company.id,
            "selectable": True,
            "sequence": 3,
            "item_ids": [
                Command.create({
                    "applied_on": "1_product",
                    "product_tmpl_id": cls.test_product_with_pricelist.id,
                    "compute_price": "discount",
                    "price_discount": 25,
                }),
                Command.create({
                    "applied_on": "1_product",
                    "product_tmpl_id": cls.test_product_with_pricelist_and_compare_list_price.id,
                    "compute_price": "discount",
                    "price_discount": 12.5,
                }),
            ],
        })

    def test_compare_list_price_price_list_display(self):
        """Test that the shop strikes through the price before a pricelist discount, or else the
        comparison price, and never the price before a fixed price."""
        self.env["res.config.settings"].create({
            "group_product_pricelist": True,
            "group_product_price_comparison": True,
        }).execute()
        products = (
            self.test_product_default
            + self.test_product_with_compare_list_price
            + self.test_product_with_pricelist
            + self.test_product_with_pricelist_and_compare_list_price
        )
        website = self.pricelist_default.website_id
        fiscal_position = self.env["account.fiscal.position"]

        # The price and the price it is struck through from, if any, of each product.
        for pricelist, expected_prices in (
            (self.pricelist_default, [(1000, None), (2000, 2500), (2000, None), (4000, 4500)]),
            (
                self.pricelist_with_discount,
                [(1000, None), (2000, 2500), (1500, None), (3500, 4000)],
            ),
            (
                self.pricelist_without_discount,
                [(1000, None), (2000, 2500), (1500, 2000), (3500, 4000)],
            ),
        ):
            with self.subTest(pricelist=pricelist.name):
                prices = products._get_sales_prices(pricelist, fiscal_position, website)
                self.assertEqual(
                    [
                        (prices[product.id]["price_reduce"], prices[product.id].get("base_price"))
                        for product in products
                    ],
                    expected_prices,
                )
