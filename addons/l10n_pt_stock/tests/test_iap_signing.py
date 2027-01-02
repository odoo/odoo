from odoo.tests import tagged

from odoo.addons.l10n_pt_certification.tests.common import L10nPtRealSigningMixin
from odoo.addons.l10n_pt_stock.tests.common import TestL10nPtStockCommon


@tagged('external_l10n', 'post_install', '-at_install', '-standard', 'external')
class TestL10nPtStockIapSigning(L10nPtRealSigningMixin, TestL10nPtStockCommon):
    """
    Smoke test against the signing service itself: the IAP's test signer, or the endpoint given by the
    `L10N_PT_IAP_ENDPOINT` environment variable.
    """

    def test_sign_chain_and_verify(self):
        """Deliveries validated apart and together are signed in one chain the service's keys verify."""
        first = self.deliver()
        batch = self.validate(self.make_transfer() + self.make_transfer())
        pickings = first + batch
        self.assertServiceSigned(pickings)
        self.assertChainVerified(pickings)

    def test_at_sample_transfers(self):
        """
        The AT's demo SAF-T transport guides, signed by a service holding the AT's demo key, get the signatures
        the AT published, byte for byte (Despacho 8632/2014 2.1).
        """
        self.skip_unless_at_demo_key()
        with self.at_sample_transfers() as signatures:
            self.assertSignedAsAt(signatures)
            self.assertChainVerified(self.env['stock.picking'].concat(*signatures))
