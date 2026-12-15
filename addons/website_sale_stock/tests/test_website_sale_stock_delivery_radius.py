# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestWebsiteSaleStockDeliveryRadius(HttpCase):
    def test_checkout_hides_delivery_methods_beyond_max_radius(self):
        """The distance is measured from the company address when the website has no warehouse."""
        if "enforce_cities" in self.env["res.country"]._fields:
            self.env.company.country_id.enforce_cities = False

        self.env["delivery.carrier"].search([]).action_archive()
        self.env.ref("base.default_website").warehouse_id = False

        # Locate the addresses to avoid calling the geolocation provider
        coordinates_values = {"should_be_geolocalized": False}
        self.env.company.partner_id.write(
            dict(coordinates_values, partner_latitude=23.19341, partner_longitude=72.6349)
        )
        customer = self.env.ref("base.partner_admin")
        customer.write({  # Avoid the address page
            "street": "215 Vine St",
            "city": "Scranton",
            "zip": "18503",
            "country_id": self.env.ref("base.us").id,
            "state_id": self.env.ref("base.state_us_39").id,
            "phone": "+1 555-555-5555",
            "email": "admin@yourcompany.example.com",
        })
        customer.write(  # ~18.9 km from the company
            dict(coordinates_values, partner_latitude=23.02635, partner_longitude=72.60075)
        )
        far_warehouse_address = self.env["res.partner"].create({"name": "Far Warehouse"})
        far_warehouse_address.write(
            dict(coordinates_values, partner_latitude=48.8566, partner_longitude=2.3522)
        )
        self.env["stock.warehouse"].search([]).partner_id = far_warehouse_address

        carrier_product = self.env["product.product"].create({
            "name": "Local Delivery",
            "type": "service",
        })
        self.env.company.distance_unit = "km"
        self.env["delivery.carrier"].create([
            {
                "name": name,
                "delivery_type": "in_house",
                "product_id": carrier_product.id,
                "max_distance": max_distance,
                "website_published": True,
            }
            for name, max_distance in (("Within 25 km", 25), ("Within 10 km", 10))
        ])
        product = self.env["product.product"].create({
            "name": "Radius Test Product",
            "list_price": 10.0,
            "website_published": True,
        })

        self.start_tour(product.website_url, "website_sale_stock.delivery_radius", login="admin")
