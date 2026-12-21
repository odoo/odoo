# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.http import request
from odoo.tools.partner_identifiers import validation_error_message

from odoo.addons.account.controllers.portal import PortalAccount as CustomerPortal
from odoo.addons.account.models.res_company import PEPPOL_LIST


class PortalAccount(CustomerPortal):

    # ------------------------------------------------------------
    # My Account
    # ------------------------------------------------------------

    def _prepare_my_account_rendering_values(self, *args, **kwargs):
        rendering_values = super()._prepare_my_account_rendering_values(*args, **kwargs)
        if request.env.company.peppol_can_send:
            partner = request.env.user.partner_id
            sending_methods = dict(partner.fields_get(['invoice_sending_method'])['invoice_sending_method']['selection'])
            rendering_values['invoice_sending_methods'].update({
                'peppol': sending_methods['peppol'],
            })
            rendering_values['routing_scheme_list'] = request.env['res.partner']._get_allowed_routing_schemes()
        return rendering_values

    def _validate_address_values(self, address_values, partner_sudo, *args, **kwargs):
        # EXTENDS 'portal'
        invalid_fields, missing_fields, error_messages = super()._validate_address_values(
            address_values, partner_sudo, *args, **kwargs
        )

        if address_values.get('invoice_sending_method') == 'peppol':
            routing_scheme = kwargs.get('routing_scheme')
            routing_endpoint = kwargs.get('routing_endpoint')
            edi_format = address_values.get('invoice_edi_format')
            network_name = request.env.company._get_einvoicing_network_name()
            country_id = address_values.get('country_id') or (partner_sudo.country_id.id if partner_sudo else False)
            if request.env['res.country'].browse(int(country_id) if country_id else False).code not in PEPPOL_LIST:
                invalid_fields.add('country_id')
                error_messages.append(request.env._(
                    'That country is not available with %(network_name)s.',
                    network_name=network_name,
                ))
                return invalid_fields, missing_fields, error_messages
            error_message = request.env._(
                'If you want to be invoiced via %(network_name)s, your configuration must be valid.',
                network_name=network_name,
            )
            if not routing_scheme or not routing_endpoint or not edi_format:
                if not routing_scheme:
                    missing_fields.add('routing_scheme')
                if not routing_endpoint:
                    missing_fields.add('routing_endpoint')
                if not edi_format:
                    missing_fields.add('invoice_edi_format')
                error_messages.append(error_message)
                return invalid_fields, missing_fields, error_messages
            if routing_scheme not in request.env['res.partner']._get_allowed_routing_schemes():
                invalid_fields.add('routing_scheme')
                error_messages.append(error_message)
                return invalid_fields, missing_fields, error_messages
            result = request.env['res.partner']._validate_identifier_by_scheme(routing_scheme, routing_endpoint)
            routing_endpoint = result['value']
            if not result['valid']:
                invalid_fields.add('routing_endpoint')
                identifier_label = request.env['res.partner']._get_identifier_label(result['key'])
                endpoint_error_message = validation_error_message(request.env, identifier_label, result['value'], example=result['example'])
                error_messages.append(endpoint_error_message)
                return invalid_fields, missing_fields, error_messages
            routing_identifier = f'{routing_scheme}:{routing_endpoint}'
            if request.env['res.partner']._get_peppol_verification_state(routing_identifier, edi_format) != 'valid':
                invalid_fields.update({'routing_scheme', 'routing_endpoint', 'invoice_edi_format'})
                error_messages.append(error_message)
                return invalid_fields, missing_fields, error_messages
            if not error_messages:
                address_values['routing_identifier_override'] = routing_identifier

        return invalid_fields, missing_fields, error_messages
