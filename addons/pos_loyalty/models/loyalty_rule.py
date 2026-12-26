# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.tools import float_round


class LoyaltyRule(models.Model):
    _name = 'loyalty.rule'
    _inherit = ['loyalty.rule', 'pos.load.mixin']

    any_product = fields.Boolean(
        compute="_compute_valid_product_ids", help="Technical field, whether all products match")
    valid_product_ids = fields.Many2many(
        'product.product', string="Valid Products", compute='_compute_valid_product_ids',
        help="these are the products that are valid for this rule.")

    promo_barcode = fields.Char("Barcode", compute='_compute_promo_barcode', store=True, readonly=False,
        help="A technical field used as an alternative to the promo code. "
        "This is automatically generated when the promo code is changed.")

    @api.model
    def _load_pos_data_domain(self, data):
        return [('program_id', 'in', data['pos.config']._get_program_ids().ids)]

    @api.model
    def _read_pos_data_from_metadata(self, server_data, local_data, config_id):
        # valid_product_ids is computed: products entering or leaving a rule do not change its write_date
        cached_dates = [
            date
            for model in ('product.product', 'product.template')
            for date in local_data['records'].get(model, {}).values()
        ]
        last_cached = cached_dates and datetime.fromtimestamp(max(cached_dates))
        if not last_cached or self.env['product.product'].with_context(active_test=False).search_count([
            '|', ('write_date', '>', last_cached), ('product_tmpl_id.write_date', '>', last_cached),
        ], limit=1):
            local_data = {**local_data, 'records': {**local_data['records'], self._name: {}}}
        return super()._read_pos_data_from_metadata(server_data, local_data, config_id)

    @api.model
    def _load_pos_data_fields(self, config):
        return ['program_id', 'valid_product_ids', 'currency_id', 'reward_point_amount', 'reward_point_mode',
                'minimum_qty', 'minimum_amount', 'minimum_amount_tax_mode', 'mode', 'code', 'any_product',
                'promo_barcode']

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

    def _in_domain(self, line):
        """
        Whether the line's product falls within this rule's product domain.
        mirror of *static/src/app/models/loyalty_rule.js* LoyaltyRule._inDomain
        """
        self.ensure_one()
        return self.any_product or line.product_id in self.valid_product_ids

    def _counts_for_points(self, line):
        """
        Whether a line participates in this rule's point computations at all.
        mirror of *static/src/app/models/loyalty_rule.js* LoyaltyRule._countsForPoints
        """
        self.ensure_one()
        return not line.combo_parent_id and not line._is_tip_line()

    def _qualifying_lines(self, order, lines=None):
        """
        Lines that match this rule's product domain (the goods it applies to).
        mirror of *static/src/app/models/loyalty_rule.js* LoyaltyRule._qualifyingLines
        """
        self.ensure_one()
        order_lines = order.lines if lines is None else lines
        return order_lines.filtered(
            lambda l: not l.is_reward_line and self._counts_for_points(l) and self._in_domain(l)
        )

    def _is_fulfilled(self, order, lines=None):
        """
        Whether the order satisfies this rule's conditions (code activated, eligible
        products, minimum quantity and amount) independent of whether the rule earns
        points.
        mirror of *static/src/app/models/loyalty_rule.js* LoyaltyRule.isFulfilled
        """
        self.ensure_one()
        if self.mode == 'with_code' and self.code not in (order.applied_codes or []):
            return False

        if self.program_id.is_nominative and not order.partner_id:
            return False

        qualifying = self._qualifying_lines(order, lines)
        if not qualifying:
            return False
        total_qty = sum(line._get_qty_in_product_uom() for line in qualifying)
        if total_qty < self.minimum_qty:
            return False
        amount = qualifying._get_loyalty_price(tax_included=self.minimum_amount_tax_mode == 'incl')
        if order.is_refund:
            amount = -amount
        return amount >= self.minimum_amount

    def _get_pos_order_points(self, order, lines=None):
        """
        Points this rule generates for `order` over `lines` (defaults to all its lines).
        mirror of *static/src/app/models/loyalty_rule.js* LoyaltyRule.getPoints
        """
        self.ensure_one()
        if not self.reward_point_amount or not self._is_fulfilled(order, lines) or not order._is_program_pricelist_valid(self.program_id):
            return 0

        order_lines = order.lines if lines is None else lines
        if self.reward_point_mode == 'order':
            return self.reward_point_amount
        elif self.reward_point_mode == 'money':
            def is_excluded_reward(line):
                return line.is_reward_line and (
                    line.reward_id.program_id == self.program_id
                    or line.reward_id.program_id.program_type in ('ewallet', 'gift_card')
                )

            money_lines = order_lines.filtered(
                lambda l: self._counts_for_points(l) and self._in_domain(l) and not is_excluded_reward(l)
            )
            money_amount = money_lines._get_loyalty_price()
            # Only refunds to cards should reach this
            if order.is_refund:
                money_amount = -money_amount
            return float_round(
                self.reward_point_amount * money_amount,
                precision_rounding=0.01,
                rounding_method='DOWN',
            )
        elif self.reward_point_mode == 'unit':
            return self.reward_point_amount * sum(line._get_qty_in_product_uom() for line in self._qualifying_lines(order, lines))
        return 0
