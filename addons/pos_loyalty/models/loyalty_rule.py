# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.fields import Domain


class LoyaltyRule(models.Model):
    _name = 'loyalty.rule'
    _inherit = ['loyalty.rule', 'pos.load.mixin']

    valid_product_ids = fields.Many2many(
        'product.product', "Valid Products", compute='_compute_valid_product_ids',
        help="These are the products that are valid for this rule.")
    any_product = fields.Boolean(
        compute='_compute_valid_product_ids', help="Technical field, whether all product match")

    promo_barcode = fields.Char("Barcode", compute='_compute_promo_barcode', store=True, readonly=False,
        help="A technical field used as an alternative to the promo code. "
        "This is automatically generated when the promo code is changed."
    )

    @api.model
    def _load_pos_data_domain(self, data, config):
        return [('program_id', 'in', config._get_program_ids().ids)]

    @api.model
    def _server_date_to_domain(self, domain):
        if domain is not False and (last_server_date := self._last_server_date_to_load()):
            if self.env['product.product'].with_context(active_test=False).search_count([
                '|', ('write_date', '>', last_server_date), ('product_tmpl_id.write_date', '>', last_server_date),
            ], limit=1):
                return domain
        return super()._server_date_to_domain(domain)

    @api.model
    def _load_pos_data_fields(self, config):
        return ['program_id', 'valid_product_ids', 'any_product', 'currency_id',
            'reward_point_amount', 'reward_point_split', 'reward_point_mode',
            'minimum_qty', 'minimum_amount', 'minimum_amount_tax_mode', 'mode', 'code']

    @api.depends('product_ids', 'product_category_id', 'product_tag_id', 'product_domain')  # TODO later: product tags
    def _compute_valid_product_ids(self):
        domain_by_rules = {}
        for key, rules in self.grouped(lambda rule: (
            tuple(rule.product_ids.ids),
            rule.product_category_id.id,
            rule.product_tag_id.id,
            rule.product_domain or '[]',
        )).items():
            if any(key[:3]) or key[3] not in ('[]', "[['sale_ok', '=', True]]"):
                domain_by_rules[rules] = rules[:1]._get_valid_product_domain()
                rules.any_product = False
            else:
                rules.valid_product_ids = False
                rules.any_product = True
        if domain_by_rules:
            products = self.env['product.product'].search(Domain.AND([
                [('available_in_pos', '=', True)],
                Domain.OR(domain_by_rules.values()),
            ]), order="id")
            tag_ids = self.product_tag_id.ids
            products_by_tag = {tag_id: set() for tag_id in tag_ids}
            if tag_ids:
                for field in ('product_tag_ids', 'additional_product_tag_ids'):
                    for tag, product_ids in self.env['product.product'].sudo().with_context(active_test=False)._read_group(
                        domain=[('available_in_pos', '=', True), (field, 'in', tag_ids)],
                        groupby=[field],
                        aggregates=['id:array_agg'],
                    ):
                        if tag.id in products_by_tag:
                            products_by_tag[tag.id].update(product_ids)

            for rules, domain in domain_by_rules.items():
                if tag_id := rules[0].product_tag_id.id:
                    tag_condition = Domain('all_product_tag_ids', 'in', tag_id)
                    product_condition = Domain('id', 'in', products_by_tag[tag_id])
                    domain = domain.map_conditions(
                        lambda condition: product_condition if condition == tag_condition else condition
                    )
                rules.valid_product_ids = products.filtered_domain(domain)

    @api.depends('code')
    def _compute_promo_barcode(self):
        for rule in self:
            rule.promo_barcode = self.env['loyalty.card']._generate_code()
