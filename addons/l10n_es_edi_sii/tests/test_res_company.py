from freezegun import freeze_time

from odoo.tests import tagged

from .common import TestEsEdiCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestResCompany(TestEsEdiCommon):

    @freeze_time('2026-01-01')
    def test_general_certificate_fallback(self):
        company = self.company_data['company']
        self.certificate.scope = 'general'
        self.assertEqual(company.l10n_es_sii_certificate_id, self.certificate, "Without SII certificate, the general one is used")

        expired_sii_certificate = self.certificate.copy({'scope': 'sii'})
        expired_sii_certificate.date_end = '2025-01-01'
        self.assertFalse(company.l10n_es_sii_certificate_id, "An expired SII certificate is not replaced by the general one")

        sii_certificate = self.certificate.copy({'scope': 'sii'})
        self.assertEqual(company.l10n_es_sii_certificate_id, sii_certificate, "A valid SII certificate has priority over the general one")
