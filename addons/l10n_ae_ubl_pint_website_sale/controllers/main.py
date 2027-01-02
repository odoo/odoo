import re

from odoo.http import request
from odoo.tools import str2bool

from odoo.addons.website_sale.controllers.main import WebsiteSale

TRN_PATTERN = re.compile(r'1\d{12}03')


class L10nAeUblPintWebsiteSale(WebsiteSale):

    def _l10n_ae_is_uae_address(self, address_values):
        """ Whether the website of a UAE company gets an address in the UAE. """
        return (
            request.website.company_id.account_fiscal_country_id.code == 'AE'
            and request.env['res.country'].browse(address_values.get('country_id')).code == 'AE'
        )

    def _prepare_address_form_values(self, *args, **kwargs):
        # EXTENDS 'website_sale'
        rendering_values = super()._prepare_address_form_values(*args, **kwargs)
        # Without automatic invoicing, the accountant completes the customer before invoicing.
        rendering_values['l10n_ae_show_e_invoicing_info'] = (
            request.website.company_id.account_fiscal_country_id.code == 'AE'
            # sudo: ir.config_parameter is only readable by system users
            and str2bool(request.env['ir.config_parameter'].sudo().get_param('sale.automatic_invoice'))
        )
        return rendering_values

    def _parse_form_data(self, form_data):
        """ The VAT number of a UAE customer holds its TRN or, when it isn't VAT-registered, its TIN. The TIN is
        its Peppol endpoint, the first 10 digits of the TRN: a TIN alone is no VAT number (ibr-132-ae).
        """
        # EXTENDS 'website_sale'
        address_values, extra_form_data = super()._parse_form_data(form_data)
        if 'vat' not in address_values or not self._l10n_ae_is_uae_address(address_values):
            return address_values, extra_form_data
        vat = address_values['vat']
        if vat and re.fullmatch(r'1\d{9}', vat):
            address_values.update({'vat': False, 'peppol_eas': '0235', 'peppol_endpoint': vat})
        elif vat and TRN_PATTERN.fullmatch(vat):
            address_values.update({'peppol_eas': '0235', 'peppol_endpoint': vat[:10]})
        elif not vat:
            address_values['peppol_endpoint'] = False
        return address_values, extra_form_data

    def _validate_address_values(self, address_values, partner_sudo, address_type, *args, **kwargs):
        """ ibr-132-ae: a TRN is 15 digits starting with 1 and ending with 03.
        ibr-135-ae: a TIN is 10 digits starting with 1.
        https://docs.peppol.eu/poac/ae/pint-ae/bis/
        """
        # EXTENDS 'website_sale'
        invalid_fields, missing_fields, error_messages = super()._validate_address_values(
            address_values, partner_sudo, address_type, *args, **kwargs
        )
        vat = address_values.get('vat')
        if (
            vat
            and 'vat' not in invalid_fields
            and not TRN_PATTERN.fullmatch(vat)
            and self._l10n_ae_is_uae_address(address_values)
        ):
            invalid_fields.add('vat')
            error_messages.append(request.env._(
                "Please enter either your 15-digit TRN if you are VAT-registered, or your 10-digit TIN if you are"
                " not. Both start with 1.",
            ))
        return invalid_fields, missing_fields, error_messages
