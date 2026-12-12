from odoo.tests import tagged
from odoo.addons.website.tests.common import HttpCaseMobileFilters
from odoo.addons.website.tests.test_website_technical_page import TestWebsiteTechnicalPage


@tagged("post_install", "-at_install")
class TestWebsiteCustomersTechnicalPage(TestWebsiteTechnicalPage):

    def test_load_website_customers_technical_pages(self):
        self._validate_routes(["/customers"])


@tagged('post_install', '-at_install')
class TestCustomersMobileFilters(HttpCaseMobileFilters):

    def test_mobile_filters(self):
        industry = self.env['res.partner.industry'].create({'name': "Mobile Filter Option"})
        reseller = self.env['res.partner'].create({'name': "Reseller"})
        self.env['res.partner'].create([
            {'name': "Mobile Filter Match", 'website_published': True, 'assigned_partner_id': reseller.id, 'industry_id': industry.id},
            {'name': "Mobile Filter Other", 'website_published': True, 'assigned_partner_id': reseller.id},
        ])
        self._check_mobile_filter('/customers')
