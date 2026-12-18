# Part of Odoo. See LICENSE file for full copyright and licensing details.
import datetime

from odoo import api, fields, models, _
from odoo.fields import Domain
from odoo.tools import SQL


class ReportPoint_Of_SaleReport_Saledetails(models.AbstractModel):
    _name = 'report.point_of_sale.report_saledetails'

    _description = 'Point of Sale Details'

    def _get_date_start_and_date_stop(self, date_start, date_stop):
        if date_start:
            date_start = fields.Datetime.from_string(date_start)
        else:
            # start by default today 00:00:00
            user_tz = self.env.tz
            today = fields.Datetime.from_string(fields.Date.context_today(self)).replace(tzinfo=user_tz)
            date_start = today.astimezone(datetime.UTC).replace(tzinfo=None)

        if date_stop:
            date_stop = fields.Datetime.from_string(date_stop)
            # avoid a date_stop smaller than date_start
            if date_stop < date_start:
                date_stop = date_start + datetime.timedelta(days=1, seconds=-1)
        else:
            # stop by default today 23:59:59
            date_stop = date_start + datetime.timedelta(days=1, seconds=-1)

        return date_start, date_stop

    def _get_domain(self, date_start=False, date_stop=False, config_ids=False, session_ids=False):
        domain = Domain('state', 'in', ['paid', 'done', 'cancel'])

        if session_ids:
            domain &= Domain('session_id', 'in', session_ids)
        else:
            date_start, date_stop = self._get_date_start_and_date_stop(date_start, date_stop)

            domain &= Domain('date_order', '>=', fields.Datetime.to_string(date_start))
            domain &= Domain('date_order', '<=', fields.Datetime.to_string(date_stop))

            if config_ids:
                domain &= Domain('config_id', 'in', config_ids)

        return domain

    @api.model
    def get_sale_details(self, date_start=False, date_stop=False, config_ids=False, session_ids=False, **kwargs):
        """ Serialise the orders of the requested time period, configs and sessions.
        :param date_start: The dateTime to start, default today 00:00:00.
        :type date_start: str.
        :param date_stop: The dateTime to stop, default date_start + 23:59:59.
        :type date_stop: str.
        :param config_ids: Pos Config id's to include.
        :type config_ids: list of numbers.
        :param session_ids: Pos Config id's to include.
        :type session_ids: list of numbers.
        :returns: dict -- Serialised sales.
        """
        if not session_ids:
            date_start, date_stop = self._get_date_start_and_date_stop(date_start, date_stop)

        domain = self._get_domain(date_start, date_stop, config_ids, session_ids, **kwargs)

        all_orders = self.env['pos.order'].search(domain)
        orders, cancel_orders = all_orders.partitioned(lambda o: o.state != 'cancel')
        PosSession = self.env['pos.session']

        if config_ids:
            configs = self.env['pos.config'].browse(config_ids).exists()
            currency_ids = configs.currency_id.ids

            if session_ids:
                sessions = PosSession.browse(session_ids).exists()
            else:
                sessions = PosSession.search([
                    ('config_id', 'in', configs.ids),
                    ('start_at', '>=', date_start),
                    ('stop_at', '<=', date_stop)
                ])
        else:
            sessions = PosSession.browse(session_ids).exists()
            currency_ids = sessions.config_id.currency_id.ids
            configs = sessions.config_id

        # If all the pos.config have the same currency, we can use it, else we use the company currency
        if len(set(currency_ids)) == 1:
            currency_id = self.env['res.currency'].browse(currency_ids[0])
        else:
            currency_id = self.env.company.currency_id

        total = 0.0
        total_tax = 0.0
        for o in orders:
            pricelist_currency = o.pricelist_id.currency_id
            if pricelist_currency != currency_id:
                date = o.date_order or fields.Date.today()
                total += pricelist_currency._convert(o.amount_total, currency_id, o.company_id, date)
                total_tax += pricelist_currency._convert(o.amount_tax, currency_id, o.company_id, date)
            else:
                total += o.amount_total
                total_tax += o.amount_tax

        presets = self._get_presets_details(orders, currency_id)
        net_taxes = self._get_net_taxes_details(orders, currency_id)

        PosOrderLine = self.env['pos.order.line']
        lines = PosOrderLine.search([('order_id', 'in', orders.ids)])

        products_sold = {}
        taxes = {'base_amount': 0.0, 'taxes': {}}
        refund_done = {}
        refund_taxes = {'base_amount': 0.0, 'taxes': {}}
        products_cancelled = {}
        cancelled_taxes = {'base_amount': 0.0, 'taxes': {}}

        for line in lines:
            if line.order_id.config_id.module_pos_discount and line.product_id.id == line.order_id.config_id.discount_product_id.id:
                continue
            currency = line.currency_id
            if not line.order_id.is_refund_or_negative():
                products_sold, taxes = self._get_products_and_taxes_dict(line, products_sold, taxes, currency)
            else:
                refund_done, refund_taxes = self._get_products_and_taxes_dict(line, refund_done, refund_taxes, currency)

        for order in cancel_orders:
            currency = order.session_id.currency_id
            for line in order.lines:
                products_cancelled, cancelled_taxes = self._get_products_and_taxes_dict(line, products_cancelled, cancelled_taxes, currency)

        taxes_info = self._get_taxes_info(taxes)
        refund_taxes_info = self._get_taxes_info(refund_taxes)
        cancelled_taxes_info = self._get_taxes_info(cancelled_taxes)
        PosPaymentMethod = self.env['pos.payment.method']

        if payment_ids := self.env['pos.payment'].search([('pos_order_id', 'in', orders.ids)]).ids:
            method_name = PosPaymentMethod._field_to_sql('method', 'name')
            self.env.cr.execute(SQL("""
                SELECT method.id as id, payment.session_id as session, %(method_name)s as name, method.type = 'cash' as cash,
                     sum(amount)::float total, method.journal_id journal_id
                FROM pos_payment AS payment,
                     pos_payment_method AS method
                WHERE payment.payment_method_id = method.id
                    AND payment.id IN %(payment_ids)s
                GROUP BY method.name, cash, payment.session_id, method.id, journal_id
                ORDER BY method.id, payment.session_id
            """, method_name=method_name, payment_ids=tuple(payment_ids)))
            payments = self.env.cr.dictfetchall()
        else:
            payments = []

        AccountPayment = self.env['account.payment']
        StatementLine = self.env['account.bank.statement.line']

        cash_rounding_total = 0.0
        for order in orders:
            order_currency = order.session_id.currency_id
            rounding_diff = order.amount_paid - order.amount_total
            if currency_id != order_currency:
                cash_rounding_total += order_currency._convert(
                    rounding_diff, currency_id, order.company_id,
                    order.date_order or fields.Date.today())
            else:
                cash_rounding_total += rounding_diff
        cash_rounding_total = currency_id.round(cash_rounding_total)

        for payment in payments:
            payment['count'] = False
        payments_by_session = {
            session.id: account_payments
            for session, account_payments in AccountPayment.sudo()._read_group(
                [('pos_session_id', 'in', sessions.ids)],
                ['pos_session_id'],
                ['id:recordset'],
            )
        }

        cash_moves_by_session = {
            session.id: lines
            for session, lines in StatementLine.sudo()._read_group(
                [('pos_session_id', 'in', sessions.ids)],
                ['pos_session_id'],
                ['id:recordset'],
            )
        }

        for session in sessions:
            cash_counted = session.closing_balance or 0
            related_moves = cash_moves_by_session.get(session.id, StatementLine).sorted('id')
            last_move = related_moves[-1:]
            closing_correction = last_move if session.state == 'closed' and last_move.move_id.line_ids.account_id & (
                last_move.journal_id.profit_account_id | last_move.journal_id.loss_account_id
            ) else StatementLine
            expected_cash = session.opening_balance + sum((related_moves - closing_correction).mapped('amount'))
            if session.state != 'closed':
                expected_cash += sum(session._get_order_for_session_closing().filtered(
                    lambda o: not o.is_singly_invoiced and not o.is_globally_invoiced,
                ).payment_ids.filtered(lambda pay: pay.payment_method_id.type == 'cash').mapped('amount'))
            expected_cash = session.currency_id.round(expected_cash)
            is_cash_method = False
            for p in payments:
                if p['session'] != session.id:
                    continue

                if p['cash']:
                    is_cash_method = True
                    p['final_count'] = expected_cash
                    p['money_counted'] = cash_counted
                    p['money_difference'] = p['money_counted'] - p['final_count']

                    slist = []
                    if session.opening_balance:
                        slist.append({'name': _('Cash Opening'), 'amount': session.opening_balance})

                    in_count = 0
                    out_count = 0
                    for m in related_moves:
                        name = m.payment_ref or (f"Cash in {in_count + 1}" if m.amount > 0 else f"Cash out {out_count + 1}")
                        slist.append({'name': name, 'amount': m.amount})
                        if m.amount > 0:
                            in_count += 1
                        else:
                            out_count += 1

                    p['cash_moves'] = slist
                    p['count'] = True
                    continue

                # A session has one correction move per bank payment method with a closing difference
                pm = PosPaymentMethod.browse(p['id'])
                pm_names = {pm.with_context(lang=lang).name for lang, _name in self.env['res.lang'].get_installed()}
                move = session.correction_move_ids.filtered(
                    lambda m: m.journal_id == pm.journal_id and pm_names.intersection(m.line_ids.mapped('name'))
                )[:1]

                if move:
                    loss = any(l.account_id == pm.journal_id.loss_account_id for l in move.line_ids)
                    profit = any(l.account_id == pm.journal_id.profit_account_id for l in move.line_ids)

                    p['final_count'] = p['total']
                    p['money_difference'] = -move.amount_total if loss else move.amount_total
                    p['money_counted'] = p['final_count'] + p['money_difference']
                    p['cash_moves'] = []
                    if p['money_difference'] != 0:
                        p['cash_moves'] = [{
                            'name': 'Difference observed during the counting (Profit)' if profit else 'Difference observed during the counting (Loss)',
                            'amount': p['money_difference']
                        }]
                    p['count'] = True
                    continue

                aps = payments_by_session.get(session.id, [])
                aps = [a for a in aps if a.pos_payment_method_id.id == p['id']]
                if aps:
                    p['final_count'] = p['total']
                    p['money_counted'] = sum(a.amount_signed for a in aps)
                    p['money_difference'] = p['money_counted'] - p['final_count']
                    name = "Profit" if p['money_difference'] > 0 else "Loss"
                    p['cash_moves'] = []
                    if p['money_difference'] != 0:
                        p['cash_moves'] = [{'name': f"Difference observed during the counting ({name})", 'amount': p['money_difference']}]
                    p['count'] = True
            if not is_cash_method:
                cash_name = _('Cash %(session_name)s', session_name=session.name)
                previous_session = PosSession.search([('id', '<', session.id), ('state', '=', 'closed'), ('config_id', '=', session.config_id.id)], limit=1)
                final_count = expected_cash
                cash_difference = session.closing_balance - final_count
                cash_moves = self.env['account.bank.statement.line'].search([('pos_session_id', '=', session.id)], order='date asc')
                cash_in_out_list = []

                if previous_session.closing_balance > 0:
                    cash_in_out_list.append({
                        'name': _('Cash Opening'),
                        'amount': previous_session.closing_balance,
                    })

                # If there is a cash difference, we remove the last cash move which is the cash difference
                if session.currency_id.round(cash_difference) != 0:
                    cash_moves = cash_moves[:-1]

                for cash_move in cash_moves:
                    cash_in_out_list.append({
                        'name': cash_move.payment_ref,
                        'amount': cash_move.amount
                    })
                payments.insert(0, {
                    'name': cash_name,
                    'method_name': _('Cash'),
                    'total': 0,
                    'final_count': final_count,
                    'money_counted': session.closing_balance,
                    'money_difference': cash_difference,
                    'cash_moves': cash_in_out_list,
                    'count': True,
                    'session': session.id,
                })

        products = [
            {
                'name': cat,
                'products': sorted([
                    {
                        'product_id': p.id,
                        'product_name': p.display_name,
                        'barcode': p.barcode,
                        'quantity': qty,
                        'price_unit': price_unit,
                        'discount': discount,
                        'uom': p.uom_id.name,
                        'total_paid': total_paid,
                        'base_amount': base_amount,
                        'combo_products_label': combo_products_label,
                    }
                    for (p, price_unit, discount), (qty, total_paid, base_amount, combo_products_label)
                    in plist.items()
                ], key=lambda x: x['product_name'])
            }
            for cat, plist in sorted(products_sold.items(), key=lambda x: x[0])
        ]

        refund_products = [
            {
                'name': cat,
                'products': sorted([
                    {
                        'product_id': p.id,
                        'product_name': p.display_name,
                        'barcode': p.barcode,
                        'quantity': qty,
                        'price_unit': price_unit,
                        'discount': discount,
                        'uom': p.uom_id.name,
                        'total_paid': total_paid,
                        'base_amount': base_amount,
                        'combo_products_label': combo_products_label,
                    }
                    for (p, price_unit, discount), (qty, total_paid, base_amount, combo_products_label)
                    in plist.items()
                ], key=lambda x: x['product_name'])
            }
            for cat, plist in sorted(refund_done.items(), key=lambda x: x[0])
        ]

        cancelled_products = [
            {
                'name': cat,
                'products': sorted([
                    {
                        'product_id': p.id,
                        'product_name': p.display_name,
                        'barcode': p.barcode,
                        'quantity': qty,
                        'price_unit': price_unit,
                        'discount': discount,
                        'uom': p.uom_id.name,
                        'total_paid': total_paid,
                        'base_amount': base_amount,
                        'combo_products_label': combo_products_label,
                    }
                    for (p, price_unit, discount), (qty, total_paid, base_amount, combo_products_label)
                    in plist.items()
                ], key=lambda x: x['product_name'])
            }
            for cat, plist in sorted(products_cancelled.items(), key=lambda x: x[0])
        ]

        products, products_info = self.with_context(config_id=configs[:1].id if configs else False)._get_total_and_qty_per_category(products)
        refund_products, refund_info = self.with_context(config_id=configs[:1].id if configs else False)._get_total_and_qty_per_category(refund_products)
        cancelled_products, cancelled_info = self.with_context(config_id=configs[:1].id if configs else False)._get_total_and_qty_per_category(cancelled_products)

        order_sessions = orders.mapped('session_id')
        pos_session_name = False
        if len(order_sessions) == 1 and session_ids:
            state = order_sessions[0].state
            date_start = order_sessions[0].start_at
            date_stop = order_sessions[0].stop_at
            pos_session_name = order_sessions[0].name
        else:
            state = "multiple"

        config_names = configs.mapped('name')

        lines_with_discount = orders.mapped('lines').filtered(lambda l: l._has_discount())
        discount_number = len(lines_with_discount)
        discount_amount = sum(l._get_discount_amount_for_report() for l in lines_with_discount)

        invoiceList = []
        invoiceTotal = 0
        totalPaymentsAmount = 0

        for session in sessions:
            invoiceList.append({
                'name': session.name,
                'invoices': session._get_invoice_total_list(),
            })
            invoiceTotal += session._get_total_invoice()
            totalPaymentsAmount += session.total_payments_amount
        payment_method_set = set()
        session_set = set()
        for p in payments:
            if p.get('id'):
                payment_method_set.add(p['id'])
            if p.get('session'):
                session_set.add(p['session'])
        payment_method_name_by_id = {
            pm.id: pm.name
            for pm in PosPaymentMethod.browse(payment_method_set)
        }
        session_name_by_id = {
            s.id: s.name
            for s in PosSession.browse(session_set)
        }
        payments_per_method = {}
        for p in payments:
            pid = p.get('id')
            if not pid:
                continue
            method_name = payment_method_name_by_id.get(pid)
            session_name = session_name_by_id.get(p['session'])
            p['name'] = f"{method_name} {session_name}"
            p['method_name'] = method_name
            payments_per_method.setdefault(pid, {
                'id': pid,
                'name': method_name,
                'total': 0,
            })['total'] += p['total']

        return {
            'opening_note': sessions[0].opening_notes if len(sessions) == 1 else False,
            'closing_note': sessions[0].closing_notes if len(sessions) == 1 else False,
            'state': state,
            'currency': {
                'symbol': currency_id.symbol,
                'position': currency_id.position == 'after',
                'total_paid': currency_id.round(total),
                'precision': currency_id.decimal_places,
                'user_currency': currency_id,
            },
            'nbr_orders': len(orders),
            'amount_untaxed': currency_id.round(total - total_tax),
            'amount_tax': currency_id.round(total_tax),
            'date_start': date_start,
            'date_stop': date_stop,
            'session_name': pos_session_name or False,
            'config_names': config_names,
            'payments': payments,
            'presets': presets,
            'net_taxes': net_taxes,
            'company_name': self.env.company.name,
            'taxes': list(taxes['taxes'].values()),
            'taxes_info': taxes_info,
            'products': products,
            'products_info': products_info,
            'refund_taxes': list(refund_taxes['taxes'].values()),
            'refund_taxes_info': refund_taxes_info,
            'refund_info': refund_info,
            'refund_products': refund_products,
            'cancelled_taxes': list(cancelled_taxes.values()),
            'cancelled_taxes_info': cancelled_taxes_info,
            'cancelled_info': cancelled_info,
            'cancelled_products': cancelled_products,
            'discount_number': discount_number,
            'discount_amount': discount_amount,
            'invoiceList': invoiceList,
            'invoiceTotal': invoiceTotal,
            'total_paid': totalPaymentsAmount,
            'payments_per_method': payments_per_method.values(),
            'show_payment_per_method': not session_ids,
            'cash_rounding_total': cash_rounding_total,
            'session_state': sessions[0].state if len(sessions) == 1 else 'multiple',
        }

    def _get_net_taxes_details(self, orders, currency):
        AccountTax = self.env['account.tax']
        amounts_by_tax = {}
        for order in orders:
            if order.state == 'cancel':
                continue
            base_lines = order.lines._prepare_base_lines_for_taxes_computation()
            AccountTax._add_tax_details_in_base_lines(base_lines, order.company_id)
            AccountTax._round_base_lines_tax_details(base_lines, order.company_id)
            sign = -1 if order.is_refund_or_negative() else 1
            date = order.date_order or fields.Date.today()
            for _base_line, amounts_by_key in AccountTax._aggregate_base_lines_tax_details(
                base_lines, lambda base_line, tax_data: tax_data['tax'] if tax_data else AccountTax,
            ):
                for tax, amounts in amounts_by_key.items():
                    tax_vals = amounts_by_tax.setdefault(tax, {'base_amount': 0.0, 'tax_amount': 0.0})
                    for field in ('base_amount', 'tax_amount'):
                        amount = sign * amounts[f'{field}_currency']
                        if order.currency_id != currency:
                            amount = order.currency_id._convert(amount, currency, order.company_id, date)
                        tax_vals[field] += amount

        return [
            {
                'id': tax.id,
                'name': tax.name if tax else _('No Taxes'),
                'base_amount': currency.round(vals['base_amount']),
                'tax_amount': currency.round(vals['tax_amount']),
            }
            for tax, vals in sorted(
                amounts_by_tax.items(),
                key=lambda item: (not item[0], item[0].sequence, item[0].id),
            )
        ]

    def _get_presets_details(self, orders, currency):
        presets_totals = {}
        for order in orders:
            if order.state == 'cancel' or order.is_refund_or_negative():
                continue
            amount = order.amount_total
            if order.currency_id != currency:
                amount = order.currency_id._convert(amount, currency, order.company_id, order.date_order or fields.Date.today())
            preset_vals = presets_totals.setdefault(order.preset_id, {'order_count': 0, 'total': 0.0})
            preset_vals['order_count'] += 1
            preset_vals['total'] += amount

        return [
            {
                'id': preset.id,
                'name': preset.name if preset else _('No Preset'),
                'order_count': vals['order_count'],
                'total': currency.round(vals['total']),
            }
            for preset, vals in sorted(
                presets_totals.items(),
                key=lambda item: (not item[0], item[0].sequence, item[0].id),
            )
        ]

    def _get_product_total_amount(self, line):
        # Lines of refund orders store their subtotals with the sign inverted: use the same sign
        refund_sign = -1 if line.order_id.is_refund else 1
        return line.currency_id.round(line.price_unit * line.qty * (100 - line.discount) / 100.0) * refund_sign

    def _get_products_and_taxes_dict(self, line, products, taxes, currency):
        key2 = (line.product_id, line.price_unit, line.discount)
        key1 = line.product_id.product_tmpl_id.pos_categ_ids[0].name if len(line.product_id.product_tmpl_id.pos_categ_ids) else _('Not Categorized')
        precision = self.env['decimal.precision'].precision_get('Product Unit')
        products.setdefault(key1, {})
        products[key1].setdefault(key2, [0.0, 0.0, 0.0, ''])
        products[key1][key2][0] = round(products[key1][key2][0] + abs(line.qty), precision)
        products[key1][key2][1] += self._get_product_total_amount(line)
        products[key1][key2][2] += line.price_subtotal

        # Name of each combo products along with the combo
        if line.combo_line_ids:
            combo_products_label = ' (' + ", ".join(line.combo_line_ids.product_id.mapped('name')) + ')'
            products[key1][key2][3] = combo_products_label

        if line.tax_ids_after_fiscal_position:
            line_taxes = line.tax_ids_after_fiscal_position.sudo().compute_all(line.price_unit * (1-(line.discount or 0.0)/100.0), currency, line.qty, product=line.product_id, partner=line.order_id.partner_id or False)
            base_amounts = {}
            for tax in line_taxes['taxes']:
                taxes['taxes'].setdefault(tax['id'], {'name': tax['name'], 'tax_amount': 0.0, 'base_amount': 0.0})
                taxes['taxes'][tax['id']]['tax_amount'] += tax['amount']
                base_amounts[tax['id']] = tax['base']

            for tax_id, base_amount in base_amounts.items():
                taxes['taxes'][tax_id]['base_amount'] += currency.round(base_amount)
        else:
            taxes['taxes'].setdefault(0, {'name': _('No Taxes'), 'tax_amount': 0.0, 'base_amount': 0.0})
            taxes['taxes'][0]['base_amount'] += line.price_subtotal_incl

        refund_sign = -1 if line.order_id.is_refund_or_negative() else 1
        taxes['base_amount'] += line.price_subtotal * refund_sign
        return products, taxes

    def _get_total_and_qty_per_category(self, categories):
        all_qty = 0
        all_total = 0
        qty_precision = self.env['decimal.precision'].precision_get('Product Unit')
        price_precision = self.env['decimal.precision'].precision_get('Product Price')
        for category_dict in categories:
            qty_cat = 0
            total_cat = 0
            total_paid_cat = 0
            for product in category_dict['products']:
                qty_cat += product['quantity']
                total_cat += product['base_amount']
                total_paid_cat += product['total_paid']
            # `total` is always tax excluded, `total_paid` follows the price tax setting
            category_dict['total'] = round(total_cat, price_precision)
            category_dict['total_paid'] = round(total_paid_cat, price_precision)
            category_dict['qty'] = round(qty_cat, qty_precision)
        # IMPROVEMENT: It would be better if the `products` are grouped by pos.order.line.id.
        unique_products = list({tuple(sorted(product.items())): product for category in categories for product in category['products']}.values())
        all_qty = sum([product['quantity'] for product in unique_products])
        all_total = sum([product['base_amount'] for product in unique_products])

        return categories, {'total': all_total, 'qty': all_qty}

    def _prepare_get_sale_details_args_kwargs(self, data):
        configs = self.env['pos.config'].browse(data['config_ids'])
        args = (data['date_start'], data['date_stop'], configs.ids, data['session_ids'])
        kwargs = {}
        return args, kwargs

    @api.model
    def _get_report_values(self, docids, data=None):
        data = dict(data or {})
        # initialize data keys with their value if provided, else None
        data.update({
            #If no data is provided it means that the report is called from the PoS, and docids represent the session_id
            'session_ids': data.get('session_ids') or (docids if not data.get('config_ids') and not data.get('date_start') and not data.get('date_stop') else None),
            'config_ids': data.get('config_ids'),
            'date_start': data.get('date_start'),
            'date_stop': data.get('date_stop'),
        })
        args, kwargs = self._prepare_get_sale_details_args_kwargs(data)
        data.update(self.get_sale_details(*args, **kwargs))
        return data

    def _get_taxes_info(self, taxes):
        total_tax_amount = 0
        total_base_amount = taxes['base_amount']
        for tax in taxes['taxes'].values():
            total_tax_amount += tax['tax_amount']
        return {'tax_amount': total_tax_amount, 'base_amount': total_base_amount}
