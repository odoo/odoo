from odoo import Command, api, fields, models
from odoo.exceptions import RedirectWarning, UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import float_round

from odoo.addons.l10n_pt_certification.models.account_move_line import (
    DEFER_LINE_AMOUNT_CHECK,
)
from odoo.addons.l10n_pt_sale.models.l10n_pt_at_series import (
    AT_SERIES_SALES_DOCUMENT_TYPES,
    AT_SERIES_WORKING_DOCUMENT_SAFT_TYPE_MAP,
)


class SaleOrderLine(models.Model):
    _name = 'sale.order.line'
    _inherit = ['sale.order.line', 'l10n_pt.priced.line.mixin']

    # As core's `discount`: the one the pricelist shows, unless another is typed.
    l10n_pt_line_discount = fields.Float(
        compute='_compute_l10n_pt_line_discount',
        store=True,
        readonly=False,
        precompute=True,
        default=None,
    )

    def _l10n_pt_get_document(self):
        self.ensure_one()
        return self.order_id

    def _l10n_pt_takes_global_discount(self):
        # EXTENDS l10n_pt_certification
        # A down payment is a share of lines already discounted.
        return super()._l10n_pt_takes_global_discount() and not self.is_downpayment

    @api.depends('product_id', 'product_uom_id', 'product_uom_qty')
    def _compute_l10n_pt_line_discount(self):
        # As core's `_compute_discount`, which keeps the discount of a line when pricelists show none.
        discount_enabled = self.env['product.pricelist.item']._is_discount_feature_enabled()
        precision = self.env['decimal.precision'].precision_get('Discount')
        for line in self:
            discount = line.l10n_pt_line_discount
            if line.order_id.country_code == 'PT':
                if not line.product_id or line.display_type:
                    discount = 0.0
                elif discount_enabled and line.order_id.pricelist_id and line.product_uom_id:
                    discount = 0.0
                    if line.pricelist_item_id._show_discount():
                        company_line = line.with_company(line.company_id)
                        base_price = company_line._get_pricelist_price_before_discount()
                        if base_price > 0:
                            price = company_line._get_pricelist_price()
                            discount = max(0.0, float_round((base_price - price) / base_price * 100, precision_digits=precision))
            line.l10n_pt_line_discount = discount

    @api.depends('l10n_pt_line_discount')
    def _compute_discount(self):
        # EXTENDS sale
        # Combines the line discount and the order's global discount.
        pt_lines = self.filtered(lambda line: line.order_id.country_code == 'PT')
        super(SaleOrderLine, self - pt_lines)._compute_discount()
        for line in pt_lines:
            line._l10n_pt_set_discount()

    @api.model_create_multi
    def create(self, vals_list):
        given_vals_list = [dict(vals) for vals in vals_list]
        lines = super().create(vals_list)
        lines._l10n_pt_keep_given_discounts(given_vals_list)
        lines._l10n_pt_name_product_in_label()
        lines._l10n_pt_check_total_unchanged()
        return lines

    def write(self, vals):
        if 'order_id' in vals:
            target = self.env['sale.order'].browse(vals['order_id'])
            moved = self.filtered(lambda line: line.order_id != target)
            if moved and (moved.order_id | target)._l10n_pt_issued():
                raise UserError(self.env._("You cannot move lines from or to an issued Portuguese quotation or sales order."))
        res = super().write(vals)
        if {'name', 'product_id'} & vals.keys():
            self._l10n_pt_name_product_in_label()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_l10n_pt_issued(self):
        self._l10n_pt_check_total_unchanged()

    def _l10n_pt_check_total_unchanged(self):
        """Refuse adding or removing the lines of ``self`` when it changes the signed total of an issued order."""
        # Core locks the existing lines only. Lines without amount are let through: core adds the down payments
        # and the products added to a delivery as such.
        if (issued := self.order_id._l10n_pt_issued()) and self.filtered(lambda line: line.order_id in issued and line.price_total):
            raise UserError(self.env._("You cannot add or remove lines on an issued Portuguese quotation or sales order."))

    def _l10n_pt_is_labelled(self):
        # EXTENDS l10n_pt_certification
        # A down payment is described in words ("Down payment of ...").
        self.ensure_one()
        return (
            not self.display_type
            and bool(self.product_id)
            and not self.is_downpayment
            and self.order_id._l10n_pt_country_ok()
        )

    def _l10n_pt_get_label_lang(self):
        # EXTENDS l10n_pt_certification
        self.ensure_one()
        return self.order_id._get_lang()

    def _compute_name(self):
        # EXTENDS sale
        # PT orders use the products' name on Portuguese documents, whichever company is active.
        pt_lines = self.filtered(lambda line: line.order_id.country_code == 'PT')
        super(SaleOrderLine, (self - pt_lines).with_context(l10n_pt_frozen_product_name=False))._compute_name()
        super(SaleOrderLine, pt_lines.with_context(l10n_pt_frozen_product_name=True))._compute_name()

    @api.constrains('tax_ids')
    def _check_l10n_pt_tax_id(self):
        self.filtered(lambda line: not line.display_type and line.order_id.country_code == 'PT')._l10n_pt_check_taxes()

    @api.constrains('price_subtotal')
    def _check_l10n_pt_negative_lines(self):
        if non_positive_lines := self.filtered(
            lambda line: not line.display_type
            and line.order_id.country_code == 'PT'
            and (
                (line.price_total <= 0.0 and not line.is_downpayment)
                or (line.price_unit <= 0.0 and line.is_downpayment)
            ),
        ):
            if any(line.price_total < 0.0 for line in non_positive_lines):
                raise ValidationError(self.env._(
                    "You cannot create a %s with negative lines on it. "
                    "To add a discount, add a Line Discount or a Global Discount.",
                    non_positive_lines[0].order_id.type_name,
                ))
            raise ValidationError(self.env._(
                "%s lines with an amount of 0 are not allowed.", non_positive_lines[0].order_id.type_name,
            ))

    def _prepare_invoice_line(self, **optional_values):
        values = super()._prepare_invoice_line(**optional_values)
        if self.order_id.country_code == 'PT':
            values['l10n_pt_line_discount'] = self.l10n_pt_line_discount
            # A PT invoice line needs a product; core leaves down payment lines without one.
            if self.is_downpayment and not self.display_type and not values.get('product_id'):
                product = self.company_id._l10n_pt_get_down_payment_product()
                values['product_id'] = product.id
                values['product_uom_id'] = values.get('product_uom_id') or product.uom_id.id
        return values


