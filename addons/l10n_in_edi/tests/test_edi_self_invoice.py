# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged("post_install_l10n", "post_install", "-at_install")
class TestEdiSelfInvoice(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls, chart_template_ref="l10n_in.indian_chart_template_standard"):
        super().setUpClass(chart_template_ref=chart_template_ref)
        cls.maxDiff = None
        company = cls.company_data["company"]
        company.write({
            "street": "Block no. 401",
            "street2": "Street 2",
            "city": "City 1",
            "zip": "500001",
            "state_id": cls.env.ref("base.state_in_ts").id,
            "country_id": cls.env.ref("base.in").id,
            "vat": "36AABCT1332L011",
        })
        cls.einvoice_format = cls.env.ref("l10n_in_edi.edi_in_einvoice_json_1_03")
        cls.self_invoice_journal = cls.env["account.journal"].create({
            "name": "Self Invoice",
            "code": "SELF",
            "type": "purchase",
            "refund_sequence": True,
            "company_id": company.id,
        })
        # E-Invoice (IN) ticked on a purchase journal makes it a self invoice journal
        cls.self_invoice_journal.edi_format_ids = [Command.link(cls.einvoice_format.id)]

        cls.unregistered_vendor = cls.env["res.partner"].create({
            "name": "Unregistered Vendor",
            "l10n_in_gst_treatment": "unregistered",
            "street": "Block no. 402",
            "city": "City 2",
            "zip": "500002",
            "state_id": cls.env.ref("base.state_in_ts").id,
            "country_id": cls.env.ref("base.in").id,
        })
        cls.overseas_vendor = cls.env["res.partner"].create({
            "name": "Overseas Vendor",
            "l10n_in_gst_treatment": "overseas",
            "street": "351 Horner Chapel Rd",
            "city": "Peebles",
            "zip": "45660",
            "country_id": cls.env.ref("base.us").id,
        })
        cls.product_a.l10n_in_hsn_code = "01111"
        cls.product_service = cls.env["product.product"].create({
            "name": "Consulting Service",
            "type": "service",
            "uom_id": cls.env.ref("uom.product_uom_unit").id,
            "uom_po_id": cls.env.ref("uom.product_uom_unit").id,
            "property_account_expense_id": cls.company_data["default_account_expense"].id,
            "l10n_in_hsn_code": "998311",
        })
        cls.gst_purchase_5_rc = cls.env.ref("l10n_in.%s_sgst_purchase_5_rc" % company.id)
        cls.igst_purchase_18_rc = cls.env.ref("l10n_in.%s_igst_purchase_18_rc" % company.id)

    def _create_self_invoice(self, partner, product, taxes, move_type="in_invoice", journal=None, post=True):
        move = self.env["account.move"].create({
            "move_type": move_type,
            "journal_id": (journal or self.self_invoice_journal).id,
            "partner_id": partner.id,
            "invoice_date": "2026-10-16",
            "date": "2026-10-16",
            "invoice_line_ids": [Command.create({
                "product_id": product.id,
                "quantity": 1.0,
                "price_unit": 1000.0,
                "tax_ids": [Command.set(taxes.ids)],
            })],
        })
        if post:
            move.action_post()
        return move

    def _get_einvoice_document(self, move):
        return move.edi_document_ids.filtered(lambda doc: doc.edi_format_id == self.einvoice_format)

    def test_self_invoice_journal(self):
        self.assertIn(self.einvoice_format, self.self_invoice_journal.compatible_edi_ids)
        # Not enabled by default on purchase journals: only the self invoice journals have it
        self.assertNotIn(self.einvoice_format, self.company_data["default_journal_purchase"].edi_format_ids)

    def test_self_invoice_rcm_domestic(self):
        bill = self._create_self_invoice(self.unregistered_vendor, self.product_a, self.gst_purchase_5_rc)
        self.assertEqual(bill.name, "SELF/26-27/0001")
        self.assertEqual(self._get_einvoice_document(bill).state, "to_send")

        json_value = self.einvoice_format._l10n_in_edi_generate_invoice_json(bill)
        self.assertDictEqual(
            json_value["TranDtls"],
            {"TaxSch": "GST", "SupTyp": "RCMDOM", "RegRev": "Y", "IgstOnIntra": "N"},
        )
        self.assertDictEqual(json_value["DocDtls"], {"Typ": "INV", "No": "SELF/26-27/0001", "Dt": "16/10/2026"})
        # The vendor is the seller, the company is the buyer
        self.assertDictEqual(
            json_value["SellerDtls"],
            {
                "Addr1": "Block no. 402",
                "Loc": "City 2",
                "Pin": 500002,
                "Stcd": "36",
                "LglNm": "Unregistered Vendor",
                "GSTIN": "URP",
            },
        )
        self.assertEqual(json_value["BuyerDtls"]["GSTIN"], "36AABCT1332L011")
        self.assertEqual(json_value["BuyerDtls"]["POS"], "36")
        self.assertDictEqual(
            json_value["ItemList"][0],
            {
                "SlNo": "1",
                "PrdDesc": "product_a",
                "IsServc": "N",
                "HsnCd": "01111",
                "Qty": 1.0,
                "Unit": "UNT",
                "UnitPrice": 1000.0,
                "TotAmt": 1000.0,
                "Discount": 0.0,
                "AssAmt": 1000.0,
                "GstRt": 5.0,
                "IgstAmt": 0.0,
                "CgstAmt": 25.0,
                "SgstAmt": 25.0,
                "CesRt": 0.0,
                "CesAmt": 0.0,
                "CesNonAdvlAmt": 0.0,
                "StateCesRt": 0.0,
                "StateCesAmt": 0.0,
                "StateCesNonAdvlAmt": 0.0,
                "OthChrg": 0.0,
                "TotItemVal": 1000.0,
            },
        )
        self.assertDictEqual(
            json_value["ValDtls"],
            {
                "AssVal": 1000.0,
                "CgstVal": 25.0,
                "SgstVal": 25.0,
                "IgstVal": 0.0,
                "CesVal": 0.0,
                "StCesVal": 0.0,
                "RndOffAmt": 0.0,
                "TotInvVal": 1000.0,
            },
        )
        self.assertNotIn("DispDtls", json_value)
        self.assertNotIn("ExpDtls", json_value)

    def test_self_invoice_rcm_import(self):
        bill = self._create_self_invoice(self.overseas_vendor, self.product_service, self.igst_purchase_18_rc)
        self.assertEqual(self._get_einvoice_document(bill).state, "to_send")

        json_value = self.einvoice_format._l10n_in_edi_generate_invoice_json(bill)
        self.assertDictEqual(
            json_value["TranDtls"],
            {"TaxSch": "GST", "SupTyp": "RCMIMP", "RegRev": "Y", "IgstOnIntra": "N"},
        )
        self.assertDictEqual(
            json_value["SellerDtls"],
            {
                "Addr1": "351 Horner Chapel Rd",
                "Loc": "Peebles",
                "Pin": 999999,
                "Stcd": "96",
                "LglNm": "Overseas Vendor",
                "GSTIN": "URP",
            },
        )
        self.assertEqual(json_value["BuyerDtls"]["GSTIN"], "36AABCT1332L011")
        self.assertEqual(json_value["BuyerDtls"]["POS"], "36")
        item = json_value["ItemList"][0]
        self.assertDictEqual(
            {key: item[key] for key in ("IsServc", "HsnCd", "GstRt", "IgstAmt", "AssAmt", "TotItemVal", "OrgCntry")},
            {
                "IsServc": "Y",
                "HsnCd": "998311",
                "GstRt": 18.0,
                "IgstAmt": 180.0,
                "AssAmt": 1000.0,
                "TotItemVal": 1000.0,
                "OrgCntry": "US",
            },
        )
        self.assertEqual(json_value["ValDtls"]["IgstVal"], 180.0)
        self.assertEqual(json_value["ValDtls"]["TotInvVal"], 1000.0)
        self.assertNotIn("ExpDtls", json_value)

    def test_self_invoice_rcm_import_goods_not_allowed(self):
        self.product_service.l10n_in_hsn_code = "01111"
        bill = self._create_self_invoice(
            self.overseas_vendor, self.product_service, self.igst_purchase_18_rc, post=False,
        )
        with self.assertRaisesRegex(UserError, "Only service HSN codes"):
            bill.action_post()

    def test_self_invoice_requires_reverse_charge_tax(self):
        gst_purchase_5 = self.env.ref("l10n_in.%s_sgst_purchase_5" % self.company_data["company"].id)
        bill = self._create_self_invoice(self.unregistered_vendor, self.product_a, self.gst_purchase_5_rc, post=False)
        bill.invoice_line_ids = [Command.create({
            "product_id": self.product_a.id,
            "price_unit": 500.0,
            "tax_ids": [Command.set(gst_purchase_5.ids)],
        })]
        with self.assertRaisesRegex(UserError, "reverse charge GST tax"):
            bill.action_post()

    def test_self_invoice_credit_note(self):
        bill = self._create_self_invoice(self.unregistered_vendor, self.product_a, self.gst_purchase_5_rc)
        credit_note = bill._reverse_moves([{"invoice_date": bill.invoice_date, "date": bill.date}])
        credit_note.action_post()

        self.assertEqual(credit_note.name, "RSELF/26-27/0001")
        self.assertEqual(self._get_einvoice_document(credit_note).state, "to_send")
        json_value = self.einvoice_format._l10n_in_edi_generate_invoice_json(credit_note)
        self.assertEqual(json_value["DocDtls"]["Typ"], "CRN")
        self.assertEqual(json_value["TranDtls"]["SupTyp"], "RCMDOM")
        self.assertEqual(json_value["SellerDtls"]["GSTIN"], "URP")
        self.assertDictEqual(
            {key: json_value["ValDtls"][key] for key in ("AssVal", "CgstVal", "SgstVal", "TotInvVal")},
            {"AssVal": 1000.0, "CgstVal": 25.0, "SgstVal": 25.0, "TotInvVal": 1000.0},
        )

    def test_regular_bill_not_sent(self):
        bill = self._create_self_invoice(
            self.unregistered_vendor, self.product_a, self.gst_purchase_5_rc,
            journal=self.company_data["default_journal_purchase"],
        )
        self.assertFalse(self._get_einvoice_document(bill))

    def test_registered_vendor_bill_on_self_invoice_journal_not_sent(self):
        self.unregistered_vendor.write({"l10n_in_gst_treatment": "regular", "vat": "36BBBFF5679L8ZR"})
        bill = self._create_self_invoice(self.unregistered_vendor, self.product_a, self.gst_purchase_5_rc)
        self.assertFalse(self._get_einvoice_document(bill))
