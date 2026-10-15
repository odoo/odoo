# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.fields import Command
from odoo.tests import new_test_user

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.l10n_ph_qrph_maya import const
from odoo.addons.point_of_sale.tests.common import TestPoSCommon

MAYA_REQUEST = 'odoo.addons.l10n_ph_qrph_maya.models.res_bank.ResPartnerBank._l10n_ph_qrph_make_request'


class TestL10nPhPosQrphCommon(TestPoSCommon):
    """ A point of sale whose configuration accepts QRPH payments, and has a session open. """

    @classmethod
    @AccountTestInvoicingCommon.setup_country('ph')
    def setUpClass(cls):
        super().setUpClass()
        company = cls.company_data['company']
        company.display_qr_code = True

        cls.bank_qrph = cls.env['res.partner.bank'].create({
            'account_number': '1234567890',
            'partner_id': company.partner_id.id,
            'company_id': company.id,
            'country_id': cls.env.ref('base.ph').id,
            'l10n_ph_qrph_public_key': 'pk-test-key',
            'allow_out_payment': True,
        })
        cls.qrph_journal = cls.env['account.journal'].create({
            'name': "QRPH Bank",
            'type': 'bank',
            'code': 'QRPHB',
            'company_id': company.id,
            'bank_account_id': cls.bank_qrph.id,
        })
        cls.qrph_method = cls.env['pos.payment.method'].create({
            'name': "QRPH",
            'company_id': company.id,
            'type': 'bank',
            'journal_id': cls.qrph_journal.id,
            'payment_method_type': 'bank_qr_code',
            'qr_code_method': const.QR_METHOD,
        })

        cls.config = cls.basic_config
        cls.config.write({'payment_method_ids': [Command.link(cls.qrph_method.id)]})
        cls.meal = cls.create_product("Meal", cls.categ_basic, 90.0)
        # Nothing the point of sale does is done with more access than a cashier has: a cashier may
        # read the transactions of an order but not write them.
        cls.cashier = new_test_user(
            cls.env, login='qrph_cashier', groups='point_of_sale.group_pos_user',
            company_id=company.id, company_ids=[Command.set(company.ids)],
        )

    def setUp(self):
        super().setUp()
        self.open_new_session()
