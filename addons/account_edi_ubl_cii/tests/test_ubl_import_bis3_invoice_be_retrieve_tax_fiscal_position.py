from odoo import Command
from odoo.addons.account_edi_ubl_cii.tests.test_ubl_import_bis3_invoice_be import TestUblImportBis3InvoiceBE
from odoo.tests import tagged

from freezegun import freeze_time


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestUblImportBis3InvoiceBERetrieveTaxFiscalPosition(TestUblImportBis3InvoiceBE):

    def _create_reverse_charge_tax(self, amount, **kwargs):
        repartition_lines = [
            Command.create({'factor_percent': 100, 'repartition_type': 'base'}),
            Command.create({'factor_percent': 100, 'repartition_type': 'tax'}),
            Command.create({'factor_percent': -100, 'repartition_type': 'tax'}),
        ]
        return self.percent_tax(
            amount,
            type_tax_use='purchase',
            invoice_repartition_line_ids=repartition_lines,
            refund_repartition_line_ids=repartition_lines,
            **kwargs,
        )

    def _create_intra_community_fiscal_position(self):
        domestic_21 = self.percent_tax(21.0, type_tax_use='purchase', name='21% S')
        domestic_12 = self.percent_tax(12.0, type_tax_use='purchase', name='12% M')
        tax_21_eu_s = self._create_reverse_charge_tax(21.0, name='21% EU S', sequence=1)
        tax_12_eu_m = self._create_reverse_charge_tax(12.0, name='12% EU M', sequence=2)

        fiscal_position = self.env['account.fiscal.position'].create({
            'name': 'Intra-Community',
            'company_id': self.company_data['company'].id,
            'tax_ids': [
                Command.create({'tax_src_id': domestic_21.id, 'tax_dest_id': tax_21_eu_s.id}),
                Command.create({'tax_src_id': domestic_12.id, 'tax_dest_id': tax_12_eu_m.id}),
            ],
        })
        self.partner_nl.property_account_position_id = fiscal_position
        return domestic_21, domestic_12, tax_21_eu_s, tax_12_eu_m

    def test_intra_community_no_history_no_account_default_tax(self):
        _domestic_21, _domestic_12, tax_21_eu_s, _tax_12_eu_m = self._create_intra_community_fiscal_position()

        bill = self._import_invoice_as_attachment_on(test_name='test_fiscal_position_matching_nl_vendor')

        self.assertEqual(bill.partner_id, self.partner_nl)
        self.assertEqual(bill.invoice_line_ids.tax_ids, tax_21_eu_s)

    @freeze_time('2020-01-01')
    def test_intra_community_account_default_tax(self):
        self.ensure_installed('account_accountant')
        _domestic_21, domestic_12, _tax_21_eu_s, tax_12_eu_m = self._create_intra_community_fiscal_position()

        account_with_tax = self.env['account.account'].create({
            'name': "Cross border services",
            'code': "XBORDER",
            'account_type': 'expense',
            'tax_ids': [Command.set(domestic_12.ids)],
        })
        # Train account prediction with a non-reverse-charge tax.
        self._create_invoice(
            move_type='in_invoice',
            partner_id=self.partner_nl,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    name="cross border service",
                    price_unit=500.0,
                    account_id=account_with_tax.id,
                    tax_ids=domestic_12,
                ),
            ],
            post=True,
        )

        bill = self._import_invoice_as_attachment_on(test_name='test_fiscal_position_matching_nl_vendor')

        self.assertEqual(bill.invoice_line_ids.account_id, account_with_tax)
        self.assertEqual(bill.invoice_line_ids.tax_ids, tax_12_eu_m)

    @freeze_time('2020-01-01')
    def test_intra_community_learned_from_history(self):
        # Two bills manually corrected to 12% EU M teach the import to prefer it over the
        # fiscal position's own fallback tax (21% EU S, lower sequence).
        self.ensure_installed('account_accountant')
        _domestic_21, _domestic_12, _tax_21_eu_s, tax_12_eu_m = self._create_intra_community_fiscal_position()

        for __ in range(2):
            self._create_invoice(
                move_type='in_invoice',
                partner_id=self.partner_nl,
                invoice_line_ids=[
                    self._prepare_invoice_line(name="cross border service", price_unit=500.0, tax_ids=tax_12_eu_m),
                ],
                post=True,
            )

        bill = self._import_invoice_as_attachment_on(test_name='test_fiscal_position_matching_nl_vendor')

        self.assertEqual(bill.invoice_line_ids.tax_ids, tax_12_eu_m)

    def test_co_contractant_no_regression(self):
        tax_0_cocont = self.percent_tax(0.0, type_tax_use='purchase', name='0% M.Cocont')
        domestic_21 = self.percent_tax(21.0, type_tax_use='purchase', name='21% S (BE)')
        fiscal_position = self.env['account.fiscal.position'].create({
            'name': 'Co-Contractant',
            'company_id': self.company_data['company'].id,
            'tax_ids': [Command.create({'tax_src_id': domestic_21.id, 'tax_dest_id': tax_0_cocont.id})],
        })
        self.partner_be.property_account_position_id = fiscal_position

        bill = self._import_invoice_as_attachment_on(test_name='test_fiscal_position_matching_be_vendor')

        self.assertEqual(bill.partner_id, self.partner_be)
        self.assertEqual(bill.invoice_line_ids.tax_ids, tax_0_cocont)

    def test_no_fiscal_position_unchanged(self):
        # Vendor without any fiscal position: first active tax found at the XML rate
        self.partner_be.property_account_position_id = False
        tax_0_plain = self.percent_tax(0.0, type_tax_use='purchase', name='0% Plain')

        bill = self._import_invoice_as_attachment_on(test_name='test_fiscal_position_matching_be_vendor')

        self.assertEqual(bill.invoice_line_ids.tax_ids, tax_0_plain)
