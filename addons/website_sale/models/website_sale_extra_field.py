# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class WebsiteSaleExtraField(models.Model):
    _name = "website.sale.extra.field"
    _description = "E-Commerce Extra Info Shown on product page"
    _order = "sequence, id"

    def _get_field_domain(self):
        return [
            ("model_id.model", "=", "product.template"),
            ("ttype", "in", ["char", "float", "selection"]),
        ]

    category_id = fields.Many2one(comodel_name="product.attribute.category")
    website_id = fields.Many2one(comodel_name="website", index="btree_not_null")
    sequence = fields.Integer(default=10)
    field_id = fields.Many2one(
        comodel_name="ir.model.fields",
        domain=lambda self: self._get_field_domain(),
        required=True,
        ondelete="cascade",
    )
    label = fields.Char(related="field_id.field_description")
    name = fields.Char(related="field_id.name")

    @api.model
    def get_product_fields_for_extra_fields(self):
        """Return the product fields that can be shown on the product page.

        :return: The id, name and label of each available field.
        :rtype: list[dict]
        """
        if not self.env.user.has_group("website.group_website_designer"):
            return []
        return (
            self
            .env["ir.model.fields"]
            .sudo()
            .search_read(self._get_field_domain(), ["name", "field_description"])
        )

    def _get_values_for_display(self, product_variant, product_template):
        """Return non-empty product values to show for each extra field."""
        product_record = (product_variant or product_template).sudo()
        display_values = {}
        for extra_field in self:
            display_value = product_record[extra_field.name]
            if not display_value:
                continue
            field = product_record._fields[extra_field.name]
            if field.type == "selection":
                display_value = dict(field._description_selection(self.env)).get(display_value)
            display_values[extra_field] = display_value
        return display_values
