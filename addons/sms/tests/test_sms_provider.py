# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.sms.tests.common import SMSCommon
from odoo.addons.sms.tools.sms_api import SmsApi
from odoo.tests import tagged


@tagged('post_install', '-at_install')
class TestSmsProvider(SMSCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_iap, cls.company_iap_2 = cls.env['res.company'].create([
            {'name': 'IAP 1'},
            {'name': 'IAP 2'},
        ])

    def test_default_provider(self):
        self.assertEqual(self.company_iap.sms_provider, 'iap')
        self.assertIs(self.company_iap._get_sms_api_class(), SmsApi)

    def test_record_company(self):
        """ Company is the given one, falling back on the current one. """
        sms_given, sms_default = self.env['sms.sms'].create([
            {'body': 'Hello', 'number': '+32456000001', 'record_company_id': self.company_iap.id},
            {'body': 'Hello', 'number': '+32456000002'},
        ])
        self.assertEqual(sms_given.record_company_id, self.company_iap)
        self.assertEqual(sms_given._get_sms_company(), self.company_iap)
        self.assertEqual(sms_default.record_company_id, self.env.company)

    def test_record_company_mass_composer(self):
        """ Company comes from the records in mass mode. """
        partners = self.env['res.partner'].create([
            {'name': 'P1', 'phone': '+32456000001', 'company_id': self.company_iap.id},
            {'name': 'P2', 'phone': '+32456000002', 'company_id': self.company_iap_2.id},
            {'name': 'P3', 'phone': '+32456000003', 'company_id': False},
        ])
        sms_all = self.env['sms.composer'].create({
            'body': 'Hello',
            'composition_mode': 'mass',
            'mass_force_send': False,
            'res_ids': partners.ids,
            'res_model': 'res.partner',
        })._action_send_sms()
        company_by_partner = {sms.partner_id: sms.record_company_id for sms in sms_all}
        self.assertEqual(company_by_partner, {
            partners[0]: self.company_iap,
            partners[1]: self.company_iap_2,
            partners[2]: self.env.company,
        })

    def test_iap_companies_share_batch(self):
        """ There is a single IAP account: one call, whatever the companies. """
        sms_all = self.env['sms.sms'].create([
            {'body': 'Hello', 'number': '+32456000001', 'record_company_id': self.company_iap.id},
            {'body': 'Hello', 'number': '+32456000002', 'record_company_id': self.company_iap_2.id},
        ])
        with self.mockSMSGateway():
            sms_all.send()
            self.assertEqual(self._sms_api_contact_iap_mock.call_count, 1)
        self.assertEqual(sms_all.mapped('state'), ['pending', 'pending'])
