# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import HttpCase, tagged


@tagged("-at_install", "post_install")
class TestSaleOrderProductCatalog(HttpCase):
    def test_sale_order_product_catalog_tour(self):
        """Add a section and a parent company's product from a branch company's quotation,
        then edit the product quantity from the catalog."""
        admin = self.env.ref("base.user_admin")
        branch = (
            self
            .env["res.company"]
            .with_user(admin)
            .create({"name": "Branch Company", "parent_id": self.env.company.id})
        )
        admin.company_id = branch
        # `addSectionFromProductCatalog` adds "Test Product"; favorites are listed first.
        self.env["product.template"].create({
            "name": "Test Product",
            "company_id": self.env.company.id,
            "is_favorite": True,
        })
        partner = self.env["res.partner"].create({"name": "Test Partner"})
        order = self.env["sale.order"].with_company(branch).create({"partner_id": partner.id})
        self.start_tour(f"/odoo/sales/{order.id}", "sale_catalog", login="admin")
