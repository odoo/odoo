from odoo.tests import tagged

from odoo.addons.l10n_pt_certification.tests.common import L10nPtRealSigningMixin
from odoo.addons.l10n_pt_sale.tests.common import TestL10nPtSaleCommon


@tagged('external_l10n', 'post_install', '-at_install', '-standard', 'external')
class TestL10nPtSaleIapSigning(L10nPtRealSigningMixin, TestL10nPtSaleCommon):
    """
    Smoke test against the signing service itself: the IAP's test signer, or the endpoint given by the
    `L10N_PT_IAP_ENDPOINT` environment variable.
    """

    def test_sign_chain_and_verify(self):
        """Quotations and sales orders are signed in their chains, which the service's keys verify."""
        first = self.issue(self.make_order())
        batch = self.issue(self.make_order() + self.make_order())
        quotations = first + batch
        sales_order = self.issue(self.confirm(first))
        self.assertServiceSigned(quotations + sales_order)
        self.assertChainVerified(quotations + sales_order)
        self.tamper(batch[0], 'amount_total', 1.0)
        self.assertEqual(self.integrity_results(quotations)[self.series_or]['status'], 'corrupted')
