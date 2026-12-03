# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo.addons.base.tests.common import BaseCommon


class TestStockQuantReservationInfo(BaseCommon):
    def test_reserved_moves_match_quant_package(self):
        product = self.env["product.product"].create(
            {"name": "Package reservation", "is_storable": True}
        )
        location = self.env.ref("stock.stock_location_stock")
        destination = self.env.ref("stock.stock_location_customers")
        packages = self.env["stock.package"].create([{}, {}])
        quant_model = self.env["stock.quant"]
        reservations = {}
        for package in [self.env["stock.package"], *packages]:
            quant_model._update_available_quantity(
                product, location, 10, package_id=package
            )
            move = self.env["stock.move"].create(
                {
                    "product_id": product.id,
                    "product_uom": product.uom_id.id,
                    "product_uom_qty": 2,
                    "location_id": location.id,
                    "location_dest_id": destination.id,
                }
            )
            move._action_confirm()
            move._update_reserved_quantity(2, location, package_id=package, strict=True)
            reservations[package.id] = move.move_line_ids

        quants = quant_model.search(
            [("product_id", "=", product.id), ("location_id", "=", location.id)]
        )
        self.assertEqual(len(quants), 3)
        for quant in quants:
            with self.subTest(package=quant.package_id.display_name):
                action = quant.action_reserved_moves()
                lines = self.env["stock.move.line"].search(action["domain"])
                self.assertEqual(lines, reservations[quant.package_id.id])
