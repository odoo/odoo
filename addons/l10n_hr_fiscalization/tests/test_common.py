from freezegun import freeze_time

from odoo import Command, fields
from odoo.tools import BinaryBytes, file_open
from odoo.addons.l10n_hr_edi.tests.test_hr_edi_common import TestL10nHrEdiCommon


class TestL10nHrFiscalizationCommon(TestL10nHrEdiCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.startClassPatcher(freeze_time('2026-06-15 08:00:00'))

        key = cls.env['certificate.key'].create({
            'name': 'Fiscalization key',
            'content': BinaryBytes(
                cls._read_test_file('test_files/fiscal_certificate.key')
            ),
        })
        cls.env.company.write({
            'vat': 'HR68139364755',
            'l10n_hr_fiscalization_mode': 'test',
            'l10n_hr_fiscalization_certificate': cls.env['certificate.certificate'].create({
                'name': 'Fiscalization',
                'content': BinaryBytes(
                    cls._read_test_file('test_files/fiscal_certificate.pem')
                ),
                'private_key_id': key.id,
                'scope': 'fiscalization',
            }).id,
        })

        cls.tax_pdv_25 = cls.env['account.chart.template'].ref('VAT_S_IN_ROC_25')
        cls.tax_pdv_25.tax_group_id.l10n_hr_fiscalization_tax_group_id = 'pdv'
        cls.tax_pnp_3 = cls.env['account.tax'].create({
            'name': 'PNP 3%',
            'amount': 3.0,
            'type_tax_use': 'sale',
            'tax_group_id': cls.env['account.tax.group']
            .create({
                'name': 'PNP',
                'l10n_hr_fiscalization_tax_group_id': 'pnp',
            }).id,
        })

    @staticmethod
    def _read_test_file(path):
        with file_open(f'l10n_hr_fiscalization/tests/{path}', 'rb') as f:
            return f.read()

    def _create_invoice(self, taxes=None):
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'l10n_hr_payment_method_type': 'G',
            'invoice_line_ids': [
                Command.create({
                    'product_id': self.product_a.id,
                    'price_unit': 100.0,
                    'tax_ids': [Command.set((taxes or self.tax_pdv_25).ids)],
                }),
            ],
        })
        invoice.action_post()
        # Manually create the addendum which normally happens during sending
        invoice.l10n_hr_edi_addendum_id = self.env['l10n_hr_edi.addendum'].create({
            'move_id': invoice.id,
            'invoice_sending_time': fields.Datetime.now(),
            'fiscalization_number': '1/POS1/1',
        })
        return invoice
