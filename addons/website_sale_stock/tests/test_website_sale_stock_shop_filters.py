from odoo.tests import HttpCase, tagged

from odoo.addons.website_sale_stock.tests.common import WebsiteSaleStockCommon


@tagged("post_install", "-at_install")
class TestWebsiteSaleStockShopFilters(HttpCase, WebsiteSaleStockCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref("website_sale.ribbon_filter_pills").active = True
        cls.in_stock_product = cls._create_product(name="Stockfilter In Stock")
        cls._add_product_qty_to_wh(cls.in_stock_product.id, 5, cls.warehouse.lot_stock_id.id)
        cls._create_product(name="Stockfilter Oos Allowed", allow_out_of_stock_order=True)
        cls._create_product(name="Stockfilter Not Storable", is_storable=False)
        cls._create_product(name="Stockfilter Sold Out")

    def test_in_stock_filter_excludes_sold_out_products(self):
        response = self.url_open("/shop", params={"search": "Stockfilter"})
        self.assertIn(
            "Stockfilter Sold Out", response.text, "Sold out products are shown without the filter"
        )

        response = self.url_open("/shop", params={"search": "Stockfilter", "in_stock": 1})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Stockfilter Sold Out", response.text)
        self.assertIn("Stockfilter In Stock", response.text)
        self.assertIn("Stockfilter Oos Allowed", response.text)
        self.assertIn("Stockfilter Not Storable", response.text)
