from odoo.tests import tagged

from odoo.addons.l10n_pt_certification.tests.common import (
    L10nPtRealSigningMixin,
    TestL10nPtCommon,
)


@tagged('external_l10n', 'post_install', '-at_install', '-standard', 'external')
class TestL10nPtIapSigning(L10nPtRealSigningMixin, TestL10nPtCommon):
    """Smoke test against the signing service itself (``IAP_TEST_ENDPOINT``)."""

    def test_sign_chain_and_verify(self):
        """Two invoices issued apart, and two together, are signed in one chain the service's keys verify."""
        first = self.issue(self.post(self.make_invoice()))
        batch = self.issue(self.post(self.make_invoice() + self.make_invoice()))
        invoices = first + batch
        self.assertServiceSigned(invoices)
        self.assertChainVerified(invoices)
        self.tamper(batch[0], 'amount_total_signed', 1.0)
        self.assertEqual(self.integrity_results(invoices)[self.series_ft]['status'], 'corrupted')

    def test_at_sample_documents(self):
        """
        A service holding the AT's demo key gives the documents of the AT's demo SAF-T (saft_idemo599999999.xml) the
        signatures the AT published, byte for byte (Despacho 8632/2014 2.1).
        """
        self.skip_unless_at_demo_key()
        with self.at_sample_documents() as signatures:
            self.assertSignedAsAt(signatures)
            self.assertChainVerified(self.env['account.move'].concat(*signatures))
