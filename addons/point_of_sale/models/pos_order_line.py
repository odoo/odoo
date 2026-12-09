# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from uuid import uuid4

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tools import float_is_zero


class PosOrderLine(models.Model):
    _name = 'pos.order.line'
    _description = "Point of Sale Order Line"
    _rec_name = 'product_id'
    _parent_name = 'combo_parent_id'
    _inherit = ['pos.load.mixin', 'res.currency.rate.consolidation.mixin']

    company_id = fields.Many2one('res.company', string='Company', related='order_id.company_id', store=True)
    name = fields.Char(string='Line No', required=True, copy=False)
    notice = fields.Char(string='Discount Notice')
    product_id = fields.Many2one('product.product', string='Product', domain=[('sale_ok', '=', True)], required=True, index=True)
    attribute_value_ids = fields.Many2many('product.template.attribute.value', string="Selected Attributes")
    custom_attribute_value_ids = fields.One2many(
        comodel_name='product.attribute.custom.value', inverse_name='pos_order_line_id',
        string="Custom Values",
        store=True, readonly=False)
    attribute_description = fields.Char(
        string="Attribute Description",
        compute='_compute_attribute_description',
        help="Attribute values chosen on the line that are not part of the product variant name.",
    )
    price_unit = fields.Float(string='Unit Price', digits=0)
    qty = fields.Float('Quantity', digits='Product Unit', default=1)
    price_subtotal = fields.Monetary(string='Tax Excl.',
        readonly=True, required=True)
    price_subtotal_incl = fields.Monetary(string='Tax Incl.',
        readonly=True, required=True)
    price_extra = fields.Float(string="Price extra")
    price_type = fields.Selection([
        ('original', 'Original'),
        ('manual', 'Manual'),
        ('automatic', 'Automatic'),
    ], string='Price Type', default='original')
    margin = fields.Monetary(string="Margin", compute='_compute_margin')
    margin_percent = fields.Float(string="Margin (%)", compute='_compute_margin', digits=(12, 4))
    total_cost = fields.Float(string='Total cost', min_display_digits='Product Price', readonly=True)
    is_total_cost_computed = fields.Boolean(help="Allows to know if the total cost has already been computed or not")
    discount = fields.Float(string='Discount (%)', digits=0)
    order_id = fields.Many2one('pos.order', string='Order Ref', ondelete='cascade', required=True, index=True)
    tax_ids = fields.Many2many(
        comodel_name='account.tax',
        relation='account_tax_pos_order_line_rel',
        column1='pos_order_line_id',
        column2='account_tax_id',
        string='Taxes',
        readonly=True,
    )
    tax_ids_after_fiscal_position = fields.Many2many('account.tax', compute='_get_tax_ids_after_fiscal_position', string='Taxes to Apply')
    product_uom_id = fields.Many2one('uom.uom', string='Product Unit', related='product_id.uom_id')
    currency_id = fields.Many2one('res.currency', related='order_id.currency_id')
    full_product_name = fields.Char('Full Product Name')
    customer_note = fields.Char('Customer Note')
    refund_orderline_ids = fields.One2many('pos.order.line', 'refunded_orderline_id', 'Refund Order Lines', help='Orderlines in this field are the lines that refunded this orderline.')
    refunded_orderline_id = fields.Many2one('pos.order.line', 'Refunded Order Line', index='btree_not_null', help='If this orderline is a refund, then the refunded orderline is specified in this field.')
    refunded_qty = fields.Float('Refunded Quantity', compute='_compute_refund_qty', help='Number of items refunded in this orderline.')
    uuid = fields.Char(string='Uuid', readonly=True, default=lambda self: str(uuid4()), copy=False)
    note = fields.Char('Product Note')

    combo_parent_id = fields.Many2one('pos.order.line', string='Combo Parent', index='btree_not_null')  # FIXME rename to parent_line_id
    combo_line_ids = fields.One2many('pos.order.line', 'combo_parent_id', string='Combo Lines')  # FIXME rename to child_line_ids

    combo_item_id = fields.Many2one('product.combo.item', string='Combo Item')
    is_edited = fields.Boolean('Edited')
    # Technical field holding custom data for the taxes computation engine.
    extra_tax_data = fields.Json()

    _unique_uuid = models.Constraint('unique (uuid)', 'An order line with this uuid already exists')

    prep_line_ids = fields.One2many('pos.prep.line', 'pos_order_line_id', string='Preparation lines')

    @api.model
    def _load_pos_data_domain(self, data):
        return [('order_id', 'in', data['pos.order'].ids), ('product_id.active', '=', True)]

    @api.model
    def _load_pos_data_dependencies(self):
        return ['pos.order']

    @api.model
    def _load_pos_data_fields(self, config):
        return [
            'id', 'qty', 'attribute_value_ids', 'custom_attribute_value_ids', 'price_unit',
            'uuid', 'price_subtotal', 'price_subtotal_incl', 'order_id', 'note', 'price_type',
            'product_id', 'discount', 'tax_ids', 'customer_note',
            'refunded_qty', 'price_extra', 'full_product_name', 'refunded_orderline_id',
            'combo_parent_id', 'combo_line_ids', 'combo_item_id', 'refund_orderline_ids',
            'extra_tax_data', 'write_date', 'prep_line_ids',
        ]

    @api.depends('refund_orderline_ids', 'refund_orderline_ids.order_id.state')
    def _compute_refund_qty(self):
        for orderline in self:
            refund_order_line = orderline.refund_orderline_ids.filtered(lambda line: line.order_id.state != 'cancel')
            orderline.refunded_qty = -sum(refund_order_line.mapped('qty'))

    def _prepare_refund_data(self, refund_order):
        """
        This prepares data for refund order line. Inheritance may inject more data here

        @param refund_order: the pre-created refund order
        @type refund_order: pos.order

        @return: dictionary of data which is for creating a refund order line from the original line
        @rtype: dict
        """
        self.ensure_one()
        return {
            'name': _('%(name)s REFUND', name=self.name),
            'qty': -(self.qty - self.refunded_qty),
            'order_id': refund_order.id,
            'is_total_cost_computed': False,
            'refunded_orderline_id': self.id,
        }

    def _is_tip_line(self):
        self.ensure_one()
        tip_product = self.order_id.config_id.tip_product_id
        return bool(self.order_id.config_id.iface_tipproduct) and bool(tip_product) and self.product_id == tip_product

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            order = self.env['pos.order'].browse(vals['order_id']) if vals.get('order_id') else False
            if order and order.exists() and not vals.get('name'):
                # set name based on the sequence specified on the config
                config = order.session_id.config_id
                if config.order_line_seq_id:
                    vals['name'] = config.order_line_seq_id._next()
            if not vals.get('name'):
                # fallback on any pos.order sequence
                vals['name'] = self.env['ir.sequence'].next_by_code('pos.order.line')
        return super().create(vals_list)

    def write(self, vals):
        new_product = (
            vals.get('product_id')
            and 'attribute_value_ids' not in vals
            and self.env['product.product'].browse(vals['product_id'])
        )
        res = True
        lines_by_vals = defaultdict(self.browse)
        for line in self:
            line_vals = {}
            if new_product and line.product_id != new_product:
                line_vals['attribute_value_ids'] = tuple(line._get_attribute_values_for_product(new_product).ids)
            if vals.get('qty') is not None and vals['qty'] < line.qty:
                line_vals['is_edited'] = True
                body = self.env._("%(product_name)s: Ordered quantity: %(old_qty)s", product_name=line.full_product_name, old_qty=line.qty)
                body += Markup(" &rarr; ") + str(vals['qty'])
                line.order_id.message_post(body=line.order_id._prepare_pos_log(body))
            lines_by_vals[tuple(line_vals.items())] |= line
        for line_vals, lines in lines_by_vals.items():
            line_vals = dict(line_vals)
            if 'attribute_value_ids' in line_vals:
                line_vals['attribute_value_ids'] = [Command.set(line_vals['attribute_value_ids'])]
            res &= super(PosOrderLine, lines).write({**vals, **line_vals})
        if vals.keys() & {'product_id', 'attribute_value_ids', 'custom_attribute_value_ids'}:
            # PoS users can only read their own custom values and cannot unlink them
            self.sudo().custom_attribute_value_ids.filtered(
                lambda custom_value: custom_value.custom_product_template_attribute_value_id
                not in custom_value.pos_order_line_id.attribute_value_ids
            ).unlink()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_order_state(self):
        if self.filtered(lambda x: x.order_id.state not in ["draft", "cancel"]):
            raise UserError(_("You can only unlink PoS order lines that are related to orders in new or cancelled state."))
        for line in self:
            line.order_id.has_deleted_line = True
            body = _("%(product_name)s: Deleted line (quantity: %(qty)s)", product_name=line.full_product_name, qty=line.qty)
            line.order_id.message_post(body=line.order_id._prepare_pos_log(body))

    @api.onchange('price_unit', 'tax_ids', 'qty', 'discount', 'product_id')
    def _onchange_amount_line_all(self):
        for line in self:
            res = line._compute_amount_line_all()
            line.update(res)

    def _compute_amount_line_all(self, qty=None):
        self.ensure_one()
        fpos = self.order_id.fiscal_position_id
        tax_ids_after_fiscal_position = fpos.map_tax(self.tax_ids)
        price = self.price_unit * (1 - (self.discount or 0.0) / 100.0)
        line_qty = qty or self.qty
        line_qty = -abs(line_qty) if self.order_id.is_refund_or_negative() else line_qty  # All lines quantity must be negative in refund
        taxes = tax_ids_after_fiscal_position.compute_all(
            price,
            self.order_id.currency_id,
            line_qty,
            product=self.product_id,
            partner=self.order_id.partner_id,
        )
        return {
            'price_subtotal_incl': abs(taxes['total_included']),  # Line prices are always positive
            'price_subtotal': abs(taxes['total_excluded']),  # Line prices are always positive
        }

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.attribute_value_ids = self._get_attribute_values_for_product(self.product_id)
            price = self.order_id.pricelist_id._get_product_price(
                self.product_id, self.qty or 1.0, currency=self.currency_id,
            )
            self.tax_ids = self.product_id.taxes_id.filtered_domain(self.env['account.tax']._check_company_domain(self.company_id))
            tax_ids_after_fiscal_position = self.order_id.fiscal_position_id.map_tax(self.tax_ids)
            self.price_unit = self.env['account.tax']._fix_tax_included_price_company(price, self.tax_ids, tax_ids_after_fiscal_position, self.company_id)
            self._onchange_qty()

    @api.onchange('qty', 'discount', 'price_unit', 'tax_ids')
    def _onchange_qty(self):
        if self.refunded_orderline_id:
            line_id = self.ids[0]  # do not just use `id` in case of NewId
            already_refunded_qty = sum(self.refunded_orderline_id.refund_orderline_ids
                                       .filtered(lambda l: l.id != line_id and l.order_id.state != 'cancel')
                                       .mapped('qty'))
            total_refunded_qty = abs(already_refunded_qty) + abs(self.qty)
            if abs(self.refunded_orderline_id.qty) - total_refunded_qty < 0:
                raise ValidationError(_("You cannot refund more than the outstanding quantity for this product."))
        if self.product_id:
            price = self.price_unit * (1 - (self.discount or 0.0) / 100.0)
            self.price_subtotal = self.price_subtotal_incl = price * self.qty
            if (self.tax_ids):
                taxes = self.tax_ids_after_fiscal_position.compute_all(price, self.order_id.currency_id, self.qty, product=self.product_id, partner=False)
                self.price_subtotal = taxes['total_excluded']
                self.price_subtotal_incl = taxes['total_included']

    @api.depends('order_id', 'order_id.fiscal_position_id', 'tax_ids')
    def _get_tax_ids_after_fiscal_position(self):
        for line in self:
            line.tax_ids_after_fiscal_position = line.order_id.fiscal_position_id.map_tax(line.tax_ids)

    def _prepare_reference_vals(self):
        return {
            'name': self.order_id.name,
            'pos_order_ids': [Command.link(self.order_id.id)],
        }

    def _compute_total_cost(self, at_closing=False):
        """
        Compute the total cost of the order lines.
        """
        for line in self.filtered(lambda line: not line.is_total_cost_computed):
            product = line.product_id
            cost_currency = product.sudo().cost_currency_id
            product_cost = line._get_product_cost(at_closing)
            line.total_cost = line.qty * cost_currency._convert(
                from_amount=product_cost,
                to_currency=line.currency_id,
                company=line.company_id or self.env.company,
                date=line.order_id.date_order,
                round=False,
            )
            line.is_total_cost_computed = True

    @api.depends('price_subtotal', 'total_cost')
    def _compute_margin(self):
        for line in self:
            sign = -1 if line.order_id.is_refund_or_negative() else 1
            if line.product_id.type == 'combo':
                line.margin = 0
                line.margin_percent = 0
            else:
                line.margin = (line.price_subtotal * sign) - line.total_cost
                line.margin_percent = (not float_is_zero(line.price_subtotal, precision_rounding=line.currency_id.rounding)
                                        and line.margin / (line.price_subtotal * sign)) \
                                        or 0

    def _get_discount_amount(self):
        self.ensure_one()
        original_price = self.tax_ids_after_fiscal_position.compute_all(self.price_unit, self.currency_id, self.qty, product=self.product_id, partner=self.order_id.partner_id)['total_included']
        # Use magnitudes and reapply the line sign
        sign = -1 if self.price_unit * self.qty < 0 else 1
        return sign * (abs(original_price) - abs(self.price_subtotal_incl))

    def _get_product_cost(self, at_closing=False):
        self.ensure_one()
        return self.product_id.standard_price

    def _get_discount_amount_for_report(self):
        return self._get_discount_amount()

    def _has_discount(self):
        return self.discount > 0

    def _get_price_no_discount(self, config_id):
        def get_total(line):
            data = self.tax_ids_after_fiscal_position.compute_all(line.price_unit, line.currency_id, self.qty, product=line.product_id, partner=line.order_id.partner_id)
            return (
                data['total_included']
                if config_id.iface_tax_included == "total"
                else data['total_excluded']
            )

        if not self.combo_line_ids:
            return get_total(self)
        return sum(get_total(cl) for cl in self.combo_line_ids)

    ##############################################################
    #                 Accounting related methods                 #
    ##############################################################
    def _prepare_base_lines_for_taxes_computation(self):
        base_lines = []
        is_order_refund = self.order_id.is_refund_or_negative()  # All lines are refunds or not
        # A consolidated invoice signs lines by the group's move_type, not each order's own.
        group_move_type = self.env.context.get('pos_invoice_group_move_type')
        is_refund_document = (group_move_type == 'out_refund') if group_move_type else is_order_refund
        commercial_partner = self.order_id.partner_id.commercial_partner_id
        fiscal_position = self.order_id.fiscal_position_id

        for record in self:
            line = record.with_company(record.order_id.company_id)
            lang = line.order_id.partner_id.lang or record.env.user.lang
            account = line.product_id._get_product_accounts()['income'] or record.order_id.config_id.journal_id.default_account_id
            product_name = line.with_context(lang=lang).full_product_name or line.product_id.with_context(lang=lang).display_name

            if not account:
                raise UserError(_(
                    "Please define income account for this product: '%(product)s' (id:%(id)d).",
                    product=line.product_id.name, id=line.product_id.id,
                ))

            if fiscal_position:
                account = fiscal_position.map_account(account)

            quantity = line.qty * (-1 if is_refund_document else 1)
            extra_tax_data = line.extra_tax_data
            if extra_tax_data and quantity * extra_tax_data.get('quantity', quantity) < 0:
                extra_tax_data = self.env['account.tax']._reverse_quantity_base_line_extra_tax_data(extra_tax_data)

            base_lines.append({
                **record.env['account.tax']._prepare_base_line_for_taxes_computation(
                    line,
                    partner_id=commercial_partner,
                    currency_id=record.order_id.currency_id,
                    rate=record.order_id.currency_rate,
                    product_id=line.product_id,
                    tax_ids=line.tax_ids_after_fiscal_position,
                    price_unit=line.price_unit,
                    quantity=quantity,
                    discount=line.discount,
                    account_id=account,
                    is_refund=is_refund_document,
                    sign=-1 if is_refund_document else 1,
                    extra_tax_data=extra_tax_data,
                ),
                'uom_id': line.product_uom_id,
                'name': product_name,
            })

        return base_lines

    @api.depends(
        'attribute_value_ids.name',
        'attribute_value_ids.display_type',
        'attribute_value_ids.attribute_line_id.value_count',
        'custom_attribute_value_ids.name',
        'custom_attribute_value_ids.custom_product_template_attribute_value_id',
    )
    @api.depends_context('lang')
    def _compute_attribute_description(self):
        for line in self:
            custom_value_names = {
                custom_value.custom_product_template_attribute_value_id: custom_value.name
                for custom_value in line.custom_attribute_value_ids
            }
            # Variant values are in the product name and single-value lines were never a choice
            attribute_names = [
                custom_value_names.get(ptav) or ptav.name
                for ptav in line.attribute_value_ids
                if ptav in custom_value_names or (
                    ptav.attribute_id.create_variant == 'no_variant'
                    and (ptav.display_type == 'multi' or ptav.attribute_line_id.value_count > 1)
                )
            ]
            line.attribute_description = f"({', '.join(attribute_names)})" if attribute_names else False

    def _get_attribute_values_for_product(self, product):
        self.ensure_one()
        attribute_values = product.product_template_attribute_value_ids | self.attribute_value_ids.filtered(
            lambda ptav: ptav.product_tmpl_id == product.product_tmpl_id
            and ptav.attribute_id.create_variant == 'no_variant'
        )
        for attribute_line in product.product_tmpl_id.attribute_line_ids:
            if (
                attribute_line.attribute_id.create_variant == 'no_variant'
                and attribute_line not in attribute_values.attribute_line_id
            ):
                attribute_values |= attribute_line.product_template_value_ids[:1]
        return attribute_values

    def _get_invoice_line_name(self):
        self.ensure_one()
        line = self.with_context(lang=self.order_id.partner_id.lang or self.env.user.lang)
        attribute_description = line.attribute_description
        description = line.product_id.description_sale
        if not attribute_description:
            return description
        return f"{attribute_description}\n{description}" if description else attribute_description
