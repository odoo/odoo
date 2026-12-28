# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

from odoo.http import request

from odoo.addons.l10n_tw_edi_ecpay.utils import call_ecpay_api
from odoo.addons.website_sale.controllers import address


class WebsiteSaleAddress(address.WebsiteSaleAddress):
    def _is_valid_tax_id(self, tax_id, order):
        json_data = {
            "MerchantID": order.company_id.l10n_tw_edi_ecpay_merchant_id,
            "UnifiedBusinessNo": tax_id,
        }

        response_data = call_ecpay_api("/GetCompanyNameByTaxID", json_data, order.company_id)
        return response_data.get("RtnCode") == 1 and response_data.get("CompanyName")

    def _prepare_address_form_values(
        self,
        *args,
        callback='',
        order_sudo=False,
        **kwargs
    ):
        rendering_values = super()._prepare_address_form_values(*args, callback=callback, order_sudo=order_sudo, **kwargs)
        partner_sudo = kwargs.get('partner_sudo') or (args[0] if args else None)
        if partner_sudo and self.env.website.sudo().company_id.account_fiscal_country_id.code == 'TW' and self.env.website.sudo().company_id._is_ecpay_enabled():
            rendering_values["l10n_tw_edi_require_paper_format"] = partner_sudo.l10n_tw_edi_require_paper_format
        return rendering_values

    def _validate_address_values(self, address_values, partner_sudo, address_type, *args, **kwargs):
        invalid_fields, missing_fields, error_messages = super()._validate_address_values(
            address_values, partner_sudo, address_type, *args, **kwargs
        )

        if address_type == 'billing' and self.env.website.sudo().company_id.account_fiscal_country_id.code == 'TW' and self.env.website.sudo().company_id._is_ecpay_enabled():
            phone = address_values.get('phone')
            if phone:
                formatted_phone = request.env['account.move']._reformat_phone_number(phone)
                if not re.fullmatch(r'[\d]+', formatted_phone):
                    invalid_fields.add('phone')
                    error_messages.append(request.env._("Phone number contains invalid characters! It should be in the format: '+886 0997624293'."))
            if address_values.get('parent_name'):  # B2B customer
                if not address_values.get('vat'):
                    missing_fields.add('vat')
                if not self._is_valid_tax_id(address_values.get('vat'), request.cart):
                    invalid_fields.add('vat')
                    error_messages.append(request.env._("Please enter a valid Tax ID"))

        return invalid_fields, missing_fields, error_messages

    def _create_or_update_address(
            self,
            partner_sudo,
            address_type='billing',
            use_delivery_as_billing=False,
            callback='/my/addresses',
            required_fields=False,
            verify_address_values=True,
            **form_data
    ):
        partner_sudo, res = super()._create_or_update_address(
            partner_sudo,
            address_type=address_type,
            use_delivery_as_billing=use_delivery_as_billing,
            callback=callback,
            required_fields=required_fields,
            verify_address_values=verify_address_values,
            **form_data
        )

        address_values, extra_form_data = self._parse_form_data(form_data)

        if self.env.website.sudo().company_id.account_fiscal_country_id.code == 'TW' and self.env.website.sudo().company_id._is_ecpay_enabled():
            order_sudo = request.cart
            if address_values.get('parent_name'):
                l10n_tw_edi_is_print = True
            else:
                l10n_tw_edi_is_print = extra_form_data.get('l10n_tw_edi_require_paper_format') == "1"
            if address_values.get('parent_name'):  # B2B customer
                # Create company contact if it does not exist
                if not partner_sudo.parent_id:
                    company_contact = request.env['res.partner'].sudo().create({
                        'name': address_values.get('parent_name'),
                        'vat': address_values.get('vat'),
                        'l10n_tw_edi_require_paper_format': l10n_tw_edi_is_print,
                    })
                    partner_sudo.parent_id = company_contact
                else:
                    partner_sudo.parent_id.write({
                        'name': address_values.get('parent_name'),
                        'vat': address_values.get('vat'),
                        'l10n_tw_edi_require_paper_format': l10n_tw_edi_is_print,
                    })
            else:  # B2C customer
                partner_sudo.l10n_tw_edi_require_paper_format = l10n_tw_edi_is_print

            order_sudo.l10n_tw_edi_is_print = l10n_tw_edi_is_print
        return partner_sudo, res
