# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.http import request, route

from odoo.addons.portal.controllers.address import Address


class AccountAddress(Address):

    # ------------------------------------------------------------
    # My Account
    # ------------------------------------------------------------

    def _prepare_my_account_rendering_values(self, *args, **kwargs):
        rendering_values = super()._prepare_my_account_rendering_values(*args, **kwargs)
        rendering_values.update({
            'invoice_sending_methods': {'email': self.env._("by Email")},
            'invoice_edi_formats': dict(request.env['res.partner']._fields['invoice_edi_format']._description_selection(request.env)),
        })
        return rendering_values

    # ------------------------------------------------------------
    # Address form - additional identifiers
    # ------------------------------------------------------------

    def _get_checkout_additional_identifiers_metadata(self, country_sudo, **kwargs):
        """Return the additional identifiers shown for a country, with their required flag."""
        if not country_sudo:
            return {}
        ResPartner = request.env['res.partner']
        optional, mandatory = ResPartner._get_portal_additional_identifiers(country_sudo, **kwargs)
        metadata = {
            key: ResPartner._lazy_translate_additional_identifiers_metadata(entry)
            for key, entry in ResPartner._get_all_additional_identifiers_metadata().items()
            if key in optional | mandatory
        }
        return {
            key: {
                'label': entry.get('label') or key,
                'placeholder': entry.get('placeholder') or '',
                'help': entry.get('help') or '',
                'individual': ResPartner._is_individual_identifier(key),
                'required': key in mandatory,
            }
            for key, entry in sorted(metadata.items(), key=lambda item: item[1].get('sequence', 100))
        }

    def _prepare_address_form_values(self, partner_sudo, *args, **kwargs):
        rendering_values = super()._prepare_address_form_values(partner_sudo, *args, **kwargs)
        if rendering_values['is_used_as_billing']:
            metadata = self._get_checkout_additional_identifiers_metadata(rendering_values['country'], **kwargs)
            current_partner = partner_sudo or rendering_values['current_partner']
            rendering_values.update({
                'additional_identifiers_metadata': metadata,
                'partner_additional_identifiers': current_partner.additional_identifiers or {},
            })
        return rendering_values

    @route()
    def portal_address_country_info(self, country, address_type, **kw):
        res = super().portal_address_country_info(country, address_type, **kw)
        res['additional_identifiers_metadata'] = self._get_checkout_additional_identifiers_metadata(country, **kw)
        return res

    def _validate_address_values(
        self, address_values, partner_sudo, address_type, use_delivery_as_billing, *args, **kwargs,
    ):
        invalid_fields, missing_fields, error_messages = super()._validate_address_values(
            address_values, partner_sudo, address_type, use_delivery_as_billing, *args, **kwargs,
        )
        additional_identifiers = address_values.get('additional_identifiers') or {}
        ResPartner = request.env['res.partner']
        if address_values.get('vat'):
            individual_keys = [key for key in additional_identifiers if ResPartner._is_individual_identifier(key)]
            if individual_keys:
                invalid_fields.update(individual_keys)
                error_messages.append(request.env._(
                    "An individual identifier cannot be combined with a VAT number."
                ))
        if address_type == 'billing' or use_delivery_as_billing:
            country = request.env['res.country'].browse(address_values.get('country_id'))
            # The VAT is absent from the payload when hidden or popped as a commercial field.
            vat = address_values.get('vat', partner_sudo.vat)
            _optional, mandatory = ResPartner._get_portal_additional_identifiers(country, **kwargs)
            for key in mandatory:
                if vat and ResPartner._is_individual_identifier(key):
                    continue
                # An unchanged identifier is popped from the payload by the commercial-field block.
                if not additional_identifiers.get(key) and not partner_sudo._get_additional_identifier(key):
                    if not missing_fields:
                        error_messages.append(request.env._("Some required fields are empty."))
                    missing_fields.add(key)
        return invalid_fields, missing_fields, error_messages
