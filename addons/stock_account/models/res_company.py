from collections import defaultdict
from datetime import datetime

from odoo import _, fields, models
from odoo.fields import Domain


class ResCompany(models.Model):
    _inherit = "res.company"

    account_production_wip_account_id = fields.Many2one('account.account', string='Production WIP Account', check_company=True)
    account_production_wip_overhead_account_id = fields.Many2one('account.account', string='Production WIP Overhead Account', check_company=True)
    cost_method = fields.Selection(
        selection_add=[('fifo', "First In First Out (FIFO)")],
        ondelete={'fifo': 'set default'},
    )

    def write(self, vals):
        companies = self.filtered(lambda c: c.cost_method != vals['cost_method']) if 'cost_method' in vals else []
        res = super().write(vals)
        for company in companies:
            products = self.env['product.product'].with_company(company).search([
                ('is_storable', '=', True),
                '|',
                    ('categ_id', '=', False),
                    ('categ_id.property_cost_method', '=', False)
            ])
            last_closing_date = company._get_last_closing_date()
            products._correct_inventory_valuation(last_closing_date)
        return res

    def use_stock_account(self):
        # OVERRIDE: real/physical stock valuation is available.
        return True

    def get_inventory_value(self, at_date=None):
        # OVERRIDE: use the real valuation computed from stock moves/quants instead of the
        # `qty_available * standard_price` approximation used when stock isn't installed.
        self.ensure_one()
        value_by_account: dict = defaultdict(float)
        accounts_by_product = self.with_context(prefetch_fields=False)._get_accounts_by_product(at_date)
        product_ids_with_stock = self._get_inventory_product_ids_with_stock(at_date)
        account_by_product_id = {
            product.id: accounts['valuation']
            for product, accounts in accounts_by_product.items()
            if accounts['valuation'] and product.id in product_ids_with_stock
        }
        if not account_by_product_id:
            return value_by_account
        products = next(iter(accounts_by_product)).browse(account_by_product_id)
        for product in products.with_context(to_date=at_date):
            value_by_account[account_by_product_id[product.id]] += product.total_value
        return value_by_account

    def _get_inventory_product_ids_with_stock(self, at_date=None):
        """ Return the ids of the storable products with a done move or a quant in a valued
        location of the valued companies. The other products have no value at any date.
        """
        self.ensure_one()
        Product = self.env['product.product'].sudo().with_company(self).with_context(active_test=False)
        domain = Domain('stock_quant_ids', 'any', [
            ('location_id.is_valued', '=', True),
            ('quantity', '!=', 0),
        ])
        if at_date:
            domain |= Domain('stock_move_ids', 'any', [
                ('company_id', 'in', Product.env.companies.ids),
                ('state', '=', 'done'),
            ])
        return set(Product.search(Domain('is_storable', '=', True) & domain).ids)

    def _get_inventory_valuation_products(self, date):
        # OVERRIDE: properly scope `qty_available` to valued internal locations (and to the
        # given date) rather than the plain field value.
        # sudo: qty_available expands kit BoMs (mrp.bom) which accounting users cannot read.
        # Kits are never valued on their own, so restrict to the valuation product domain
        # and skip the kit BoM expansion that qty_available would otherwise trigger.
        self.ensure_one()
        valued_product_context = self.env['product.product'].sudo().with_company(self).with_context(
            skip_kit_qty_available=True,
        )._with_valuation_context()
        if date:
            valued_product_context = valued_product_context.with_context(at_date=date, to_date=date)
        domain = Domain(self._get_inventory_valuation_products_domain()) & Domain([
            '|',
            ('stock_move_ids', 'any', [
                ('company_id', '=', self.id),
                ('state', '=', 'done'),
            ]),
            ('stock_quant_ids', 'any', [
                ('company_id', '=', self.id),
                ('location_id.is_valued', '=', True),
                ('quantity', '!=', 0),
            ]),
        ])
        return valued_product_context.search(domain)

    def _get_closing_move_extra_aml_vals(self, at_date):
        # OVERRIDE: also account for location-to-location reclassification entries.
        return self._get_location_valuation_vals(at_date)

    def _get_closing_move_extra_vals(self, at_date):
        vals = super()._get_closing_move_extra_vals(at_date)
        vals['closing_datetime'] = self._to_datetime_upper_bound(at_date) if at_date else fields.Datetime.now()
        return vals

    def _get_closing_date_field(self):
        return 'closing_datetime'

    def _get_last_closing_date(self):
        closing = self._get_last_closing_move()
        if not closing:
            return datetime.min
        return closing.closing_datetime

    def _get_location_valuation_vals(self, at_date=None, location_domain=False):
        """ Reclassification entries between stock locations with their own valuation account. """
        location_domain = Domain.AND([
            location_domain or [],
            [('valuation_account_id', '!=', False)],
            [('company_id', '=', self.id)],
        ])
        amls_vals_list = []
        valued_location = self.env['stock.location'].search(location_domain)
        last_closing_date = self._get_last_closing_date()
        moves_base_domain = Domain([
            ('product_id.is_storable', '=', True),
            ('product_id.valuation', '=', 'periodic')
        ])
        if last_closing_date:
            moves_base_domain &= Domain([('date', '>', last_closing_date)])
        if at_date:
            moves_base_domain &= Domain([('date', '<=', self._to_datetime_upper_bound(at_date))])
        moves_in_domain = Domain([
            ('is_out', '=', True),
            ('company_id', '=', self.id),
            ('location_dest_id', 'in', valued_location.ids),
        ]) & moves_base_domain
        moves_in_by_location = self.env['stock.move']._read_group(
            moves_in_domain,
            ['location_dest_id', 'product_category_id'],
            ['value:sum'],
        )
        moves_out_domain = Domain([
            ('is_in', '=', True),
            ('company_id', '=', self.id),
            ('location_id', 'in', valued_location.ids),
        ]) & moves_base_domain
        moves_out_by_location = self.env['stock.move']._read_group(
            moves_out_domain,
            ['location_id', 'product_category_id'],
            ['value:sum'],
        )
        account_balance = defaultdict(float)
        for location, category, value in moves_in_by_location:
            stock_valuation_acc = category.property_stock_valuation_account_id or self.account_stock_valuation_id
            account_balance[location.valuation_account_id, stock_valuation_acc] += value

        for location, category, value in moves_out_by_location:
            stock_valuation_acc = category.property_stock_valuation_account_id or self.account_stock_valuation_id
            account_balance[location.valuation_account_id, stock_valuation_acc] -= value

        for (location_account, stock_account), balance in account_balance.items():
            if balance == 0:
                continue
            amls_vals = self._prepare_inventory_aml_vals(
                location_account,
                stock_account,
                balance,
                _('Closing: Location Reclassification - [%(account)s]', account=location_account.display_name),
            )
            amls_vals_list += amls_vals
        return amls_vals_list
