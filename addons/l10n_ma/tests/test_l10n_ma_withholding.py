# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64

from odoo import Command
from odoo.tests import Form, freeze_time, new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nMaWithholding(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('ma')
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data['company']
        cls.chart_template = cls.env['account.chart.template'].with_company(cls.company)

        cls.individual = cls.env['res.partner'].create({
            'name': "Individual supplier",
            'l10n_ma_supplier_type': 'individual',
            'country_id': cls.env.ref('base.ma').id,
            'vat': '10000030',
            'l10n_ma_tax_certificate_date': '2026-03-01',
        })
        cls.company_supplier = cls.env['res.partner'].create({
            'name': "Legal entity supplier",
            'country_id': cls.env.ref('base.ma').id,
            'vat': '10000050',
        })

        cls.product_service = cls._create_product(
            name="Maintenance",
            type='service',
            supplier_taxes_id=cls.chart_template.ref('vat_in_20_140'),
            taxes_id=cls.chart_template.ref('vat_out_20_81'),
        )
        cls.product_goods = cls._create_product(
            name="Desk",
            type='consu',
            supplier_taxes_id=cls.chart_template.ref('vat_in_20_140'),
        )

    def _assert_withholding_tax(self, move, xmlid=None):
        expected = self.chart_template.ref(xmlid) if xmlid else self.env['account.tax']
        self.assertEqual(move.invoice_line_ids.tax_ids.filtered('is_withholding_tax'), expected)

    def test_vat_withholding_individual(self):
        """ Every company withholds 75% of the VAT of the services of individuals with a valid certificate. """
        bill = self._create_invoice_one_line(
            move_type='in_invoice', partner_id=self.individual, product_id=self.product_service, price_unit=10000.0,
            invoice_date='2026-03-10', post=True,
        )
        self._assert_withholding_tax(bill, 'ma_wht_vat_75_20_purchase')
        self.assertEqual(bill.amount_total, 12000.0)

        wizard = self.env['account.payment.register'].with_context(active_model='account.move', active_ids=bill.ids).create({
            'payment_date': '2026-03-20',
        })
        self.assertRecordValues(wizard.withholding_line_ids, [{'base_amount': 10000.0, 'amount': 1500.0}])
        self.assertEqual(wizard.withholding_net_amount, 10500.0)
        payment = wizard._create_payments()
        self.assertRecordValues(payment.move_id.line_ids.filtered('tax_line_id'), [{
            'account_id': self.chart_template.ref('pcg_44571').id,
            'balance': -1500.0,
        }])

    def test_vat_withholding_certificate(self):
        """ 100% of the VAT is withheld without a certificate issued less than 6 months before the bill. """
        for invoice_date, xmlid in (
            ('2026-08-31', 'ma_wht_vat_75_20_purchase'),
            ('2026-09-01', 'ma_wht_vat_100_20_purchase'),
            ('2026-02-28', 'ma_wht_vat_100_20_purchase'),
        ):
            bill = self._create_invoice_one_line(
                move_type='in_invoice', partner_id=self.individual, product_id=self.product_service, price_unit=10000.0,
                invoice_date=invoice_date,
            )
            self._assert_withholding_tax(bill, xmlid)

    def test_vat_withholding_company(self):
        """ The VAT of legal entities is only withheld by the companies set to. """
        for company_withholds, xmlid in ((False, None), (True, 'ma_wht_vat_100_20_purchase')):
            self.company.l10n_ma_vat_withholding = company_withholds
            bill = self._create_invoice_one_line(
                move_type='in_invoice', partner_id=self.company_supplier, product_id=self.product_service, price_unit=10000.0,
                invoice_date='2026-03-10',
            )
            self._assert_withholding_tax(bill, xmlid)

    def test_no_vat_withholding(self):
        self.company.l10n_ma_vat_withholding = True
        foreign_supplier = self.env['res.partner'].create({
            'name': "Foreign supplier",
            'country_id': self.env.ref('base.fr').id,
        })
        exempt_supplier = self.env['res.partner'].create({
            'name': "Telecom operator",
            'country_id': self.env.ref('base.ma').id,
            'l10n_ma_supplier_type': 'exempt',
        })
        for partner, product in (
            (self.individual, self.product_goods),
            (foreign_supplier, self.product_service),
            (exempt_supplier, self.product_service),
        ):
            bill = self._create_invoice_one_line(
                move_type='in_invoice', partner_id=partner, product_id=product, price_unit=10000.0,
                invoice_date='2026-03-10',
            )
            self._assert_withholding_tax(bill)

    def test_vat_withholding_partner_without_country(self):
        partner = self.env['res.partner'].create({'name': "Supplier without country"})
        bill = self._create_invoice_one_line(
            move_type='in_invoice', partner_id=partner, product_id=self.product_service, price_unit=10000.0,
            invoice_date='2026-03-10',
        )
        self._assert_withholding_tax(bill, 'ma_wht_vat_100_20_purchase')

    def test_vat_withholding_threshold(self):
        """ A bill of 5,000 MAD or less including taxes is withheld once the bills of services of the supplier in
        the month, up to it, total more than 50,000 MAD.
        """
        for product, price_unit, invoice_date, xmlid in (
            # 4,800 MAD including taxes.
            (self.product_service, 4000.0, '2026-03-02', None),
            # Goods don't count: 4,800 + 4,800 = 9,600 MAD.
            (self.product_goods, 50000.0, '2026-03-03', None),
            (self.product_service, 4000.0, '2026-03-04', None),
            # 45,000 MAD including taxes.
            (self.product_service, 37500.0, '2026-03-05', 'ma_wht_vat_75_20_purchase'),
            # 9,600 + 45,000 + 4,800 = 59,400 MAD.
            (self.product_service, 4000.0, '2026-03-25', 'ma_wht_vat_75_20_purchase'),
            # The bills dated after it don't count.
            (self.product_service, 4000.0, '2026-03-01', None),
            # A new month starts a new total.
            (self.product_service, 4000.0, '2026-04-01', None),
        ):
            bill = self._create_invoice_one_line(
                move_type='in_invoice', partner_id=self.individual, product_id=product, price_unit=price_unit,
                invoice_date=invoice_date, post=True,
            )
            self._assert_withholding_tax(bill, xmlid)

    def test_vat_withholding_follows_draft_bill(self):
        """ The tax follows the supplier, the amount and the certificate while the bill is a draft, and again when
        it is reset to draft. A tax changed by the user is kept until then.
        """
        partner = self.env['res.partner'].create({'name': "Supplier", 'country_id': self.env.ref('base.ma').id})
        bill = self._create_invoice_one_line(
            move_type='in_invoice', partner_id=partner, product_id=self.product_service, price_unit=1000.0,
            invoice_date='2026-03-10',
        )
        self._assert_withholding_tax(bill)

        # As the form saves the lines of a bill.
        bill.invoice_line_ids = [Command.update(bill.invoice_line_ids.id, {'price_unit': 10000.0})]
        self._assert_withholding_tax(bill, 'ma_wht_vat_100_20_purchase')

        # A user without access to the bills can change the partner.
        contact_user = new_test_user(self.env, login='contact_user', groups='base.group_user,base.group_partner_manager')
        partner.with_user(contact_user).l10n_ma_tax_certificate_date = '2026-03-01'
        self._assert_withholding_tax(bill, 'ma_wht_vat_75_20_purchase')

        bill.invoice_line_ids = [Command.update(bill.invoice_line_ids.id, {'tax_ids': self.chart_template.ref('vat_in_20_140').ids})]
        self._assert_withholding_tax(bill)

        bill.action_post()
        bill.button_draft()
        self._assert_withholding_tax(bill, 'ma_wht_vat_75_20_purchase')

        bill.partner_id = self.company_supplier
        self._assert_withholding_tax(bill)

    def test_vat_withholding_supplier_type_kept(self):
        """ Setting or fixing the Tax ID of a supplier keeps its type, so its draft bills keep their withholding. """
        partner = self.env['res.partner'].create({'name': "Supplier", 'country_id': self.env.ref('base.ma').id})
        bill = self._create_invoice_one_line(
            move_type='in_invoice', partner_id=partner, product_id=self.product_service, price_unit=10000.0,
            invoice_date='2026-03-10',
        )
        for vat in ('10000070', '10000080'):
            with Form(partner) as partner_form:
                partner_form.vat = vat
            self.assertEqual(partner.l10n_ma_supplier_type, 'individual')
            self._assert_withholding_tax(bill, 'ma_wht_vat_100_20_purchase')

        self.assertEqual(self.company_supplier.l10n_ma_supplier_type, 'company')

    def test_vat_withholding_certificate_at_payment(self):
        """ A certificate presented before the payment brings the VAT withheld to 75%. """
        partner = self.env['res.partner'].create({'name': "Supplier", 'country_id': self.env.ref('base.ma').id})
        bill = self._create_invoice_one_line(
            move_type='in_invoice', partner_id=partner, product_id=self.product_service, price_unit=10000.0,
            invoice_date='2026-03-10', post=True,
        )
        self._assert_withholding_tax(bill, 'ma_wht_vat_100_20_purchase')

        partner.write({
            'l10n_ma_tax_certificate_date': '2026-03-15',
            'l10n_ma_tax_certificate': base64.b64encode(b'%PDF-1.4 certificate').decode(),
            'l10n_ma_tax_certificate_filename': 'certificate.pdf',
        })
        self.assertEqual(partner.message_ids[0].attachment_ids.mapped('name'), ['certificate.pdf'])

        wizard = self.env['account.payment.register'].with_context(active_model='account.move', active_ids=bill.ids).create({
            'payment_date': '2026-03-20',
        })
        self.assertRecordValues(wizard.withholding_line_ids, [{
            'tax_id': self.chart_template.ref('ma_wht_vat_75_20_purchase').id,
            'base_amount': 10000.0,
            'amount': 1500.0,
        }])

        # The certificate expires on 2026-09-15.
        with Form(wizard) as wizard_form:
            for payment_date, xmlid, amount in (
                ('2026-09-15', 'ma_wht_vat_100_20_purchase', 2000.0),
                ('2026-09-14', 'ma_wht_vat_75_20_purchase', 1500.0),
                ('2026-03-14', 'ma_wht_vat_100_20_purchase', 2000.0),
            ):
                wizard_form.payment_date = payment_date
                wizard_form.save()
                self.assertRecordValues(wizard.withholding_line_ids, [{
                    'tax_id': self.chart_template.ref(xmlid).id,
                    'base_amount': 10000.0,
                    'amount': amount,
                }])

    def test_vat_withholding_certificate_expired_at_payment(self):
        """ A bill withheld at 75% is withheld at 100% when the certificate has expired on the payment date, except
        for the public customers, which always withhold 75%.
        """
        bill = self._create_invoice_one_line(
            move_type='in_invoice', partner_id=self.individual, product_id=self.product_service, price_unit=10000.0,
            invoice_date='2026-03-10', post=True,
        )
        invoice = self._create_invoice_one_line(
            partner_id=self.env['res.partner'].create({'name': "Ministry", 'l10n_ma_customer_type': 'state'}),
            product_id=self.product_service, price_unit=10000.0, invoice_date='2026-03-10', post=True,
        )
        for move, amount in ((bill, 2000.0), (invoice, 1500.0)):
            wizard = self.env['account.payment.register'].with_context(active_model='account.move', active_ids=move.ids).create({
                'payment_date': '2026-09-20',
            })
            self.assertRecordValues(wizard.withholding_line_ids, [{'base_amount': 10000.0, 'amount': amount}])

    @freeze_time('2026-03-20')
    def test_vat_withholding_alerts(self):
        partner = self.env['res.partner'].create({
            'name': "Individual without certificate nor Tax ID",
            'country_id': self.env.ref('base.ma').id,
        })
        bill = self._create_invoice_one_line(
            move_type='in_invoice', partner_id=partner, product_id=self.product_service, price_unit=10000.0,
            invoice_date='2026-03-10', post=True,
        )
        self.assertTrue({'l10n_ma_vat_withholding_100', 'l10n_ma_partner_vat_missing'} <= bill.alerts.keys())

        bill.action_l10n_ma_dismiss_alert('l10n_ma_partner_vat_missing')
        self.assertNotIn('l10n_ma_partner_vat_missing', bill.alerts)

        bill.button_draft()
        self.assertIn('l10n_ma_partner_vat_missing', bill.alerts)

        partner.l10n_ma_tax_certificate_date = '2026-03-15'
        self.assertNotIn('l10n_ma_vat_withholding_100', bill.alerts)

    def test_vat_withheld_by_customer(self):
        """ Public customers withhold 75% of the VAT, other customers set to withhold 100% when the company has no
        valid certificate.
        """
        public_customer = self.env['res.partner'].create({'name': "Ministry", 'l10n_ma_customer_type': 'state'})
        bank = self.env['res.partner'].create({'name': "Bank", 'l10n_ma_customer_type': 'private_withholding'})
        for customer, xmlid in (
            (self.partner_a, None),
            (public_customer, 'ma_wht_vat_75_20_sale'),
            (bank, 'ma_wht_vat_100_20_sale'),
        ):
            invoice = self._create_invoice_one_line(
                partner_id=customer, product_id=self.product_service, price_unit=10000.0, invoice_date='2026-03-10',
            )
            self._assert_withholding_tax(invoice, xmlid)

        self.company.partner_id.l10n_ma_tax_certificate_date = '2026-03-01'
        self._assert_withholding_tax(invoice, 'ma_wht_vat_75_20_sale')

        invoice.action_post()
        wizard = self.env['account.payment.register'].with_context(active_model='account.move', active_ids=invoice.ids).create({
            'payment_date': '2026-03-20',
        })
        self.assertRecordValues(wizard.withholding_line_ids, [{'base_amount': 10000.0, 'amount': 1500.0}])
        self.assertEqual(wizard.withholding_net_amount, 10500.0)
