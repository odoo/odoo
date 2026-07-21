# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo import http
from odoo.tests.common import HttpCase, new_test_user, tagged
from odoo.exceptions import UserError

CALL_API_METHOD = 'odoo.addons.l10n_tw_edi_ecpay_website_sale.controllers.main.call_ecpay_api'


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestUi(HttpCase):
    def setUp(self):
        super().setUp()
        self.env['product.product'].create({
            'name': 'Test Product',
            'standard_price': 60.0,
            'list_price': 68.0,
            'website_published': True,
        })
        # set current company's fiscal country to Taiwan
        website = self.env['website'].get_current_website()
        website.company_id.write({
            'l10n_tw_edi_ecpay_staging_mode': True,
            'l10n_tw_edi_ecpay_merchant_id': '1234',
            'l10n_tw_edi_ecpay_hashkey': 'aaBBccDDeeFFggHH',
            'l10n_tw_edi_ecpay_hashIV': 'bbCCDDeeFFggHHaa',
            'phone': '+886 123 456 781',
        })
        website.company_id.account_fiscal_country_id = website.company_id.country_id = self.env.ref('base.tw')
        self.env.ref('l10n_tw_edi_ecpay_website_sale.checkout_step_invoicing').website_id = website
        self.env.ref('l10n_tw_edi_ecpay_website_sale.checkout_step_invoicing').is_published = True

    def test_validate_customer_info_error(self):
        with patch(CALL_API_METHOD, new=self._test_validation_mock):
            self.start_tour("/shop", "test_validate_customer_info_error")

    def test_checkout_b2c_carrier(self):
        self.start_tour("/shop", "test_checkout_b2c_carrier")
        # Check the invoice info is updated on the sale order
        sale_order = self.env['sale.order'].search([], limit=1, order="create_date desc")
        self.assertRecordValues(sale_order, [{
            'l10n_tw_edi_carrier_type': "4",
            'l10n_tw_edi_carrier_number': "123",
            'l10n_tw_edi_carrier_number_2': "456",
        }])

    def test_checkout_b2c_love_code(self):
        with patch(CALL_API_METHOD, new=self._test_checkout_b2c_love_code_mock):
            self.start_tour("/shop", "test_checkout_b2c_love_code")
        # Check the invoice info is updated on the sale order
        sale_order = self.env['sale.order'].search([], limit=1, order="create_date desc")
        self.assertRecordValues(sale_order, [{
            'l10n_tw_edi_love_code': "123",
        }])

    def test_checkout_b2b(self):
        with patch(CALL_API_METHOD, new=self._test_checkout_b2b_mock):
            self.start_tour("/shop", "test_checkout_b2b")
        # Check the invoice info is updated on the sale order
        sale_order = self.env['sale.order'].search([], limit=1, order="create_date desc")
        self.assertRecordValues(sale_order, [{
            'l10n_tw_edi_is_print': True,
        }])

    def test_checkout_b2c_mobile_barcode(self):
        with patch(CALL_API_METHOD, new=self._test_checkout_b2c_mobile_barcode_mock):
            self.start_tour("/shop", "test_checkout_b2c_mobile_barcode")
        # Check the invoice info is updated on the sale order
        sale_order = self.env['sale.order'].search([], limit=1, order="create_date desc")
        self.assertRecordValues(sale_order, [{
            'l10n_tw_edi_carrier_type': "3",
            'l10n_tw_edi_carrier_number': "/1234567",
        }])

    def _create_portal_customer(self, **values):
        customer = new_test_user(self.env, login='tw_portal', groups='base.group_portal').partner_id
        customer.write({
            'phone': "+886 912 345 678",
            'street': "Xinyi Road 33",
            'city': "Taipei",
            'zip': "10000",
            'country_id': self.env.ref('base.tw').id,
            **values,
        })
        self.authenticate('tw_portal', 'tw_portal')
        return customer

    def test_paper_copy_is_kept_for_the_next_orders(self):
        customer = self._create_portal_customer(l10n_tw_edi_require_paper_format=True)
        product = self.env['product.product'].search([('name', '=', 'Test Product')], limit=1)
        self.make_jsonrpc_request('/shop/cart/add', {
            'product_template_id': product.product_tmpl_id.id,
            'product_id': product.id,
            'quantity': 1,
        })
        self.url_open('/shop/checkout?try_skip_step=true')
        self.assertTrue(customer.sale_order_ids.l10n_tw_edi_is_print)

    def test_contact_cannot_change_the_tax_id_of_its_company(self):
        company = self.env['res.partner'].create({
            'name': "TW Company", 'is_company': True, 'vat': '23638777',
        })
        contact = self._create_portal_customer(parent_id=company.id)
        with patch(CALL_API_METHOD, new=self._test_checkout_b2b_mock):
            self.url_open('/my/address/submit', data={
                'partner_id': contact.id,
                'address_type': 'billing',
                'name': contact.name,
                'company_name': "TW Company",
                'vat': '23638776',
                'country_id': contact.country_id.id,
                'csrf_token': http.Request.csrf_token(self),
            })
        self.assertEqual(company.vat, '23638777')

    def test_tax_id_is_checked_with_the_website_company_without_cart(self):
        customer = self._create_portal_customer()
        with patch(CALL_API_METHOD, return_value={'RtnCode': 0}) as mocked_call:
            self.url_open('/my/address/submit', data={
                'partner_id': customer.id,
                'address_type': 'billing',
                'name': customer.name,
                'company_name': "TW Company",
                'vat': '23638777',
                'country_id': customer.country_id.id,
                'csrf_token': http.Request.csrf_token(self),
            })
        company = self.env['website'].get_current_website().company_id
        self.assertEqual(mocked_call.call_args.args[2], company)

    # -------------------------------------------------------------------------
    # Patched methods
    # -------------------------------------------------------------------------
    def _test_validation_mock(self, endpoint, params, company_id, is_b2b=False):
        if endpoint == "/GetCompanyNameByTaxID":
            return {
                "RtnCode": 0,
                "CompanyName": False,
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, params))

    def _test_checkout_b2c_love_code_mock(self, endpoint, params, company_id, is_b2b=False):
        if endpoint == "/CheckLoveCode":
            return {
                "RtnCode": 1,
                "IsExist": "Y",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, params))

    def _test_checkout_b2b_mock(self, endpoint, params, company_id, is_b2b=False):
        if endpoint == "/GetCompanyNameByTaxID":
            return {
                "RtnCode": 1,
                "CompanyName": "Test Company",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, params))

    def _test_checkout_b2c_mobile_barcode_mock(self, endpoint, params, company_id, is_b2b=False):
        if endpoint == "/CheckBarcode":
            return {
                "RtnCode": 1,
                "IsExist": "Y",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, params))
