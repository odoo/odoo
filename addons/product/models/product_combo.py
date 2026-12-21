# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import SQL


class ProductCombo(models.Model):
    _name = 'product.combo'
    _description = "Product Combo"
    _order = 'sequence, id'

    name = fields.Char(string="Name", required=True, translate=True)
    sequence = fields.Integer(default=10, copy=False)
    company_id = fields.Many2one(string="Company", comodel_name='res.company', index=True)
    combo_item_ids = fields.One2many(
        comodel_name='product.combo.item',
        inverse_name='combo_id',
        copy=True,
    )
    combo_item_count = fields.Integer(string="Product Count", compute='_compute_combo_item_count')
    currency_id = fields.Many2one(comodel_name='res.currency', compute='_compute_currency_id', compute_sql='_compute_sql_currency_id', compute_sudo=True)
    base_price = fields.Float(
        string="Combo Price",
        help="The minimum price among the products in this combo. This value will be used to"
             " prorate the price of this combo with respect to the other combos in a combo product."
             " This heuristic ensures that whatever product the user chooses in a combo, it will"
             " always be the same price.",
        min_display_digits='Product Price',
        compute='_compute_base_price',
    )
    included_qty = fields.Integer(
        string="Included", default=1, help="Number of free items included in the combo."
    )
    qty_max = fields.Integer(
        string="Maximum quantity", default=1, help="Maximum number of items to select in the combo."
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            included_qty = vals.get('included_qty', 1)
            if included_qty > vals.get('qty_max', 1):
                vals['qty_max'] = included_qty
        return super().create(vals_list)

    @api.onchange('qty_max', 'included_qty')
    def _onchange_included_qty_adjust_qty_max(self):
        if self.included_qty > self.qty_max:
            self.qty_max = self.included_qty

    def _split_included_extra_qty(self, ordered_qty_pairs):
        """Split a list of (key, qty) pairs, given in priority order, into their "included"
        (free) and "extra" portions of this combo's `included_qty` allowance, consumed greedily
        in order: whichever pair comes first gets priority on the included quota.

        :param list(tuple) ordered_qty_pairs: A list of (key, qty) pairs, in priority order.
        :rtype: list(tuple)
        :return: A list of (key, free_qty, extra_qty) tuples, in the same order.
        """
        self.ensure_one()
        remaining = self.included_qty
        result = []
        for key, qty in ordered_qty_pairs:
            free_qty = max(0.0, min(qty, remaining))
            remaining -= free_qty
            result.append((key, free_qty, qty - free_qty))
        return result

    @api.depends('combo_item_ids')
    def _compute_combo_item_count(self):
        # Initialize combo_item_count to 0 as _read_group won't return any results for new combos.
        self.combo_item_count = 0
        # Optimization to count the number of combo items in each combo.
        for combo, item_count in self.env['product.combo.item']._read_group(
            domain=[('combo_id', 'in', self.ids)],
            groupby=['combo_id'],
            aggregates=['__count'],
        ):
            combo.combo_item_count = item_count

    @api.depends('company_id')
    def _compute_currency_id(self):
        main_company = self.env['res.company']._get_main_company()
        for combo in self:
            combo.currency_id = (
                combo.company_id.sudo().currency_id or main_company.currency_id
            )

    def _compute_sql_currency_id(self, table):
        main_company = self.env['res.company']._get_main_company()
        return SQL("COALESCE(%s, %s)", table.company_id.currency_id, main_company.currency_id.id)

    @api.depends('combo_item_ids')
    def _compute_base_price(self):
        for combo in self:
            combo.base_price = min(combo.combo_item_ids.mapped(
                lambda item: item.currency_id._convert(
                    from_amount=item.lst_price,
                    to_currency=combo.currency_id,
                    company=combo.company_id or self.env.company,
                    date=self.env.cr.now(),
                )
            )) if combo.combo_item_ids else 0

    @api.constrains('combo_item_ids')
    def _check_combo_item_ids_not_empty(self):
        if any(not combo.combo_item_ids for combo in self):
            raise ValidationError(_("A combo choice must contain at least 1 product."))

    @api.constrains('combo_item_ids')
    def _check_combo_item_ids_no_duplicates(self):
        for combo in self:
            if len(combo.combo_item_ids.mapped('product_id')) < len(combo.combo_item_ids):
                raise ValidationError(_("A combo choice can't contain duplicate products."))

    @api.constrains('company_id')
    def _check_company_id(self):
        templates = self.env['product.template'].sudo().search([('combo_ids', 'in', self.ids)])
        templates._check_company(fnames=['combo_ids'])
        self.combo_item_ids._check_company(fnames=['product_id'])

    @api.constrains('included_qty')
    def _check_included_qty(self):
        if any(combo.included_qty < 0 for combo in self):
            raise ValidationError(
                self.env._("The included quantity of a combo must be greater or equal to 0.")
            )

    @api.constrains('qty_max')
    def _check_qty_max(self):
        if any(combo.qty_max < 1 for combo in self):
            raise ValidationError(_("The maximum quantity of a combo must be greater or equal to 1."))

    @api.constrains('qty_max', 'included_qty')
    def _check_qty_max_greater_than_included_qty(self):
        if any(combo.included_qty > combo.qty_max for combo in self):
            raise ValidationError(_("The included quantity must be smaller or equal to the maximum quantity."))
