# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from functools import partial

from odoo import _, api, models
from odoo.fields import Domain
from odoo.tools import SQL, format_datetime

from .pos_report_handler import report_section


class PosSalesDetailReport(models.AbstractModel):
    """Sales, taxes, payments and session control of POS orders, by session or by period."""
    _name = 'pos.sales.detail.report'
    _inherit = 'pos.report.handler'
    _description = 'POS Sales Detail Report Handler'

    def _get_filters(self):
        return [
            {'type': 'date_range', 'key': 'date_range', 'default': 'month'},
            {'type': 'multi_select', 'key': 'config_ids', 'model': 'pos.config', 'label': _('Point of Sale'), 'icon': 'shopping_bag_speed'},
            {
                'type': 'single_select',
                'key': 'session_id',
                'model': 'pos.session',
                'label': _('Session'),
                'icon': 'schedule',
                'domain': [
                    ('config_id', 'in', 'config_ids'),
                    ('start_at', '>=', 'date_from'),
                    ('start_at', '<=', 'date_to'),
                ],
            },
        ]

    def _get_filter_descriptions(self, options):
        if session_id := options.get('session_id'):
            # A session overrides the date and POS filters.
            return [{'label': _('Session'), 'value': self.env['pos.session'].browse(session_id).name}]

        descriptions = super()._get_filter_descriptions(options)

        if config_ids := options.get('config_ids'):
            configs = self.env['pos.config'].browse(config_ids)
            descriptions.append({
                'label': _('Point of Sale'),
                'value': ', '.join(configs.mapped('name')),
            })

        return descriptions

    def _get_report_name(self, options):
        session = self.env['pos.session'].browse(options.get('session_id'))
        if not session.exists():
            return super()._get_report_name(options)
        return _('Daily Sales Report %s', 'Z' if session.state == 'closed' else 'X')

    def _get_pdf_templates(self):
        templates = super()._get_pdf_templates()
        for key, xml_id in [
            ('header', 'point_of_sale.pos_sales_detail_pdf_header'),
            ('data_row', 'point_of_sale.pos_sales_detail_pdf_data_row'),
        ]:
            if self.env.ref(xml_id, raise_if_not_found=False):
                templates[key] = xml_id
        return templates

    def _get_export_context(self, report, options, export_context):
        session = self.env['pos.session'].browse(options.get('session_id')).exists()
        if session:
            date_start, date_stop, configs = session.start_at, session.stop_at, session.config_id
        else:
            date_start, date_stop = options.get('date_from'), options.get('date_to')
            if config_ids := options.get('config_ids'):
                configs = self.env['pos.config'].browse(config_ids).exists()
            else:
                configs = self.env['pos.config'].browse(
                    config.id for config, in self.env['pos.order']._read_group(self._get_order_domain(options), ['config_id'])
                )

        export_context.update({
            'company': configs.company_id if len(configs.company_id) == 1 else self.env.company,
            'session_name': session.name if session else False,
            'session_state': session.state if session else 'multiple',
            'config_names': configs.mapped('name') if not session else False,
            **{
                key: format_datetime(self.env, date, tz=self.env.context.get('tz')) if date else False
                for key, date in [('date_start', date_start), ('date_stop', date_stop)]
            },
        })
        return super()._get_export_context(report, options, export_context)

    def _get_xlsx_section_columns(self, section):
        columns = super()._get_xlsx_section_columns(section)
        section_id = section.get('section_id')
        if section_id in ('sales', 'refunds'):
            return [{'id': 'discount', 'label': 'Disc', 'type': 'percentage'}, {'id': 'combo_label', 'label': 'Combo'}] + columns
        if section_id == 'invoices':
            return [{'id': 'order_ref', 'label': 'Order Ref'}] + columns
        return columns

    def _get_sections_columns(self):
        """Columns of each root section, also used by its child lines and exports."""
        quantity_digits = self.env['decimal.precision'].precision_get('Product Unit')
        return {
            'sales': [
                {'id': 'price_unit', 'label': _('Unit Price'), 'type': 'monetary', 'align': 'right'},
                {'id': 'qty', 'label': _('Qty'), 'type': 'quantity', 'align': 'right', 'digits': quantity_digits},
                {'id': 'amount_total', 'label': _('Total'), 'type': 'monetary', 'align': 'right'},
            ],
            'refunds': [
                {'id': 'price_unit', 'label': _('Unit Price'), 'type': 'monetary', 'align': 'right'},
                {'id': 'qty', 'label': _('Qty'), 'type': 'quantity', 'align': 'right', 'digits': quantity_digits},
                {'id': 'amount_total', 'label': _('Total'), 'type': 'monetary', 'align': 'right'},
            ],
            'taxes_sales': [
                {'id': 'tax_amount', 'label': _('Tax'), 'type': 'monetary', 'align': 'right'},
                {'id': 'base_amount', 'label': _('Base'), 'type': 'monetary', 'align': 'right'},
                {'id': 'amount_total', 'label': _('Total'), 'type': 'monetary', 'align': 'right'},
            ],
            'taxes_refunds': [
                {'id': 'tax_amount', 'label': _('Tax'), 'type': 'monetary', 'align': 'right'},
                {'id': 'base_amount', 'label': _('Base'), 'type': 'monetary', 'align': 'right'},
                {'id': 'amount_total', 'label': _('Total'), 'type': 'monetary', 'align': 'right'},
            ],
            'payments': [
                {'id': 'amount_total', 'label': _('Amount'), 'type': 'monetary', 'align': 'right'},
            ],
            'discounts': [
                {'id': 'count', 'label': _('Count'), 'type': 'integer', 'align': 'right'},
                {'id': 'amount', 'label': _('Amount'), 'type': 'monetary', 'align': 'right'},
            ],
            'invoices': [
                {'id': 'count', 'label': _('Count'), 'type': 'integer', 'align': 'right'},
                {'id': 'amount_total', 'label': _('Total'), 'type': 'monetary', 'align': 'right'},
            ],
            'session_control': [
                {'id': 'expected', 'label': _('Expected'), 'type': 'monetary', 'align': 'right'},
                {'id': 'counted', 'label': _('Counted'), 'type': 'monetary', 'align': 'right'},
                {'id': 'difference', 'label': _('Diff'), 'type': 'monetary', 'align': 'right'},
            ],
            'opening_notes': [
                {'id': 'note', 'label': _('Note'), 'type': 'string', 'align': 'left'},
            ],
            'closing_notes': [
                {'id': 'note', 'label': _('Note'), 'type': 'string', 'align': 'left'},
            ],
        }

    def _get_currency(self, options):
        """Report display currency."""
        def compute():
            if session_id := options.get('session_id'):
                domain = [('session_ids', '=', session_id)]
            else:
                domain = [('id', 'in', options['config_ids'])] if options.get('config_ids') else []
            currencies = self.env['pos.config'].search(domain).currency_id
            return currencies if len(currencies) == 1 else self.env.company.currency_id

        return self._get_cached('currency', options, compute)

    def _get_receipt_products(self, lines):
        """Group order lines by category then product for the X and Z receipts."""
        qty_precision = self.env['decimal.precision'].precision_get('Product Unit')
        price_precision = self.env['decimal.precision'].precision_get('Product Price')

        categories = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
        for line in lines:
            category = self._get_product_category(line.product_id)
            totals = categories[category.name or _('Not Categorized')][line.product_id]
            refund_sign = -1 if line.order_id.is_refund else 1
            amount = line.currency_id.round(line.price_unit * line.qty * (100 - line.discount) / 100.0) * refund_sign
            totals[0] = round(totals[0] + abs(line.qty), qty_precision)
            totals[1] += amount

        return [
            {
                'name': name,
                'qty': round(sum(qty for qty, amount in products.values()), qty_precision),
                'total_paid': round(sum(amount for qty, amount in products.values()), price_precision),
                'products': sorted([
                    {
                        'product_id': product.id,
                        'product_name': product.display_name,
                        'quantity': qty,
                        'total_paid': amount,
                    }
                    for product, (qty, amount) in products.items()
                ], key=lambda p: p['product_name']),
            }
            for name, products in sorted(categories.items())
        ]

    def _get_receipt_taxes(self, lines):
        taxes = {}
        for line in lines:
            if not line.tax_ids_after_fiscal_position:
                taxes.setdefault(0, {'name': _('No Taxes'), 'tax_amount': 0.0})
                continue
            computed = line.tax_ids_after_fiscal_position.sudo().compute_all(
                line.price_unit * (1 - (line.discount or 0.0) / 100.0),
                line.currency_id, line.qty, product=line.product_id,
                partner=line.order_id.partner_id or False,
            )
            for tax in computed['taxes']:
                taxes.setdefault(tax['id'], {'name': tax['name'], 'tax_amount': 0.0})
                taxes[tax['id']]['tax_amount'] += tax['amount']
        return list(taxes.values())

    def _get_receipt_payments(self, options, orders):
        """Payment totals per method and session, with a zero cash line for sessions without cash payments."""
        currency = self._get_currency(options)
        results = self.env['pos.payment']._read_group(
            [('pos_order_id', 'in', orders.ids)],
            ['session_id', 'payment_method_id'],
            ['amount:sum'],
        )

        totals = defaultdict(float)
        rows = {}
        sessions = orders.session_id
        cash_sessions = set()
        for session, method, amount in results:
            key = (session.id, method.id)
            if key not in rows:
                rows[key] = f'{method.name} {session.name}'
            totals[key] += amount
            if method.type == 'cash':
                cash_sessions.add(session.id)

        payments = [
            {'name': rows[key], 'total': currency.round(amount)}
            for key, amount in totals.items()
        ]

        for session in sessions:
            if session.id not in cash_sessions:
                payments.append({'name': _('Cash %(session_name)s', session_name=session.name), 'total': 0})

        return payments

    @api.model
    def get_sale_details_receipt_data(self, options):
        """Return sales details in the format expected by the receipt generator."""
        session = self.env['pos.session'].browse(options.get('session_id')).exists()
        orders = self.env['pos.order'].search(self._get_order_domain(options))
        cancelled_orders = self.env['pos.order'].search(self._get_order_domain(options, states=('cancel',)))

        refund_lines = orders.lines.filtered(lambda line: line.order_id.is_refund_or_negative())
        sold_lines = orders.lines - refund_lines
        # Global discounts count in taxes but not in products.
        discount_lines = orders.lines.filtered(lambda line: line._is_discount_line())

        total_paid = sum(order.amount_total for order in orders)

        return {
            'products': self._get_receipt_products(sold_lines - discount_lines),
            'refund_products': self._get_receipt_products(refund_lines - discount_lines),
            'cancelled_products': self._get_receipt_products(cancelled_orders.lines),
            'taxes': self._get_receipt_taxes(sold_lines),
            'payments': self._get_receipt_payments(options, orders),
            'currency': {'total_paid': self._get_currency(options).round(total_paid)},
            'session_state': session.state if session else 'multiple',
        }

    def _get_sale_lines_query(self, options, is_refund=None, extra_domain=None):
        """Query of the sale lines matching the report filters."""
        domain = self._get_sale_line_domain(options, is_refund=is_refund)
        if extra_domain:
            domain &= Domain(extra_domain)

        return self.env['pos.order.line']._search(domain)

    def _get_sale_line_totals_query(self, options, is_refund=False, group_fields=(), extra_domain=None):
        """Build the query for sale line totals."""
        query = self._get_sale_lines_query(options, is_refund, extra_domain)

        line_table = query.table
        order_table = line_table._join('order_id')
        config_table = order_table._join('config_id')

        # Keep currencies and conversion dates separate until amounts are converted.
        group_by = [
            config_table['currency_id'],
            line_table['company_id'],
            SQL("CAST(%s AS date)", order_table['date_order']),
            *(line_table[field] for field in group_fields),
        ]
        query.groupby = SQL(", ").join(group_by)

        select = [
            SQL("COALESCE(SUM(ABS(%s)), 0.0)::float", line_table['qty']),
            # Refund subtotals can be stored as absolute amounts. Preserve the
            # discounted line's sign while using its computed tax-excluded amount.
            SQL(
                "COALESCE(SUM(CASE WHEN %s * %s * (100.0 - COALESCE(%s, 0.0)) < 0 "
                "THEN -ABS(%s) ELSE ABS(%s) END), 0.0)::float",
                line_table['price_unit'],
                line_table['qty'],
                line_table['discount'],
                line_table['price_subtotal'],
                line_table['price_subtotal'],
            ),
        ]

        return query, select, group_by

    def _get_sale_line_totals(self, options, is_refund=False, group_fields=(), extra_domain=None):
        """Return quantities and tax-excluded amounts by group in report currency."""
        query, select, group_by = self._get_sale_line_totals_query(options, is_refund, group_fields, extra_domain)

        rows = self.env.execute_query(query.select(*select, *group_by))

        sign = -1 if is_refund else 1
        totals = defaultdict(lambda: [0.0, 0.0])
        for qty, amount, curr_id, comp_id, date_order, *group in rows:
            total = totals[group[0] if len(group) == 1 else tuple(group) if group else 'default']
            total[0] += qty
            total[1] += sign * self._convert_to_report_currency(options, amount, curr_id, comp_id, date_order)
        return totals

    @report_section(id='sales', name='Sales', sequence=10, foldability="expanded")
    def _section_sales(self, options):
        qty, amount = self._get_sale_line_totals(options).get('default', [0.0, 0.0])

        return {
            'name': _('Sales'),
            'foldability': 'expanded' if (qty or amount) else 'static',
            'qty': qty,
            'amount_total': self._get_currency(options).round(amount),
        }

    @report_section(id='category', parent='sales')
    def _section_sales_categories(self, options):
        return self._build_category_lines(options, is_refund=False)

    @report_section(id='product', parent='category')
    def _section_sales_products(self, options):
        return self._build_product_lines(options, is_refund=False)

    @report_section(id='taxes_sales', name='Taxes on Sales', sequence=15)
    def _section_taxes_sales(self, options):
        lines, base = self._get_tax_totals(options)
        tax = sum(tax_amount for tax_amount, _ in lines.values())
        return {
            'name': _('Taxes on Sales'),
            'foldability': 'collapsed',
            'tax_amount': tax,
            'base_amount': base,
            'amount_total': base + tax,
        }

    @report_section(id='tax_line', parent='taxes_sales')
    def _section_taxes_sales_lines(self, options):
        return self._build_tax_lines(options, is_refund=False)

    @report_section(id='refunds', name='Refunds', sequence=20)
    def _section_refunds(self, options):
        qty, amount = self._get_sale_line_totals(options, is_refund=True).get('default', [0.0, 0.0])

        return {
            'name': _('Refunds'),
            'foldability': 'collapsed' if (qty or amount) else 'static',
            'qty': qty,
            'amount_total': self._get_currency(options).round(amount),
        }

    @report_section(id='refund_category', parent='refunds')
    def _section_refunds_categories(self, options):
        return self._build_category_lines(options, is_refund=True)

    @report_section(id='refund_product', parent='refund_category')
    def _section_refunds_products(self, options):
        return self._build_product_lines(options, is_refund=True)

    @report_section(id='taxes_refunds', name='Taxes on Refunds', sequence=25)
    def _section_taxes_refunds(self, options):
        lines, base = self._get_tax_totals(options, is_refund=True)
        tax = sum(tax_amount for tax_amount, _ in lines.values())
        return {
            'name': _('Taxes on Refunds'),
            'foldability': 'collapsed',
            'tax_amount': tax,
            'base_amount': base,
            'amount_total': base + tax,
        }

    @report_section(id='refund_tax_line', parent='taxes_refunds')
    def _section_taxes_refunds_lines(self, options):
        return self._build_tax_lines(options, is_refund=True)

    def _build_category_lines(self, options, is_refund):
        """Sales or refund totals per POS category, sorted by name."""
        product_totals = self._get_sale_line_totals(options, is_refund=is_refund, group_fields=['product_id'])
        products = self.env['product.product'].browse(list(product_totals))

        names = {}
        totals = defaultdict(lambda: [0.0, 0.0])
        for product in products:
            category = self._get_product_category(product)
            names[category.id or 0] = category.name or _('Not Categorized')
            qty, amount = product_totals[product.id]
            totals[category.id or 0][0] += qty
            totals[category.id or 0][1] += amount

        return [
            {
                'record_id': cid,
                'name': names[cid],
                'foldability': 'collapsed',
                'qty': totals[cid][0],
                'amount_total': self._get_currency(options).round(totals[cid][1]),
            }
            for cid in sorted(names, key=lambda cid: str(names[cid] or ''))
        ]

    def _build_product_lines(self, options, is_refund):
        """Product lines of the unfolded category, split by price and discount."""
        category_id = options.get('record_id')
        category_domain = [
            ('product_id.product_tmpl_id.pos_categ_ids', '=', False)
            if not category_id
            else ('product_id.product_tmpl_id.pos_categ_ids', 'in', [category_id]),
        ]
        line_totals = self._get_sale_line_totals(
            options,
            is_refund=is_refund,
            group_fields=['product_id', 'price_unit', 'discount'],
            extra_domain=category_domain,
        )
        # An empty discount and a zero discount are the same, so their lines are merged.
        totals = defaultdict(lambda: [0.0, 0.0])
        for (product_id, price, discount), (qty, amount) in line_totals.items():
            total = totals[product_id, float(price or 0), float(discount or 0)]
            total[0] += qty
            total[1] += amount

        products = self.env['product.product'].browse({key[0] for key in totals})
        products = products.filtered(lambda product: self._get_product_category(product).id == (category_id or False))
        product_ids = set(products.ids)
        combo_lines = self.env['pos.order.line'].search(
            self._get_sale_line_domain(options, is_refund=is_refund)
            & Domain(category_domain)
            & Domain([('combo_line_ids', '!=', False)]),
        )

        combo_labels = {
            (line.product_id.id, line.price_unit, line.discount):
                ' (' + ', '.join(line.combo_line_ids.product_id.mapped('name')) + ')'
            for line in combo_lines
        }

        result = []
        for (product_id, price, discount), (qty, amount) in totals.items():
            if product_id not in product_ids:
                continue
            product = products.browse(product_id)
            result.append({
                'record_id': f'{product_id}_{price}_{discount}'.replace('.', '_'),
                'name': product.display_name,
                'foldability': 'static',
                'qty': qty,
                'amount_total': self._get_currency(options).round(amount),
                'price_unit': price,
                'discount': discount,
                'uom': product.uom_id.name if product.uom_id != self.env.ref('uom.product_uom_unit') else False,
                'combo_label': combo_labels.get((product_id, price, discount), ''),
            })

        return sorted(result, key=lambda line: line['name'])

    def _get_tax_totals(self, options, is_refund=False):
        """Tax totals per tax and the overall base, in the report currency."""
        def compute():
            snapshots = self.env['pos.snapshot']._get(
                'pos.order._snapshot_taxes',
                self._get_order_domain(options),
                self._get_snapshot_session_ids(options),
            )
            result = {kind: [defaultdict(lambda: [0.0, 0.0]), 0.0] for kind in ('sale', 'refund')}
            for session, data in snapshots.items():
                convert = partial(
                    self._convert_to_report_currency, options,
                    from_currency=session.currency_id, company=session.company_id, date=session.start_at,
                )
                for kind, res in result.items():
                    # Refunds are shown as positive amounts, like the refunds section.
                    sign = -1 if kind == 'refund' else 1
                    res[1] += sign * convert(data[f'{kind}_base'])
                    for tax_id, (tax_amount, base_amount) in data[kind].items():
                        total = res[0][int(tax_id)]
                        total[0] += sign * convert(tax_amount)
                        total[1] += sign * convert(base_amount)
            return result

        return self._get_cached('tax_totals', options, compute)['refund' if is_refund else 'sale']

    def _build_tax_lines(self, options, is_refund):
        totals = self._get_tax_totals(options, is_refund)[0]
        taxes = self.env['account.tax'].browse(tax_id for tax_id in totals if tax_id)
        taxes.fetch(['name'])
        tax_names = {tax.id: tax.name for tax in taxes}
        return [
            {
                'record_id': tax_id,
                'name': tax_names.get(tax_id, _('No Taxes')),
                'foldability': 'static',
                'tax_amount': tax_amount,
                'base_amount': base_amount,
                'amount_total': base_amount + tax_amount,
            }
            for tax_id, (tax_amount, base_amount) in sorted(totals.items())
        ]

    @report_section(id='payments', name='Payments', sequence=30)
    def _section_payments(self, options):
        payment_groups = self.env['pos.payment']._read_group(
            [('pos_order_id', 'any', self._get_order_domain(options))],
            ['pos_order_id.currency_id', 'pos_order_id.company_id', 'pos_order_id.date_order:day'],
            ['amount:sum'],
        )

        total = 0.0
        for currency, company, date_order, amount in payment_groups:
            total += self._convert_to_report_currency(options, amount, currency, company, date_order)

        return {
            'name': _('Payments'),
            'foldability': 'collapsed' if payment_groups else 'static',
            'amount_total': self._get_currency(options).round(total),
        }

    def _get_payment_totals_by(self, options, group_field, extra_domain=()):
        """Payment amounts of the filtered orders grouped by a field, in the report currency."""
        groups = self.env['pos.payment']._read_group(
            [('pos_order_id', 'any', self._get_order_domain(options)), *extra_domain],
            [group_field, 'pos_order_id.currency_id', 'pos_order_id.company_id', 'pos_order_id.date_order:day'],
            ['amount:sum'],
        )
        totals = defaultdict(float)
        for record, currency, company, date_order, amount in groups:
            totals[record] += self._convert_to_report_currency(options, amount, currency, company, date_order)
        return totals

    @report_section(id='payment_method', parent='payments')
    def _section_payments_methods(self, options):
        return [
            {
                'record_id': method.id,
                'name': method.name,
                'foldability': 'collapsed',
                'amount_total': self._get_currency(options).round(amount),
            }
            for method, amount in self._get_payment_totals_by(options, 'payment_method_id').items()
        ]

    @report_section(id='payment_method_session', parent='payment_method')
    def _section_payments_method_sessions(self, options):
        method_id = options.get('record_id')
        if not method_id:
            return []

        method = self.env['pos.payment.method'].browse(method_id).exists()
        totals = self._get_payment_totals_by(options, 'session_id', [('payment_method_id', '=', method_id)])
        return [
            {
                'record_id': f'{method_id}_{session.id}',
                'name': f'{method.name} ({session.name})',
                'foldability': 'static',
                'amount_total': self._get_currency(options).round(amount),
            }
            for session, amount in totals.items()
        ]

    @report_section(id='discounts', name='Discounts', sequence=40)
    def _section_discounts(self, options):
        discount_snapshots = self.env['pos.snapshot']._get(
            'pos.order._snapshot_discounts',
            self._get_order_domain(options),
            self._get_snapshot_session_ids(options),
        )

        count = amount = 0
        for session, data in discount_snapshots.items():
            count += data['count']
            amount += self._convert_to_report_currency(
                options, data['amount'], session.currency_id, session.company_id, session.start_at,
            )

        return {
            'name': _('Discounts'),
            'foldability': 'static',
            'count': count,
            'amount': self._get_currency(options).round(amount),
        }

    def _get_singly_invoiced_orders(self, options):
        """Invoiced orders of the report, shared by the three invoice sections of a request."""
        def compute():
            domain = self._get_order_domain(options) & Domain([('account_move', '!=', False)])
            return self.env['pos.order'].search_fetch(
                domain, ['is_singly_invoiced', 'account_move', 'session_id', 'pos_reference'],
            ).filtered('is_singly_invoiced')

        return self._get_cached('singly_invoiced_orders', options, compute)

    @report_section(id='invoices', name='Invoices', sequence=45)
    def _section_invoices(self, options):
        orders = self._get_singly_invoiced_orders(options)

        if not orders:
            return {
                'name': _('Invoices'),
                'foldability': 'static',
                'count': 0,
                'amount_total': 0.0,
            }

        moves = orders.account_move
        total = 0.0
        for move in moves:
            company = move.company_id
            total += self._convert_to_report_currency(options, move.amount_total_signed, company.currency_id, company, move.date)

        return {
            'name': _('Invoices'),
            'foldability': 'collapsed' if moves else 'static',
            'count': len(moves),
            'amount_total': self._get_currency(options).round(total),
        }

    @report_section(id='invoice_session', parent='invoices')
    def _section_invoices_sessions(self, options):
        orders = self._get_singly_invoiced_orders(options)

        if not orders:
            return []

        sessions = defaultdict(set)
        for order in orders:
            sessions[order.session_id].add(order.account_move)

        return [
            {
                'record_id': session.id,
                'name': session.name,
                'foldability': 'collapsed',
                'count': len(moves),
                'amount_total': self._get_currency(options).round(sum(
                    self._convert_to_report_currency(
                        options,
                        move.amount_total_signed,
                        move.company_id.currency_id,
                        move.company_id,
                        move.date,
                    )
                    for move in moves
                )),
            }
            for session, moves in sessions.items()
        ]

    @report_section(id='invoice_line', parent='invoice_session')
    def _section_invoices_lines(self, options):
        session_id = options.get('record_id')
        orders = self._get_singly_invoiced_orders(options).filtered(lambda order: order.session_id.id == session_id)

        if not orders:
            return []

        moves = defaultdict(list)
        for order in orders:
            moves[order.account_move].append(order)

        return [
            {
                'record_id': move.id,
                'name': move.name,
                'foldability': 'static',
                'count': 1,
                'amount_total': self._get_currency(options).round(
                    self._convert_to_report_currency(
                        options,
                        move.amount_total_signed,
                        move.company_id.currency_id,
                        move.company_id,
                        move.date,
                    ),
                ),
                'order_ref': ', '.join(order.pos_reference for order in move_orders if order.pos_reference),
            }
            for move, move_orders in moves.items()
        ]

    @report_section(id='session_control', name='Session Control', sequence=50)
    def _section_session_control(self, options):
        currency = self._get_currency(options)
        lines = self._get_session_control_lines(options)
        # Cash drawers of different sessions cannot be added up, only differences can.
        is_single_session = self._is_session_report(options)
        # Total only counted lines, so expected and counted cover the same lines.
        lines = [line for line in lines if line['counted'] is not None] or lines

        def total(column):
            values = [line[column] for line in lines if line[column] is not None]
            return currency.round(sum(values)) if values else None

        return {
            'name': _('Session Control'),
            'foldability': 'collapsed',
            'expected': total('expected') if is_single_session else None,
            'counted': total('counted') if is_single_session else None,
            'difference': total('difference'),
        }

    @report_section(id='sc_cash_rounding', parent='session_control', sequence=1, foldability='static')
    def _section_session_control_cash_rounding(self, options):
        groups = self.env['pos.order']._read_group(
            self._get_order_domain(options),
            ['session_id', 'date_order:day'],
            ['amount_paid:sum', 'amount_total:sum'],
        )
        rounding = self._get_currency(options).round(sum(
            self._convert_to_report_currency(options, paid - total, session.currency_id, session.company_id, day)
            for session, day, paid, total in groups
        ))

        if not rounding:
            return None
        return {'name': _('Cash Rounding'), 'expected': rounding}

    @report_section(id='sc_method', parent='session_control', sequence=2)
    def _section_session_control_payments(self, options):
        return self._get_session_control_lines(options)

    def _get_session_control_lines(self, options):
        """Session Control lines, computed once per request for both the section total and its lines."""
        def compute():
            report_currency = self._get_currency(options)
            order_domain = self._get_order_domain(options)
            convert = partial(self._convert_to_report_currency, options)

            payment_groups = self.env['pos.payment']._read_group(
                [('pos_order_id', 'any', order_domain)],
                ['session_id', 'payment_method_id', 'currency_id', 'company_id', 'pos_order_id.date_order:day'],
                ['amount:sum'],
            )
            session_by_id = {}
            method_by_id = {}
            cash_keys = set()
            noncash_keys = set()
            expected = defaultdict(float)
            for session, method, currency, company, date_order, amount in payment_groups:
                session_id = session.id
                method_id = method.id
                key = (session_id, method_id)

                session_by_id[session_id] = session
                method_by_id[method_id] = method
                expected[key] += convert(amount, currency, company, date_order)

                if method.type == 'cash':
                    cash_keys.add(key)
                else:
                    noncash_keys.add(key)

            if session_id := options.get('session_id'):
                sessions_in_scope = self.env['pos.session'].browse(session_id).exists()
            else:
                sessions_in_scope = self.env['pos.session'].browse(
                    session.id for session, in self.env['pos.order']._read_group(order_domain, ['session_id'])
                )

            # A session still has cash to reconcile when no orders were paid in cash.
            for session in self.env['pos.session'].browse(session_by_id) | sessions_in_scope:
                if cash_method := session.config_id._get_cash_payment_method():
                    key = (session.id, cash_method.id)
                    expected.setdefault(key, 0.0)
                    cash_keys.add(key)
                    session_by_id[session.id] = session
                    method_by_id[cash_method.id] = cash_method

            if not expected:
                return []

            sessions = self.env['pos.session'].browse(session_by_id.keys())
            sessions.fetch(['name', 'start_at', 'currency_id', 'company_id', 'opening_balance', 'closing_balance', 'correction_move_ids'])
            methods = self.env['pos.payment.method'].browse(method_by_id.keys())
            methods.fetch(['name', 'type', 'journal_id'])

            correction_moves = sessions.correction_move_ids
            correction_moves.fetch(['amount_total', 'currency_id', 'company_id', 'date'])

            account_payment_keys = {
                key for key in noncash_keys
                if not self._get_correction_move(options, session_by_id[key[0]], method_by_id[key[1]])
            }

            counted = defaultdict(float)
            has_account_pay = set()
            if account_payment_keys:
                account_session_ids, account_method_ids = map(set, zip(*account_payment_keys))
                # Cashiers print this report at closing without accounting rights, and only totals are read.
                account_groups = self.env['account.payment'].sudo()._read_group(
                    [
                        ('pos_session_id', 'in', list(account_session_ids)),
                        ('pos_payment_method_id', 'in', list(account_method_ids)),
                    ],
                    ['pos_session_id', 'pos_payment_method_id', 'payment_type', 'currency_id', 'company_id', 'date:day'],
                    ['amount:sum'],
                )

                for session, method, payment_type, currency, company, pay_date, amount in account_groups:
                    key = (session.id, method.id)
                    if key not in account_payment_keys:
                        continue

                    has_account_pay.add(key)
                    signed_amount = -amount if payment_type == 'outbound' else amount
                    counted[key] += convert(signed_amount, currency, company, pay_date)

            loss_accounts = methods.journal_id.loss_account_id
            loss_pairs = set()
            if correction_moves and loss_accounts:
                loss_groups = self.env['account.move.line']._read_group(
                    [('move_id', 'in', correction_moves.ids), ('account_id', 'in', loss_accounts.ids)],
                    ['move_id', 'account_id'],
                )
                loss_pairs = {(move.id, account.id) for move, account in loss_groups}

            # Counting is done per session, so only sessions fully within the filter can be compared.
            covered_ids = set(self._get_snapshot_session_ids(options)) | {options.get('session_id')}
            result = []
            for (session_id, method_id), raw_expected in expected.items():
                session = session_by_id[session_id]
                method = method_by_id[method_id]
                key = (session_id, method_id)

                is_covered = session_id in covered_ids
                counted_amount = difference = 0.0
                has_moves = False

                if is_covered and key in cash_keys:
                    if session.state == 'closed':
                        # The cash statement holds every cash movement, the counting difference being its last line.
                        closing_difference = self._get_cash_closing_difference(options, session, method)
                        counted_amount = convert(session.closing_balance, session.currency_id, session.company_id, session.start_at)
                        difference = convert(closing_difference.amount, session.currency_id, session.company_id, session.start_at)
                        raw_expected = counted_amount - difference
                    else:
                        # Same expected cash as the closing popup, which does not count invoiced cash sales twice.
                        cash_details = session.get_closing_control_data()['default_cash_details']
                        raw_expected = convert(cash_details['amount'], session.currency_id, session.company_id, session.start_at)
                    has_moves = True

                elif is_covered and (correction := self._get_correction_move(options, session, method)):
                    loss_account = method.journal_id.loss_account_id
                    is_loss = bool(loss_account and (correction.id, loss_account.id) in loss_pairs)
                    move_amount = convert(correction.amount_total, correction.currency_id, correction.company_id, correction.date)
                    difference = -move_amount if is_loss else move_amount
                    counted_amount = raw_expected + difference
                    has_moves = True

                elif is_covered and key in has_account_pay:
                    counted_amount = counted[key]
                    difference = counted_amount - raw_expected
                    has_moves = True

                # Nothing is counted before closing (X report), nor for methods like customer account.
                if not is_covered or session.state != 'closed' or not has_moves:
                    counted_amount = difference = None

                result.append({
                    'record_id': f'{session_id}_{method_id}',
                    'name': f'{method.name} ({session.name})',
                    'foldability': 'collapsed' if has_moves else 'static',
                    'expected': report_currency.round(raw_expected),
                    'counted': None if counted_amount is None else report_currency.round(counted_amount),
                    'difference': None if difference is None else report_currency.round(difference),
                })

            return result

        return self._get_cached('session_control_lines', options, compute)

    @report_section(id='sc_move', parent='sc_method')
    def _section_session_control_cash_moves(self, options):
        record_id = options.get('record_id')
        if not record_id:
            return []

        session_id, method_id = map(int, record_id.split('_', 1))
        session = self.env['pos.session'].browse(session_id)
        method = self.env['pos.payment.method'].browse(method_id)

        if not session.exists() or not method.exists():
            return []

        return (
            self._build_cash_moves_cash(options, session, method)
            if method.type == 'cash'
            else self._build_cash_moves_non_cash(options, session, method)
        )

    def _get_correction_move(self, options, session, method):
        """Return the correction move of ``method`` in ``session``, matched by journal and method name."""
        def compute():
            # Correction moves have no link to their payment method, so match them by journal
            # and method name, as the legacy report did.
            names = {method.with_context(lang=lang).name for lang, _name in self.env['res.lang'].get_installed()}
            return session.correction_move_ids.filtered(
                lambda move: move.journal_id == method.journal_id and names.intersection(move.line_ids.mapped('name')),
            )[:1]

        return self._get_cached(('correction_move', session.id, method.id), options, compute)

    def _get_cash_closing_difference(self, options, session, method):
        """Statement line booking the cash counting difference of a closed session, if any."""
        def compute():
            last_line = self.env['account.bank.statement.line']
            if session.state != 'closed':
                return last_line
            last_line = last_line.search_fetch([
                ('pos_session_id', '=', session.id),
                ('move_id.journal_id', '=', method.journal_id.id),
            ], ['amount', 'move_id'], order='id desc', limit=1)
            difference_accounts = method.journal_id.profit_account_id | method.journal_id.loss_account_id
            return last_line if difference_accounts & last_line.move_id.line_ids.account_id else last_line.browse()

        return self._get_cached(('cash_closing_difference', session.id, method.id), options, compute)

    def _build_cash_moves_cash(self, options, session, method):
        """Detail of the expected cash: opening balance, cash payments, cash in and out, and counting difference."""
        currency = self._get_currency(options)
        closing_difference = self._get_cash_closing_difference(options, session, method)
        result = []
        if session.opening_balance > 0:
            result.append({
                'record_id': 'opening',
                'name': _('Cash Opening'),
                'foldability': 'static',
                'expected': currency.round(self._convert_to_report_currency(
                    options,
                    session.opening_balance,
                    session.currency_id,
                    session.company_id,
                    session.start_at,
                )),
            })

        cash_moves = self.env['account.bank.statement.line'].search([
            ('pos_session_id', '=', session.id),
            ('move_id.journal_id', '=', method.journal_id.id),
        ], order='id') - closing_difference

        for counter, move in enumerate(cash_moves, 1):
            result.append({
                'record_id': move.id,
                'name': move.payment_ref or (
                    _('Cash in %s', counter) if move.amount > 0 else _('Cash out %s', counter)
                ),
                'foldability': 'static',
                'expected': currency.round(self._convert_to_report_currency(
                    options,
                    move.amount,
                    move.currency_id,
                    move.company_id,
                    move.date,
                )),
            })

        # Cash sales reach the cash statement only at closing, invoiced ones excepted.
        if session.state != 'closed' and (payment_amount := session.get_closing_control_data()['default_cash_details']['payment_amount']):
            result.append({
                'record_id': 'cash_payments',
                'name': _('Cash payments'),
                'foldability': 'static',
                'expected': currency.round(self._convert_to_report_currency(
                    options, payment_amount, session.currency_id, session.company_id, session.start_at,
                )),
            })

        if closing_difference:
            difference = currency.round(self._convert_to_report_currency(
                options, closing_difference.amount, session.currency_id, session.company_id, session.start_at,
            ))
            result.append({
                'record_id': closing_difference.id,
                'name': _('Difference observed during the counting (%s)', _('Profit') if difference > 0 else _('Loss')),
                'foldability': 'static',
                'expected': None,
                'counted': None,
                'difference': difference,
            })

        return result

    def _build_cash_moves_non_cash(self, options, session, method):
        """Counting difference of a non-cash method, booked as a correction move at closing."""
        currency = self._get_currency(options)
        if move := self._get_correction_move(options, session, method):
            is_loss = method.journal_id.loss_account_id in move.line_ids.account_id
            amount = self._convert_to_report_currency(
                options,
                move.amount_total,
                move.currency_id,
                move.company_id,
                move.date,
            )
            difference = -amount if is_loss else amount
            label = _('Loss') if is_loss else _('Profit')
        else:
            # Cashiers print this report at closing without accounting rights, and only totals are read.
            account_payments = self.env['account.payment'].sudo().search_fetch(
                [('pos_session_id', '=', session.id), ('pos_payment_method_id', '=', method.id)],
                ['amount_signed', 'currency_id', 'company_id', 'date'],
            )
            if not account_payments:
                return []

            counted = sum(
                self._convert_to_report_currency(
                    options,
                    payment.amount_signed,
                    payment.currency_id,
                    payment.company_id,
                    payment.date,
                )
                for payment in account_payments
            )

            pos_payments = self.env['pos.payment'].search_fetch(
                [('session_id', '=', session.id), ('payment_method_id', '=', method.id)],
                ['amount', 'pos_order_id'],
            )
            pos_payments.pos_order_id.fetch(['currency_id', 'company_id', 'date_order'])

            expected = sum(
                self._convert_to_report_currency(
                    options,
                    payment.amount,
                    payment.pos_order_id.currency_id,
                    payment.pos_order_id.company_id,
                    payment.pos_order_id.date_order,
                )
                for payment in pos_payments
            )

            difference = counted - expected
            if currency.is_zero(difference):
                return []

            label = _('Profit') if difference > 0 else _('Loss')

        return [{
            'name': _('Difference observed during the counting (%s)', label),
            'foldability': 'static',
            'expected': None,
            'counted': None,
            'difference': currency.round(difference),
        }]

    @report_section(id='opening_notes', name='Opening Notes', sequence=60)
    def _section_opening_notes(self, options):
        if not self._is_session_report(options):
            return None

        session = self.env['pos.session'].browse(options.get('session_id')).exists()
        return {
            'name': _('Opening Notes'),
            'foldability': 'static',
            'note': session.opening_notes or '',
        }

    @report_section(id='closing_notes', name='Closing Notes', sequence=70)
    def _section_closing_notes(self, options):
        if not self._is_session_report(options):
            return None

        session = self.env['pos.session'].browse(options.get('session_id')).exists()
        return {
            'name': _('Closing Notes'),
            'foldability': 'static',
            'note': session.closing_notes or '',
        }

    def _is_session_report(self, options):
        return bool(options.get('session_id'))

    def _get_product_category(self, product):
        return product.product_tmpl_id.pos_categ_ids[:1]

    def _get_sale_line_domain(self, options, is_refund=None):
        """Select paid sales or refunds; a session overrides date and POS filters."""
        domain = Domain('order_id', 'any', self._get_order_domain(options))

        if is_refund is not None:
            refund_domain = Domain('order_id.is_refund', '=', True) | Domain('order_id.amount_total', '<', 0)
            domain &= refund_domain if is_refund else ~refund_domain

        return domain

    def _get_order_domain(self, options, states=('paid', 'done')):
        """Select orders by state; a session overrides date and POS filters."""
        domain = Domain([('state', 'in', states)])

        if session_id := options.get('session_id'):
            domain &= Domain([('session_id', '=', session_id)])
        else:
            if date_from := options.get('date_from'):
                domain &= Domain([('date_order', '>=', date_from)])

            if date_to := options.get('date_to'):
                domain &= Domain([('date_order', '<=', date_to)])

            if config_ids := options.get('config_ids'):
                domain &= Domain([('config_id', 'in', config_ids)])

        return domain

    def _get_snapshot_session_ids(self, options):
        """Sessions whose stored snapshots can be used"""
        def compute():
            domain = self._get_order_domain(options)
            return self.env['pos.session'].search([
                ('order_ids', 'any', domain),
                ('order_ids', 'not any', Domain('state', 'in', ('paid', 'done')) & ~domain),
            ]).ids

        return self._get_cached('snapshot_sessions', options, compute)

    def _convert_to_report_currency(self, options, amount, from_currency, company=False, date=False):
        """Convert amount from from_currency to the report currency."""
        to_currency = self._get_currency(options)

        if isinstance(from_currency, int):
            from_currency = self.env['res.currency'].browse(from_currency)
        if isinstance(company, int):
            company = self.env['res.company'].browse(company)

        if not from_currency or from_currency == to_currency:
            return amount

        return from_currency._convert(amount, to_currency, company, date)
