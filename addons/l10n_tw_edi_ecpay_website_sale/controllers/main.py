# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import UserError
from odoo.http import request, route

from odoo.addons.l10n_tw_edi_ecpay.utils import call_ecpay_api
from odoo.addons.website_sale.controllers.main import WebsiteSale


class WebsiteSaleL10nTW(WebsiteSale):

    # === ECPAY LOOKUPS === #

    def _l10n_tw_edi_call_ecpay(self, endpoint, **params):
        company_sudo = self.env.website.sudo().company_id
        response_data = call_ecpay_api(
            endpoint,
            {'MerchantID': company_sudo.l10n_tw_edi_ecpay_merchant_id, **params},
            company_sudo,
        )
        return response_data if response_data.get('RtnCode') == 1 else {}

    def _is_valid_mobile_barcode(self, barcode):
        return self._l10n_tw_edi_call_ecpay('/CheckBarcode', BarCode=barcode).get('IsExist') == 'Y'

    def _is_valid_love_code(self, love_code):
        return (
            self._l10n_tw_edi_call_ecpay('/CheckLoveCode', LoveCode=love_code).get('IsExist') == 'Y'
        )

    def _is_valid_tax_id(self, tax_id):
        return bool(
            self
            ._l10n_tw_edi_call_ecpay('/GetCompanyNameByTaxID', UnifiedBusinessNo=tax_id)
            .get('CompanyName')
        )

    # === ADDRESS === #

    def _validate_address_values(
        self, address_values, partner_sudo, address_type, use_delivery_as_billing, *args, **kwargs
    ):
        """Override of `portal` to check the data ECPay needs to issue the e-invoice."""
        invalid_fields, missing_fields, error_messages = super()._validate_address_values(
            address_values, partner_sudo, address_type, use_delivery_as_billing, *args, **kwargs
        )
        if (
            not (address_type == 'billing' or use_delivery_as_billing)
            or not self.env.website.company_id._is_ecpay_enabled()
        ):
            return invalid_fields, missing_fields, error_messages

        country = self.env['res.country'].browse(address_values.get('country_id'))
        if phone := address_values.get('phone'):
            try:
                # Other formats may be refused by the e-invoice, e.g. (+886) 912 345 678
                address_values['phone'] = self.env['res.partner']._phone_format(
                    number=phone,
                    country=country,
                    force_format='INTERNATIONAL',
                    raise_exception=True,
                )
            except UserError as error:
                invalid_fields.add('phone')
                error_messages.append(str(error))

        current_partner = self.env['res.partner']._get_current_partner(**kwargs)
        can_edit_vat = not current_partner or (
            partner_sudo == current_partner and current_partner._is_main_contact()
        )
        is_company = bool(address_values.get('parent_name'))
        # In Taiwan, a tax ID is enough to be invoiced as a company
        if can_edit_vat and (is_company or country.code == 'TW'):
            # `super` drops the tax ID when it can't be changed anymore
            vat = address_values.get('vat', partner_sudo.vat)
            if not vat and is_company:
                missing_fields.add('vat')
                error_messages.append(self.env._("A Tax ID is required to invoice a company."))
            elif (
                vat
                and vat != partner_sudo.vat
                and 'vat' not in invalid_fields
                and not self._is_valid_tax_id(vat)
            ):
                invalid_fields.add('vat')
                error_messages.append(self.env._("Please enter a valid Tax ID"))

        return invalid_fields, missing_fields, error_messages

    # === INVOICING INFO STEP === #

    @route(
        '/shop/l10n_tw_invoicing_info',
        type='http',
        auth='public',
        methods=['GET', 'POST'],
        website=True,
        sitemap=False,
    )
    def l10n_tw_invoicing_info(self, **post):
        order_sudo = request.cart
        if redirect := self.env['website.checkout.step'].validate_checkout_progress(
            '/shop/l10n_tw_invoicing_info', order_sudo
        ):
            return request.redirect(redirect)

        checkout_step_values = self.env.website._get_checkout_step_values(
            '/shop/l10n_tw_invoicing_info', order_sudo
        )
        next_step_href = checkout_step_values['next_website_checkout_step_href']
        if not self.env.website._l10n_tw_edi_require_invoicing_info(order_sudo):
            return request.redirect(next_step_href)

        if request.httprequest.method == 'POST':
            is_donation = post.get('l10n_tw_edi_is_donate') == 'on'
            invoicing_info = self._l10n_tw_edi_parse_invoicing_info(is_donation, **post)
            error_message = self._l10n_tw_edi_check_invoicing_info(is_donation, invoicing_info)
            if not error_message:
                order_sudo.write(invoicing_info)
                return request.redirect(next_step_href)
        else:
            is_donation = bool(order_sudo.l10n_tw_edi_love_code)
            invoicing_info = {
                'l10n_tw_edi_love_code': order_sudo.l10n_tw_edi_love_code,
                'l10n_tw_edi_carrier_type': order_sudo.l10n_tw_edi_carrier_type,
                'l10n_tw_edi_carrier_number': order_sudo.l10n_tw_edi_carrier_number,
                'l10n_tw_edi_carrier_number_2': order_sudo.l10n_tw_edi_carrier_number_2,
            }
            error_message = None

        carrier_type_field = self.env['sale.order']._fields['l10n_tw_edi_carrier_type']
        return request.render(
            'l10n_tw_edi_ecpay_website_sale.l10n_tw_edi_invoicing_info',
            {
                'website_sale_order': order_sudo,
                'is_donation': is_donation,
                'invoicing_info': invoicing_info,
                'carrier_type': invoicing_info['l10n_tw_edi_carrier_type'] or '1',
                'carrier_types': carrier_type_field._description_selection(self.env),
                'error_message': error_message,
                **checkout_step_values,
            },
        )

    def _l10n_tw_edi_parse_invoicing_info(self, is_donation, **post):
        """Return the order values of the submitted form, without those of the unused options."""
        carrier_type = not is_donation and post.get('l10n_tw_edi_carrier_type')
        return {
            'l10n_tw_edi_love_code': is_donation and post.get('l10n_tw_edi_love_code'),
            'l10n_tw_edi_carrier_type': carrier_type,
            'l10n_tw_edi_carrier_number': (
                carrier_type in {'2', '3', '4', '5'} and post.get('l10n_tw_edi_carrier_number')
            ),
            'l10n_tw_edi_carrier_number_2': (
                carrier_type in {'4', '5'} and post.get('l10n_tw_edi_carrier_number_2')
            ),
        }

    def _l10n_tw_edi_check_invoicing_info(self, is_donation, invoicing_info):
        """Return the error to display if the invoicing info is invalid."""
        carrier_type = invoicing_info['l10n_tw_edi_carrier_type']
        carrier_number = invoicing_info['l10n_tw_edi_carrier_number']
        if is_donation:
            if not self._is_valid_love_code(invoicing_info['l10n_tw_edi_love_code']):
                return self.env._("Donation Code is invalid")
        elif carrier_type == '2' and not carrier_number:
            return self.env._("Please enter the storage code")
        elif carrier_type == '3' and not self._is_valid_mobile_barcode(carrier_number):
            return self.env._("Mobile Barcode is invalid")
        elif carrier_type in {'4', '5'} and not (
            carrier_number and invoicing_info['l10n_tw_edi_carrier_number_2']
        ):
            return self.env._("Please enter the storage code and storage code 2")

    @route(
        '/shop/l10n_tw_invoicing_info/check_mobile_barcode',
        type='jsonrpc',
        auth='public',
        website=True,
    )
    def l10n_tw_check_mobile_barcode(self, carrier_number):
        return bool(request.cart) and self._is_valid_mobile_barcode(carrier_number)

    @route(
        '/shop/l10n_tw_invoicing_info/check_love_code',
        type='jsonrpc',
        auth='public',
        website=True,
    )
    def l10n_tw_check_love_code(self, love_code):
        return bool(request.cart) and self._is_valid_love_code(love_code)
