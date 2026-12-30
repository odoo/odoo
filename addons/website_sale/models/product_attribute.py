# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class ProductAttribute(models.Model):
    _inherit = "product.attribute"

    category_id = fields.Many2one(
        string="Category",
        help="Set a category to regroup similar attributes under the same section in the Comparison"
        " page of eCommerce.",
        comodel_name="product.attribute.category",
        index=True,
    )

    visibility = fields.Selection(
        selection=[("visible", "Visible"), ("hidden", "Hidden")], default="visible"
    )
    preview_variants = fields.Selection(
        string="On Product Cards",
        selection=[("visible", "Visible"), ("hidden", "Hidden"), ("hover", "Hover")],
        default="hidden",
        help="Instantly created variants are available for selection from your /shop page.",
    )
    is_thumbnail_visible = fields.Boolean(
        string="Show Thumbnails",
        help="Use product variant images instead of the attribute values displays.",
    )
    external_identifier = fields.Char(
        string="External Identifier",
        help="External Identifier will ensure a precise matching between your attributes "
        "and attributes in SEO and other external platforms.",
    )

    @api.onchange("create_variant", "display_type")
    def _onchange_disable_preview_variants(self):
        """Disable preview variants for multi display types and if variant creation method is not
        set to instant."""
        if self.create_variant != "always" or self.display_type == "multi":
            self.preview_variants = "hidden"
            self.is_thumbnail_visible = False

    @api.onchange("display_type")
    def _onchange_clear_parent_values(self):
        """Clear parent values for range display type as grouping is not supported."""
        if self.display_type == "range":
            self.value_ids.parent_id = False

    @api.constrains("display_type")
    def _check_display_type_parent_values(self):
        """Re-check parent constraints when display_type changes, since the onchange and the
        constraint on product.attribute.value don't cover direct writes to display_type."""
        self.value_ids._check_parent_id()