class SaleOrder(models.Model):
    _name = 'sale.order'
    _inherit = ['sale.order', 'l10n_pt.hashed.document.mixin', 'l10n_pt.priced.document.mixin']

    _l10n_pt_date_field = "date_order"
    _l10n_pt_document_type_depends = ('state', 'country_code')

    l10n_pt_at_series_id = fields.Many2one(
        compute='_compute_l10n_pt_at_series_id',
        readonly=False,
        store=True,
        # The companies as in `_l10n_pt_company_domain`.
        domain="""[
            ('active', '=', True),
            ('document_type', '=', l10n_pt_document_type),
            '|',
                '&', ('company_id', '=', company_id), ('company_exclusive_series', '=', True),
                '&', ('company_id', 'parent_of', company_id), ('company_exclusive_series', '=', False),
        ]""",
    )
    l10n_pt_document_type = fields.Selection(selection_add=AT_SERIES_SALES_DOCUMENT_TYPES)
    l10n_pt_quotation_id = fields.Many2one(
        comodel_name='sale.order',
        string="Quotation",
        copy=False,
        index='btree_not_null',
        ondelete='set null',
        help="The quotation from which this sales order was created.",
    )
    l10n_pt_sales_order_ids = fields.One2many(
        comodel_name='sale.order',
        inverse_name='l10n_pt_quotation_id',
        string="Sales Orders",
        copy=False,
        help="Sales orders created from this quotation.",
    )
    l10n_pt_sales_order_count = fields.Integer(compute="_compute_l10n_pt_sales_order_count", string="Sales Order Count")
    l10n_pt_ordered = fields.Boolean(
        string="Ordered",
        compute='_compute_l10n_pt_ordered',
        search='_search_l10n_pt_ordered',
        help="A sales order was confirmed from this quotation, and is not cancelled.",
    )

    ####################################
    # COMPUTE, INVERSE AND CONSTRAINS
    ####################################

    @api.depends('state', 'company_id', 'l10n_pt_document_type')
    def _compute_l10n_pt_at_series_id(self):
        at_series_model = self.env['l10n_pt.at.series']
        # An issued order keeps its series, even ended. Confirming a quotation in place changes its document
        # type, so also its series.
        sale_orders = self.filtered(lambda so: (
            so.state != 'cancel'
            and so.l10n_pt_document_type
            and not so.l10n_pt_document_number
            and (
                not so.l10n_pt_at_series_id.active
                or so.l10n_pt_at_series_id.document_type != so.l10n_pt_document_type
                # The order's company was changed.
                or not so.l10n_pt_at_series_id.filtered_domain(at_series_model._l10n_pt_company_domain(so.company_id))
            )
        ))
        # Not grouped by state: an issued quotation confirmed by core's `action_confirm` is in state 'sale' but
        # remains a quotation.
        for (company, document_type), orders in sale_orders.grouped(lambda o: (o.company_id, o.l10n_pt_document_type)).items():
            series_domain = Domain([
                *at_series_model._l10n_pt_company_domain(company),
                ('active', '=', True),
                ('document_type', '=', document_type),
            ])
            # Check the series too: the orders being computed have their new type and company but still their
            # old series.
            last_order = self.env['sale.order'].search([
                ('company_id', '=', company.id),
                ('l10n_pt_document_type', '=', document_type),
                ('l10n_pt_at_series_id', 'any', series_domain),
            ], order='id desc', limit=1)
            orders.l10n_pt_at_series_id = (
                last_order.l10n_pt_at_series_id or at_series_model.search(series_domain, limit=1)
            )

    @api.depends('l10n_pt_sales_order_ids')
    def _compute_l10n_pt_sales_order_count(self):
        for order in self:
            order.l10n_pt_sales_order_count = len(order.l10n_pt_sales_order_ids)

    @api.depends('l10n_pt_sales_order_ids.state')
    def _compute_l10n_pt_ordered(self):
        for order in self:
            order.l10n_pt_ordered = bool(order._l10n_pt_live_sales_orders())

    def _search_l10n_pt_ordered(self, operator, value):
        if operator != 'in':
            return NotImplemented
        return Domain('l10n_pt_sales_order_ids', 'any', [('state', '!=', 'cancel')])

    @api.constrains('l10n_pt_at_series_id')
    def _check_l10n_pt_at_series_id(self):
        orders = self.filtered(lambda so: so.country_code == 'PT' and so.l10n_pt_document_type)
        if missing_series := orders.filtered(lambda so: not so.l10n_pt_at_series_id):
            document_types = dict(self._fields['l10n_pt_document_type']._description_selection(self.env))
            missing_types = list(dict.fromkeys(missing_series.mapped('l10n_pt_document_type')))
            raise RedirectWarning(
                self.env._(
                    "There is no AT series for the document type %(document_type)s. "
                    "Create a new series or view existing series via the Accounting Settings.",
                    document_type=[document_types[document_type] for document_type in missing_types],
                ),
                self.env['l10n_pt.at.series']._l10n_pt_action_new(missing_types, company_id=missing_series.company_id[:1].id),
                self.env._('Add an AT Series'),
            )
        # An issued order keeps its series, which expires in the normal course of things.
        to_issue = orders.filtered(lambda so: not so.l10n_pt_document_number)
        super(SaleOrder, to_issue)._check_l10n_pt_at_series_id()

    ####################################
    # OVERRIDES
    ####################################

    def action_quotation_send(self):
        if not self.env.context.get('l10n_pt_has_reprint_reason'):
            self._l10n_pt_issue()
            if self.env.context.get('check_document_layout') and any(
                order.country_code == 'PT' and order.l10n_pt_print_version for order in self
            ):
                return {
                    'name': self.env._('Reprint Reason'),
                    'type': 'ir.actions.act_window',
                    'res_model': 'l10n_pt.reprint.reason',
                    'view_mode': 'form',
                    'target': 'new',
                }
        return super().action_quotation_send()

    def write(self, vals):
        # However a quotation is marked sent (wizard, button, pending payment), it is never sent unissued.
        if vals.get('state') == 'sent':
            self.filtered(lambda o: o.state == 'draft')._l10n_pt_issue()
        # The lock is what protects the lines of an issued order (`_get_protected_fields`). It is kept, not refused:
        # core unlocks the subscription that a late payment reopens.
        if 'locked' in vals and not vals['locked'] and (locked := self._l10n_pt_issued().filtered('locked')):
            super(SaleOrder, locked).write({name: value for name, value in vals.items() if name != 'locked'})
            return super(SaleOrder, self - locked).write(vals)
        return super().write(vals)

    def action_unlock(self):
        if self._l10n_pt_issued().filtered('locked'):
            raise UserError(self.env._("An issued Portuguese quotation or sales order cannot be unlocked."))
        return super().action_unlock()

    def _validate_order(self):
        # EXTENDS sale
        # The customer signs the quotation or checks out a cart: confirm as `action_l10n_pt_confirm` does.
        to_copy = self.filtered(lambda o: not o._l10n_pt_confirms_in_place())
        super(SaleOrder, self - to_copy)._validate_order()
        for quotation in to_copy:
            quotation.with_context(send_email=True)._l10n_pt_create_sales_order()

    def action_cancel(self):
        # Cancelling an issued order needs a reason (Portaria 302/2016 4.3.4.3.3): the wizard writes it, then cancels.
        if self._l10n_pt_issued().filtered(lambda o: not o.l10n_pt_cancel_reason):
            return self._l10n_pt_action_cancel_with_reason()
        # An issued order is never unlocked but must be cancellable: skip core's guard on locked orders. A PT
        # order not issued has no Unlock button, so unlock it here.
        pt_orders = self.filtered(lambda o: o.country_code == 'PT')
        issued = pt_orders._l10n_pt_issued()
        (pt_orders - issued).action_unlock()
        issued._action_cancel()
        return super(SaleOrder, self - issued).action_cancel()

    def _action_cancel(self):
        # Every cancellation comes through here, mass cancel and RPC included.
        if self._l10n_pt_issued().filtered(lambda o: not o.l10n_pt_cancel_reason):
            raise UserError(self.env._("An issued Portuguese quotation or sales order can only be cancelled with a reason."))
        res = super()._action_cancel()
        self._l10n_pt_record_cancellation()
        return res

    def action_draft(self):
        if self._l10n_pt_issued().filtered(lambda o: o.state == 'cancel'):
            raise UserError(self.env._("A cancelled Portuguese quotation or sales order that was issued cannot be reset to draft."))
        return super().action_draft()

    def _create_invoices(self, grouped=False, final=False, date=None):
        # The invoice references its orders, so they are issued first.
        self.filtered(lambda so: so.state == 'sale')._l10n_pt_issue()
        # Core credits returned goods with a negative invoice that it then turns into a credit note: check the lines
        # of the result only.
        moves = super(
            SaleOrder, self.with_context(l10n_pt_defer_line_amount_check=DEFER_LINE_AMOUNT_CHECK),
        )._create_invoices(grouped=grouped, final=final, date=date)
        context = dict(moves.env.context)
        context.pop('l10n_pt_defer_line_amount_check', None)
        moves = moves.with_context(context)
        moves.invoice_line_ids._check_l10n_pt_zero_negative_lines()
        return moves

    def _prepare_confirmation_values(self):
        values = super()._prepare_confirmation_values()
        # An issued quotation confirmed in place, e.g. over RPC, keeps the date it was signed with.
        if any(order._l10n_pt_country_ok() and order.l10n_pt_inalterable_hash for order in self):
            values.pop('date_order', None)
        return values

    def _has_to_be_signed(self):
        # A quotation confirmed into a sales order is already accepted.
        return super()._has_to_be_signed() and not self.l10n_pt_sales_order_ids

    def _has_to_be_paid(self):
        return super()._has_to_be_paid() and not self.l10n_pt_sales_order_ids

    def _can_be_edited_on_portal(self):
        return super()._can_be_edited_on_portal() and not self._l10n_pt_issued()

    def _prepare_invoice(self):
        invoice_vals = super()._prepare_invoice()
        if self.country_code == 'PT':
            invoice_vals['l10n_pt_global_discount'] = self.l10n_pt_global_discount
        return invoice_vals

    def _get_invoice_grouping_keys(self):
        # An invoice has one global discount, applied to all its lines.
        return super()._get_invoice_grouping_keys() + ['l10n_pt_global_discount']

    ####################################
    # ACTIONS
    ####################################

    def action_l10n_pt_confirm(self):
        """Confirm in place, or open the sales order confirmed from the issued quotation, creating it if needed."""
        self.ensure_one()
        if not (sales_order := self._l10n_pt_live_sales_orders()[-1:]):
            if self._l10n_pt_confirms_in_place():
                return self.action_confirm()
            sales_order = self._l10n_pt_create_sales_order()
        action = self.env["ir.actions.actions"]._for_xml_id("sale.action_orders")
        action['context'] = dict(self.env.context)
        action['views'] = [(self.env.ref('sale.view_order_form').id, 'form')]
        action['res_id'] = sales_order.id
        return action

    def _l10n_pt_confirms_in_place(self):
        """
        Whether confirming makes the order itself the sales order. An issued PT quotation stays as it was
        presented to the customer: `_l10n_pt_create_sales_order` confirms a new order from it.
        """
        self.ensure_one()
        return not self._l10n_pt_country_ok() or not self.l10n_pt_document_number

    def _l10n_pt_create_sales_order(self, transactions=None):
        """
        Confirm a new sales order from an issued quotation, which stays as issued.

        :param transactions: the quotation's payments, moved to the sales order before it is confirmed
        """
        self.ensure_one()
        if sales_orders := self._l10n_pt_live_sales_orders():
            # One quotation, one order: a repeat order is a duplicated quotation.
            raise UserError(self.env._(
                "The quotation %(quotation)s was already confirmed into the sales order %(sales_order)s.",
                quotation=self.l10n_pt_document_number or self.name,
                sales_order=sales_orders.mapped(lambda so: so.l10n_pt_document_number or so.name),
            ))
        self._l10n_pt_issue()
        sales_order = self.with_context(l10n_pt_create_sales_order=True).copy(default={
            'l10n_pt_quotation_id': self.id,
            'locked': False,
            # The signature accepting the quotation accepts the order; the AT signature covers none of it.
            'signature': self.signature,
            'signed_by': self.signed_by,
            'signed_on': self.signed_on,
        })
        # Compute the type and series under the context that makes the copy a sales order, before dropping it.
        sales_order.flush_recordset(['l10n_pt_document_type', 'l10n_pt_at_series_id'])
        sales_order = sales_order.with_env(self.env)
        if transactions:
            transactions.sale_order_ids = [Command.set(sales_order.ids)]
        sales_order.action_confirm()
        # A quotation issued while a draft (printed, shared) was presented and accepted.
        self.filtered(lambda o: o.state == 'draft').write({'state': 'sent'})
        return sales_order

    def _l10n_pt_is_unissued_document(self):
        """Whether the order is a PT document (a quotation or sales order) not issued yet."""
        self.ensure_one()
        return self.country_code == 'PT' and bool(self.l10n_pt_document_type) and not self.l10n_pt_document_number

    def _l10n_pt_live_sales_orders(self):
        """The sales orders confirmed from this quotation and not cancelled since."""
        self.ensure_one()
        return self.l10n_pt_sales_order_ids.filtered(lambda so: so.state != 'cancel')

    def action_l10n_pt_view_sales_orders(self):
        self.ensure_one()
        sale_orders = self.l10n_pt_sales_order_ids
        result = self.env['ir.actions.act_window']._for_xml_id('sale.action_orders')
        if len(sale_orders) > 1:
            result['domain'] = [('id', 'in', sale_orders.ids)]
        elif len(sale_orders) == 1:
            result['views'] = [(self.env.ref('sale.view_order_form').id, 'form')]
            result['res_id'] = sale_orders.id
        return result

    def action_l10n_pt_view_quotation(self):
        self.ensure_one()
        result = self.env['ir.actions.act_window']._for_xml_id('sale.action_quotations')
        result['views'] = [(self.env.ref('sale.view_order_form').id, 'form')]
        result['res_id'] = self.l10n_pt_quotation_id.id
        return result

    ####################################
    # AT DOCUMENT HOOKS
    ####################################

    def _l10n_pt_get_responsible_issuer(self):
        # Nobody issues the order when the customer accepts or pays online: take whoever issued its quotation,
        # else its salesperson.
        self.ensure_one()
        return self._l10n_pt_first_person(self.l10n_pt_quotation_id.l10n_pt_issue_user_id | self.user_id)

    def _l10n_pt_get_document_type(self):
        self.ensure_one()
        if self.state == 'sale' or self.env.context.get('l10n_pt_create_sales_order'):
            return 'sales_order'
        if self.state in ('draft', 'sent'):
            return 'quotation'
        # An order cancelled before it was issued is not an AT document.
        return False

    def _l10n_pt_get_lines(self):
        return self.order_line.filtered(lambda line: not line.display_type)

    def _l10n_pt_document_is_open(self):
        # Unlike a move or a payment, a quotation stays editable until it is cancelled.
        self.ensure_one()
        return self.state != 'cancel'

    def _l10n_pt_get_gross_total(self):
        # In EUR whatever the order's currency, as the QR code's `O:` (Despacho 8632/2014 2.1.7).
        self.ensure_one()
        return self._l10n_pt_amount_to_eur(self.amount_total)

    def _l10n_pt_get_saft_doc_type(self):
        self.ensure_one()
        return AT_SERIES_WORKING_DOCUMENT_SAFT_TYPE_MAP[self.l10n_pt_document_type]

    def _get_integrity_hash_fields(self):
        if hash_fields := super()._get_integrity_hash_fields():
            return [*hash_fields, 'date_order', 'amount_total', 'partner_id', 'company_id']
        return hash_fields

    def _l10n_pt_post_hash_hook(self):
        self.locked = True

    def _l10n_pt_document_label(self, at_series):
        if at_series.document_type == 'sales_order':
            return self.env._("sales order"), self.env._("sales orders"), self.env._("Sales Orders")
        return self.env._("quotation"), self.env._("quotations"), self.env._("Quotations")

    def _l10n_pt_issue(self):
        """
        Number, sign and lock the orders in one step: no order may exist numbered but unsigned (Despacho
        8632/2014 2.1.1 and 1.11). Call it wherever an order first reaches the customer or another document;
        Preview and the customer's portal page do not issue.
        """
        pt_orders = self.filtered(lambda o: o.country_code == 'PT')
        to_issue = pt_orders.filtered(lambda so: so.l10n_pt_document_type and not so.l10n_pt_document_number)
        to_issue._l10n_pt_date_late_orders()
        to_issue._check_l10n_pt_dates()
        to_issue._check_l10n_pt_at_series_id()
        to_issue._check_l10n_pt_lines_exemption_reasons()
        to_issue._set_l10n_pt_document_number()
        pt_orders._l10n_pt_compute_missing_hashes()

    def _l10n_pt_date_late_orders(self):
        """
        Date now the orders dated before the last one issued in their series: orders are not issued in the
        order they are dated, and `_check_l10n_pt_dates` would refuse them forever.
        """
        last_dates = self._l10n_pt_last_date_per_series()
        late_orders = self.filtered(lambda so: (
            (last_date := last_dates.get(so.l10n_pt_at_series_id)) and so.date_order < last_date
        ))
        if late_orders:
            late_orders.date_order = fields.Datetime.now()

    ####################################
    # QR CODE
    ####################################

    def _l10n_pt_qr_get_totals(self):
        self.ensure_one()
        return self._l10n_pt_qr_format_amount(self.amount_tax), self._l10n_pt_qr_format_amount(self.amount_total)
