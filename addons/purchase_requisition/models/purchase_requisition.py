# Part of Odoo. See LICENSE file for full copyright and licensing details.

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from odoo.tools import formatLang


class PurchaseRequisition(models.Model):
    _name = 'purchase.requisition'
    _description = "Purchase Requisition"
    _inherit = ['mail.thread', 'mail.activity.mixin', 'product.catalog.mixin']
    _order = "id desc"

    name = fields.Char(
        string='Agreement', copy=False, readonly=True, required=True,
        default=lambda self: _('New'))
    active = fields.Boolean('Active', default=True)
    reference = fields.Char(string='Reference')
    order_count = fields.Integer(compute='_compute_orders_number', string='Number of Orders')
    vendor_id = fields.Many2one('res.partner', string='Vendor', check_company=True)
    requisition_type = fields.Selection([
        ('blanket_order', 'Blanket Order'), ('purchase_template', 'Purchase Template')],
         string='Agreement Type', required=True, default='blanket_order')
    date_start = fields.Date(string='Start Date', tracking=True)
    date_end = fields.Date(string='End Date', tracking=True)
    user_id = fields.Many2one(
        'res.users', string='Purchase Representative',
        default=lambda self: self.env.user, check_company=True)
    description = fields.Html()
    company_id = fields.Many2one('res.company', string='Company', required=True, default=lambda self: self.env.company)
    purchase_ids = fields.Many2many(
        'purchase.order',
        relation='purchase_order_requisition_rel',
    )
    line_ids = fields.One2many('purchase.requisition.line', 'requisition_id', string='Products to Purchase', copy=True)
    product_id = fields.Many2one('product.product', related='line_ids.product_id', string='Product')
    state = fields.Selection(
        selection=[
            ('draft', 'Draft'),
            ('confirmed', 'Confirmed'),
            ('done', 'Closed'),
            ('cancel', 'Cancelled')
        ],
        string='Status', tracking=True, required=True,
        copy=False, default='draft')
    currency_id = fields.Many2one(
        'res.currency', 'Currency', required=True, precompute=True,
        compute='_compute_currency_id', store=True, readonly=False)

    @api.onchange('vendor_id')
    def _onchange_vendor(self):
        requisitions = self.env['purchase.requisition'].search([
            ('vendor_id', '=', self.vendor_id.id),
            ('state', '=', 'confirmed'),
            ('requisition_type', '=', 'blanket_order'),
            ('company_id', '=', self.company_id.id),
        ])
        if any(requisitions):
            title = _("Warning for %s", self.vendor_id.name)
            message = _("There is already an open blanket order for this supplier. We suggest you complete this open blanket order, instead of creating a new one.")
            warning = {
                'title': title,
                'message': message
            }
            return {'warning': warning}

    @api.depends('vendor_id')
    def _compute_currency_id(self):
        for requisition in self:
            if not requisition.vendor_id or not requisition.vendor_id.property_purchase_currency_id:
                requisition.currency_id = requisition.company_id.currency_id.id
            else:
                requisition.currency_id = requisition.vendor_id.property_purchase_currency_id.id

    @api.depends('purchase_ids')
    def _compute_orders_number(self):
        for requisition in self:
            requisition.order_count = len(requisition.purchase_ids)

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        invalid_requsitions = self.filtered(lambda r: r.date_end and r.date_start and r.date_end < r.date_start)
        if invalid_requsitions:
            raise ValidationError(_(
                "End date cannot be earlier than start date. Please check dates for agreements: %s", ', '.join(invalid_requsitions.mapped('name'))
            ))

    @api.model_create_multi
    def create(self, vals_list):
        defaults = self.default_get(['requisition_type', 'company_id'])
        for vals in vals_list:
            requisition_type = vals.get('requisition_type', defaults['requisition_type'])
            company_id = vals.get('company_id', defaults['company_id'])
            if requisition_type == 'blanket_order':
                vals['name'] = self.env['ir.sequence'].with_company(company_id).next_by_code('purchase.requisition.blanket.order')
            else:
                vals['name'] = self.env['ir.sequence'].with_company(company_id).next_by_code('purchase.requisition.purchase.template')
        return super().create(vals_list)

    def write(self, vals):
        requisitions_to_rename = self.env['purchase.requisition']
        if 'requisition_type' in vals or 'company_id' in vals:
            requisitions_to_rename = self.filtered(lambda r:
                r.requisition_type != vals.get('requisition_type', r.requisition_type) or
                r.company_id.id != vals.get('company_id', r.company_id.id))
        res = super().write(vals)
        if 'date_start' in vals or 'date_end' in vals:
            for requisition in self:
                supplier_infos = requisition.line_ids.supplier_info_ids.filtered(
                    lambda s: s.date_start != requisition.date_start or s.date_end != requisition.date_end)
                supplier_infos.sudo().write({
                    'date_start': requisition.date_start,
                    'date_end': requisition.date_end,
                })
        for requisition in requisitions_to_rename:
            if requisition.state != 'draft':
                raise UserError(_("You cannot change the Agreement Type or Company of a not draft purchase agreement."))
            if requisition.requisition_type == 'purchase_template':
                requisition.date_start = requisition.date_end = False
            code = requisition.requisition_type == 'blanket_order' and 'purchase.requisition.blanket.order' or 'purchase.requisition.purchase.template'
            requisition.name = self.env['ir.sequence'].with_company(requisition.company_id).next_by_code(code)
        return res

    def action_cancel(self):
        # try to set all associated quotations to cancel state
        for requisition in self:
            for requisition_line in requisition.line_ids:
                requisition_line.supplier_info_ids.sudo().unlink()
            cancellable_pos = requisition.purchase_ids.filtered(lambda po: po.state == 'draft')
            cancellable_pos.button_cancel()
            for po in cancellable_pos:
                po.message_post(body=_('Cancelled by the agreement associated to this quotation.'))
        self.state = 'cancel'

    def action_confirm(self):
        self.ensure_one()
        product_lines = self.line_ids.filtered(lambda line: not line.display_type)
        if self.requisition_type == 'blanket_order':
            for requisition_line in product_lines:
                if requisition_line.price_unit <= 0.0:
                    raise UserError(_('You cannot confirm a blanket order with lines missing a price.'))
                if requisition_line.product_qty <= 0.0:
                    raise UserError(_('You cannot confirm a blanket order with lines missing a quantity.'))
                requisition_line._create_supplier_info()
        self.state = 'confirmed'

    def action_draft(self):
        self.ensure_one()
        self.state = 'draft'

    def action_done(self):
        """
        Generate all purchase order based on selected lines, should only be called on one agreement at a time
        """
        if any(purchase_order.state in ['draft', 'sent', 'to approve'] for purchase_order in self.mapped('purchase_ids')):
            raise UserError(_("To close this purchase requisition, cancel related Requests for Quotation.\n\n"
                "Imagine the mess if someone confirms these duplicates: double the order, double the trouble :)"))
        for requisition in self:
            for requisition_line in requisition.line_ids:
                requisition_line.supplier_info_ids.sudo().unlink()
        self.write({'state': 'done'})

    @api.ondelete(at_uninstall=False)
    def _unlink_if_draft_or_cancel(self):
        if any(requisition.state not in ('draft', 'cancel') for requisition in self):
            raise UserError(_('You can only delete draft or cancelled requisitions.'))

    def _get_vendor_price(self, product, uom, **kwargs):
        """ Return the vendor's price for the product, in the agreement's currency
        and in the given unit, or 0 if the vendor has none. """
        seller_info = self.vendor_id and product.with_company(self.company_id)._select_seller(
            partner_id=self.vendor_id, date=self.date_start, uom_id=uom, **kwargs)
        if not seller_info:
            return 0.0
        price = seller_info['currency_id']._convert(
            seller_info['price_discounted'], self.currency_id, self.company_id, self.date_start, round=False)
        return product.uom_id._compute_price(price, uom)

    def action_add_from_catalog(self):
        res = super().action_add_from_catalog()
        kanban_view_id = self.env.ref('purchase.product_view_kanban_catalog_purchase_only').id
        res['views'][0] = (kanban_view_id, 'kanban')
        res['search_view_id'] = [self.env.ref('purchase.product_view_search_catalog').id, 'search']
        return res

    def _get_action_add_from_catalog_extra_context(self):
        return {
            **super()._get_action_add_from_catalog_extra_context(),
            'precision': self.env['decimal.precision'].precision_get('Product Unit'),
            'is_purchase_document': True,
            'search_default_sold_by_vendor_id': self.vendor_id.id,
            'partner_id': self.vendor_id.id,
        }

    def _get_catalog_currency(self):
        return self.currency_id or super()._get_catalog_currency()

    def _is_readonly(self) -> bool:
        return super()._is_readonly() or self.state in ('done', 'cancel')

    def _show_prices(self) -> bool:
        return bool(self.vendor_id)

    def _get_product_catalog_default_prices(self, products, *, uom=None, **kwargs):
        return {
            product.id: self._get_vendor_price(product, uom or product.uom_id, quantity=None, ordered_by='min_qty')
            for product in products if self.vendor_id
        }

    def _get_product_catalog_product_data(self, product, **kwargs):
        res = super()._get_product_catalog_product_data(product, **kwargs)
        seller_info = self.vendor_id and product.with_company(self.company_id)._select_seller(
            partner_id=self.vendor_id, quantity=None, date=self.date_start, ordered_by='min_qty')
        if seller_info:
            res['min_qty'] = seller_info['uom_id']._compute_quantity(seller_info['min_qty'], product.uom_id)
        return res

    def _get_product_catalog_uom_data(self, product, uom, **kwargs):
        res = super()._get_product_catalog_uom_data(product, uom, **kwargs)
        if 'availableUoms' in res:
            res['availableUoms'] = (product._get_available_uoms() | product.seller_ids.uom_id | uom).read(['name', 'factor'])
        return res

    def _catalog_prepare_new_line_vals(self, child_field, product, quantity, uom, **kwargs):
        return {
            **super()._catalog_prepare_new_line_vals(child_field, product, quantity, uom, **kwargs),
            'price_unit': self._get_vendor_price(product, uom, quantity=quantity),
        }


