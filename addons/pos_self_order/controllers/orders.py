import base64
import math

from odoo import http
from odoo.addons.google_address_autocomplete.controllers.google_address_autocomplete import AutoCompleteController
from odoo.fields import Domain
from odoo.http import request
from odoo.http.stream import content_disposition
from werkzeug.exceptions import Forbidden, NotFound, BadRequest, Unauthorized
from odoo.exceptions import MissingError, UserError
from odoo.tools import consteq


# Some payment methods are client-side only, for example a cash machine on
# the local network that the DB has no way of contacting to verify a payment.
# In these cases only, we will have to trust the frontend and add a payment
# without being able to verify it.
_UNSAFE_PAYMENT_METHODS = ["glory", "cashdro", "cashmatic", "tyro"]


def _haversine_distance(lat1, long1, lat2, long2):
    """Compute the straight-line distance in km between two lat/long points."""
    R = 6371  # earth's radius in km
    dlat = math.radians(lat2 - lat1)
    dlong = math.radians(long2 - long1)
    arcsin = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
        * math.sin(dlong / 2) ** 2
    )
    return 2 * R * math.atan2(math.sqrt(arcsin), math.sqrt(1 - arcsin))


class PosSelfOrderController(http.Controller):
    @http.route("/pos-self-order/process-order/<device_type>/", auth="public", type="jsonrpc", website=True)
    def process_order(self, order, access_token, table_identifier, device_type):
        pos_config, table = self._verify_authorization(access_token, table_identifier, order)
        if not pos_config.self_ordering_mode == device_type:
            raise Unauthorized("Invalid device type")
        if order.get('partner_id') and not self._is_session_partner(pos_config, order['partner_id']):
            order['partner_id'] = False

        # Create a safe copy of the order with only the necessary fields for order creation to
        # avoid potential security issues and to reduce the payload size
        safe_data = pos_config.env['pos.order']._check_pos_order(pos_config, order, device_type, table)
        results = pos_config.env['pos.order'].sudo().with_company(pos_config.company_id.id).sync_from_ui([safe_data])
        order_ids = pos_config.env['pos.order'].browse([order['id'] for order in results['pos.order']])
        preset_id = order_ids.preset_id

        for order in order_ids:
            if not order.floating_order_name:
                order.floating_order_name = order._get_self_order_floating_name(
                    pos_config,
                    safe_data,
                    device_type,
                    table,
                    order.tracking_number,
                )

        if preset_id and preset_id.service_at == 'delivery':
            self._ensure_delivery_fee(order_ids, preset_id)

        if preset_id:
            self._ensure_service_fee(order_ids, preset_id)

        # Recompute all prices from newly created lines to ensure price correctness and
        # avoid potential manipulation from the frontend
        order_ids.recompute_prices()

        # A negative line (a price_extra configured below the product price) would offset
        # the other lines of the order. A line priced at exactly 0 is still accepted: it can
        # only come from the merchant's configuration and is auto-paid like any free order.
        currency = pos_config.currency_id
        if any(currency.compare_amounts(line.price_subtotal_incl, 0) < 0 for line in order_ids.lines):
            raise UserError(self.env._("Invalid product configuration"))

        amount_total = order_ids.amount_total

        if amount_total == 0:
            order_ids.state = 'paid'
            order_ids._process_saved_order(False)
            order_ids._send_self_order_receipt()

        for order in order_ids:
            order._send_order()

        return self._generate_return_values(order_ids, pos_config)

    def _generate_return_values(self, order, config):
        orders = self.env['pos.order']._load_pos_self_data_read(order, config)

        for o in orders:
            if config.self_ordering_mode != 'kiosk':
                # Kiosk needs this data to print the preparation receipt
                del o['email']
                del o['mobile']
            o['partner_id'] = order._get_signed_self_partner_id(config, o['partner_id']) if o.get('partner_id') else False

        result = {
            'pos.order': orders,
            'pos.order.line': self.env['pos.order.line']._load_pos_self_data_read(order.lines, config),
            'pos.payment': self.env['pos.payment']._load_pos_self_data_read(order.payment_ids, config),
            'product.attribute.custom.value': self.env['product.attribute.custom.value']._load_pos_self_data_read(order.lines.custom_attribute_value_ids, config),
            'pos.prep.order': [],  # Never load prep order in self-ordering mode, isn't required and it blocks the kiosk print
            'pos.prep.line': [],  # Never load prep order in self-ordering mode, isn't required and it blocks the kiosk print
        }
        if config.self_ordering_mode == 'mobile':
            result['pos.payment.method'] = self.env['pos.payment.method']._load_pos_self_data_read(order.payment_ids.payment_method_id, config)
        return result

    def _ensure_delivery_fee(self, order, preset):
        """Add or remove the delivery fee line based on the order total and preset configuration."""
        delivery_product = preset.delivery_product_id
        if not delivery_product:
            return

        non_delivery_lines = order.lines.filtered(
            lambda l: l.product_id != delivery_product
        )
        tax_included = order.config_id.iface_tax_included == 'total'
        total_field = 'price_subtotal_incl' if tax_included else 'price_subtotal'
        non_delivery_total = sum(non_delivery_lines.mapped(total_field))

        free_min = preset.free_delivery_min_amount
        delivery_is_free = bool(free_min) and non_delivery_total >= free_min

        existing_delivery_lines = order.lines.filtered(
            lambda l: l.product_id == delivery_product
        )
        if delivery_is_free:
            existing_delivery_lines.unlink()
        elif not existing_delivery_lines:
            new_line = order.env['pos.order.line'].sudo().create({
                'order_id': order.id,
                'product_id': delivery_product.id,
                'qty': 1,
                'price_subtotal': 0.0,
                'price_subtotal_incl': 0.0,
                'full_product_name': delivery_product.name,
            })
            order._compute_line_price(new_line, price=preset.delivery_product_price)

    def _ensure_service_fee(self, order, preset):
        """Add or remove the service fee line based on the preset configuration."""
        service_fee_product = preset.service_fee_product_id
        if not service_fee_product:
            return

        existing_service_fee_lines = order.lines.filtered(
            lambda l: l.product_id == service_fee_product
        )
        if not preset.service_fee:
            existing_service_fee_lines.unlink()
        elif not existing_service_fee_lines:
            order.env['pos.order.line'].sudo().create({
                'order_id': order.id,
                'product_id': service_fee_product.id,
                'qty': 1,
                'price_subtotal': 0.0,
                'price_subtotal_incl': 0.0,
                'full_product_name': service_fee_product.name,
            })

    @http.route('/pos-self-order/get-order/<int:order_id>', auth='public', type='jsonrpc', website=True)
    def get_order(self, access_token, order_id, order_access_token):
        pos_config = self._verify_pos_config(access_token)
        pos_order = pos_config.env['pos.order'].browse(order_id)

        if not pos_order.exists() or not consteq(pos_order.access_token, order_access_token):
            raise MissingError(self.env._("Your order does not exist or has been removed"))

        return self._generate_return_values(pos_order, pos_config)

    @http.route('/pos-self-order/validate-partner', auth='public', type='jsonrpc', website=True)
    def validate_partner(self, access_token, name, phone, street, zip, city, country_id, state_id=None, partner_id=None, email=None, preset_id=None):
        pos_config = self._verify_pos_config(access_token)
        preset = pos_config.env['pos.preset'].browse(int(preset_id)) if preset_id else False
        POSOrder = pos_config.env['pos.order']
        existing_partner = POSOrder._get_self_partner_from_token(pos_config, partner_id)
        google_places_api_key = request.env['ir.config_parameter'].sudo().get_str('google_address_autocomplete.google_places_api_key') or None

        if self._is_session_partner(pos_config, partner_id):
            if google_places_api_key and preset and preset.exists() and preset.service_at == 'delivery':
                error = self._check_delivery_address_for_partner(preset, existing_partner)
                if error:
                    return {'error': error}
            return {
                'res.partner': [{'id': partner_id}],
            }

        state_id = pos_config.env['res.country.state'].browse(int(state_id)) if state_id else False
        country_id = pos_config.env['res.country'].browse(int(country_id))
        partner_sudo = request.env['res.partner'].sudo().create({
            'name': name,
            'email': email,
            'phone': phone,
            'street': street,
            'zip': zip,
            'city': city,
            'country_id': country_id.id,
            'state_id': state_id.id if state_id else False,
            'company_id': pos_config.company_id.id,
        })
        request.session['pos_self_order_partner_id'] = partner_sudo.id
        if google_places_api_key and preset and preset.exists() and preset.service_at == 'delivery':
            error = self._check_delivery_address_for_partner(preset, partner_sudo)
            if error:
                return {'error': error}

        return {
            'res.partner': [{'id': POSOrder._get_signed_self_partner_id(pos_config, partner_sudo.id)}],
        }

    def _check_delivery_address_for_partner(self, preset, partner):
        if not partner.partner_latitude and not partner.partner_longitude:
            partner.geo_localize()
        if not partner.partner_latitude and not partner.partner_longitude:
            return {
                'type': 'address',
                'message': self.env._("We couldn't locate this address. Please enter a complete address with a street number."),
            }
        if not preset.delivery_from_address:
            return None
        distance_km = _haversine_distance(
            partner.partner_latitude, partner.partner_longitude,
            preset.delivery_from_latitude, preset.delivery_from_longitude,
        )
        max_distance = preset.delivery_max_distance_km
        max_distance_km = max_distance * 1.60934 if preset.delivery_distance_unit == 'mi' else max_distance
        if max_distance_km and distance_km > max_distance_km:
            return {
                'type': 'delivery',
                'message': self.env._("Delivery isn't available for this address. You can still place your order using another method."),
            }
        return None

    def _is_session_partner(self, pos_config, signed_partner):
        partner = pos_config.env['pos.order']._get_self_partner_from_token(pos_config, signed_partner)
        return bool(partner) and partner.id == request.session.get('pos_self_order_partner_id')

    @http.route('/pos-self-order/remove-order', auth='public', type='jsonrpc', website=True)
    def remove_order(self, access_token, order_id, order_access_token):
        pos_config = self._verify_pos_config(access_token)
        pos_order = pos_config.env['pos.order'].browse(order_id)

        if not pos_order.exists() or not consteq(pos_order.access_token, order_access_token):
            raise MissingError(self.env._("Your order does not exist or has been removed"))

        if pos_order.state != 'draft':
            raise Unauthorized(self.env._("You are not authorized to remove this order"))

        pos_order.remove_from_ui([pos_order.id])

    @http.route('/pos-self-order/get-user-data', auth='public', type='jsonrpc', website=True)
    def get_orders_by_access_token(self, access_token, order_access_tokens, table_identifier=None):
        pos_config = self._verify_pos_config(access_token)
        domain = [(False, '=', True)]

        for data in order_access_tokens:
            domain = Domain.OR([domain, ['&',
                ('access_token', '=', data['access_token']),
                '|',
                ('write_date', '>', data.get('write_date')),
                ('state', '!=', data.get('state')),
            ]])

        if (
            table_identifier
            and pos_config.self_ordering_service_mode == 'table'
            and pos_config.self_ordering_pay_after == 'meal'
        ):
            table = pos_config.env['restaurant.table'].search([('identifier', '=', table_identifier)], limit=1)
            if table:
                domain = Domain.OR([domain, ['&', ('table_id', '=', table.id), ('state', '=', 'draft')]])

        orders = pos_config.env['pos.order'].search(domain)
        access_tokens = set({o.get('access_token') for o in order_access_tokens})
        # Do not use session.order_ids, it may fail if there is shared sessions
        existing_order_tokens = pos_config.env['pos.order'].search([('access_token', 'in', access_tokens)]).mapped('access_token')
        if deleted_order_tokens := list(access_tokens - set(existing_order_tokens)):
            # Remove orders that no longer exist on the server but are still shown in the self-order UI
            pos_config._notify('REMOVE_ORDERS', {'deleted_order_tokens': deleted_order_tokens})
        return self._generate_return_values(orders, pos_config) if orders else {}

    @http.route('/pos-self-order/kiosk/change-receipt/<int:order_id>', auth='public', type='jsonrpc', website=True)
    def pos_self_order_change_receipt(self, access_token, order_id, order_access_token):
        pos_config = self._verify_pos_config(access_token)
        if pos_config.self_ordering_mode != 'kiosk':
            raise Forbidden()
        pos_order_sudo = self._verify_pos_order(pos_config, order_id, order_access_token).sudo()

        receipts = {}
        default_lang = pos_order_sudo.config_id.self_ordering_default_user_id.lang
        data = pos_order_sudo.with_company(pos_order_sudo.company_id)\
            .with_context(reprint_preparation_receipt=True, lang=default_lang)\
            ._order_change_receipts_generate_html()

        for printer, htmls in data.items():
            # For the moment, the backend only generates 80mm receipts
            if printer.paper_size != '80' or not htmls:
                continue
            images = pos_order_sudo.env['ir.actions.report']._run_image_engine('wkhtmltopdf', htmls, 512, 0)
            receipts[printer.id] = [base64.b64encode(image).decode() for image in images] if all(images) else []

        return {'receipts': receipts}

    @http.route('/pos-self-order/receipt/<int:order_id>', auth='public', type='http')
    def pos_self_order_receipt(self, order_id, access_token=None):
        pos_order_sudo = request.env['pos.order'].sudo().browse(order_id)

        if not pos_order_sudo.exists() or not pos_order_sudo.access_token or pos_order_sudo.state not in ('paid', 'done', 'invoiced'):
            return request.not_found()

        if not access_token or not consteq(pos_order_sudo.access_token, access_token):
            return request.not_found()

        image = pos_order_sudo.with_company(pos_order_sudo.company_id).order_receipt_generate_image()
        if not image:
            return request.not_found()

        return request.make_response(image, [
            ('Content-Type', 'image/png'),
            ('Content-Length', len(image)),
            ('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"),
            ('Content-Disposition', content_disposition(f'Receipt-{pos_order_sudo.name}.png')),
        ])

    @http.route('/kiosk/payment/<int:pos_config_id>/<device_type>', auth='public', type='jsonrpc', website=True)
    def pos_self_order_kiosk_payment(self, pos_config_id, order, payment_method_id, access_token, device_type):
        pos_config = self._verify_pos_config(access_token)
        results = self.process_order(order, access_token, None, device_type)

        if not results['pos.order'][0].get('id'):
            raise BadRequest("Something went wrong")

        # access_token verified in process_new_order
        order_sudo = pos_config.env['pos.order'].browse(results['pos.order'][0]['id'])
        payment_method_sudo = pos_config.env["pos.payment.method"].browse(payment_method_id)
        if not order_sudo or not payment_method_sudo or payment_method_sudo not in order_sudo.config_id.payment_method_ids:
            raise NotFound("Order or payment method not found")

        payment_method_sudo._payment_request_from_kiosk(order_sudo)
        return {'order': self.env['pos.order']._load_pos_self_data_read(order_sudo, pos_config)}

    @http.route('/pos_self_order/kiosk/increment_nb_print/', auth='public', type='jsonrpc', website=True)
    def pos_kiosk_increment_nb_print(self, access_token, order_id, order_access_token):
        pos_config = self._verify_pos_config(access_token)
        pos_order = pos_config.env['pos.order'].browse(order_id)

        if not pos_order.exists() or not consteq(pos_order.access_token, order_access_token):
            raise MissingError(self.env._("Your order does not exist or has been removed"))

        pos_order.write({
            'nb_print': 1,
        })

    @http.route('/pos-self-order/change-printer-status', auth='public', type='jsonrpc', website=True)
    def change_printer_status(self, access_token, has_paper):
        pos_config = self._verify_pos_config(access_token)
        if has_paper != pos_config.has_paper:
            pos_config.write({'has_paper': has_paper})

    @http.route('/pos-self-order/get-slots', auth='public', type='jsonrpc', website=True)
    def get_slots(self, access_token, preset_id):
        pos_config = self._verify_pos_config(access_token)
        preset = pos_config.env['pos.preset'].browse(preset_id)
        return preset.get_available_slots()

    def _get_order_prices(self, lines):
        amount_untaxed = sum(lines.mapped('price_subtotal'))
        amount_total = sum(lines.mapped('price_subtotal_incl'))
        return amount_total, amount_untaxed

    @http.route('/pos-self/autocomplete/address', methods=['POST'], type='jsonrpc', auth='public', website=True)
    def pos_self_order_autocomplete_address(self, access_token, partial_address, **kwargs):
        self._verify_pos_config(access_token)
        google_places_api_key = request.env['ir.config_parameter'].sudo().get_str('google_address_autocomplete.google_places_api_key') or None
        if not google_places_api_key:
            return {'results': []}
        return AutoCompleteController()._perform_place_search(partial_address, api_key=google_places_api_key)

    @http.route('/pos-self/autocomplete/address_full', methods=['POST'], type='jsonrpc', auth='public', website=True)
    def pos_self_order_autocomplete_address_full(self, access_token, address, google_place_id=None, **kwargs):
        self._verify_pos_config(access_token)
        google_places_api_key = request.env['ir.config_parameter'].sudo().get_str('google_address_autocomplete.google_places_api_key') or None
        if not google_places_api_key:
            return {'address': None}
        return AutoCompleteController()._perform_complete_place_search(address, api_key=google_places_api_key, google_place_id=google_place_id)

    def _verify_pos_config(self, access_token):
        """
        Finds the pos.config with the given access_token and returns a record with reduced privileges.
        The record is has no sudo access and is in the context of the record's company and current pos.session's user.
        """
        pos_config_sudo = request.env['pos.config'].sudo().search([('access_token', '=', access_token)], limit=1)
        if self._verify_config_constraint(pos_config_sudo):
            raise Unauthorized("Invalid access token")
        company = pos_config_sudo.company_id
        user = pos_config_sudo.self_ordering_default_user_id
        return pos_config_sudo.sudo(False).with_company(company).with_user(user).with_context(allowed_company_ids=company.ids)

    def _verify_config_constraint(self, pos_config_sudo):
        return not pos_config_sudo or (pos_config_sudo.self_ordering_mode != 'mobile' and pos_config_sudo.self_ordering_mode != 'kiosk')

    def _verify_pos_order(self, pos_config, order_id, order_access_token):
        """Verify the POS order and its access token for the given POS config."""
        pos_order = pos_config.env['pos.order'].browse(int(order_id))
        if (
            not pos_order.exists()
            or pos_order.config_id != pos_config
            or not order_access_token
            or not consteq(pos_order.access_token, order_access_token)
        ):
            raise NotFound()
        return pos_order

    def _verify_authorization(self, access_token, table_identifier, order):
        """
        Similar to _verify_pos_config but also looks for the restaurant.table of the given identifier.
        The restaurant.table record is also returned with reduced privileges.
        """
        pos_config = self._verify_pos_config(access_token)

        if pos_config.self_ordering_service_mode == 'dynamic_qr':
            table_sudo = self._verify_dynamic_qr_order_authorization(pos_config, order)
        else:
            table_sudo = request.env["restaurant.table"].sudo().search([('identifier', '=', table_identifier)], limit=1)

        preset = request.env['pos.preset'].sudo().browse(order.get('preset_id'))
        is_takeaway = order and pos_config.use_presets and preset and preset.service_at != 'table'
        if not table_sudo and not pos_config.self_ordering_mode == 'kiosk' and pos_config.self_ordering_service_mode == 'table' and not is_takeaway:
            raise Unauthorized("Table not found")

        company = pos_config.company_id
        user = pos_config.self_ordering_default_user_id
        table = table_sudo.sudo(False).with_company(company).with_user(user).with_context(allowed_company_ids=company.ids)
        return pos_config, table

    def _verify_dynamic_qr_order_authorization(self, pos_config, order):
        existing_order = request.env['pos.order'].sudo().search([('uuid', '=', order.get('uuid'))], limit=1)
        if not existing_order or existing_order.config_id != pos_config:
            raise Unauthorized("Self-order is disabled for this table; scan the QR code provided by the staff")
        if existing_order.state != 'draft':
            raise Unauthorized("This order has already been paid; ask our staff for a new QR code")
        if not order.get('access_token') or not consteq(existing_order.access_token or '', order.get('access_token')):
            raise Unauthorized("Invalid order access token")
        return existing_order.table_id.sudo()

    @http.route(['/pos-self/ping'], type='jsonrpc', auth='public')
    def pos_ping(self, access_token):
        self._verify_pos_config(access_token)
        return {'response': 'pong'}

    ########################################
    # pos.electronic.payment proxy methods #
    ########################################

    @http.route("/kiosk/payment/start_payment", auth="public", type="jsonrpc")
    def pos_self_order_kiosk_start_payment(self, access_token, electronic_payment_id, args):
        electronic_payment = self._verify_electronic_payment_method(access_token, electronic_payment_id)
        return electronic_payment.start_payment(*args)

    @http.route("/kiosk/payment/cancel_transaction", auth="public", type="jsonrpc")
    def pos_self_order_kiosk_cancel_transaction(self, access_token, electronic_payment_id, args):
        electronic_payment = self._verify_electronic_payment_method(access_token, electronic_payment_id)
        return electronic_payment.cancel_transaction(*args)

    @http.route("/kiosk/payment/get_transaction_status", auth="public", type="jsonrpc")
    def pos_self_order_kiosk_get_transaction_status(self, access_token, electronic_payment_id, args):
        electronic_payment = self._verify_electronic_payment_method(access_token, electronic_payment_id)
        return electronic_payment.get_transaction_status(*args)

    @http.route("/kiosk/payment/init_payment_method", auth="public", type="jsonrpc")
    def pos_self_order_kiosk_init_payment_method(self, access_token, electronic_payment_id, args):
        electronic_payment = self._verify_electronic_payment_method(access_token, electronic_payment_id)
        return electronic_payment.init_payment_method(*args)

    @http.route("/kiosk/payment/add_unsafe_payment", auth="public", type="jsonrpc")
    def pos_self_order_kiosk_add_unsafe_payment(self, access_token, electronic_payment_id, payment_method_id, order_id, order_access_token, payment_result):
        config = self._verify_pos_config(access_token)
        electronic_payment = self._verify_electronic_payment_method(access_token, electronic_payment_id)
        order = self._verify_pos_order(config, order_id, order_access_token)
        if electronic_payment.payment_provider not in _UNSAFE_PAYMENT_METHODS:
            raise Forbidden("Not allowed for this payment method")

        if order.state == "draft" and len(order.payment_ids) == 0:
            electronic_payment._kiosk_add_payment_and_validate(order.amount_total, order.currency_id, payment_method_id, order_id, payment_result)

    def _verify_electronic_payment_method(self, access_token, electronic_payment_id):
        pos_config = self._verify_pos_config(access_token)
        if not isinstance(electronic_payment_id, int):
            raise TypeError("ID must be an int")
        if pos_config.self_ordering_mode != "kiosk":
            raise Forbidden("Method only allowed in kiosk mode")
        electronic_payment = pos_config.env["pos.electronic.payment"].browse(electronic_payment_id).exists()
        payment_method = next(
            (pm for pm in pos_config.payment_method_ids if pm.electronic_payment_id == electronic_payment),
            None,
        )
        if not payment_method:
            raise NotFound("Payment method not found in config")
        return electronic_payment
