# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import json

from odoo import http, _
from odoo.fields import Domain
from odoo.http import request
from odoo.http.session import touch
from odoo.tools import format_amount, file_open
from odoo.addons.account.controllers.portal import PortalAccount
from datetime import timedelta, datetime

_logger = logging.getLogger(__name__)


class PosController(PortalAccount):

    @http.route('/pos/service-worker.js', type='http', auth='user')
    def pos_web_service_worker(self):
        response = request.make_response(
            self._get_pos_service_worker(),
            [
                ('Content-Type', 'text/javascript'),
                ('Service-Worker-Allowed', '/pos'),
            ],
        )
        return response

    def _get_pos_service_worker(self):
        with file_open('point_of_sale/static/src/app/service_worker.js') as f:
            body = f.read()
            return body

    # Support old routes for backward compatibility
    @http.route(['/pos/web', '/pos/ui'], type='http', auth='user')
    def old_pos_web(self, config_id=False, from_backend=False, **k):
        return self.pos_web(config_id, from_backend, **k)

    @http.route(["/pos/ui/<config_id>", "/pos/ui/<config_id>/<path:subpath>"], auth="user", type='http')
    def pos_web(self, config_id=False, from_backend=False, subpath=None, **k):
        """Open a pos session for the given config.

        The right pos session will be selected to open, if non is open yet a new session will be created.

        /pos/ui and /pos/web both can be used to access the POS. On the SaaS,
        /pos/ui uses HTTPS while /pos/web uses HTTP.

        :param debug: The debug mode to load the session in.
        :type debug: str.
        :param config_id: id of the config that has to be loaded.
        :type config_id: str.
        :returns: object -- The rendered pos session.
        """
        is_internal_user = request.env.user._is_internal()
        pos_config = False
        if not is_internal_user:
            return request.not_found()

        # Touch the session to update its last activity timestamp.
        # Without this a POS user session could be considered inactive even if the user is actively using the POS.
        touch(request.session)

        domain = [
                ('state', 'in', ['opening_control', 'opened']),
                ('user_id', '=', request.session.uid),
                ]
        if config_id and request.env['pos.config'].sudo().browse(int(config_id)).exists():
            domain = Domain.AND([domain, [('config_id', '=', int(config_id))]])
            pos_config = request.env['pos.config'].sudo().browse(int(config_id))
        pos_session = request.env['pos.session'].sudo().search(domain, limit=1)

        # The same POS session can be opened by a different user => search without restricting to
        # current user. Note: the config must be explicitly given to avoid fallbacking on a random
        # session.
        if not pos_session and config_id:
            domain = [
                ('state', 'in', ['opening_control', 'opened']),
                ('config_id', '=', int(config_id)),
            ]
            pos_session = request.env['pos.session'].sudo().search(domain, limit=1)

        if not pos_config or not pos_config.active or pos_config.current_session_id and not pos_session:
            return request.redirect('/odoo/action-point_of_sale.action_client_pos_menu')

        if not pos_config.current_session_id:
            pos_config.open_session_if_not_opened()  # Create a session after doing the necessary checks.
            pos_session = request.env['pos.session'].sudo().search(domain, limit=1)

        # The POS only works in one company, so we enforce the one of the session in the context
        company = pos_session.company_id
        session_info = request.env['ir.http'].session_info()
        session_info['user_context']['allowed_company_ids'] = company.ids
        session_info['user_companies'] = {'current_company': company.id, 'allowed_companies': {company.id: session_info['user_companies']['allowed_companies'][company.id]}}
        session_info['nomenclature_id'] = pos_session.company_id.nomenclature_id.id
        fallback_nomenclature = pos_session.config_id.fallback_nomenclature_id
        session_info['fallback_nomenclature_id'] = fallback_nomenclature.id if fallback_nomenclature != company.nomenclature_id else False
        context = {
            'from_backend': 1 if from_backend else 0,
            'session_info': session_info,
            'pos_session_id': pos_session.id,
            'pos_config_id': pos_session.config_id.id,
            'access_token': pos_session.config_id.access_token,
            'last_data_change': pos_session.config_id.last_data_change.strftime("%Y-%m-%d %H:%M:%S"),
            'urls_to_cache': json.dumps(pos_config._get_url_to_cache(request.session.debug)),
            'is_restaurant': pos_config.module_pos_restaurant,
        }
        response = request.render('point_of_sale.index', context)
        response.headers['Cache-Control'] = 'no-store'
        return response

    @http.route(['/pos/ping'], type='jsonrpc', auth='user', replica=True)
    def pos_ping(self):
        # Touch the session to update its last activity timestamp.
        # Without this a POS user session could be considered inactive even if the user is actively using the POS.
        touch(request.session)
        return {'response': 'pong'}

    @http.route('/pos/sale_details_report', type='http', auth='user')
    def print_sale_details(self, date_start=False, date_stop=False, **kw):
        r = request.env['report.point_of_sale.report_saledetails']
        pdf, _ = request.env['ir.actions.report'].with_context(date_start=date_start, date_stop=date_stop)._render_qweb_pdf('point_of_sale.sale_details_report', r)
        pdfhttpheaders = [('Content-Type', 'application/pdf'), ('Content-Length', len(pdf))]
        return request.make_response(pdf, headers=pdfhttpheaders)

    @http.route(['/pos/ticket'], type='http', auth="public", website=True, sitemap=False)
    def invoice_request_screen(self, **kwargs):
        errors = {}
        form_values = {}
        if request.httprequest.method == 'POST':
            for field in ['pos_reference', 'date_order', 'ticket_code']:
                value = (kwargs.get(field) or '').strip()
                if not value:
                    errors[field] = " "
                else:
                    form_values[field] = value

            if errors:
                errors['generic'] = _("Please fill all the required fields.")
            elif len(form_values['pos_reference']) < 12:
                errors['pos_reference'] = _("The Ticket Number should be at least 12 characters long.")
            else:
                date_order = datetime(*[int(i) for i in form_values['date_order'].split('-')])
                order = request.env['pos.order'].sudo().search([
                    ('pos_reference', '=like', '%' + form_values['pos_reference'].replace('%', r'\%').replace('_', r'\_')),
                    ('date_order', '>=', date_order - timedelta(days=1)),
                    ('date_order', '<', date_order + timedelta(days=2)),
                    ('ticket_code', '=', form_values['ticket_code']),
                    ('state', 'in', ('paid', 'done')),
                ], limit=1)
                if order:
                    return request.redirect('/pos/ticket/validate?access_token=%s' % (order.access_token))
                else:
                    errors['generic'] = _("No sale order found.")

        elif request.httprequest.method == 'GET':
            if kwargs.get('order_uuid'):
                order = self.env['pos.order'].sudo().search([
                    ('uuid', '=', kwargs['order_uuid']),
                    ('state', 'in', ('paid', 'done')),
                ], limit=1)
                if order:
                    return request.redirect('/pos/ticket/validate?access_token=%s' % (order.access_token))

        return request.render("point_of_sale.ticket_request_with_code", {
            'errors': errors,
            'banner_error': " ".join(errors.values()),
            'form_values': form_values,
        })

    @http.route(['/pos/ticket/validate'], type='http', auth="public", website=True, sitemap=False)
    def show_ticket_validation_screen(self, access_token='', **kwargs):
        pos_order = self._get_order_to_self_invoice(access_token)
        if pos_order.is_singly_invoiced:
            return request.redirect(self._get_self_invoice_url(pos_order))

        is_self_invoicing_allowed = pos_order._is_self_invoicing_allowed()
        partner = self._get_self_invoicing_partner(pos_order)
        missing_address_messages = []
        address_url = ''
        if is_self_invoicing_allowed and partner:
            if not partner._can_be_edited_by_current_customer():
                # The customer data can neither be shown nor edited: there is nothing to validate
                self._create_self_invoice(pos_order, partner)
                return request.redirect(self._get_self_invoice_url(pos_order))
            partner = pos_order._get_invoice_address(partner)
            if partner._can_be_edited_by_current_customer():
                missing_fields = self._get_missing_billing_fields(pos_order, partner)
                missing_address_messages = [
                    self.env._(
                        "The %s must be filled in your details.",
                        partner.country_id._get_vat_label() if fname == 'vat'
                        else partner._fields[fname]._description_string(self.env),
                    )
                    for fname in sorted(missing_fields)
                ]
                validation_url = f'/pos/ticket/validate?access_token={access_token}'
                if (
                    partner == self.env.user.partner_id
                    # Commercial fields can only be edited on the main address
                    or not missing_fields.isdisjoint(partner._commercial_fields())
                ):
                    address_url = f'/my/account?redirect={validation_url}'
                else:
                    address_url = f'/my/address?partner_id={partner.id}&callback={validation_url}'

        return request.render("point_of_sale.ticket_validation_screen", {
            **self._prepare_address_form_values(partner, pos_order=pos_order),
            'partner': partner,
            'address_url': address_url,
            'missing_address_messages': missing_address_messages,
            'is_self_invoicing_allowed': is_self_invoicing_allowed,
            'format_amount': format_amount,
            'env': request.env,
            'pos_order': pos_order,
            'access_token': access_token,
        })

    @http.route(
        '/pos/ticket/get_invoice',
        type='http',
        methods=['POST'],
        auth='public',
        website=True,
        sitemap=False,
    )
    def pos_ticket_get_invoice(self, access_token='', **form_data):
        """Invoice the order, after creating its customer from the address form if it has none."""
        pos_order = self._get_order_to_self_invoice(access_token)
        if not pos_order.is_singly_invoiced:
            if not pos_order._is_self_invoicing_allowed():
                raise request.not_found()
            partner = self._get_self_invoicing_partner(pos_order)
            invoice_address = pos_order._get_invoice_address(partner)
            if not partner:
                partner, feedback = self._create_or_update_address(partner, **form_data)
                if feedback.get('invalid_fields'):
                    return request.make_json_response(feedback)
            elif (
                invoice_address._can_be_edited_by_current_customer()
                and self._get_missing_billing_fields(pos_order, invoice_address)
            ):
                return request.redirect(f'/pos/ticket/validate?access_token={access_token}')
            self._create_self_invoice(pos_order, partner, **form_data)

        invoice_url = self._get_self_invoice_url(pos_order)
        if 'address_type' in form_data:  # The address form is submitted through JS
            return request.make_json_response({'redirectUrl': invoice_url})
        return request.redirect(invoice_url)

    def _get_order_to_self_invoice(self, access_token):
        """Return the paid order matching the token, in the context of its company."""
        # The order id is unknown when the QR code is generated: only the token can be used
        pos_order = access_token and self.env['pos.order'].sudo().search([
            ('access_token', '=', access_token),
            ('state', 'in', ('paid', 'done')),
        ], limit=1)
        if not pos_order:
            raise request.not_found()
        # Unauthenticated users may access the order from the website of another company
        return pos_order.with_company(pos_order.company_id).with_context(
            allowed_company_ids=pos_order.company_id.ids,
        )

    def _get_self_invoicing_partner(self, pos_order):
        """Return the customer to invoice, empty if it must be created from the address form."""
        if pos_order.partner_id or self.env.user._is_public():
            return pos_order.partner_id
        return self.env.user.partner_id.sudo()

    def _get_missing_billing_fields(self, pos_order, partner):
        """Return the names of the fields the customer must fill before invoicing the order.

        Meant to be overridden to add the fields required by a localization.
        """
        mandatory_fields = partner._get_mandatory_billing_address_fields(partner.country_id)
        return {fname for fname in mandatory_fields if not partner[fname]}

    def _create_self_invoice(self, pos_order, partner, **form_data):
        """Invoice the order to the given customer.

        Meant to be overridden to store the additional form data needed on the invoice.
        """
        self.env['res.company']._with_locked_records(pos_order)
        pos_order.partner_id = partner
        pos_order.action_pos_order_invoice()

    def _get_self_invoice_url(self, pos_order):
        invoice = pos_order.account_move
        # Force the access token so that public users can see the invoice
        return f'/my/invoices/{invoice.id}?access_token={invoice._portal_ensure_token()}'

    def _get_default_country(self, pos_order=False, **kwargs):
        if pos_order:
            # Most of the time, the country of the customer will be the same as the order. We can
            # prefill it by default with the country of the company.
            return pos_order.company_id.account_fiscal_country_id
        return super()._get_default_country(pos_order=pos_order, **kwargs)
