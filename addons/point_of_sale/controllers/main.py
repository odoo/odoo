# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import json
from contextlib import contextmanager

from odoo import http, _
from odoo.fields import Domain
from odoo.http import request
from odoo.http.session import touch
from odoo.tools import format_amount, file_open
from odoo.addons.account.controllers.portal import PortalAccount
from odoo.exceptions import UserError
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
        def _parse_additional_values(fields, prefix, kwargs):
            """ Parse the values in the kwargs by extracting the ones matching the given fields name.
            :return a dict with the parsed value and the field name as key, and another on with the prefix to
            re-render the form with previous values if needed.
            """
            res, res_prefixed = {}, {}
            for field in fields:
                key = prefix + field.name
                if key in kwargs:
                    val = kwargs.pop(key)
                    res[field.name] = val
                    res_prefixed[key] = val
            return res, res_prefixed

        def _validate_connected_user_data(partner):
            missing_fields, error_message = set(), []
            for field in partner._get_mandatory_billing_address_fields(partner.country_id):
                if not partner[field]:
                    missing_fields.add(field)
                    error_message.append(_('The %s must be filled in your details.', request.env['ir.model.fields']._get('res.partner', field).field_description))
            return missing_fields, error_message

        # If the route is called directly, return a 404
        if not access_token:
            raise request.not_found()
        # Get the order using the access token. We can't use the id in the route because we may not have it yet when the QR code is generated.
        pos_order = request.env['pos.order'].sudo().search([
            ('access_token', '=', access_token),
            ('state', 'in', ('paid', 'done')),
        ], limit=1)
        if not pos_order:
            raise request.not_found()

        # Set the proper context in case of unauthenticated user accessing
        # from the main company website
        pos_order = pos_order.with_company(pos_order.company_id).with_context(allowed_company_ids=pos_order.company_id.ids)

        # If the order was already invoiced, return the invoice directly by forcing the access token so that the non-connected user can see it.
        if pos_order.is_singly_invoiced:
            return request.redirect('/my/invoices/%s?access_token=%s' % (pos_order.account_move.id, pos_order.account_move._portal_ensure_token()))

        if not pos_order._is_self_invoicing_allowed():
            return request.render("point_of_sale.ticket_validation_screen", {
                'self_invoicing_unavailable': True,
                'required_fields': [],
                'format_amount': format_amount,
                'env': request.env,
                'pos_order': pos_order,
                'access_token': access_token,
            })

        if not request.env['res.company']._with_locked_records(pos_order, allow_raising=False):
            return

        # Get the optional extra fields that could be required for a localisation.
        pos_order_country = pos_order.company_id.account_fiscal_country_id
        additional_partner_fields = request.env['res.partner'].get_partner_localisation_fields_required_to_invoice(pos_order_country)
        additional_invoice_fields = request.env['account.move'].get_invoice_localisation_fields_required_to_invoice(pos_order_country)

        user_is_connected = not request.env.user._is_public()

        # Validate the form by ensuring required fields are filled and the VAT is correct.
        form_values = {'extra_field_values': {}}
        has_order_partner = bool(pos_order.partner_id)
        partner = (user_is_connected and (pos_order.partner_id or request.env.user.partner_id)) or pos_order.partner_id
        if kwargs and request.httprequest.method == 'POST':
            form_values.update(kwargs)
            # Extract the additional fields values from the kwargs now as they can't be there when validating the 'regular' partner form.
            partner_values, prefixed_partner_values = _parse_additional_values(additional_partner_fields, 'partner_', kwargs)
            form_values['extra_field_values'].update(prefixed_partner_values)
            # Do the same for invoice values, separately as they are only needed for the invoice creation.
            invoice_values, prefixed_invoice_values = _parse_additional_values(additional_invoice_fields, 'invoice_', kwargs)
            form_values['extra_field_values'].update(prefixed_invoice_values)
            # Allow partner creation for anonymous and connected users, only connected users may modify it.
            if not partner or (user_is_connected and self._user_can_edit_partner(partner, request.env.user.partner_id)):
                authorized_partner_fields = request.env['res.partner']._get_frontend_writable_fields()
                address_values = {k: v for k, v in kwargs.items() if k in authorized_partner_fields} | partner_values
                with self._as_visitor_of_company(pos_order.company_id):
                    partner, feedback_dict = self._create_or_update_address(partner, **address_values)
                form_values.update(feedback_dict)
            missing_fields, error_messages = self._validate_extra_form_details(
                partner_values | invoice_values,
                additional_partner_fields + additional_invoice_fields
            )
            form_values.update({
                'invalid_field': form_values.get('invalid_fields', []) + list(missing_fields),
                'error_message': form_values.get('messages', []) + error_messages
            })
            if not form_values.get('invalid_fields'):
                return self._get_invoice(partner, invoice_values, pos_order, additional_invoice_fields, kwargs)
            raise UserError(_(
                "Message: %(messages)s\nPlease update the %(invalid_fields)s",
                messages=form_values.get('messages'),
                invalid_fields=form_values.get('invalid_fields'),
            ))

        elif user_is_connected:
            partner_to_check = pos_order.partner_id or request.env.user.partner_id
            missing_fields, error_messages = set(), []
            if self._user_can_edit_partner(partner_to_check, request.env.user.partner_id):
                missing_fields, error_messages = _validate_connected_user_data(partner_to_check)
            if not missing_fields:
                return self._get_invoice(partner, {}, pos_order, additional_invoice_fields, kwargs)
            else:
                form_values.update({
                    'invalid_field': form_values.get('invalid_fields', []) + list(missing_fields),
                    'error_message': form_values.get('messages', []) + error_messages
                })
        elif pos_order.partner_id:
            return self._get_invoice(pos_order.partner_id, {}, pos_order, additional_invoice_fields, kwargs)

        # Prefill the customer extra values if there is any and an user is connected
        if partner:
            if additional_partner_fields:
                form_values['extra_field_values'] = {'partner_' + field.name: partner[field.name] for field in additional_partner_fields if field.name not in form_values['extra_field_values']}

            # This is just to ensure that the user went and filled its information at least once.
            # Another more thorough check is done upon posting the form.
            if not partner.country_id or not partner.street:
                form_values['partner_address'] = False
            else:
                form_values['partner_address'] = partner.contact_address

        with self._as_visitor_of_company(pos_order.company_id):
            address_form_values = self._prepare_address_form_values(
                partner, pos_order=pos_order, **kwargs
            )
        return request.render("point_of_sale.ticket_validation_screen", {
            **address_form_values,
            'partner': partner,
            'has_order_partner': has_order_partner,
            'address_url': f'/my/account?redirect=/pos/ticket/validate?access_token={access_token}',
            'user_is_connected': user_is_connected,
            'format_amount': format_amount,
            'env': request.env,
            'pos_order': pos_order,
            'invoice_required_fields': additional_invoice_fields,
            'partner_required_fields': additional_partner_fields,
            'access_token': access_token,
            'invoice_sending_methods': {'email': _("by Email")},
            **form_values,
        })

    @http.route()
    def portal_address_country_info(self, country, address_type, access_token='', **kwargs):
        # EXTENDS portal
        company = self.env.company
        if access_token:
            pos_order_sudo = self.env['pos.order'].sudo().search(
                [('access_token', '=', access_token)], limit=1,
            )
            company = pos_order_sudo.company_id or company
        with self._as_visitor_of_company(company):
            return super().portal_address_country_info(
                country.with_env(self.env), address_type, **kwargs,
            )

    @contextmanager
    def _as_visitor_of_company(self, company):
        """Run the block as a visitor of the given company instead of the company of the website."""
        env = self.env
        if env.user._is_public() and env.company != company:
            request.update_env(
                user=company._get_public_user(),  # The current one can't access other companies
                context={**env.context, 'allowed_company_ids': company.ids},
            )
        try:
            yield
        finally:
            request.update_env(user=env.user, context=env.context, su=env.su)

    def _get_default_country(self, pos_order=False, **kwargs):
        if pos_order:
            # Most of the time, the country of the customer will be the same as the order. We can
            # prefill it by default with the country of the company.
            return pos_order.company_id.account_fiscal_country_id
        return super()._get_default_country(pos_order=pos_order, **kwargs)

    def _validate_extra_form_details(self, addtional_form_values, additional_required_fields):
        """ Ensure that all additional required fields have a value in the data. """
        missing_fields = set()
        error_messages = []
        for field in additional_required_fields:
            if field.name not in addtional_form_values or not addtional_form_values[field.name]:
                missing_fields.add(field.name)
                error_messages.append(_("The field %s must be filled.", field.field_description.lower()))
        return missing_fields, error_messages

    def _get_invoice(self, partner, invoice_values, pos_order, additional_invoice_fields, kwargs):

        pos_order.partner_id = partner
        # Get the required fields for the invoice and add them to the context as default values.
        with_context = {}
        for field in additional_invoice_fields:
            with_context.update({f'default_{field.name}': invoice_values.get(field.name)})
        # Allowing default values for moves is important for some localizations that would need specific fields to be set on the invoice, such as Mexico.
        pos_order.with_context(with_context).action_pos_order_invoice()
        return request.redirect('/my/invoices/%s?access_token=%s' % (pos_order.account_move.id, pos_order.account_move._portal_ensure_token()))

    def _user_can_edit_partner(self, partner_to_edit, partner_edited_by):
        children_partner_ids = request.env['res.partner']._search([
            ('id', 'child_of', partner_edited_by.commercial_partner_id.id),
            ('type', 'in', ('invoice', 'delivery', 'other')),
        ])
        return partner_to_edit == partner_edited_by or partner_to_edit.id in children_partner_ids
