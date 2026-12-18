# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, api, models


class ProductProduct(models.Model):
    _name = 'product.product'
    _inherit = ['product.product', 'pos.load.mixin']

    @api.model
    def create(self, vals_list):
        new_product = super().create(vals_list)
        pos_session_id = self.env.context.get('pos_session_id')
        if pos_session_id and new_product.product_tmpl_id.pos_categ_ids:
            session = self.env['pos.session'].browse(pos_session_id)
            config = session.config_id

            # Check if any of the categories is already in the pos
            if config.iface_available_categ_ids and not set(config.iface_available_categ_ids).intersection(new_product.product_tmpl_id.pos_categ_ids):
                # Add the first chosen category to the POS by default
                category = new_product.product_tmpl_id.pos_categ_ids[0]
                if category not in config.iface_available_categ_ids:
                    config.link_category_form_pos(category)

        return new_product

    @api.model
    def _load_pos_data_domain(self, data):
        return [('product_tmpl_id', 'in', data['product.template'].ids)]

    @api.model
    def _load_pos_data_dependencies(self):
        return ['product.template.attribute.value', 'product.template']

    @api.model
    def _load_pos_data_fields(self, config):
        taxes = self.env['account.tax'].search(self.env['account.tax']._check_company_domain(config.company_id.id))
        product_fields = taxes._eval_taxes_computation_prepare_product_fields()
        return list(product_fields.union({
            'id', 'lst_price', 'display_name', 'product_tmpl_id', 'product_template_variant_value_ids',
            'product_template_attribute_value_ids', 'barcode', 'default_code', 'standard_price',
        }))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_active_pos_session_or_special_product(self):
        self.product_tmpl_id._check_is_special_product()
        self.product_tmpl_id._ensure_unused_in_pos()

    @api.model
    def _load_pos_data_read(self, records, config):
        read_records = super()._load_pos_data_read(records, config)
        special_product_ids = set(config._get_special_products().ids)
        for product in read_records:
            product['_is_pos_special_product'] = product['id'] in special_product_ids

        # Product currencies all come from a company: skip reading them when every company uses the PoS currency
        companies = self.env['res.company'].sudo().with_context(active_test=False).search_fetch([], ['currency_id'])
        if companies.currency_id == config.currency_id:
            return read_records

        templates = self.env['product.template'].browse({product['product_tmpl_id'] for product in read_records})
        template_by_id = {template.id: template for template in templates}
        for product in read_records:
            template = template_by_id[product['product_tmpl_id']]
            for price_field, currency in (('lst_price', template.currency_id), ('standard_price', template.cost_currency_id)):
                if currency != config.currency_id:
                    product[price_field] = currency._convert(product[price_field], config.currency_id, self.env.company)
        return read_records

    def _can_return_content(self, field_name=None, access_token=None):
        if field_name == "image_128" and self.sudo().available_in_pos:
            return True
        return super()._can_return_content(field_name, access_token)

    def action_archive(self):
        self.product_tmpl_id._check_is_special_product()
        self.product_tmpl_id._ensure_unused_in_pos()
        return super().action_archive()

    def _build_duplicate_barcode_error_string(self, barcode, duplicate_products):
        if not self.env.context.get("is_pos_product_action"):
            return super()._build_duplicate_barcode_error_string(barcode, duplicate_products)

        return _(
            "Barcode \"%(barcode)s\" already assigned to \"%(product_list)s\"",
            barcode=barcode,
            product_list=(duplicate_products - self).mapped('display_name'),
        )

    def _build_duplicate_barcode_error_note(self):
        if not self.env.context.get("is_pos_product_action"):
            return super()._build_duplicate_barcode_error_note()
        return ""