class PurchaseRequisitionLine(models.Model):
    _name = 'purchase.requisition.line'
    _inherit = ['analytic.mixin', 'product.catalog.line.mixin']
    _description = "Purchase Requisition Line"
    _rec_name = 'product_id'
    _order = 'sequence, id'

    sequence = fields.Integer(string='Sequence', default=10)
    display_type = fields.Selection([
        ('line_section', "Section"),
        ('line_subsection', "Subsection"),
        ('line_note', "Note"),
    ], default=False, help="Technical field for UX purpose.")
    name = fields.Text(string='Line Description')
    product_id = fields.Many2one('product.product', string='Product', domain=[('purchase_ok', '=', True)])
    uom_id = fields.Many2one(
        'uom.uom', 'Unit',
        compute='_compute_uom_id', store=True, readonly=False, precompute=True)
    product_qty = fields.Float(string='Quantity', digits='Product Unit')
    product_description_variants = fields.Char('Description')
    price_unit = fields.Float(
        string='Unit Price', min_display_digits='Product Price', default=0.0,
        compute="_compute_price_unit", readonly=False, store=True)
    price_subtotal = fields.Monetary(compute='_compute_price_subtotal', string='Amount', store=True)
    qty_ordered = fields.Float(compute='_compute_ordered_qty', string='Ordered')
    requisition_id = fields.Many2one('purchase.requisition', required=True, string='Purchase Agreement', ondelete='cascade', index=True)
    purchase_line_ids = fields.One2many(
        'purchase.order.line',
        'requisition_line_id',
    )
    currency_id = fields.Many2one('res.currency', related='requisition_id.currency_id')
    company_id = fields.Many2one('res.company', related='requisition_id.company_id', string='Company', store=True, readonly=True)
    supplier_info_ids = fields.One2many('product.supplierinfo', 'purchase_requisition_line_id')
    parent_id = fields.Many2one(
        'purchase.requisition.line',
        string="Parent Section Line",
        compute='_compute_parent_id',
    )
    received_qty = fields.Float(compute='_compute_received_qty', string="Received")
    remaining_qty = fields.Float(compute='_compute_remaining_qty', string="Remaining")
    lead_time = fields.Integer(
        compute='_compute_lead_time',
        inverse='_inverse_lead_time',
        store=True,
        readonly=False,
    )

    @api.depends('supplier_info_ids.delay')
    def _compute_lead_time(self):
        for line in self:
            if line.supplier_info_ids:
                line.lead_time = line.supplier_info_ids[:1].delay

    def _inverse_lead_time(self):
        for line in self:
            line.supplier_info_ids.filtered(lambda s: s.delay != line.lead_time).write({
                'delay': line.lead_time,
            })

    @api.depends('requisition_id.name', 'remaining_qty', 'uom_id.name')
    @api.depends_context('show_remaining_qty')
    def _compute_display_name(self):
        """ With `show_remaining_qty` in the context (e.g. on vendor pricelists), the
        line is named after its agreement and the quantity left to order on it. """
        if not self.env.context.get('show_remaining_qty'):
            return super()._compute_display_name()
        for line in self:
            line.display_name = _(
                "%(agreement)s - %(quantity)s %(unit)s left",
                agreement=line.requisition_id.name,
                quantity=formatLang(self.env, line.remaining_qty, dp='Product Unit'),
                unit=line.uom_id.name,
            )

    def get_record_default_action(self, access_uid=None):
        # an agreement line is opened through its agreement
        return self.requisition_id.get_record_default_action(access_uid=access_uid)

    @api.depends('product_qty', 'qty_ordered')
    def _compute_remaining_qty(self):
        for line in self:
            line.remaining_qty = line.product_qty - line.qty_ordered

    @api.depends('purchase_line_ids.state', 'purchase_line_ids.qty_received', 'purchase_line_ids.uom_id')
    def _compute_received_qty(self):
        for line in self:
            if line.display_type:
                line.received_qty = 0.0
                continue

            total_received = 0.0
            for po_line in line.purchase_line_ids.filtered(lambda l: l.state in ('purchase', 'done')):
                if po_line.uom_id != line.uom_id:
                    total_received += po_line.uom_id._compute_quantity(
                        po_line.qty_received, line.uom_id
                    )
                else:
                    total_received += po_line.qty_received

            line.received_qty = total_received

    @api.constrains('display_type', 'product_id')
    def _check_line_type(self):
        for line in self:
            if line.display_type and line.product_id:
                raise ValidationError(_("A section or note line cannot have a product."))
            if not line.display_type and not line.product_id:
                raise ValidationError(_("A product is required on purchase agreement lines."))

    @api.depends('display_type', 'product_qty', 'price_unit')
    def _compute_price_subtotal(self):
        for line in self:
            line.price_subtotal = 0.0 if line.display_type else line.product_qty * line.price_unit

    def _compute_parent_id(self):
        purchase_requisition_lines = set(self)
        for requisition, lines in self.grouped('requisition_id').items():
            if not requisition:
                lines.parent_id = False
                continue
            last_section = False
            last_subsection = False
            for line in requisition.line_ids.sorted('sequence'):
                if line.display_type == 'line_section':
                    last_section = line
                    if line in purchase_requisition_lines:
                        line.parent_id = False
                    last_subsection = False
                elif line.display_type == 'line_subsection':
                    if line in purchase_requisition_lines:
                        line.parent_id = last_section
                    last_subsection = line
                elif line in purchase_requisition_lines:
                    line.parent_id = last_subsection or last_section

    @api.depends('purchase_line_ids.state', 'purchase_line_ids.product_qty', 'purchase_line_ids.uom_id')
    def _compute_ordered_qty(self):
        for line in self:
            if line.display_type:
                line.qty_ordered = 0.0
                continue
            total = 0.0
            for po_line in line.purchase_line_ids.filtered(lambda l: l.state == 'purchase'):
                if po_line.uom_id != line.uom_id:
                    total += po_line.uom_id._compute_quantity(po_line.product_qty, line.uom_id)
                else:
                    total += po_line.product_qty
            line.qty_ordered = total

    @api.depends('product_id')
    def _compute_uom_id(self):
        for line in self:
            line.uom_id = line.product_id.uom_id

    @api.depends('product_id', 'company_id', 'requisition_id.date_start', 'product_qty', 'uom_id', 'requisition_id.vendor_id', 'requisition_id.currency_id')
    def _compute_price_unit(self):
        for line in self:
            # Once the agreement is confirmed, only its new lines get the vendor's price
            if not line.product_id or (line.requisition_id.state != 'draft' and line._origin):
                continue
            if price := line.requisition_id._get_vendor_price(line.product_id, line.uom_id, quantity=line.product_qty):
                line.price_unit = price

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('display_type'):
                vals.update(self._get_display_line_vals())
        lines = super().create(vals_list)
        for line in lines:
            if line.display_type:
                continue
            if line.requisition_id.requisition_type == 'blanket_order' and line.requisition_id.state not in ['draft', 'cancel', 'done']:
                if line.price_unit < 0.0:
                    raise UserError(_("You cannot have a negative unit price for an already confirmed blanket order."))
                # Without a price, wait for the buyer to fill it in
                if line.price_unit:
                    line._create_missing_supplier_info()
        return lines

    def write(self, vals):
        if 'display_type' in vals and self.filtered(lambda line: line.display_type != vals.get('display_type')):
            raise UserError(_("You cannot change the type of a purchase agreement line. Instead you should delete the current line and create a new line of the proper type."))
        if vals.get('display_type'):
            vals = dict(vals, **self._get_display_line_vals())
        res = super().write(vals)
        if 'product_id' in vals or 'uom_id' in vals:
            # Keep the SupplierInfo in line with the product and the unit its price is expressed in
            for line in self.filtered('supplier_info_ids'):
                line.supplier_info_ids.sudo().write({
                    'product_id': line.product_id.id,
                    'product_tmpl_id': line.product_id.product_tmpl_id.id,
                    'uom_id': line.uom_id.id,
                })
        if 'price_unit' not in vals:
            return res
        confirmed_lines = self.filtered(lambda line:
            line.requisition_id.requisition_type == 'blanket_order' and
            line.requisition_id.state not in ['draft', 'cancel', 'done'])
        if (vals['price_unit'] < 0.0 and confirmed_lines) or (not vals['price_unit'] and confirmed_lines.supplier_info_ids):
            raise UserError(_("You cannot have a negative or unit price of 0 for an already confirmed blanket order."))
        # If the price is updated, we have to update the related SupplierInfo
        self.supplier_info_ids.write({'price': vals['price_unit']})
        if vals['price_unit']:
            for line in confirmed_lines:
                line._create_missing_supplier_info()
        return res

    @api.model
    def _get_display_line_vals(self):
        return {
            'product_id': False,
            'product_qty': 0.0,
            'uom_id': False,
            'price_unit': 0.0,
        }

    def _delete_extra(self):
        yield from super()._delete_extra()
        to_unlink = self.filtered(lambda r: r.requisition_id.state not in ['draft', 'cancel', 'done'])
        yield to_unlink.supplier_info_ids

    def _create_missing_supplier_info(self):
        self.ensure_one()
        if not self.env['product.supplierinfo'].search_count([
            ('product_id', '=', self.product_id.id),
            ('partner_id', '=', self.requisition_id.vendor_id.id),
            ('purchase_requisition_line_id', '!=', False),
        ], limit=1):
            self._create_supplier_info()

    def _create_supplier_info(self):
        self.ensure_one()
        purchase_requisition = self.requisition_id
        if not self.display_type and purchase_requisition.requisition_type == 'blanket_order' and purchase_requisition.vendor_id:
            # create a supplier_info only in case of blanket order
            self.env['product.supplierinfo'].sudo().create({
                'partner_id': purchase_requisition.vendor_id.id,
                'product_id': self.product_id.id,
                'uom_id': self.uom_id.id,
                'product_tmpl_id': self.product_id.product_tmpl_id.id,
                'price': self.price_unit,
                'currency_id': self.requisition_id.currency_id.id,
                'purchase_requisition_line_id': self.id,
                'date_start': self.requisition_id.date_start,
                'date_end': self.requisition_id.date_end,
                'delay': self.lead_time,
                # a blanket order pricelist is used in priority over any other pricelist, regardless of price
                'sequence': 0,
            })

    def _get_section_totals(self, totals_field):
        """Return the total/subtotal amount of purchase agreement lines linked to section."""
        self.ensure_one()
        section_lines = self._get_section_lines()
        return sum(section_lines.mapped(totals_field))

    def _get_section_lines(self):
        self.ensure_one()
        return self.requisition_id.line_ids.filtered(self._is_line_in_section)

    def _is_line_in_section(self, line):
        """Return whether the line is a direct or indirect child of the section."""
        self.ensure_one()
        is_direct_child = line.parent_id == self
        is_indirect_child = (
            self.display_type == 'line_section'
            and line.parent_id
            and line.parent_id.display_type == 'line_subsection'
            and line.parent_id.parent_id == self
        )
        return is_direct_child or is_indirect_child

    def _prepare_purchase_order_line(self, name, product_qty=0.0, price_unit=0.0, taxes_ids=False):
        self.ensure_one()
        if self.display_type:
            return {
                'display_type': self.display_type,
                'name': self.name,
                'sequence': self.sequence,
                'requisition_line_id': self._origin.id or self.id,
            }
        if self.product_description_variants:
            name += '\n' + self.product_description_variants
        date_planned = fields.Datetime.now()
        if self.requisition_id.date_start:
            date_planned = max(date_planned, fields.Datetime.to_datetime(self.requisition_id.date_start))
        date_planned += relativedelta(days=self.lead_time)
        return {
            'name': name,
            'product_id': self.product_id.id,
            'uom_id': self.uom_id.id,
            'product_qty': product_qty,
            'price_unit': price_unit,
            'tax_ids': [(6, 0, taxes_ids)],
            'date_planned': date_planned,
            'analytic_distribution': self.analytic_distribution,
            'sequence': self.sequence,
            'requisition_line_id': self._origin.id or self.id,
        }

    def action_add_from_catalog(self):
        requisition = self.env['purchase.requisition'].browse(self.env.context.get('order_id'))
        return requisition.with_context(child_field='line_ids').action_add_from_catalog()

    def _get_quantity_field(self) -> str:
        return 'product_qty'

    def _get_product_uom_field(self) -> str:
        return 'uom_id'

    def _get_catalog_unit_price(self, *args, **kwargs) -> float:
        return self[0].price_unit

    def _update_catalog_quantity(self, quantity, uom, **kwargs):
        old_uom, old_price = self.uom_id, self.price_unit
        super()._update_catalog_quantity(quantity, uom, **kwargs)
        if self.uom_id != old_uom and (
            self.requisition_id.state != 'draft'
            or not self.requisition_id._get_vendor_price(self.product_id, uom, quantity=quantity)
        ):
            # No vendor's price applied for the new unit, convert the current one
            self.price_unit = old_uom._compute_price(old_price, self.uom_id)
