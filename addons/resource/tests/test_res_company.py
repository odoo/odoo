# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestResCompanyTestTz(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_test_tz('Pacific/Kiritimati')

    def test_setup_test_tz_company(self):
        self.assertEqual(self.env.company.tz, 'Pacific/Kiritimati')
        # Belgium has a single timezone, which the company would get otherwise
        company = self.env['res.company'].create({'name': 'Company', 'country_id': self.env.ref('base.be').id})
        self.assertEqual(company.tz, 'Pacific/Kiritimati')
