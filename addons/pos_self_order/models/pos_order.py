# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
import logging
import math
from itertools import zip_longest

from odoo import Command, models, fields, api, _
from odoo.exceptions import UserError, ValidationError, LockError
from odoo.tools import consteq, hmac

_logger = logging.getLogger(__name__)


class PosOrder(models.Model):
    _inherit = "pos.order"

    table_stand_number = fields.Char(string="Table Stand Number")
    self_ordering_table_id = fields.Many2one('restaurant.table', string='Table reference', readonly=True)
    source = fields.Selection(selection_add=[
        ('mobile', 'Self-Order Mobile'),
        ('kiosk', 'Self-Order Kiosk')
    ])
    self_ordering_lang_id = fields.Many2one(
        comodel_name='res.lang',
        string='Self-Ordering Language',
        readonly=True,
    )

    @api.model
    def _load_pos_self_data_domain(self, data):
        return [('id', '=', False)]

    @api.model
    def remove_from_ui(self, server_ids):
        order_ids = self.env['pos.order'].browse(server_ids)
        order_ids.state = 'cancel'
        self._send_notification(order_ids)
        return super().remove_from_ui(server_ids)

    @api.model
    def sync_from_ui(self, orders):
        result = super().sync_from_ui(orders)
        order_ids = self.browse([order['id'] for order in result['pos.order'] if order.get('id')])
        self._send_notification(order_ids)
        return result

    def cancel_order_from_pos(self):
        orders = super().cancel_order_from_pos()
        success_orders_ids = [o['id'] for o in orders['pos.order'] if o['state'] == 'cancel']
        orders_ids = self.browse(success_orders_ids).exists()
        self._send_notification(orders_ids)
        return orders

    def action_pos_order_cancel(self):
        super().action_pos_order_cancel()
        self._send_notification(self)

    def _send_notification(self, order_ids):
        config_ids = order_ids.config_id
        for config in config_ids:
            config.notify_synchronisation(config.current_session_id.id, self.env.context.get('device_identifier', 0))
            config._notify('ORDER_STATE_CHANGED', {})
        order_ids.filtered(lambda order: order.state in ('draft', 'cancel'))._notify_restaurants()

    def _notify_restaurants(self):
        """Kiosk orders are shared with all the restaurants of the company."""
        kiosk_orders = self.filtered(lambda order: order.source == 'kiosk')
        sessions = self.env['pos.session'].search([
            ('state', '!=', 'closed'),
            ('config_id', 'not in', kiosk_orders.config_id.ids),
            ('config_id.company_id', 'in', kiosk_orders.company_id.ids),
            ('config_id.module_pos_restaurant', '=', True),
            ('config_id.self_ordering_mode', '!=', 'kiosk'),
        ])
        for session in sessions:
            session.config_id.notify_synchronisation(session.id, 0)

    def action_pos_order_paid(self):
        result = super().action_pos_order_paid()
        self._notify_restaurants()
        return result

    def _send_self_order_receipt(self):
        self.ensure_one()
        if (
            self.state not in ('paid', 'done')
            or not self.email
            or not self.preset_id.mail_template_id
        ):
            return
        try:
            ticket_image = self.order_receipt_generate_image()
            basic_image = False
            if self.config_id.basic_receipt:
                basic_image = self.order_receipt_generate_image(True)
            self.action_send_self_order_receipt(self.email, self.preset_id.mail_template_id.id, ticket_image, basic_image)
        except UserError as e:
            _logger.warning("Error while sending email: %s", e.args[0])

    def action_send_self_order_receipt(self, email, mail_template_id, ticket_image, basic_image):
        self.ensure_one()
        self.email = email
        mail_template = self.env['mail.template'].browse(mail_template_id)
        if not mail_template:
            raise UserError(_("The mail template with xmlid %s has been deleted.", mail_template_id))
        email_values = {'email_to': email}
        if self.state in ('paid', 'done') and ticket_image:
            email_values['attachment_ids'] = self._get_mail_attachments(self.name, ticket_image, basic_image)
        mail_template.send_mail(self.id, force_send=True, email_values=email_values)

    def _should_send_to_preparation(self):
        """
        Determine whether the order should be sent to preparation based
        on its payment status and the config's payment method configuration
        or the pay-after setting.
        """
        if self.config_id.self_ordering_pay_after != 'each' and self.source == 'mobile':
            return True

        return not self.config_id.has_valid_self_payment_method() or super()._should_send_to_preparation()

    def _send_payment_result(self, payment_result):
        self.ensure_one()
        order_fields = [field for field in self._load_pos_self_data_fields(self.config_id) if field != 'partner_id']
        self.config_id._notify('PAYMENT_STATUS', {
            'payment_result': payment_result,
            'data': {
                'pos.order': self.read(order_fields, load=False),
                'pos.order.line': self.lines.read(self.lines._load_pos_self_data_fields(self.config_id), load=False),
                'pos.payment': self.payment_ids.read(self.payment_ids._load_pos_self_data_fields(self.config_id), load=False),
            },
        })
        if payment_result == 'Success':
            self._send_self_order_receipt()
            self._send_order()

    def _load_pos_self_data_fields(self, config):
        return ['id', 'uuid', 'name', 'display_name', 'access_token', 'date_order', 'amount_total', 'amount_paid', 'amount_return', 'user_id', 'amount_tax', 'lines', 'pricelist_id', 'company_id', 'country_code', 'sequence_number', 'session_id',
                'config_id', 'currency_id', 'currency_rate', 'is_refund', 'has_refundable_lines', 'state', 'account_move', 'preset_id', 'floating_order_name', 'general_customer_note', 'internal_note', 'nb_print', 'pos_reference', 'fiscal_position_id', 'payment_ids', 'to_invoice',
                'preset_time', 'is_singly_invoiced', 'is_globally_invoiced', 'is_tipped', 'tip_amount', 'ticket_code', 'tracking_number', 'email', 'mobile', 'table_id',
                'table_stand_number', 'self_ordering_table_id', 'create_date', 'write_date', 'source', 'partner_id', 'customer_count']

    @api.model
    def _check_pos_order_lines(self, pos_config, order, line, fiscal_position_id):
        existing_order = pos_config.env['pos.order'].browse(order.get('id'))
        existing_lines = existing_order.lines if existing_order.exists() else pos_config.env['pos.order.line']

        if line[0] == Command.DELETE and line[1] in existing_lines.ids:
            return [Command.DELETE, line[1]]
        if line[0] == Command.UNLINK and line[1] in existing_lines.ids:
            return [Command.UNLINK, line[1]]
        if line[0] == Command.CREATE or line[0] == Command.UPDATE:
            line_data = line[2]

            product = pos_config.env['product.product'].browse(line_data.get('product_id'))
            tax_ids = fiscal_position_id.map_tax(product.taxes_id)
            command = Command.CREATE if line[0] == Command.CREATE else Command.UPDATE
            id_to_use = line[1] if line[0] == Command.UPDATE else 0

            # An update must target a line of the order being synced. Without this an arbitrary
            # line id would be written, and reparented to this order through the order_id below.
            if command == Command.UPDATE and id_to_use not in existing_lines.ids:
                return []

            # A public payload must carry finite, strictly positive quantities. A negative or
            # non-finite quantity is a way to zero a combo total (see _compute_combo_price):
            # returns, if ever needed, require a separate authorized refund flow.
            qty = line_data.get('qty')
            if command == Command.CREATE or qty is not None:
                if isinstance(qty, bool) or not isinstance(qty, (int, float)) or not math.isfinite(qty) or qty <= 0:
                    raise UserError(_("Invalid quantity"))

            # Attribute extras are priced server-side (their price_extra is summed into the line
            # price, see _compute_combo_price). The payload must therefore not attach an attribute
            # that does not belong to the ordered product's template, otherwise an unrelated
            # possibly negative, attribute extra could be applied to this line.
            requested_attr_ids = [id for id in line_data.get('attribute_value_ids', []) if isinstance(id, int)]
            attribute_values = pos_config.env['product.template.attribute.value'].browse(requested_attr_ids).exists()
            if set(attribute_values.ids) != set(requested_attr_ids) or any(
                ptav.product_tmpl_id != product.product_tmpl_id for ptav in attribute_values
            ):
                raise UserError(_("Invalid product attribute"))

            # Only the values of the ordered variant, and the template's active no_variant values,
            # may be attached: a sibling variant's value would add its price_extra to this line.
            no_variant_lines = product.product_tmpl_id.attribute_line_ids.filtered(lambda ptal: ptal.attribute_id.create_variant == 'no_variant')
            valid_ptavs = product.product_template_attribute_value_ids | no_variant_lines.product_template_value_ids._only_active()
            if command == Command.UPDATE:
                # A value archived since the line was ordered stays valid on that line,
                # otherwise updating the line would change what was ordered and its price.
                valid_ptavs |= existing_lines.filtered(lambda existing_line: existing_line.id == id_to_use).attribute_value_ids
            if attribute_values - valid_ptavs:
                raise UserError(_("Invalid product attribute"))

            # Only 'multi' attributes accept several values; any other no_variant
            # attribute must carry at most one value per line.
            for attribute_line in no_variant_lines.filtered(lambda ptal: ptal.attribute_id.display_type != 'multi'):
                if len(attribute_values & attribute_line.product_template_value_ids) > 1:
                    raise UserError(_("Invalid product configuration"))

            # Reject combinations forbidden by the template's exclusion rules
            # (e.g. a no_variant value marked incompatible with the variant).
            combination = product.product_template_attribute_value_ids | attribute_values
            exclusions = product.product_tmpl_id._get_own_attribute_exclusions()
            excluded_ids = {ptav_id for ptav in combination for ptav_id in exclusions.get(ptav.id, [])}
            if excluded_ids & set(combination.ids):
                raise UserError(_("Invalid product configuration"))

            return [command, id_to_use, {
                'combo_id': line_data.get('combo_id'),
                'product_id': line_data.get('product_id'),
                'tax_ids': tax_ids.ids,
                'attribute_value_ids': attribute_values.ids,
                'price_unit': line_data.get('price_unit'),
                'qty': qty,
                'price_subtotal': 0.0,  # always recomputed server-side by recompute_prices().
                'price_subtotal_incl': 0.0,  # always recomputed server-side by recompute_prices().
                'price_extra': line_data.get('price_extra'),
                'price_type': line_data.get('price_type'),
                'full_product_name': line_data.get('full_product_name'),
                'customer_note': line_data.get('customer_note'),
                'uuid': line_data.get('uuid'),
                'order_id': existing_order.id if existing_order.exists() else None,
                'combo_parent_id': line_data.get('combo_parent_id'),
                'combo_item_id': line_data.get('combo_item_id'),
                'combo_line_ids': [id for id in line_data.get('combo_line_ids', []) if isinstance(id, int)],
            }]
        return []

    @api.model
    def _check_pos_order_payment(self, device_type, order, payment):
        if device_type != "kiosk" or not payment or len(payment) != 1 or len(payment[0]) != 3:
            return []

        command, payment_id = payment[0][0:2]
        if command != Command.CREATE or payment_id != 0:
            return []

        payment_line = payment[0][2]
        if "amount" not in payment_line or payment_line["amount"] != order.get("amount_total", 0):
            return []

        safe_fields = [
            "payment_method_id", "card_type", "card_brand", "card_no", "cardholder_name",
            "payment_ref_no", "payment_method_authcode", "payment_method_issuer_bank",
            "payment_method_payment_mode", "qr_code", "transaction_id", "ticket", "uuid",
        ] + self.env["pos.payment"]._get_additional_payment_fields()

        return [[Command.CREATE, 0, {
            'amount': order.get('amount_total'),
            'payment_status': 'done',
            **{field: payment_line.get(field) for field in safe_fields}
        }]]

    def _allocate_self_order_courses(self):
        """Put the new lines in the course of their product category, like the POS does. A line
        whose categories have no course follows the line before it, or the first course of the
        order if no line before it has one. The first course is fired: the order reaches the
        kitchen as soon as it is sent."""
        for order in self.filtered('config_id.use_course_allocation'):
            order_course = self.env['restaurant.order.course']
            lines_without_course = self.env['pos.order.line']
            # Combo items follow their combo, so only the top lines decide the course
            for line in order.lines.filtered(lambda line: not line.combo_parent_id).sorted('id'):
                if line.course_id:
                    order_course = line.course_id
                    continue

                pos_course = line.product_id.pos_categ_ids.course_id.sorted()[:1]
                if pos_course:
                    order_course = order.course_ids.filtered(lambda course: course.course_id == pos_course)[:1]
                    if not order_course:
                        order_course = self.env['restaurant.order.course'].create({
                            'order_id': order.id,
                            'course_id': pos_course.id,
                            'name': pos_course.name,
                            'index': pos_course.sequence,
                        })

                lines_without_course |= line | line.combo_line_ids
                if order_course:
                    lines_without_course.course_id = order_course
                    lines_without_course = self.env['pos.order.line']

            if not order.course_ids.filtered('fired'):
                order.course_ids.sorted('index')[:1].fired = True

    @api.model
    def _get_self_order_floating_name(self, pos_config, order, device_type, table, tracking_number, prefix=""):
        if device_type == 'kiosk':
            return f"Table tracker {order['table_stand_number']}" if order.get('table_stand_number') else f"Kiosk Order {tracking_number}"
        if not table and order.get('floating_order_name'):
            return order.get('floating_order_name')
        elif not table:
            return f"Self-Order {tracking_number}"
        if pos_config.self_ordering_service_mode == 'dynamic_qr':
            return f"T {table.table_number} - {tracking_number}"
        return f"Self-Order T {table.table_number}"

    @api.model
    def _check_pos_order(self, pos_config, order, device_type, table=None):
        company = pos_config.company_id
        preset_id = order['preset_id'] if pos_config.use_presets else False
        preset_id = pos_config.env['pos.preset'].browse(preset_id) if preset_id else False
        floating_order_name = order.get('floating_order_name')

        if not preset_id and pos_config.use_presets:
            raise UserError(_("Invalid preset"))

        if preset_id and not preset_id.available_in_self and preset_id != pos_config.default_preset_id:
            raise UserError(_("Preset is not available in self-ordering"))

        if preset_id and preset_id not in pos_config.available_preset_ids:
            raise UserError(_("Preset is not available in this configuration"))

        if not order['session_id'] or order['session_id'] != pos_config.current_session_id.id:
            try:
                pos_config.open_session_if_not_opened()  # Create a session after doing the necessary checks.
            except ValidationError as e:
                _logger.warning("pos_self_order: Error while opening a session for future orders: %s", e.args[0])
                raise UserError(_("Impossible to create a new order."))
            except LockError:
                _logger.warning("pos_self_order: Lock not available while opening a session for future orders.")
                raise UserError(_("Error while creating the order. Please try again."))
            order['session_id'] = pos_config.current_session_id.id

        fiscal_position_id = preset_id.fiscal_position_id if preset_id else pos_config.default_fiscal_position_id
        pricelist_id = preset_id.pricelist_id if preset_id else pos_config.pricelist_id
        lines = [self._check_pos_order_lines(pos_config, order, line, fiscal_position_id) for line in order.get('lines', [])]
        lines = [line for line in lines if len(line)]
        payment_lines = self._check_pos_order_payment(device_type, order, order.get("payment_ids"))
        payment_lines = [line for line in payment_lines if len(line)]
        partner = self._get_self_partner_from_token(pos_config, order.get('partner_id')) if order.get('partner_id') else False
        lang = pos_config.self_ordering_available_language_ids.filtered(lambda lg: lg.code == pos_config.env.lang)[:1]
        lang = lang or pos_config.self_ordering_default_language_id

        if order.get('id') and order.get('uuid') and isinstance(order['id'], int):
            existing_order = pos_config.env['pos.order'].browse(order['id'])
            if not existing_order.exists() or existing_order.uuid != order['uuid']:
                raise UserError(_("The order ID isn't linked to the order UUID. This is a sign of a tampered payload."))
            if not partner:
                partner = existing_order.partner_id

        result = {
            'id': order.get('id'),
            'customer_count': order.get('customer_count'),
            'date_order': str(fields.Datetime.now()),
            'amount_difference': order.get('amount_difference'),
            'amount_tax': order.get('amount_tax'),
            'amount_total': order.get('amount_total'),
            'amount_paid': order.get('amount_paid'),
            'amount_return': order.get('amount_return'),
            'company_id': company.id,
            'pricelist_id': pricelist_id.id if pricelist_id else False,
            'partner_id': partner.id if partner else False,
            'sequence_number': order.get('sequence_number'),
            'session_id': pos_config.current_session_id.id,
            'fiscal_position_id': fiscal_position_id.id if fiscal_position_id else False,
            'preset_id': preset_id.id if preset_id else False,
            'preset_time': order.get('preset_time'),
            'source': 'kiosk' if device_type == 'kiosk' else 'mobile',
            'self_ordering_lang_id': lang.id,
            'email': partner.email if partner else order.get('email'),
            'mobile': partner.phone if partner else order.get('mobile'),
            'state': 'draft',
            'floating_order_name': floating_order_name,
            'general_customer_note': order.get('general_customer_note'),
            'nb_print': order.get('nb_print'),
            'to_invoice': order.get('to_invoice'),
            'is_tipped': order.get('is_tipped'),
            'tip_amount': order.get('tip_amount'),
            'ticket_code': order.get('ticket_code'),
            'uuid': order.get('uuid'),
            'has_deleted_line': order.get('has_deleted_line'),
            'lines': lines,
            'payment_ids': payment_lines,
            'relations_uuid_mapping': order.get('relations_uuid_mapping', {}),
        }

        if pos_config.self_ordering_mode == 'kiosk':
            result['table_stand_number'] = order.get('table_stand_number')

        if (table and pos_config.self_ordering_service_mode == 'table'):
            result['table_stand_number'] = order.get('table_stand_number')
            result['self_ordering_table_id'] = table.id
            if pos_config.self_ordering_pay_after == 'meal':
                result['table_id'] = table.id

        return result

    def _check_combo_lines(self):
        """
        Refuse an order whose combo hierarchy has been tampered with.

        A combo child is the only line whose price is derived from another line instead of
        from its own product (see _compute_combo_price), so a parent or a combo item chosen
        freely from the public self-order route is a way to get any product for the price of
        a combo item.
        """
        for line in self.lines:
            parent = line.combo_parent_id
            combo_item = line.combo_item_id
            children = line.combo_line_ids

            if not parent and not combo_item and not children:
                continue

            # Child -> parent edge: a combo child must point up to a valid parent and item of
            # this order. This rejects a child whose parent belongs to another order, or a child
            # sold through an unrelated combo item.
            if parent or combo_item:
                if (
                    parent.order_id != self
                    or parent.product_id.type != 'combo'
                    or combo_item.combo_id not in parent.product_id.combo_ids
                    or combo_item.product_id != line.product_id
                ):
                    raise UserError(_("Invalid combo line"))

            # Parent -> child edge: every line reachable through a parent's inverse collection
            # must belong to this order and point back to it. The upward check alone is
            # one-directional; without this a foreign child injected into combo_line_ids would
            # never be validated
            for child in children:
                if child.order_id != self or child.combo_parent_id != line:
                    raise UserError(_("Invalid combo line"))

    @api.model
    def _get_self_partner_token(self, pos_config, partner_id):
        return hmac(self.env(su=True), 'pos-self-order-partner', (pos_config.id, partner_id))

    @api.model
    def _get_signed_self_partner_id(self, pos_config, partner_id):
        return f"{partner_id}-{self._get_self_partner_token(pos_config, partner_id)}"

    @api.model
    def _get_self_partner_from_token(self, pos_config, signed_partner):
        if not isinstance(signed_partner, str) or "-" not in signed_partner:
            return False
        raw_id, _sep, token = signed_partner.partition("-")
        try:
            partner_id = int(raw_id)
        except ValueError:
            return False
        if not consteq(token, self._get_self_partner_token(pos_config, partner_id)):
            return False
        partner = pos_config.env['res.partner'].sudo().browse(partner_id)
        return partner if partner.exists() else False

    def recompute_prices(self):
        self.ensure_one()
        self._check_combo_lines()
        company = self.company_id
        tip_product = self.config_id.tip_product_id

        _service_fee_lines, other_lines = self.lines.partitioned(
            lambda line: line.product_id == self.preset_id.service_fee_product_id,
        )

        # First process regular lines so service fee can derive taxes from them
        for line in other_lines:
            if len(line.combo_line_ids):
                self._compute_combo_price(line)
            elif line.product_id == self.preset_id.delivery_product_id:
                self._compute_line_price(line, price=self.preset_id.delivery_product_price)
            elif line.product_id == tip_product:
                if line.price_unit <= 0:
                    line.unlink()
                else:
                    line.qty = 1
                    self._compute_line_price(line, price=line.price_unit)
            elif not line.combo_parent_id:
                # Lines without a combo parent are priced on their own. A line whose combo
                # parent doesn't belong to this order is never reached by _compute_combo_price,
                # so it is priced the same way instead of keeping its frontend price.
                self._compute_line_price(line)

        # Then process service fee lines using the now-computed applicable lines
        self._compute_service_fee_price()

        order_lines = self.lines
        base_lines = order_lines._prepare_base_lines_for_taxes_computation()
        self.env['account.tax']._add_tax_details_in_base_lines(base_lines, company)
        self.env['account.tax']._round_base_lines_tax_details(base_lines, company)
        tax_totals = self.env['account.tax']._get_tax_totals_summary(
            base_lines=base_lines,
            currency=self.currency_id or company.currency_id,
            company=company,
        )
        self.amount_tax = tax_totals['tax_amount_currency']
        self.amount_total = tax_totals['total_amount_currency']

    def _compute_line_price(self, line, price=False):
        pricelist = self.pricelist_id
        selected_attributes = line.attribute_value_ids
        product = line.product_id.with_context(line.product_id._get_product_price_context(selected_attributes))
        price = price or pricelist._get_product_price(product, 1.0, currency=self.currency_id)
        line.price_unit = price
        line.tax_ids = line.product_id.taxes_id._filter_taxes_by_company(self.company_id)
        self._compute_line_subtotals(line)

    def _compute_line_subtotals(self, line):
        """
        Recompute the price_subtotal and price_subtotal_incl of a line based on its
        price_unit, quantity, and taxes.
        In self order the price_unit is always computed server-side, so this method
        is called after the price_unit is set.
        """
        product = line.product_id.with_context(line.product_id._get_product_price_context(line.attribute_value_ids))
        taxes = line.tax_ids_after_fiscal_position.compute_all(
            line.price_unit,
            self.currency_id,
            line.qty,
            product=product,
            partner=self.partner_id,
        )
        line.price_subtotal = taxes['total_excluded']
        line.price_subtotal_incl = taxes['total_included']

    def _compute_service_fee_price(self):
        preset = self.preset_id
        if not preset.service_fee:
            return

        service_fee_product = preset.service_fee_product_id
        existing_service_fee_lines = self.lines.filtered(
            lambda line: line.product_id == service_fee_product,
        )
        applicable_lines = self.lines.filtered(
            lambda line: line.product_id != service_fee_product
            and line.product_id != self.config_id.tip_product_id,
        )

        if not applicable_lines:
            existing_service_fee_lines.unlink()
            return

        # Build base lines from applicable order lines to derive the correct taxes
        base_lines = applicable_lines._prepare_base_lines_for_taxes_computation()

        # For 'pre_discount', ignore discounts when computing service fee
        if preset.service_fee_based_on == 'pre_discount':
            for bl in base_lines:
                bl['discount'] = 0

        self.env['account.tax']._add_tax_details_in_base_lines(base_lines, self.company_id)
        self.env['account.tax']._round_base_lines_tax_details(base_lines, self.company_id)

        amount = preset.service_fee_amount
        if preset.service_fee_type == 'percent':
            amount *= 100

        # Group base lines by tax so each tax group produces its own
        # service fee contribution with the correct tax breakdown
        def grouping_function(base_line):
            return {'product_id': service_fee_product}

        service_fee_base_lines = self.env['account.tax']._reduce_base_lines_to_target_amount(
            base_lines=base_lines,
            company=self.company_id,
            amount_type=preset.service_fee_type,
            amount=amount,
            grouping_function=grouping_function,
        )

        surplus_lines = self.env['pos.order.line']
        for bl, service_fee_line in zip_longest(service_fee_base_lines, existing_service_fee_lines):
            if not bl:
                surplus_lines |= service_fee_line
                continue
            if not service_fee_line:
                service_fee_line = self.env['pos.order.line'].sudo().create({
                    'order_id': self.id,
                    'product_id': service_fee_product.id,
                    'price_subtotal': 0.0,
                    'price_subtotal_incl': 0.0,
                    'full_product_name': service_fee_product.name,
                })
            service_fee_line.qty = 1
            service_fee_line.price_type = 'automatic'
            service_fee_line.price_unit = bl['price_unit']
            service_fee_line.tax_ids = bl['tax_ids']
            self._compute_line_subtotals(service_fee_line)
        surplus_lines.unlink()

    def _compute_combo_price(self, parent_line):
        """
        This method is a python version of odoo/addons/point_of_sale/static/src/app/models/utils/compute_combo_items.js
        It is used to compute the price of combo items on the server side when an order is received from
        the POS frontend. In an accounting perspective, isn't correct but we still waiting the combo
        computation from accounting side.
        """
        child_lines = parent_line.combo_line_ids
        currency = parent_line.order_id.currency_id
        taxes = self.fiscal_position_id.map_tax(parent_line.product_id.taxes_id)
        parent_line.tax_ids = taxes
        parent_lst_price = self.pricelist_id._get_product_price(parent_line.product_id, parent_line.qty)
        child_line_free = []
        child_line_extra = []

        child_lines_by_combo = {}
        for line in child_lines:
            combo = line.combo_item_id.combo_id
            child_lines_by_combo.setdefault(combo, []).append(line)

        for combo, child_lines in child_lines_by_combo.items():
            free_count = 0
            max_free = combo.included_qty

            for line in child_lines:
                qty_per_line = line.qty / line.combo_parent_id.qty if line.combo_parent_id.qty else line.qty
                qty_free = max(0, max_free - free_count)
                free_qty = min(qty_per_line, qty_free)
                extra_qty = qty_per_line - free_qty

                if free_qty > 0:
                    child_line_free.append(line)
                    free_count += free_qty

                if extra_qty > 0:
                    child_line_extra.append(line)

        original_total = sum(
            line.combo_item_id.combo_id.base_price * (
                line.qty / line.combo_parent_id.qty
                if line.combo_parent_id.qty
                else line.qty
            ) for line in child_line_free if line.combo_item_id.combo_id.included_qty > 0
        )
        remaining_total = parent_lst_price

        for index, child in enumerate(child_line_free):
            combo_item = child.combo_item_id
            combo = combo_item.combo_id
            unit_devision_factor = original_total or 1
            price_unit = currency.round(combo.base_price * parent_lst_price / unit_devision_factor)
            remaining_total -= price_unit * (child.qty / child.combo_parent_id.qty if child.combo_parent_id.qty else child.qty)

            if index == len(child_line_free) - 1:
                price_unit += remaining_total
                remaining_total = 0

            selected_attributes = child.attribute_value_ids
            price_extra = sum(attr.price_extra for attr in selected_attributes)
            total_price = price_unit + price_extra + child.combo_item_id.extra_price
            child.price_unit = total_price

        extra_original_total = 0
        if remaining_total and child_line_extra:
            extra_original_total = sum(
                line.combo_item_id.combo_id.base_price * line.qty
                for line in child_line_extra
            ) or 1

        for index, child in enumerate(child_line_extra):
            combo_item = child.combo_item_id
            price_unit = currency.round(combo_item.combo_id.base_price)

            if extra_original_total:
                remaining_proportion = currency.round(
                    combo_item.combo_id.base_price * parent_lst_price / extra_original_total
                )
                price_unit += remaining_proportion
                remaining_total -= remaining_proportion * child.qty

                if index == len(child_line_extra) - 1:
                    price_unit += remaining_total / child.qty

            selected_attributes = child.attribute_value_ids
            price_extra = sum(attr.price_extra for attr in selected_attributes)
            total_price = price_unit + price_extra + child.combo_item_id.extra_price
            child.price_unit = total_price

        # The whole combo price is carried by the child lines, the parent line is always free.
        parent_line.price_unit = 0.0
        # Only the unit prices are computed above; the subtotals the order total is derived from
        # must be recomputed too, on the parent line as well as on every child line.
        combo_lines = parent_line | parent_line.combo_line_ids
        for line in combo_lines:
            self._compute_line_subtotals(line)
