from collections import defaultdict
from datetime import datetime, time, UTC

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools import DEFAULT_SERVER_DATETIME_FORMAT, frozendict, get_lang
from odoo.tools.float_utils import float_compare, float_round


class PurchaseOrderLine(models.Model):
    _name = 'purchase.order.line'
    _inherit = [
        'analytic.mixin',
        'res.currency.rate.consolidation.mixin',
        'product.catalog.line.mixin',
    ]
    _description = 'Purchase Order Line'
    _order = 'order_id, sequence, id'
    _rec_names_search = ('name', 'order_id.name')

    name = fields.Text(
        string='Description', compute='_compute_price_unit_and_date_planned_and_name', store=True, readonly=False)
    label = fields.Text(string="Label", compute="_compute_label", inverse="_inverse_label")
    sequence = fields.Integer(string='Sequence', default=10)
    product_qty = fields.Float(string='Quantity', digits='Product Unit', required=True)
    product_uom_qty = fields.Float(string='Total Quantity', compute='_compute_product_uom_qty', store=True)
    date_planned = fields.Datetime(
        string='Expected Arrival', index=True,
        compute="_compute_price_unit_and_date_planned_and_name", readonly=False, store=True,
        help="Delivery date expected from vendor. This date respectively defaults to vendor pricelist lead time then today's date.")
    discount = fields.Float(
        string="Discount (%)",
        compute='_compute_price_unit_and_date_planned_and_name',
        min_display_digits='Discount', aggregator='avg',
        store=True, readonly=False)
    tax_ids = fields.Many2many(
        comodel_name='account.tax',
        relation='account_tax_purchase_order_line_rel',
        column1='purchase_order_line_id',
        column2='account_tax_id',
        string='Taxes',
        context={'active_test': False, 'hide_original_tax_ids': True},
    )
    document_tax_mode = fields.Selection(related='order_id.document_tax_mode')
    allowed_uom_ids = fields.Many2many('uom.uom', compute='_compute_allowed_uom_ids')
    uom_id = fields.Many2one('uom.uom', string='Unit', ui_domain="[('id', 'in', allowed_uom_ids)]", ondelete='restrict')
    product_id = fields.Many2one('product.product', string='Product', domain=[('purchase_ok', '=', True)], change_default=True, index='btree_not_null', ondelete='restrict')
    product_type = fields.Selection(related='product_id.type', readonly=True)
    price_unit = fields.Float(
        string='Unit Price', required=True, min_display_digits='Product Price', aggregator='avg',
        compute="_compute_price_unit_and_date_planned_and_name", readonly=False, store=True)
    price_unit_product_uom = fields.Float(
        string='Unit Price Product UoM', min_display_digits='Product Price', compute="_compute_price_unit_product_uom",
        help="The Price of one unit of the product's Unit of Measure", aggregator='avg', store=True)
    price_unit_discounted = fields.Float('Unit Price (Discounted)', compute='_compute_price_unit_discounted')

    price_subtotal = fields.Monetary(compute='_compute_amount', string='Subtotal', store=True)
    price_subtotal_to_invoice = fields.Monetary(compute='_compute_price_subtotal_to_invoice', string='To Invoice')
    price_total = fields.Monetary(compute='_compute_amount', string='Total', store=True)
    price_tax = fields.Float(compute='_compute_amount', string='Tax', store=True)
    non_deductible_tax = fields.Float(compute='_compute_amount', store=True)

    order_id = fields.Many2one('purchase.order', string='Order Reference', index=True, required=True, ondelete='cascade')

    company_id = fields.Many2one('res.company', related='order_id.company_id', string='Company', store=True, readonly=True, index=True)
    state = fields.Selection(related='order_id.state')

    invoice_lines = fields.One2many('account.move.line', 'purchase_line_id', string="Bill Lines", readonly=True, copy=False)
    matched_invoice_count = fields.Integer(compute="_compute_matched_invoice_count", string='Matched Invoices Count')

    # Replace by invoiced Qty
    qty_invoiced = fields.Float(compute='_compute_qty_invoiced', string="Billed Qty", digits='Product Unit', store=True)

    qty_received_method = fields.Selection([('manual', 'Manual')], string="Received Qty Method", compute='_compute_qty_received_method', store=True,
        help="According to product configuration, the received quantity can be automatically computed by mechanism:\n"
             "  - Manual: the quantity is set manually on the line\n"
             "  - Stock Moves: the quantity comes from confirmed pickings\n")
    qty_received = fields.Float("Received Qty", compute='_compute_qty_received', inverse='_inverse_qty_received', compute_sudo=True, store=True, digits='Product Unit')
    qty_received_manual = fields.Float("Manual Received Qty", digits='Product Unit', copy=False)
    qty_to_invoice = fields.Float(compute='_compute_qty_invoiced', string='To Invoice Quantity', store=True, readonly=True,
                                  digits='Product Unit')
    qty_to_invoice_raw = fields.Float(compute='_compute_qty_to_invoice_raw', string='Not Invoiced Quantity', store=True, digits='Product Unit',
                                  help="Ordered quantity not invoiced. This may or may not include quantities that won't be invoiced, depending on the product's Control Policy.")

    # Same than `qty_received` and `qty_to_invoice` but non-stored and depending of the context.
    qty_received_at_date = fields.Float(
        string="Received",
        compute='_compute_qty_received_at_date',
        digits='Product Unit'
    )
    qty_invoiced_at_date = fields.Float(
        string="Billed",
        compute='_compute_qty_invoiced_at_date',
        digits='Product Unit'
    )

    amount_to_invoice_at_date = fields.Float(string='Amount', compute='_compute_amount_to_invoice_at_date')

    accrual_move_ids = fields.Many2many(
        comodel_name='account.move',
        relation='purchase_order_line_accrual_move_rel',
        column1='order_line_id',
        column2='move_id',
        string="Accrual Entries",
        copy=False,
        help="Accrual entries generated for this line, so it isn't accrued again while one is "
             "still standing (posted, not yet reversed or cancelled).",
    )

    prepaid_expense = fields.Boolean(
        string='Prepaid Expense', search='_search_prepaid_expense', store=False)
    bill_to_receive = fields.Boolean(
        string='Bill to Receive', search='_search_bill_to_receive', store=False)

    partner_id = fields.Many2one('res.partner', related='order_id.partner_id', string='Partner', readonly=True, store=True, index='btree_not_null')
    currency_id = fields.Many2one(related='order_id.currency_id', string='Currency')
    date_order = fields.Datetime(related='order_id.date_order', string='Order Deadline', readonly=True)
    date_approve = fields.Datetime(related="order_id.date_approve", string='Confirmation Date', readonly=True)
    tax_calculation_rounding_method = fields.Selection(
        related='company_id.tax_calculation_rounding_method',
        string='Tax calculation rounding method', readonly=True)
    display_type = fields.Selection([
        ('line_section', "Section"),
        ('line_subsection', "Subsection"),
        ('line_note', "Note")], default=False, help="Technical field for UX purpose.")
    is_downpayment = fields.Boolean()
    selected_seller_id = fields.Many2one('product.supplierinfo', compute='_compute_selected_seller_id', help='Technical field to get the vendor pricelist used to generate this line')

    _accountable_required_fields = models.Constraint(
        'CHECK(display_type IS NOT NULL OR is_downpayment OR (product_id IS NOT NULL AND uom_id IS NOT NULL AND date_planned IS NOT NULL))',
        'Missing required fields on accountable purchase order line.',
    )
    _non_accountable_null_fields = models.Constraint(
        'CHECK(display_type IS NULL OR (product_id IS NULL AND price_unit = 0 AND product_uom_qty = 0 AND uom_id IS NULL AND date_planned is NULL))',
        'Forbidden values on non-accountable purchase order line',
    )
    product_template_attribute_value_ids = fields.Many2many(related='product_id.product_template_attribute_value_ids', readonly=True)
    product_no_variant_attribute_value_ids = fields.Many2many('product.template.attribute.value', string='Product attribute values that do not create variants', ondelete='restrict')
    purchase_line_warn_msg = fields.Text(compute='_compute_purchase_line_warn_msg')
    parent_id = fields.Many2one(
        'purchase.order.line',
        string="Parent Section Line",
        compute='_compute_parent_id',
    )
    section_line_ids = fields.Many2many(
        'purchase.order.line',
        compute='_compute_section_line_ids',
    )  # The lines of this section or subsection, see `_is_line_in_section`.
    technical_price_unit = fields.Float(help="Technical field for price computation", readonly=False, store=True,
                                        compute='_compute_price_unit_and_date_planned_and_name')

    @api.depends('product_qty', 'price_unit', 'tax_ids', 'discount', 'document_tax_mode')
    def _compute_amount(self):
        AccountTax = self.env['account.tax']
        for line in self:
            company = line.company_id or self.env.company
            base_line = line._prepare_base_line_for_taxes_computation()
            AccountTax._add_tax_details_in_base_line(base_line, company)
            AccountTax._round_base_lines_tax_details([base_line], company)
            line.price_subtotal = base_line['tax_details']['total_excluded_currency']
            line.price_total = base_line['tax_details']['total_included_currency']
            line.price_tax = line.price_total - line.price_subtotal
            line.non_deductible_tax = sum(
                tax_data['tax_amount_currency'] * tax_data['tax'].non_deductible_amount
                for tax_data in base_line['tax_details']['taxes_data']
            )

    def _prepare_base_line_for_taxes_computation(self):
        """ Convert the current record to a dictionary in order to use the generic taxes computation method
        defined on account.tax.

        :return: A python dictionary.
        """
        self.ensure_one()
        company = self.order_id.company_id or self.env.company
        res = self.env['account.tax']._prepare_base_line_for_taxes_computation(
            self,
            tax_ids=self.tax_ids,
            quantity=self.product_qty,
            partner_id=self.order_id.partner_id,
            currency_id=self.order_id.currency_id or company.currency_id,
            rate=self.order_id.currency_rate,
            name=self.name,
            product_uom_id=self.uom_id,
        )
        return res

    @api.depends('invoice_lines.move_id')
    def _compute_matched_invoice_count(self):
        for line in self:
            line.matched_invoice_count = len(line.invoice_lines.move_id)

    def _compute_tax_id(self):
        for line in self:
            line = line.with_company(line.company_id)
            fpos = line.order_id.fiscal_position_id or line.order_id.fiscal_position_id._get_fiscal_position(line.order_id.partner_id)
            # filter taxes by company
            taxes = line.product_id.supplier_taxes_id._filter_taxes_by_company(line.company_id)
            line.tax_ids = fpos.map_tax(taxes)

    @api.depends('discount', 'price_unit')
    def _compute_price_unit_discounted(self):
        for line in self:
            line.price_unit_discounted = line.price_unit * (1 - line.discount / 100)

    @api.depends('uom_id', 'price_unit')
    def _compute_price_unit_product_uom(self):
        for line in self:
            line.price_unit_product_uom = not line.display_type and not line.is_downpayment and line.uom_id._compute_price(line.price_unit, line.product_id.uom_id)

    @api.depends('invoice_lines.move_id.state', 'invoice_lines.quantity', 'qty_received', 'product_uom_qty', 'order_id.state', 'product_id.purchase_method')
    def _compute_qty_invoiced(self):
        invoiced_quantities = self._prepare_qty_invoiced()
        for line in self:
            line.qty_invoiced = invoiced_quantities[line]

            # compute qty_to_invoice
            if line.order_id.state == 'purchase':
                if line.product_id.purchase_method == 'purchase':
                    line.qty_to_invoice = line.product_qty - line.qty_invoiced
                else:
                    line.qty_to_invoice = line.qty_received - line.qty_invoiced
            else:
                line.qty_to_invoice = 0

    @api.depends('name', 'order_id.name', 'qty_to_invoice', 'uom_id.name', 'price_unit', 'currency_id', 'product_id.display_name')
    @api.depends_context('display_order_name', 'formatted_display_name')
    def _compute_display_name(self):
        if self.env.context.get('formatted_display_name') and self.env.context.get('display_order_name'):
            for line in self:
                price = line.currency_id.format(line.price_unit_discounted)
                header = f"**{line.order_id.name}**\t{line.qty_to_invoice} {line.uom_id.name}\t{price}"
                detail = f"--{line.name}--"
                line.display_name = f"{header}\n{detail}"
        elif self.env.context.get('display_order_name'):
            for line in self:
                line.display_name = line.order_id.name
        else:
            super()._compute_display_name()

    @api.depends('price_subtotal', 'product_qty', 'qty_to_invoice')
    def _compute_price_subtotal_to_invoice(self):
        for line in self:
            line.price_subtotal_to_invoice = line.price_subtotal / line.product_qty * line.qty_to_invoice if line.product_qty else 0

    @api.depends('product_qty', 'qty_invoiced')
    def _compute_qty_to_invoice_raw(self):
        for line in self:
            line.qty_to_invoice_raw = line.product_qty - line.qty_invoiced

    @api.depends('qty_invoiced')
    @api.depends_context('accrual_entry_date')
    def _compute_qty_invoiced_at_date(self):
        if not self._date_in_the_past():
            for line in self:
                line.qty_invoiced_at_date = line.qty_invoiced
            return
        invoiced_quantities = self._prepare_qty_invoiced()
        for line in self:
            line.qty_invoiced_at_date = invoiced_quantities[line]

    def _prepare_qty_invoiced(self):
        # Compute qty_invoiced
        invoiced_qties = defaultdict(float)
        for line in self:
            for inv_line in line._get_invoice_lines():
                if inv_line.move_id.state not in ['cancel'] or inv_line.move_id.payment_state == 'invoicing_legacy':
                    if inv_line.move_id.move_type == 'in_invoice':
                        invoiced_qties[line] += inv_line.product_uom_id._compute_quantity(inv_line.quantity, line.uom_id, round=False)
                    elif inv_line.move_id.move_type == 'in_refund':
                        invoiced_qties[line] -= inv_line.product_uom_id._compute_quantity(inv_line.quantity, line.uom_id, round=False)
        return invoiced_qties

    def _get_invoice_lines(self):
        self.ensure_one()
        if self.env.context.get('accrual_entry_date'):
            accrual_date = fields.Date.from_string(self.env.context['accrual_entry_date'])
            return self.invoice_lines.filtered(
                lambda l: l.move_id.invoice_date and l.move_id.invoice_date <= accrual_date
            )
        elif excluded_ids := self.env.context.get('excluded_aml_ids'):
            return self.invoice_lines.filtered(lambda il: il.ids[0] not in excluded_ids)
        else:
            return self.invoice_lines

    @api.depends('product_id.purchase_line_warn_msg')
    def _compute_purchase_line_warn_msg(self):
        has_warning_group = self.env.user.has_group('purchase.group_warning_purchase')
        for line in self:
            line.purchase_line_warn_msg = line.product_id.purchase_line_warn_msg if has_warning_group else ""

    @api.depends('product_id', 'product_id.type')
    def _compute_qty_received_method(self):
        for line in self:
            if line.product_id and line.product_id.type in ['consu', 'service']:
                line.qty_received_method = 'manual'
            else:
                line.qty_received_method = False

    @api.depends('qty_received_method', 'qty_received_manual')
    def _compute_qty_received(self):
        received_qties = self._prepare_qty_received()
        for line in self:
            if not line.qty_received or line in received_qties:
                line.qty_received = received_qties[line]

    @api.depends('qty_received')
    @api.depends_context('accrual_entry_date')
    def _compute_qty_received_at_date(self):
        if not self._date_in_the_past():
            for line in self:
                line.qty_received_at_date = line.qty_received
            return
        received_quantities = self._prepare_qty_received()
        for line in self:
            line.qty_received_at_date = received_quantities[line]

    def _prepare_qty_received(self):
        received_qties = defaultdict(float)
        for line in self:
            if line.qty_received_method == 'manual':
                received_qties[line] = line.qty_received_manual or 0.0
            else:
                received_qties[line] = 0.0
        return received_qties

    @api.onchange('qty_received')
    def _inverse_qty_received(self):
        """ When writing on qty_received, if the value should be modify manually (`qty_received_method` = 'manual' only),
            then we put the value in `qty_received_manual`. Otherwise, `qty_received_manual` should be False since the
            received qty is automatically compute by other mecanisms.
        """
        for line in self:
            if line.qty_received_method == 'manual':
                line.qty_received_manual = line.qty_received
            else:
                line.qty_received_manual = 0.0

    @api.depends('product_id', 'product_id.seller_ids', 'partner_id', 'product_qty', 'order_id.date_order', 'uom_id')
    def _compute_selected_seller_id(self):
        for line in self:
            if line.product_id:
                line.selected_seller_id = line._get_seller_info().get('supplierinfo')
            else:
                line.selected_seller_id = False

    @api.depends('price_unit_discounted', 'qty_invoiced_at_date', 'qty_received_at_date')
    @api.depends_context('accrual_entry_date')
    def _compute_amount_to_invoice_at_date(self):
        for line in self:
            line.amount_to_invoice_at_date = line._get_qty_to_invoice_at_date() * line.price_unit_discounted

    def _get_qty_to_invoice_at_date(self):
        """Return the quantity to invoice at the accrual date."""
        self.ensure_one()
        return self.qty_received_at_date - self.qty_invoiced_at_date

    def _get_accrual_domain(self, date=False):
        """ Reused by account.accrued.orders.wizard and stock_account's Stock Valuation report.
        When `date` is given, also restrict to lines that need an accrual entry as of it: the
        ones currently out of sync, or that were out of sync as of `date` but have since been
        settled (nothing left to accrue today). Extended by `purchase_stock`, which can also
        detect a receipt-side mismatch via stock moves.
        Lines with an accrual entry still active as of `date` are left out, their mismatch was
        already accounted for.
        """
        domain = Domain([
            ('state', '=', 'purchase'),
            ('display_type', '=', False),
            ('is_downpayment', '=', False),
        ])
        accrual_entry_date = date or fields.Date.to_date(self.env.context.get('accrual_entry_date')) or fields.Date.context_today(self)
        domain &= Domain(
            'accrual_move_ids',
            'any' if self.env.context.get('already_accrued') else 'not any',
            self.env['account.move']._get_active_accrual_domain(accrual_entry_date),
        )
        if date:
            domain &= Domain.OR([
                [('qty_to_invoice', '!=', 0)],
                [
                    ('order_id.invoice_status', 'in', ('to invoice', 'invoiced')),
                    ('order_id.receipt_status', 'in', ('pending', 'partial')),
                ],
                [('invoice_lines.move_id.date', '>', date)],
            ])
        return domain

    def _search_prepaid_expense(self, operator, value):
        if operator != 'in':
            return NotImplemented
        po_lines = self.env['purchase.order.line'].search(self._get_accrual_domain())
        ids = [line.id for line in po_lines if (line.qty_invoiced_at_date and line.qty_invoiced_at_date > line.qty_received_at_date)]
        return Domain([('id', 'in', ids)])

    def _search_bill_to_receive(self, operator, value):
        if operator != 'in':
            return NotImplemented
        po_lines = self.env['purchase.order.line'].search(self._get_accrual_domain())
        ids = [line.id for line in po_lines if (line.qty_invoiced_at_date and line.qty_invoiced_at_date > line.qty_received_at_date)]
        return Domain([('id', 'in', ids)])

    @api.model
    def _get_accrual_line_ids(self, mode=False, date=False, extra_domain=None):
        """ Order lines whose invoiced and received quantities are out of sync, i.e. that need
        an accrual entry as of `date` (today if not given). `mode` splits the result by the
        direction of the mismatch: 'prepaid' (invoiced ahead of receipt) or 'bill_to_receive'
        (received ahead of invoicing). Reused by the `prepaid_expense`/`bill_to_receive` filters
        and by `res.company._get_accrual_candidate_lines`.
        """
        if not date:
            date = fields.Date.to_date(self.env.context.get('accrual_entry_date'))
        accrual_entry_date = date or fields.Date.context_today(self)
        # The date is also put in the context for the stock overrides using no date in _get_accrual_domain
        domain = self.with_context(accrual_entry_date=fields.Date.to_string(accrual_entry_date))._get_accrual_domain(accrual_entry_date)
        if extra_domain:
            domain &= extra_domain
        order_lines = self.env['purchase.order.line'].search(domain)
        # Applied after the search: flushing pending computations with this
        # context would corrupt the stored quantities with at-date values.
        order_lines = order_lines.with_context(accrual_entry_date=fields.Date.to_string(accrual_entry_date))
        if mode == 'prepaid':
            order_lines = order_lines.filtered(lambda l: l.amount_to_invoice_at_date < 0)
        elif mode == 'bill_to_receive':
            order_lines = order_lines.filtered(lambda l: l.amount_to_invoice_at_date > 0)
        return order_lines

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if values.get('display_type', self.default_get(['display_type'])['display_type']):
                values.update(product_id=False, price_unit=0, product_uom_qty=0, uom_id=False, date_planned=False)
            else:
                values.update(self._prepare_add_missing_fields(values))
            # keeping technical_price_unit apart flags an imported price as
            # manually set, so a later recompute does not replace it
            if values.get('price_unit') and not values.get('technical_price_unit') \
                    and not self.env.context.get('import_file'):
                values['technical_price_unit'] = values['price_unit']

        lines = super().create(vals_list)
        for line in lines:
            if line.product_id and line.order_id.state == 'purchase' and not self.env.context.get('skip_intercompany_sync'):
                msg = _("Extra line with %s ", line.product_id.display_name)
                line.order_id.message_post(body=msg)
        return lines

    def write(self, vals):
        values = vals
        if 'display_type' in values and self.filtered(lambda line: line.display_type != values.get('display_type')):
            raise UserError(_("You cannot change the type of a purchase order line. Instead you should delete the current line and create a new line of the proper type."))

        if any(field in values for field in ('product_qty', 'price_unit')) and not self.env.context.get('skip_intercompany_sync'):
            precision = self.env['decimal.precision'].precision_get('Product Unit')
            for line in self:
                if line.order_id.state != 'purchase':
                    continue
                render_values = {}
                if (
                    'product_qty' in values
                    and float_compare(line.product_qty, values['product_qty'], precision_digits=precision) != 0
                ):
                    render_values['product_qty'] = float_round(values['product_qty'], precision_digits=precision)
                if (
                    'price_unit' in values
                    and float_compare(line.price_unit, values['price_unit'], precision_digits=precision) != 0
                ):
                    render_values['price_unit'] = values['price_unit']
                if render_values:
                    line.order_id.message_post_with_source(
                        'purchase.track_po_line_template',
                        render_values={**render_values, 'line': line},
                        subtype_xmlid='mail.mt_note',
                    )

        if 'qty_received' in values:
            for line in self:
                line._track_qty_received(values['qty_received'])
        return super().write(values)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_purchase(self):
        for line in self:
            if line.order_id.state == 'purchase' and line.display_type not in ['line_section', 'line_subsection', 'line_note']:
                state_description = {state_desc[0]: state_desc[1] for state_desc in self._fields['state']._description_selection(self.env)}
                raise UserError(_('Cannot delete a purchase order line which is in state “%s”.', state_description.get(line.state)))

    @api.model
    def _get_date_planned(self, seller_info, po=False):
        """Return the datetime value to use as Schedule Date (``date_planned``) for
           PO Lines that correspond to the given product.seller_ids,
           when ordered at `date_order_str`.

           :param dict seller_info: used to fetch the delivery delay
                                    (if empty, the delay is 0)
           :param Model po: purchase.order, necessary only if the PO line is
                            not yet attached to a PO.
           :rtype: datetime
           :return: desired Schedule Date for the PO line
        """
        date_order = po.date_order if po else self.order_id.date_order
        delay = seller_info.get('delay', 0)
        if date_order:
            return date_order + relativedelta(days=delay)
        else:
            return datetime.today() + relativedelta(days=delay)

    @api.depends('product_id', 'order_id.partner_id')
    def _compute_analytic_distribution(self):
        cache = {}
        for line in self:
            if not line.display_type:
                arguments = frozendict({
                    "product_id": line.product_id.id,
                    "product_categ_id": line.product_id.categ_id.id,
                    "partner_id": line.order_id.partner_id.id,
                    "partner_category_id": line.order_id.partner_id.category_id.ids,
                    "company_id": line.company_id.id,
                })
                if arguments not in cache:
                    cache[arguments] = self.env['account.analytic.distribution.model']._get_distribution(arguments)
                line.analytic_distribution = cache[arguments] or line.analytic_distribution

    @api.onchange('product_id')
    def onchange_product_id(self):
        # TODO: Remove when onchanges are replaced with computes
        if not self.product_id or self.env.context.get("first_onchange_call"):
            return
        if self.env.context.get('origin_po_id') and self.product_qty:
            self._compute_tax_id()
            return

        # Reset date, price and quantity since _onchange_quantity will provide default values
        self.price_unit = self.product_qty = self.technical_price_unit = 0.0

        self._product_id_change()

        self._suggest_quantity()

    def _product_id_change(self):
        if not self.product_id:
            return

        self.uom_id = self.product_id.uom_id
        product_lang = self.product_id.with_context(
            lang=get_lang(self.env, self.partner_id.lang).code,
            partner_id=None,
            company_id=self.company_id.id,
        )
        self.name = self._get_product_purchase_description(product_lang)

        self._compute_tax_id()

    @api.depends('product_id', 'product_id.uom_id', 'product_id.uom_ids', 'product_id.extra_uom_ids', 'product_id.seller_ids', 'product_id.seller_ids.uom_id')
    def _compute_allowed_uom_ids(self):
        for line in self:
            seller_uom = line.product_id.seller_ids.filtered(
                lambda s: s.product_id.id in {False, line.product_id.id},
            ).uom_id
            line.allowed_uom_ids = line.product_id._get_available_uoms() | seller_uom

    @api.depends('product_qty', 'uom_id', 'company_id', 'order_id.partner_id')
    def _compute_price_unit_and_date_planned_and_name(self):
        for line in self:
            if not line.product_id or line.invoice_lines or not line.company_id or self.env.context.get('skip_uom_conversion') or (line.technical_price_unit != line.price_unit):
                continue

            seller_info = line._get_seller_info()

            if seller_info or not line.date_planned:
                line.date_planned = line._get_date_planned(seller_info).strftime(DEFAULT_SERVER_DATETIME_FORMAT)

            if not line.name:
                product_ctx = {'lang': get_lang(line.env, line.partner_id.lang).code}
                line.name = line._get_product_purchase_description(line.product_id.with_context(product_ctx))

            supplier_taxes = line.product_id.supplier_taxes_id._filter_taxes_by_company(line.company_id)
            # If no seller, use the standard price. It needs a proper currency conversion.
            if not seller_info:
                if line.price_unit and line.uom_id == line._origin.uom_id and line.partner_id == line._origin.partner_id \
                        and not line.product_id._has_vendor_pricelist(line.partner_id, line.company_id):
                    # Avoid to modify the price unit if there is no price list for this partner and
                    # the line has already one to avoid to override unit price set manually.
                    continue
                line.discount = 0
                po_line_uom = line.uom_id or line.product_id.uom_id
                price_unit = line.env['account.tax']._fix_tax_included_price_company(
                    line.product_id.uom_id._compute_price(line.product_id.standard_price, po_line_uom),
                    supplier_taxes,
                    line.tax_ids,
                    line.company_id,
                    document_tax_mode=line.document_tax_mode,
                )
                price_unit = line.product_id.cost_currency_id._convert(
                    price_unit,
                    line.currency_id,
                    line.company_id,
                    line.date_order or fields.Date.context_today(line),
                    False
                )
                line._reset_price_unit(line.product_id._adapt_price_unit_to_document_tax_mode(
                    price_unit,
                    supplier_taxes,
                    line.uom_id,
                    line.document_tax_mode,
                    ),
                )

            else:
                price_unit = line.env['account.tax']._fix_tax_included_price_company(seller_info['price'], supplier_taxes, line.tax_ids, line.company_id, document_tax_mode=line.document_tax_mode)
                price_unit = seller_info['currency_id']._convert(price_unit, line.currency_id, line.company_id, line.date_order or fields.Date.context_today(line), False)
                line.price_unit = line.technical_price_unit = line.product_id._adapt_price_unit_to_document_tax_mode(
                    seller_info['uom_id']._compute_price(price_unit, line.uom_id),
                    supplier_taxes,
                    line.uom_id,
                    line.document_tax_mode,
                )
                line.discount = seller_info['discount'] or 0.0

    def _reset_price_unit(self, price_unit):
        self.ensure_one()
        self.update({
            'price_unit': price_unit,
            'technical_price_unit': price_unit,
        })

    @api.depends("product_id", "selected_seller_id", "partner_id.lang", "name")
    def _compute_label(self):
        for line in self:
            if not line.product_id:
                line.label = line.name
                continue

            product_display_name = line._get_product_display_name()
            if not line.name:
                line.label = product_display_name
            elif line.name.splitlines()[0] == product_display_name:
                # If description already holds the product name, use it as label
                line.label = line.name
            else:
                line.label = product_display_name + "\n" + line.name

    def _inverse_label(self):
        for line in self:
            display_name = line._get_product_display_name()

            if display_name and line.label:
                line.name = (
                    line.label
                    .removeprefix(display_name)
                    .removeprefix("\n")
                )
            else:
                line.name = line.label

    def _get_product_display_name(self):
        self.ensure_one()
        if not self.product_id:
            return ""

        product = self.product_id.with_context(
            seller_id=self.selected_seller_id.id,
            lang=get_lang(self.env, self.partner_id.lang).code,
        )
        return product.display_name

    @api.depends('uom_id', 'product_qty', 'product_id.uom_id')
    def _compute_product_uom_qty(self):
        for line in self:
            if line.product_id and line.product_id.uom_id != line.uom_id:
                line.product_uom_qty = line.uom_id._compute_quantity(line.product_qty, line.product_id.uom_id)
            else:
                line.product_uom_qty = line.product_qty

    def _get_gross_price_unit(self):
        self.ensure_one()
        price_unit = self.price_unit
        if self.discount:
            price_unit = price_unit * (1 - self.discount / 100)
        if self.tax_ids:
            qty = self.product_qty or 1
            price_unit = self.tax_ids.compute_all(
                price_unit,
                currency=self.order_id.currency_id,
                quantity=qty,
                rounding_method='round_globally',
            )['total_void']
            price_unit = price_unit / qty
        if self.uom_id.id != self.product_id.uom_id.id:
            price_unit *= self.product_id.uom_id.factor / self.uom_id.factor
        return price_unit

    def _compute_parent_id(self):
        purchase_order_lines = set(self)
        for order, lines in self.grouped('order_id').items():
            if not order:
                lines.parent_id = False
                continue
            last_section = False
            last_sub = False
            for line in order.order_line.sorted('sequence'):
                if line.display_type == 'line_section':
                    last_section = line
                    if line in purchase_order_lines:
                        line.parent_id = False
                    last_sub = False
                elif line.display_type == 'line_subsection':
                    if line in purchase_order_lines:
                        line.parent_id = last_section
                    last_sub = line
                elif line in purchase_order_lines:
                    line.parent_id = last_sub or last_section

    @api.depends(
        'order_id.order_line.display_type',
        'order_id.order_line.parent_id',
        'order_id.order_line.sequence',
    )
    def _compute_section_line_ids(self):
        self._assign_section_line_ids(self, self.order_id.order_line)

    def action_add_from_catalog(self):
        order = self.env['purchase.order'].browse(self.env.context.get('order_id'))
        return order.with_context(child_field='order_line').action_add_from_catalog()

    def _get_quantity_field(self) -> str:
        return "product_qty"

    def _get_product_uom_field(self) -> str:
        return "uom_id"

    def _get_catalog_unit_price(self, *args, **kwargs) -> float:  # noqa: ARG002
        return self[0].price_unit_discounted

    def _can_be_unlinked_from_catalog(self):
        return super()._can_be_unlinked_from_catalog() and self.state in {'draft', 'sent'}

    def _update_catalog_quantity(self, quantity, uom, **kwargs) -> float:
        if uom and self.uom_id != uom:
            old_uom = self.uom_id
            self.uom_id = uom.id
            # For real records, _origin == self, so the compute method's
            # _origin check always passes and skips price recomputation
            # when there's no vendor pricelist. Convert the price manually.
            if not self.selected_seller_id:
                self.price_unit = self.technical_price_unit = old_uom._compute_price(
                    self.price_unit, self.uom_id
                )

        super()._update_catalog_quantity(quantity, uom, **kwargs)

    def action_open_invoices(self):
        self.ensure_one()
        invoice_ids = self.invoice_lines.move_id.ids
        action = {
            'res_model': 'account.move',
            'type': 'ir.actions.act_window',
        }
        if len(invoice_ids) == 1:
            action.update({
                'view_mode': 'form',
                'res_id': invoice_ids[0],
            })
        else:
            action.update({
                'name': self.env._("Matching Invoices"),
                'domain': [('id', 'in', invoice_ids)],
                'view_mode': 'list,form',
            })
        return action

    def _suggest_quantity(self):
        ''' Suggest a minimal quantity based on the seller
        '''
        if not self.product_id:
            return
        date = self.order_id.date_order and self.order_id.date_order.date() or fields.Date.context_today(self)
        seller_min_qty = self.product_id.seller_ids\
            .filtered(lambda r: r.partner_id == self.order_id.partner_id and
                      (not r.product_id or r.product_id == self.product_id) and
                      (not r.date_start or r.date_start <= date) and
                      (not r.date_end or r.date_end >= date))\
            .sorted(key=lambda r: r.min_qty)
        if seller_min_qty:
            self.product_qty = seller_min_qty[0].min_qty or 1.0
            self.uom_id = seller_min_qty[0].uom_id
        else:
            self.product_qty = 1.0

    def _get_product_purchase_description(self, product_lang):
        self.ensure_one()
        name = product_lang.description_purchase or ""
        product_lang_no_variant_attribute_value_ids = self.with_context(
            product_lang.env.context
        ).product_no_variant_attribute_value_ids
        for no_variant_attribute_value in product_lang_no_variant_attribute_value_ids:
            if name:
                name += "\n"
            name += (
                f"{no_variant_attribute_value.attribute_id.name}: {no_variant_attribute_value.name}"
            )
        return name

    def _prepare_account_move_line(self, move=False):
        self.ensure_one()
        aml_currency = move and move.currency_id or self.currency_id
        date = move and move.date or fields.Date.context_today(self)

        res = {
            'display_type': self.display_type or 'product',
            'name': self.name,
            'product_id': self.product_id.id,
            'product_uom_id': self.uom_id.id,
            'quantity': -self.qty_to_invoice if move and move.move_type == 'in_refund' else self.qty_to_invoice,
            'discount': self.discount,
            'price_unit': self.currency_id._convert(self.price_unit, aml_currency, self.company_id, date, round=False),
            'tax_ids': [(6, 0, self.tax_ids.ids)],
            'purchase_line_id': self.id,
            'is_downpayment': self.is_downpayment,
            'document_tax_mode': self.document_tax_mode,
        }
        if self.is_downpayment and self.invoice_lines:
            res['account_id'] = self.invoice_lines.account_id[:1].id
        return res

    @api.model
    def _prepare_add_missing_fields(self, values):
        """ Deduce missing required fields from the onchange """
        res = {}
        onchange_fields = ['name', 'price_unit', 'product_qty', 'uom_id', 'tax_ids', 'date_planned', 'discount']
        if values.get('order_id') and values.get('product_id') and any(f not in values for f in onchange_fields):
            line = self.new(values)
            line.onchange_product_id()
            for field in onchange_fields:
                if field not in values:
                    res[field] = line._fields[field].convert_to_write(line[field], line)
        return res

    @api.model
    def _prepare_purchase_order_line(self, product_id, product_qty, product_uom, company_id, partner_id, po):
        values = self.env.context.get('procurement_values', {})
        uom_po_qty = product_uom._compute_quantity(product_qty, product_id.uom_id, rounding_method='HALF-UP')
        # _select_seller is used if the supplier have different price depending
        # the quantities ordered.
        today = fields.Date.context_today(self)
        seller_info = product_id.with_company(company_id)._select_seller(
            partner_id=partner_id,
            quantity=product_qty if values.get('force_uom') else uom_po_qty,
            date=max(fields.Date.context_today(self, timestamp=po.date_order), today),
            uom_id=product_uom if values.get('force_uom') else product_id.uom_id,
            params={'force_uom': values.get('force_uom')}
        )
        seller_uom = seller_info.get('uom_id', product_uom)
        if seller_info and seller_uom != product_uom:
            uom_po_qty = product_id.uom_id._compute_quantity(uom_po_qty, seller_uom, rounding_method='HALF-UP')

        tax_domain = self.env['account.tax']._check_company_domain(company_id)
        product_taxes = product_id.supplier_taxes_id.filtered_domain(tax_domain)
        taxes = po.fiscal_position_id.map_tax(product_taxes)

        if seller_info:
            price_unit = (seller_uom._compute_price(seller_info['price'], product_uom) if product_uom else seller_info['price'])
            price_unit = self.env['account.tax']._fix_tax_included_price_company(
            price_unit, product_taxes, taxes, company_id, self.document_tax_mode)
        else:
            price_unit = 0
        if price_unit and seller_info and po.currency_id and seller_info['currency_id'] != po.currency_id:
            price_unit = seller_info['currency_id']._convert(
                price_unit, po.currency_id, po.company_id, po.date_order)

        product_lang = product_id.with_prefetch().with_context(
            lang=partner_id.lang,
            partner_id=partner_id.id,
        )

        date_planned = self.order_id.date_planned or self._get_date_planned(seller_info, po=po)
        discount = seller_info.get('discount') or 0.0

        return {
            'name': product_lang.description_purchase or '',
            'product_qty': product_qty if product_uom else uom_po_qty,
            'product_id': product_id.id,
            'uom_id': product_uom.id or seller_uom.id,
            'price_unit': price_unit,
            'date_planned': date_planned,
            'tax_ids': [(6, 0, taxes.ids)],
            'order_id': po.id,
            'discount': discount,
        }

    def _convert_to_middle_of_day(self, date):
        """Return a datetime which is the noon of the input date(time) according
        to order user's time zone, convert to UTC time.
        """
        return datetime.combine(date, time(12), tzinfo=self.order_id.get_order_timezone()).astimezone(UTC).replace(tzinfo=None)

    @api.model
    def _date_in_the_past(self):
        if not 'accrual_entry_date' in self.env.context:
            return False
        accrual_date = fields.Date.from_string(self.env.context['accrual_entry_date'])
        return accrual_date and accrual_date < fields.Date.context_today(self)

    def _update_date_planned(self, updated_date):
        self.date_planned = updated_date

    def _track_qty_received(self, new_qty):
        self.ensure_one()
        # don't track anything when coming from the accrued expense entry wizard, as it is only computing fields at a past date to get relevant amounts
        # and doesn't actually change anything to the current record
        if  self.env.context.get('accrual_entry_date'):
            return
        if new_qty != self.qty_received and self.order_id.state == 'purchase':
            self.order_id.message_post_with_source(
                'purchase.track_po_line_qty_received_template',
                render_values={'line': self, 'qty_received': new_qty},
                subtype_xmlid='mail.mt_note',
            )

    def _validate_analytic_distribution(self):
        for line in self:
            if line.display_type:
                continue
            line._validate_distribution(
                product=line.product_id.id,
                business_domain='purchase_order',
                company_id=line.company_id.id,
            )

    def action_open_order(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'purchase.order',
            'res_id': self.order_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }

    def _merge_po_line(self, rfq_line):
        self.product_qty += rfq_line.product_qty

    def _get_select_sellers_params(self):
        self.ensure_one()
        return {
            "order_id": self.order_id,
            "force_uom": True,
        }

    def _get_seller_info(self):
        self.ensure_one()
        return self.product_id._select_seller(
            partner_id=self.partner_id,
            quantity=abs(self.product_qty),
            date=fields.Date.context_today(self, timestamp=self.order_id.date_order),
            uom_id=self.uom_id,
            params=self._get_select_sellers_params())

    def _get_section_totals(self):
        return sum(self._get_section_lines().mapped('price_subtotal'))

    def _get_section_lines(self):
        self.ensure_one()
        return self.section_line_ids
