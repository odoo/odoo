# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.tests.common import HttpCase, new_test_user, tagged
from odoo.exceptions import UserError

CALL_API_METHOD = 'odoo.addons.l10n_tw_edi_ecpay_website_sale.controllers.main.call_ecpay_api'


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestUi(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['product.product'].create({
            'name': 'Test Product',
            'standard_price': 60.0,
            'list_price': 68.0,
            'website_published': True,
        })
        # set current company's fiscal country to Taiwan
        website = cls.env.ref('base.default_website')
        website.company_id.write({
            'l10n_tw_edi_ecpay_staging_mode': True,
            'l10n_tw_edi_ecpay_merchant_id': '1234',
            'l10n_tw_edi_ecpay_hashkey': 'aaBBccDDeeFFggHH',
            'l10n_tw_edi_ecpay_hashIV': 'bbCCDDeeFFggHHaa',
            'phone': '+886 123 456 781',
        })
        website.company_id.account_fiscal_country_id = website.company_id.country_id = cls.env.ref('base.tw')
        website.company_id.country_id.enforce_cities = False

    def _create_portal_customer(self, **values):
        user = new_test_user(self.env, login='tw_customer', groups='base.group_portal')
        user.partner_id.write(values)
        self.authenticate('tw_customer', 'tw_customer')
        return user.partner_id

    def _submit_address(self, customer, **values):
        with patch(CALL_API_METHOD, return_value={'RtnCode': 0, 'CompanyName': False}):
            return self.url_open('/my/address/submit', data={
                'partner_id': customer.id,
                'address_type': 'billing',
                'name': customer.name,
                'email': customer.email,
                'phone': '+886 912 345 678',
                'street': "Xinyi Road 33",
                'city': "Taipei",
                'zip': '10000',
                'country_id': self.env.ref('base.tw').id,
                'csrf_token': self.csrf_token(),
                **values,
            }).json()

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

    def test_invalid_tax_id_does_not_create_company(self):
        customer = self._create_portal_customer()
        for address_type, use_delivery_as_billing, parent_name in (
            ('billing', 'false', "Unknown TW Company"),
            ('delivery', 'true', "Unknown TW Company"),
            ('billing', 'false', ""),
        ):
            self._submit_address(
                customer,
                address_type=address_type,
                use_delivery_as_billing=use_delivery_as_billing,
                parent_name=parent_name,
                vat='23638776',
            )
            self.assertFalse(customer.commercial_partner_id.is_company)

    def test_paper_copy_follows_billing_address(self):
        customer = self.env['res.partner'].create({'name': "Customer"})
        paper_address = self.env['res.partner'].create({
            'name': "Paper Address",
            'parent_id': customer.id,
            'type': 'invoice',
            'l10n_tw_edi_require_paper_format': True,
        })
        order = self.env['sale.order'].create({
            'partner_id': customer.id,
            'partner_invoice_id': customer.id,
            'l10n_tw_edi_carrier_type': '1',
        })
        order.partner_invoice_id = paper_address
        self.assertRecordValues(order, [{
            'l10n_tw_edi_is_print': True,
            'l10n_tw_edi_carrier_type': False,
        }])

    def test_open_cart_follows_the_paper_copy_choice_of_the_portal(self):
        customer = self._create_portal_customer(l10n_tw_edi_require_paper_format=True)
        order, cart = self.env['sale.order'].create([{
            'partner_id': customer.id,
            'website_id': self.env.ref('base.default_website').id,
        }] * 2)
        order.action_confirm()  # Portal locks some customer data after a first order
        self._submit_address(customer, l10n_tw_edi_require_paper_format='0')
        self.assertFalse(cart.l10n_tw_edi_is_print)

    def test_company_customer_can_save_addresses_without_changing_the_tax_id(self):
        company = self.env['res.partner'].create({
            'name': "TW Company",
            'is_company': True,
            'country_id': self.env.ref('base.tw').id,
            'vat': '23638777',
        })
        customer = self._create_portal_customer(parent_id=company.id)
        self.env['sale.order'].create({'partner_id': customer.id}).action_confirm()
        for partner_id in (customer.id, ''):  # Edit the main address, then add another one
            feedback = self._submit_address(
                customer, partner_id=partner_id, parent_name="TW Company", vat='23638777'
            )
            self.assertNotIn('vat', feedback.get('invalid_fields', []))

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
