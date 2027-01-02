from odoo import api, models
from odoo.fields import Domain


class ProductProduct(models.Model):
    _inherit = 'product.product'

    @api.model_create_multi
    def create(self, vals_list):
        products = super().create(vals_list)
        if not self.env.context.get('l10n_pt_template_create'):
            products._l10n_pt_set_missing_reference()
        return products

    def _l10n_pt_set_missing_reference(self):
        """The SAF-T (PT) identifies products by their internal reference (ProductCode)."""
        for product in self:
            if 'PT' in product.fiscal_country_codes and not product.default_code:
                product.default_code = f"{product.name.replace(' ', '_').upper()[:4]}_{product.id}"

    @api.depends('product_tmpl_id.l10n_pt_product_name')
    @api.depends_context('company', 'l10n_pt_frozen_product_name')
    def _compute_display_name(self):
        # EXTENDS product
        super()._compute_display_name()
        ProductTemplate = self.env['product.template']
        if ProductTemplate._l10n_pt_shows_pt_name():
            # sudo: as in core, attribute values are read whatever the user's access to them.
            for product in self.sudo().filtered(lambda product: product.product_tmpl_id.l10n_pt_product_name):
                pt_name = product.product_tmpl_id.l10n_pt_product_name
                variant = product.product_template_attribute_value_ids._get_combination_name()
                product.display_name = ProductTemplate._l10n_pt_format_display_name(
                    f"{pt_name} ({variant})" if variant else pt_name, product.default_code,
                )

    @api.model
    def _search_display_name(self, operator, value):
        # EXTENDS product
        domain = super()._search_display_name(operator, value)
        ProductTemplate = self.env['product.template']
        if ProductTemplate._l10n_pt_shows_pt_name():
            return ProductTemplate._l10n_pt_search_pt_name(domain, operator, value)
        return domain

    @api.model
    def name_search(self, name='', domain=None, operator='ilike', limit=100):
        # EXTENDS product
        # Core's search of variants reads `name` itself, not `_search_display_name`.
        result = super().name_search(name, domain, operator, limit)
        if (
            name and operator not in Domain.NEGATIVE_OPERATORS and (not limit or len(result) < limit)
            and self.env['product.template']._l10n_pt_shows_pt_name()
        ):
            found_ids = [product_id for product_id, _display_name in result]
            products = self.search_fetch(
                Domain(domain or Domain.TRUE) & Domain('l10n_pt_product_name', operator, name) & Domain('id', 'not in', found_ids),
                ['display_name'],
                limit=limit and limit - len(result),
            )
            # sudo: as in core, attribute values are read whatever the user's access to them.
            result += [(product.id, product.display_name) for product in products.sudo()]
        return result

    def read(self, fields=None, load='_classic_read'):
        # EXTENDS base
        values_list = super().read(fields, load)
        ProductTemplate = self.env['product.template']
        if (not fields or 'name' in fields) and ProductTemplate._l10n_pt_shows_pt_name():
            ProductTemplate._l10n_pt_read_pt_names(self, values_list)
        return values_list
