from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install_l10n", "post_install", "-at_install")
class TestMadagascarLocalization(AccountTestInvoicingCommon):
    @classmethod
    @AccountTestInvoicingCommon.setup_country("mg")
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        cls.company.partner_id.write(
            {
                "vat": "4001234567",
                "additional_identifiers": {"MG_STAT": "46101112010000123"},
            },
        )
        cls.partner_a.write(
            {
                "country_id": cls.env.ref("base.mg").id,
                "vat": "4000654321",
                "additional_identifiers": {"MG_STAT": "46521112012000222"},
            },
        )

    def _tax(self, xmlid: str):
        return self.env["account.chart.template"].ref(xmlid)

    def _account(self, code: str):
        return self.env["account.chart.template"].ref(f"mg_account_{code}")

    def test_invoice_report(self):
        """CPF art. IV-21: an invoice shows the NIF and the STAT of the seller and the customer, and its total in
        words."""
        invoice = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            amounts=[150000],
            taxes=self._tax("mg_tax_sale_20"),
            post=True,
        )
        html = (
            self.env["ir.actions.report"]
            ._render_qweb_html("account.report_invoice", invoice.ids)[0]
            .decode()
        )
        for expected in (
            # Company
            "NIF</span>:",
            "4001234567",
            "STAT: <span>46101112010000123</span>",
            # Customer
            "NIF: 4000654321<br/>STAT: 46521112012000222",
            # Total in figures and in words
            "180,000.00",
            invoice.amount_total_words,
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, html)

        for partner_values, expected in (
            ({"country_id": False}, "NIF: 4000654321<br/>STAT: 46521112012000222"),
            ({"vat": False}, "STAT: 46521112012000222"),
            ({"vat": False, "additional_identifiers": {}}, ""),
        ):
            with self.subTest(partner_values=partner_values):
                self.partner_a.write(partner_values)
                self.assertEqual(invoice._get_document_partner_ident_line(), expected)

    def test_synthetic_tax_regime_before_chart(self):
        """A company under the Impôt Synthétique when its chart is loaded puts its IS taxes on the products."""
        product = self.env["product.template"].create(
            {
                "name": "Shared product",
                "taxes_id": [Command.set(self._tax("mg_tax_sale_20").ids)],
            },
        )
        company = self.env["res.company"].create(
            {"name": "MG IS company", "country_id": self.env.ref("base.mg").id},
        )
        self.env.user.sudo().company_ids |= company
        company.l10n_mg_tax_regime = "is"
        self.env["account.chart.template"].try_loading(
            "mg",
            company,
            install_demo=False,
        )
        ChartTemplate = self.env["account.chart.template"].with_company(company)
        self.assertEqual(
            product.sudo().taxes_id.filtered(lambda t: t.company_id == company),
            ChartTemplate.ref("mg_tax_sale_not_subject"),
        )
        self.assertEqual(
            product.sudo().supplier_taxes_id.filtered(
                lambda t: t.company_id == company,
            ),
            ChartTemplate.ref("mg_tax_purchase_20_nondeductible"),
        )

    def test_stat_validation(self):
        """The STAT has 17 digits, often written in groups separated by spaces."""
        self.partner_a.additional_identifiers = {"MG_STAT": "46521 11 2012 0 00222"}
        self.assertEqual(
            self.partner_a._get_additional_identifier("MG_STAT"),
            "46521112012000222",
        )
        for stat in ("4652111201200022", "465211120120002223", "4652111201200022A"):
            with (
                self.subTest(stat=stat),
                self.assertRaisesRegex(ValidationError, "STAT"),
            ):
                self.partner_a.additional_identifiers = {"MG_STAT": stat}

    def test_foreign_fiscal_position(self):
        foreign = self.env["account.chart.template"].ref("mg_fiscal_position_foreign")
        # The butane gas rate is archived by default: it must still be mapped once enabled
        (self._tax("mg_tax_sale_10") | self._tax("mg_tax_purchase_10")).active = True
        for tax_xmlid, expected_xmlid in (
            ("mg_tax_sale_20", "mg_tax_sale_0_export"),
            ("mg_tax_sale_10", "mg_tax_sale_0_export"),
            ("mg_tax_purchase_20", "mg_tax_purchase_0_foreign"),
            ("mg_tax_purchase_10", "mg_tax_purchase_0_foreign"),
            # Default purchase tax of the companies under the Impôt Synthétique
            ("mg_tax_purchase_20_nondeductible", "mg_tax_purchase_0_foreign"),
        ):
            with self.subTest(tax=tax_xmlid):
                self.assertEqual(
                    foreign.map_tax(self._tax(tax_xmlid)),
                    self._tax(expected_xmlid),
                )

    def test_synthetic_tax_regime(self):
        """The Impôt Synthétique replaces the VAT (CDI art. 01.02.01): an IS company invoices no VAT and can't
        deduct the VAT it pays. It still owes the intermittent VAT on services from non-residents (CDI art. 06.01.04),
        without deducting it."""
        deductible_taxes = (
            self._tax("mg_tax_purchase_20")
            | self._tax("mg_tax_purchase_20_fixed")
            | self._tax("mg_tax_purchase_20_import")
            | self._tax("mg_tax_purchase_20_rc")
        )
        intermittent_not_deductible = self._tax("mg_tax_purchase_20_rc_nondeductible")
        self.assertFalse(intermittent_not_deductible.active)

        self.company.l10n_mg_tax_regime = "is"
        self.assertTrue(self.company.vat_disabled)
        self.assertEqual(
            self.company.account_sale_tax_id,
            self._tax("mg_tax_sale_not_subject"),
        )
        self.assertEqual(
            self.company.account_purchase_tax_id,
            self._tax("mg_tax_purchase_20_nondeductible"),
        )
        self.assertFalse(self._tax("mg_tax_sale_20").active)
        self.assertFalse(any(deductible_taxes.mapped("active")))
        self.assertFalse(self._tax("mg_tax_purchase_10").active)
        self.assertTrue(intermittent_not_deductible.active)

        # The intermittent VAT due is added to the cost of the service, as nothing deducts it
        bill = self.init_invoice(
            "in_invoice",
            partner=self.partner_b,
            amounts=[1000],
            taxes=intermittent_not_deductible,
            post=True,
        )
        self.assertEqual(bill.amount_total, 1000.0)
        self.assertRecordValues(
            bill.line_ids.filtered("tax_line_id").sorted("balance"),
            [
                {"account_id": self._account("4452").id, "balance": -200.0},
                {
                    "account_id": bill.invoice_line_ids.account_id.id,
                    "balance": 200.0,
                },
            ],
        )

        self.company.l10n_mg_tax_regime = "ir"
        self.assertFalse(self.company.vat_disabled)
        self.assertEqual(self.company.account_sale_tax_id, self._tax("mg_tax_sale_20"))
        self.assertEqual(
            self.company.account_purchase_tax_id,
            self._tax("mg_tax_purchase_20"),
        )
        self.assertTrue(all(deductible_taxes.mapped("active")))
        # The butane gas rate stays archived, as by default
        self.assertFalse(self._tax("mg_tax_purchase_10").active)
        self.assertFalse(intermittent_not_deductible.active)
