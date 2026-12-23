# Part of Odoo. See LICENSE file for full copyright and licensing details.

from types import SimpleNamespace
from unittest.mock import patch

from odoo import SUPERUSER_ID, api
from odoo.modules.registry import Registry
from odoo.tests import tagged
from odoo.tests.common import BaseCase, get_db_name

from odoo.addons.payment.controllers import post_processing
from odoo.addons.payment.controllers.post_processing import PaymentPostProcessing


@tagged('-standard', '-at_install', 'post_install', 'database_breaking')
class TestPostProcessingConcurrency(BaseCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.registry = Registry(get_db_name())
        cls.addClassCleanup(cls._delete_records)

        # The records must be committed to be visible to several cursors.
        with cls.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            cls.provider_id = env['payment.provider'].create({'name': "Dummy Provider"}).id
            cls.partner_id = env['res.partner'].create({'name': "Dummy Partner"}).id
            cls.tx_id = env['payment.transaction'].create({
                'provider_id': cls.provider_id,
                'payment_method_id': env.ref('payment.payment_method_unknown').id,
                'reference': "Test Post-Processing Concurrency",
                'amount': 1111.11,
                'currency_id': env.company.currency_id.id,
                'partner_id': cls.partner_id,
                'state': 'done',
            }).id

    @classmethod
    def _delete_records(cls):
        with cls.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            env['payment.transaction'].browse(cls.tx_id).unlink()
            env['payment.provider'].browse(cls.provider_id).unlink()
            env['res.partner'].browse(cls.partner_id).unlink()

    def setUp(self):
        super().setUp()
        with self.registry.cursor() as cr:
            tx = self._get_tx(cr)
            tx.is_post_processed = False
            tx.flush_recordset()

    def _get_tx(self, cr):
        return api.Environment(cr, SUPERUSER_ID, {})['payment.transaction'].browse(self.tx_id)

    def _run_cron(self):
        """ Run the post-processing cron in its own database transaction. """
        with self.registry.cursor() as cr:
            self._get_tx(cr)._cron_post_process()

    def _poll_status(self):
        """ Poll the status of the transaction in its own database transaction.

        :return: Whether the client was asked to retry later.
        :rtype: bool
        """
        with self.registry.cursor() as cr:
            request = SimpleNamespace(
                env=api.Environment(cr, SUPERUSER_ID, {}),
                session={PaymentPostProcessing.MONITORED_TX_ID_KEY: self.tx_id},
            )
            with patch.object(post_processing, 'request', request):
                try:
                    PaymentPostProcessing().poll_status()
                except Exception as e:  # noqa: BLE001
                    self.assertEqual(str(e), 'retry')
                    return True
            return False

    def _count_post_processing(self, flow, concurrent_flow):
        """ Run a flow, and a concurrent one while the first is post-processing the transaction.

        :return: The number of times that the transaction was post-processed.
        :rtype: int
        """
        calls = []

        def _post_process(tx):
            calls.append(tx.id)
            if len(calls) == 1:
                concurrent_flow()
            tx.is_post_processed = True
            tx.flush_recordset()

        with patch.object(self.registry['payment.transaction'], '_post_process', _post_process):
            flow()
        with self.registry.cursor() as cr:
            self.assertTrue(self._get_tx(cr).is_post_processed)
        return len(calls)

    def test_concurrent_polls_post_process_only_once(self):
        """ Test that two status pages open at the same time don't both post-process the tx. """
        retries = []
        count = self._count_post_processing(
            self._poll_status, lambda: retries.append(self._poll_status())
        )
        self.assertEqual(count, 1)
        self.assertEqual(retries, [True], "The second page should be asked to retry later.")
        self.assertFalse(self._poll_status(), "The second page should succeed on its next attempt.")

    def test_cron_skips_tx_being_post_processed_by_poll(self):
        """ Test that the cron doesn't post-process a tx that a status page is post-processing. """
        self.assertEqual(self._count_post_processing(self._poll_status, self._run_cron), 1)

    def test_poll_does_not_post_process_tx_being_post_processed_by_cron(self):
        """ Test that a status page doesn't post-process a tx that the cron is post-processing. """
        self.assertEqual(self._count_post_processing(self._run_cron, self._poll_status), 1)
