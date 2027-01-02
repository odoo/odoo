from datetime import date

from odoo import Command
from odoo.exceptions import RedirectWarning
from odoo.tests import freeze_time, tagged

from odoo.addons.l10n_pt_pos.tests.common import TestL10nPtPosCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPtPosConfig(TestL10nPtPosCommon):
    """
    Opening a PT PoS checks what every document it issues needs: products with a reference and a tax (SAF-T
    ProductCode, Portaria 302/2016 4.1.4.19.13), payment methods with an AT payment mechanism (4.1.4.19.17),
    and AT series holding a validation code (Portaria 195/2020 art. 3).
    """

    def _loja_journal(self):
        """A second sales journal of ``company_pt``, without any series."""
        return self.env['account.journal'].create({
            'name': 'Vendas Loja',
            'code': 'LOJ',
            'type': 'sale',
            'company_id': self.company_pt.id,
        })

    def _pos_series(self, journal):
        return self.env['l10n_pt.at.series'].search([('journal_id', '=', journal.id)], order='prefix')

    # -------------------------------------------------------------------------
    # Opening
    # -------------------------------------------------------------------------

    def test_opening_refused(self):
        """
        A product the PoS sells without a tax of its company, or a payment method without an AT payment mechanism,
        refuses the opening, naming it.
        """
        product = self._create_pos_product('Postal', 'POSTAL', 1.0, taxes_id=False)
        with self.subTest(missing='tax'):
            with self.assertRaisesRegex(RedirectWarning, "one tax and an internal reference") as caught:
                self.open_session()
            [(_field, _operator, refused_ids)] = caught.exception.args[1]['domain']
            self.assertIn(product.id, refused_ids)
            self.assertNotIn(self.product_goods.id, refused_ids)
        product.taxes_id = self.tax_sale_23

        method = self.env['pos.payment.method'].create({
            'name': 'Transferência',
            'journal_id': self.company_data['default_journal_bank'].id,
        })
        self.config.payment_method_ids = [Command.link(method.id)]
        with self.subTest(missing='payment mechanism'):
            with self.assertRaisesRegex(RedirectWarning, "should have a payment mechanism") as caught:
                self.open_session()
            self.assertEqual(caught.exception.args[1]['domain'], [('id', 'in', method.ids)])

    # -------------------------------------------------------------------------
    # AT series
    # -------------------------------------------------------------------------

    def test_missing_series_created_offline_refused(self):
        """
        Missing series are created when the PoS is opened, even by a cashier, and the opening is refused until
        they have their AT codes; then they are used, handed back without superuser rights. Test mode cannot show
        that they are created in their own transaction.
        """
        journal = self._loja_journal()
        self.config.invoice_journal_id = journal
        # assertRaisesRegex, unlike assertRaises, rolls nothing back: the series created must remain.
        with (
            self.enter_registry_test_mode(),
            self.assertRaisesRegex(RedirectWarning, "have no AT validation code yet") as caught,
        ):
            self.open_session()
        refusal = caught.exception
        # Named after the journal, as '2026' is taken by the company's series of the same types.
        series = self._pos_series(journal)
        self.assertRecordValues(series, [
            {'name': 'LOJ2026', 'prefix': 'LOJ', 'document_type': 'out_invoice', 'at_code': False},
            {'name': 'LOJ2026', 'prefix': 'RECLOJ', 'document_type': 'out_invoice_receipt', 'at_code': False},
            {'name': 'LOJ2026', 'prefix': 'RLOJ', 'document_type': 'out_refund', 'at_code': False},
            {'name': 'LOJ2026', 'prefix': 'SLOJ', 'document_type': 'out_receipt', 'at_code': False},
        ])
        for record in series:
            self.assertIn(record.document_identifier, refusal.args[0])
        self.assertEqual(set(refusal.args[1]['domain'][0][2]), set(series.ids))

        for record in series:
            record.at_code = f'AT{record.prefix}'
        with self.enter_registry_test_mode():
            session = self.open_session()
        self.assertEqual(session.state, 'opened')
        self.assertEqual(self._pos_series(journal), series)
        used_series = self.config.with_user(self.cashier)._l10n_pt_pos_ensure_at_series()
        self.assertEqual(used_series, series)
        self.assertFalse(used_series.env.su)
        self.assertEqual(used_series.env.uid, self.cashier.id)
        order = self.sell(session=session)
        self.assertEqual(order.account_move.name, 'SLOJ LOJ2026/00001')

    def test_series_of_next_year_created_at_sync(self):
        """
        A session opened on 31 December sells into the next year: the series of the order's date are provided at
        sync, and the sale is refused until they have their codes.
        """
        with freeze_time('2026-12-31 18:00:00'):
            session = self.open_session()
        with freeze_time('2027-01-01 00:30:00'):
            with (
                self.enter_registry_test_mode(),
                self.assertRaisesRegex(RedirectWarning, "SINV 2027 has no AT validation code"),
                self.env.cr.savepoint(),
            ):
                self.sell(session=session)
            with self.enter_registry_test_mode():
                series_2027 = self.config._l10n_pt_pos_ensure_at_series(date(2027, 1, 1))
            for record in series_2027:
                record.at_code = f'AT2027{record.prefix}'
            order = self.sell(session=session)
        self.assertEqual(order.account_move.name, 'SINV 2027/00001')

    # -------------------------------------------------------------------------
    # Payment mechanisms
    # -------------------------------------------------------------------------

    def test_payment_mechanism_defaults(self):
        """
        A PT cash method is paid in cash, 'NU'; a mechanism set by hand is kept, but not 'NU' once the method no
        longer counts cash.
        """
        self.cash_method.l10n_pt_pos_payment_mechanism = 'CO'
        self.assertEqual(self.cash_method.l10n_pt_pos_payment_mechanism, 'CO')
        cash = self.env['pos.payment.method'].create({
            'name': 'Numerário 2',
            'journal_id': self.company_data['default_journal_cash'].id,
        })
        self.assertEqual(cash.l10n_pt_pos_payment_mechanism, 'NU')
        cash.journal_id = self.company_data['default_journal_bank']
        self.assertFalse(cash.l10n_pt_pos_payment_mechanism)
