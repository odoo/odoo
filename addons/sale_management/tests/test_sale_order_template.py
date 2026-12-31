# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, tagged

from odoo.addons.sale_management.tests.common import SaleManagementCommon


@tagged("-at_install", "post_install")
class TestSaleOrderTemplate(SaleManagementCommon):
    _test_user_groups = (
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = 'Test Sales & Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.branch_company, cls.other_company = cls.env["res.company"].sudo().create([
            {"name": "Branch company", "parent_id": cls.company.id},
            {"name": "Other Company"},
        ])
        cls._test_user.sudo().company_ids += (cls.branch_company | cls.other_company)
        (cls.parent_company_product, cls.branch_company_product, cls.other_company_product) = (
            cls.env["product.product"].create([
                {"name": "Parent company product", "company_id": cls.company.id},
                {"name": "Branch company product", "company_id": cls.branch_company.id},
                {"name": "Other company product", "company_id": cls.other_company.id},
            ])
        )

    def test_no_restricted_product_on_shared_template(self):
        self.empty_order_template.company_id = False

        with self.assertRaises(UserError):
            self.empty_order_template.sale_order_template_line_ids = [
                Command.create({"product_id": self.parent_company_product.id})
            ]

    def test_template_cannot_use_unrelated_company_products(self):
        # Access to products of other companies
        with self.assertRaises(UserError):
            self.empty_order_template.sale_order_template_line_ids = [
                Command.create({"product_id": self.other_company_product.id})
            ]

    def test_parent_template_cannot_use_branch_company_products(self):
        with self.assertRaises(UserError):
            self.empty_order_template.sale_order_template_line_ids = [
                Command.create({"product_id": self.branch_company_product.id})
            ]

    def test_branch_template_can_use_parent_company_products(self):
        self.assertFalse(self.product.company_id)
        self.empty_order_template.company_id = self.branch_company.id

        self.empty_order_template.write({
            "sale_order_template_line_ids": [
                Command.create({"product_id": self.branch_company_product.id}),
                Command.create({"product_id": self.parent_company_product.id}),
                Command.create({  # Shared product
                    "product_id": self.product.id
                }),
            ]
        })

    def test_company_changes_on_template(self):
        """Test `_check_company_id` constraint.

        Since most multi-company issues are already catched by the automated `check_company` logic
        (see other tests), we have to trigger issues the other way (through the template field) to
        test the constraint.
        """
        self.empty_order_template.write({
            "company_id": self.company.id,
            "sale_order_template_line_ids": [
                Command.create({"product_id": self.parent_company_product.id})
            ],
        })

        # Branch company is allowed to use parent company products
        self.empty_order_template.company_id = self.branch_company.id

        # Cannot share template if contains restricted products
        with self.assertRaises(ValidationError):
            self.empty_order_template.company_id = False

        # Template cannot hold products from other companies
        with self.assertRaises(ValidationError):
            self.empty_order_template.company_id = self.other_company.id

    def test_template_visibility(self):
        def is_visible(user):
            return bool(
                self
                .env["sale.order.template"]
                .with_user(user)
                .search([("id", "=", self.empty_order_template.id)])
            )

        # Initially: shared + no teams → visible to everyone
        self.assertTrue(
            is_visible(self.sale_user), "Shared template with no teams should be visible."
        )

        # Disable sharing → visible only to creator
        self.empty_order_template.share_template = False
        self.assertFalse(
            is_visible(self.sale_user), "Non-shared template should not be visible to other users."
        )
        self.assertTrue(
            is_visible(self.env.user), "Non-shared template should remain visible to its creator."
        )

        # Enable sharing + restrict to team (no members yet)
        self.empty_order_template.write({
            "share_template": True,
            "team_ids": [Command.link(self.sale_team.id)],
        })
        self.assertFalse(
            is_visible(self.sale_user),
            "Shared team-specific template should not be visible to non-members.",
        )

        # Add user to team → becomes visible
        self.sale_team.member_ids = [Command.link(self.sale_user.id)]
        self.assertTrue(
            is_visible(self.sale_user),
            "Shared team-specific template should be visible to team members.",
        )

        with self.assertRaises(
            UserError, msg="Only the creator of a shared template can delete it."
        ):
            self.empty_order_template.with_user(self.sale_user).unlink()

    def test_new_offers_the_quotation_templates_of_the_current_company(self):
        templates = self.env["sale.order.template"].create([
            {"name": "Current company", "company_id": self.company.id},
            {"name": "Shared", "company_id": False},
            {"name": "Other company", "company_id": self.other_company.id},
            {"name": "Section", "company_id": self.company.id, "template_type": "section"},
        ])
        result = (
            self.env["sale.order"]
            .with_context(allowed_company_ids=[self.company.id, self.other_company.id])
            .get_quotation_templates()
        )
        offered = [c for c in result["choices"] if c["key"] in templates.ids]
        self.assertEqual([c["name"] for c in offered], ["Current company", "Shared"])
        self.assertEqual(
            offered[0]["context"], {"default_sale_order_template_id": templates[0].id},
            "Picking a template creates a quotation from it",
        )
        self.assertTrue(offered[0]["can_edit"] and offered[0]["can_delete"])

    def test_quotation_template_keeps_section_qty_uom(self):
        """Section quantity and UoM should survive creating a quotation template from an order and
        applying it on a new order."""
        self._enable_uom()
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                Command.create({
                    "name": "Section",
                    "display_type": "line_section",
                    "section_qty": 3.0,
                    "section_uom_id": self.uom_dozen.id,
                }),
                Command.create({"product_id": self.product.id, "product_uom_qty": 36.0}),
                Command.create({
                    "name": "Subsection",
                    "display_type": "line_subsection",
                    "section_qty": 2.0,
                }),
                Command.create({"product_id": self.product.id, "product_uom_qty": 4.0}),
                Command.create({"name": "Default section", "display_type": "line_section"}),
            ],
        })
        expected_values = [
            {"section_qty": 3.0, "section_uom_id": self.uom_dozen.id, "product_uom_qty": 0.0},
            {"section_qty": 0.0, "section_uom_id": False, "product_uom_qty": 36.0},
            {"section_qty": 2.0, "section_uom_id": self.uom_unit.id, "product_uom_qty": 0.0},
            {"section_qty": 0.0, "section_uom_id": False, "product_uom_qty": 4.0},
            {"section_qty": 1.0, "section_uom_id": self.uom_unit.id, "product_uom_qty": 0.0},
        ]

        order.action_create_quotation_template()
        template = order.sale_order_template_id
        self.assertRecordValues(template.sale_order_template_line_ids, expected_values)

        with Form(self.env["sale.order"]) as order_form:
            order_form.partner_id = self.partner
            order_form.sale_order_template_id = template
        self.assertRecordValues(order_form.record.order_line, expected_values)
