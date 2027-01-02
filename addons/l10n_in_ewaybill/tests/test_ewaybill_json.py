# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date
from freezegun import freeze_time
from unittest.mock import patch

from odoo import Command, _
from odoo.addons.l10n_in.tests.common import L10nInTestInvoicingCommon
from odoo.addons.l10n_in_ewaybill.tools.ewaybill_api import EWayBillApi
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged("post_install_l10n", "post_install", "-at_install")
class TestEwaybillJson(L10nInTestInvoicingCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.invoice = cls.init_invoice("out_invoice", post=False, products=cls.product_a + cls.product_with_cess)
        cls.invoice.write({
            "invoice_line_ids": [(1, l_id, {"discount": 10}) for l_id in cls.invoice.invoice_line_ids.ids]
        })
        cls.invoice.action_post()
        cls.invoice_full_discount = cls.init_invoice("out_invoice", post=False, products=cls.product_a)
        cls.invoice_full_discount.write({
            "invoice_line_ids": [(1, l_id, {"discount": 100}) for l_id in cls.invoice_full_discount.invoice_line_ids.ids]})
        cls.invoice_full_discount.action_post()
        cls.invoice_zero_qty = cls.init_invoice("out_invoice", post=False, products=cls.product_a)
        cls.invoice_zero_qty.write({
            "invoice_line_ids": [(1, l_id, {"quantity": 0}) for l_id in cls.invoice_zero_qty.invoice_line_ids.ids]})
        cls.invoice_zero_qty.action_post()
        cls.invoice_global_discount = cls.init_invoice("out_invoice", post=False, products=cls.product_a)
        cls.invoice_global_discount.write({
            "invoice_line_ids": [Command.create({
                "name": "Global Discount Line",
                "price_unit": -100.0,
            })]
        })
        cls.invoice_global_discount.action_post()

    def test_edi_json(self):
        default_ewaybill_vals = {
            'distance': 20,
            'type_id': self.env.ref("l10n_in_ewaybill.type_tax_invoice_sub_type_supply").id,
            'mode': "1",
            'vehicle_no': "GJ11AA1234",
            'vehicle_type': "R",
        }
        Ewaybill = self.env['l10n.in.ewaybill']
        ewaybill_invoice = Ewaybill.create({
            'account_move_id': self.invoice.id,
            **default_ewaybill_vals
        })
        ewaybill_invoice_full_discount = Ewaybill.create({
            'account_move_id': self.invoice_full_discount.id,
            **default_ewaybill_vals
        })
        ewaybill_invoice_zero_qty = Ewaybill.create({
            'account_move_id': self.invoice_zero_qty.id,
            **default_ewaybill_vals
        })
        ewaybill_global_discount = self.env["l10n.in.ewaybill"].create({
            **default_ewaybill_vals,
            "account_move_id": self.invoice_global_discount.id,
        })
        json_value = ewaybill_invoice._ewaybill_generate_direct_json()
        expected = {
            "supplyType": "O",
            "docType": "INV",
            "subSupplyType": "1",
            "transactionType": 1,
            "transDistance": "20",
            "transMode": "1",
            "vehicleNo": "GJ11AA1234",
            "vehicleType": "R",
            "docNo": "INV/18-19/0001",
            "docDate": "01/01/2019",
            "fromGstin": "24AAGCC7144L6ZE",
            "fromTrdName": "Default Company",
            "fromAddr1": "Khodiyar Chowk",
            "fromAddr2": "Sala Number 3",
            "fromPlace": "Amreli",
            "fromPincode": 365220,
            "fromStateCode": 24,
            "actFromStateCode": 24,
            "toGstin": "24ABCPM8965E1ZE",
            "toTrdName": "Partner Intra State",
            "toAddr1": "Karansinhji Rd",
            "toAddr2": "Karanpara",
            "toPlace": "Rajkot",
            "toPincode": 360001,
            "actToStateCode": 24,
            "toStateCode": 24,
            "itemList": [
            {
              "productName": "product_a",
              "hsnCode": "111111",
              "productDesc": "",
              "quantity": 1.0,
              "qtyUnit": "UNT",
              "taxableAmount": 900.0,
              "cgstRate": 2.5,
              "sgstRate": 2.5
            },
            {
              "productName": "product_with_cess",
              "hsnCode": "333333",
              "productDesc": "",
              "quantity": 1.0,
              "qtyUnit": "UNT",
              "taxableAmount": 900.0,
              "cgstRate": 6.0,
              "sgstRate": 6.0,
              "cessRate": 5.0
            }
            ],
            "totalValue": 1800.0,
            "cgstValue": 76.5,
            "sgstValue": 76.5,
            "igstValue": 0.0,
            "cessValue": 45.0,
            "cessNonAdvolValue": 1.59,
            "otherValue": 0.0,
            "totInvValue": 1999.59
        }
        self.assertDictEqual(json_value, expected, "Indian EDI send json value is not matched")

        # =================================== Different UOM Test ===========================================
        self.invoice.button_draft()
        self.invoice.invoice_line_ids.product_uom_id = self.env.ref('uom.product_uom_dozen')
        self.invoice.action_post()
        json_value = ewaybill_invoice._ewaybill_generate_direct_json()
        self.assertListEqual(
            json_value['itemList'],
            [
                {
                  "productName": "product_a",
                  "hsnCode": "111111",
                  "productDesc": "",
                  "quantity": 1.0,
                  "qtyUnit": "DOZ",
                  "taxableAmount": 900.0 * 12,
                  "cgstRate": 2.5,
                  "sgstRate": 2.5
                },
                {
                  "productName": "product_with_cess",
                  "hsnCode": "333333",
                  "productDesc": "",
                  "quantity": 1.0,
                  "qtyUnit": "DOZ",
                  "taxableAmount": 900.0 * 12,
                  "cgstRate": 6.0,
                  "sgstRate": 6.0,
                  "cessRate": 5.0
                }
            ],
            "Indian EDI send json UOM value is not matched"
        )

        # =================================== Full discount test =====================================
        json_value = ewaybill_invoice_full_discount._ewaybill_generate_direct_json()
        expected.update({
            "docNo": "INV/18-19/0002",
            "itemList": [{
                "productName": "product_a", "hsnCode": "111111", "productDesc": "", "quantity": 1.0,
                "qtyUnit": "UNT", "taxableAmount": 0.0, "cgstRate": 0.0, "sgstRate": 0.0, 'igstRate': 0.0,
            }],
            "totalValue": 0.0,
            "cgstValue": 0.0,
            "sgstValue": 0.0,
            "igstValue": 0.0,
            "cessValue": 0.0,
            "cessNonAdvolValue": 0.00,
            "otherValue": 0.0,
            "totInvValue": 0.0
        })
        self.assertDictEqual(json_value, expected, "Indian EDI with 100% discount sent json value is not matched")

        # =================================== Zero quantity test =============================================
        json_value = ewaybill_invoice_zero_qty._ewaybill_generate_direct_json()
        expected.update({
            "docNo": "INV/18-19/0003",
            "itemList": [{
                "productName": "product_a", "hsnCode": "111111", "productDesc": "", "quantity": 0.0,
                "qtyUnit": "UNT", "taxableAmount": 0.0, "cgstRate": 0.0, "sgstRate": 0.0, 'igstRate': 0.0,
            }],
            "totalValue": 0.0,
            "cgstValue": 0.0,
            "sgstValue": 0.0,
            "igstValue": 0.0,
            "cessValue": 0.0,
            "cessNonAdvolValue": 0.00,
            "otherValue": 0.0,
            "totInvValue": 0.0
        })
        self.assertDictEqual(json_value, expected, "Indian EDI with 0(zero) quantity sent json value is not matched")

        # =================================== Global discount test =============================================
        expected.update({
            "docNo": "INV/18-19/0004",
            "itemList": [
                {
                    "productName": "product_a",
                    "hsnCode": "111111",
                    "productDesc": "",
                    "quantity": 1.0,
                    "qtyUnit": "UNT",
                    "taxableAmount": 1000.0,
                    "cgstRate": 2.5,
                    "sgstRate": 2.5,
                }
            ],
            "totalValue": 1000.0,
            "cgstValue": 25.0,
            "sgstValue": 25.0,
            "igstValue": 0.0,
            "cessValue": 0.0,
            "cessNonAdvolValue": 0.0,
            "otherValue": -100.0,
            "totInvValue": 950.0,
        })
        self.assertDictEqual(
            ewaybill_global_discount._ewaybill_generate_direct_json(),
            expected,
            "Ewaybill with global discount failed"
        )

    def test_ewaybill_summarised_items(self):
        AccountChartTemplate = self.env['account.chart.template']
        uom_dozen = self.env.ref('uom.product_uom_dozen')

        def line_vals(product, quantity, price_unit, taxes, **vals):
            return Command.create({
                'product_id': product.id,
                'name': "Chair",
                'quantity': quantity,
                'price_unit': price_unit,
                'tax_ids': [Command.set(taxes.ids)],
                **vals,
            })

        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_date': '2019-01-01',
            'invoice_line_ids': [
                # Same HSN, UoM and taxes: combined, the product names differ but not the description
                line_vals(self.product_a, 2, 100, self.sgst_sale_5),
                line_vals(self.product_b, 3, 200, self.sgst_sale_5),
                # Different tax rate
                line_vals(self.product_a, 1, 100, self.sgst_sale_18),
                # Different unit of measure
                line_vals(self.product_a, 1, 100, self.sgst_sale_5, product_uom_id=uom_dozen.id),
                # Combined, with cess
                line_vals(self.product_with_cess, 1, 1000, self.gst_with_cess),
                line_vals(self.product_with_cess, 2, 1000, self.gst_with_cess),
                # Same (zero) rates but different tax treatment
                line_vals(self.product_a, 1, 50, self.exempt),
                line_vals(self.product_a, 1, 50, AccountChartTemplate.ref('nil_rated_sale')),
                # No valid HSN code: never combined
                line_vals(self.product_a, 1, 10, self.sgst_sale_5, l10n_in_hsn_code="NA"),
                line_vals(self.product_a, 1, 10, self.sgst_sale_5, l10n_in_hsn_code="NA"),
            ],
        })
        invoice.action_post()
        lines_snapshot = invoice.invoice_line_ids.read(['quantity', 'balance', 'name', 'product_uom_id', 'tax_ids'])

        ewaybill = self.env['l10n.in.ewaybill'].create({
            'account_move_id': invoice.id,
            'type_id': self.env.ref("l10n_in_ewaybill.type_tax_invoice_sub_type_supply").id,
            'distance': 20,
            'mode': "1",
            'vehicle_no': "GJ11AA1234",
            'vehicle_type': "R",
        })
        self.assertEqual(ewaybill.item_representation, 'detailed')
        detailed_json = ewaybill._ewaybill_generate_direct_json()
        self.assertEqual(len(detailed_json['itemList']), 10)

        ewaybill.item_representation = 'summarised'
        summarised_json = ewaybill._ewaybill_generate_direct_json()
        gst_5 = {'cgstRate': 2.5, 'sgstRate': 2.5}
        zero_rates = {'cgstRate': 0.0, 'sgstRate': 0.0, 'igstRate': 0.0}
        self.assertListEqual(summarised_json['itemList'], [
            {'productName': "", 'hsnCode': "111111", 'productDesc': "Chair", 'quantity': 5.0, 'qtyUnit': "UNT", 'taxableAmount': 800.0, **gst_5},
            {'productName': "product_a", 'hsnCode': "111111", 'productDesc': "Chair", 'quantity': 1.0, 'qtyUnit': "UNT", 'taxableAmount': 100.0, 'cgstRate': 9.0, 'sgstRate': 9.0},
            {'productName': "product_a", 'hsnCode': "111111", 'productDesc': "Chair", 'quantity': 1.0, 'qtyUnit': "DOZ", 'taxableAmount': 100.0, **gst_5},
            {'productName': "product_with_cess", 'hsnCode': "333333", 'productDesc': "Chair", 'quantity': 3.0, 'qtyUnit': "UNT", 'taxableAmount': 3000.0, 'cgstRate': 6.0, 'sgstRate': 6.0, 'cessRate': 5.0},
            {'productName': "product_a", 'hsnCode': "111111", 'productDesc': "Chair", 'quantity': 1.0, 'qtyUnit': "UNT", 'taxableAmount': 50.0, **zero_rates},
            {'productName': "product_a", 'hsnCode': "111111", 'productDesc': "Chair", 'quantity': 1.0, 'qtyUnit': "UNT", 'taxableAmount': 50.0, **zero_rates},
            {'productName': "product_a", 'hsnCode': "", 'productDesc': "Chair", 'quantity': 1.0, 'qtyUnit': "UNT", 'taxableAmount': 10.0, **gst_5},
            {'productName': "product_a", 'hsnCode': "", 'productDesc': "Chair", 'quantity': 1.0, 'qtyUnit': "UNT", 'taxableAmount': 10.0, **gst_5},
        ])
        # Only the item list is affected, neither the document-level values nor the invoice
        summarised_json.pop('itemList')
        detailed_json.pop('itemList')
        self.assertDictEqual(summarised_json, detailed_json)
        self.assertEqual(invoice.invoice_line_ids.read(['quantity', 'balance', 'name', 'product_uom_id', 'tax_ids']), lines_snapshot)

        # Item limit, checked on the final item list before sending it
        with patch('odoo.addons.l10n_in_ewaybill.models.l10n_in_ewaybill.EWAYBILL_MAX_ITEMS', 7):
            with self.assertRaisesRegex(UserError, "still results in 8 items after summarisation"):
                ewaybill._generate_ewaybill()
            ewaybill.item_representation = 'detailed'
            with self.assertRaisesRegex(UserError, "(?s)results in 10 items.*'Summarised'"):
                ewaybill._generate_ewaybill()
        self.assertEqual(ewaybill.state, 'pending')

    def test_ewaybill_zero_distance(self):
        """
        Ewaybill Zero distance test
        """
        ewaybill = self.env['l10n.in.ewaybill'].create({
            'type_id': self.env.ref('l10n_in_ewaybill.type_tax_invoice_sub_type_supply').id,
            'account_move_id': self.invoice.id,
            'transporter_id': self.partner_a.id,
            'mode': '2',
            'distance': 0,
            'transportation_doc_no': 123456789,
            'transportation_doc_date': '2024-04-26'
        })

        # Sub-test: Extract `Distance` when multiple alerts in response
        with self.subTest(scenario="Extract distance when multiple alerts in response"):
            expected_distance = 118
            response = {
                'status_cd': '1',
                'status_desc': 'EWAYBILL request succeeds',
                'data': {
                    'ewayBillNo': 123456789012,
                    'ewayBillDate': '26/02/2024 12:09:43 PM',
                    'validUpto': '27/02/2024 12:09:43 PM',
                    "alert": ", Distance between these two pincodes is 118, "
                }
            }
            distance_val = ewaybill._l10n_in_ewaybill_handle_zero_distance_alert_if_present(response.get('data'))
            self.assertEqual(distance_val['distance'], expected_distance)

        # Sub-test: Extract `Distance` when single alert in response
        with self.subTest(scenario="Extract distance when single alert in response"):
            ewaybill.distance = 0
            expected_distance = 222
            response = {
                'status_cd': '1',
                'status_desc': 'EWAYBILL request succeeds',
                'data': {
                    'ewayBillNo': 987654321012,
                    'ewayBillDate': '08/04/2025 11:04:04 AM',
                    'validUpto': '09/04/2025 11:04:04 AM',
                    'alert': 'Distance between these two pincodes is 222'
                }
            }
            distance_val = ewaybill._l10n_in_ewaybill_handle_zero_distance_alert_if_present(response.get('data'))
            self.assertEqual(distance_val['distance'], expected_distance)

    def test_ewaybill_export_overseas(self):
        ewaybill_invoice_with_export_without_lut = self.env['l10n.in.ewaybill'].create({
            "type_id": self.env.ref("l10n_in_ewaybill.type_tax_invoice_sub_type_export").id,
            "account_move_id": self.invoice_with_export_without_lut.id,
            "distance": 20,
            "mode": "1",
            "vehicle_no": "GJ11AA1234",
            "vehicle_type": "R",
        })

        ewaybill_invoice_with_export_lut = self.env['l10n.in.ewaybill'].create({
            "type_id": self.env.ref("l10n_in_ewaybill.type_tax_invoice_sub_type_export").id,
            "account_move_id": self.invoice_with_export_lut.id,
            "distance": 20,
            "mode": "1",
            "vehicle_no": "GJ11AA1234",
            "vehicle_type": "R",
        })

        # ================================== Ewaybill JSON for Export without LUT ===========================================
        json_value = ewaybill_invoice_with_export_without_lut._ewaybill_generate_direct_json()
        expected = {
            "supplyType": "O",
            "subSupplyType": "3",
            "docType": "INV",
            "transactionType": 1,
            "transDistance": "20",
            "docNo": False,
            "docDate": "01/01/2019",
            "fromGstin": "24AAGCC7144L6ZE",
            "fromTrdName": "Default Company",
            "fromAddr1": "Khodiyar Chowk",
            "fromAddr2": "Sala Number 3",
            "fromPlace": "Amreli",
            "fromPincode": 365220,
            "fromStateCode": 24,
            "actFromStateCode": 24,
            "toGstin": "URP",
            "toTrdName": "Foreign Partner",
            "toAddr1": "351 Horner Chapel Rd",
            "toAddr2": "",
            "toPlace": "Peebles",
            "toPincode": 999999,
            "actToStateCode": 97,
            "toStateCode": 99,
            "itemList": [{
                "productName": "product_a",
                "hsnCode": "111111",
                "productDesc": "",
                "quantity": 1.0,
                "qtyUnit": "UNT",
                "taxableAmount": 1000.0,
                "igstRate": 18.0,
            }],
            "totalValue": 1000.0,
            "cgstValue": 0.0,
            "sgstValue": 0.0,
            "igstValue": 180.0,
            "cessValue": 0.0,
            "cessNonAdvolValue": 0.0,
            "otherValue": 0.0,
            "totInvValue": 1180.0,
            "transMode": "1",
            "vehicleNo": "GJ11AA1234",
            "vehicleType": "R"
        }
        self.assertDictEqual(json_value, expected, "Indian EDI Export without LUT json value does not match")

        # ================================== Ewaybill JSON for Export with LUT ===========================================
        json_value = ewaybill_invoice_with_export_lut._ewaybill_generate_direct_json()
        expected.update({
            "igstValue": 0.0,
            "totInvValue": 1000.0,
        })
        self.assertDictEqual(json_value, expected, "Indian EDI Export with LUT json value does not match")

    def test_ewaybill_sez(self):
        ewaybill_invoice_with_sez_lut = self.env['l10n.in.ewaybill'].create({
            "type_id": self.env.ref("l10n_in_ewaybill.type_tax_invoice_sub_type_export").id,
            "account_move_id": self.invoice_with_sez_lut.id,
            "distance": 20,
            "mode": "1",
            "vehicle_no": "GJ11AA1234",
            "vehicle_type": "R",
        })

        json_value = ewaybill_invoice_with_sez_lut._ewaybill_generate_direct_json()
        expected = {
            "supplyType": "O",
            "subSupplyType": "3",
            "docType": "INV",
            "transactionType": 1,
            "transDistance": "20",
            "docNo": False,
            "docDate": "01/01/2019",
            "fromGstin": "24AAGCC7144L6ZE",
            "fromTrdName": "Default Company",
            "fromAddr1": "Khodiyar Chowk",
            "fromAddr2": "Sala Number 3",
            "fromPlace": "Amreli",
            "fromPincode": 365220,
            "fromStateCode": 24,
            "actFromStateCode": 24,
            "toGstin": "URP",
            "toTrdName": "SEZ Partner",
            "toAddr1": "Block no. 402",
            "toAddr2": "",
            "toPlace": "Some city",
            "toPincode": 500002,
            "actToStateCode": 24,
            "toStateCode": 99,
            "itemList": [{
                "productName": "product_a",
                "hsnCode": "111111",
                "productDesc": "",
                "quantity": 1.0,
                "qtyUnit": "UNT",
                "taxableAmount": 1000.0,
                "igstRate": 18.0,
            }],
            "totalValue": 1000.0,
            "cgstValue": 0.0,
            "sgstValue": 0.0,
            "igstValue": 0.0,
            "cessValue": 0.0,
            "cessNonAdvolValue": 0.0,
            "otherValue": 0.0,
            "totInvValue": 1000.0,
            "transMode": "1",
            "vehicleNo": "GJ11AA1234",
            "vehicleType": "R",
        }
        self.assertDictEqual(json_value, expected, "Indian EDI Ewaybill SEZ json value does not match")

    def test_ewaybill_transporter_gst(self):
        self.partner_b.write({
            "vat": False,
            "street": "Block no. 401",
            "street2": "Street 2",
            "city": "City 2",
            "zip": "500001",
            "state_id": self.env.ref("base.state_in_ts").id,
            "country_id": self.env.ref("base.in").id,
            "l10n_in_gst_treatment": "unregistered",
        })
        ewaybill_invoice = self.env['l10n.in.ewaybill'].create({
            "type_id": self.env.ref("l10n_in_ewaybill.type_tax_invoice_sub_type_supply").id,
            "account_move_id": self.invoice.id,
            "distance": 20,
            "mode": "1",
            "vehicle_no": "GJ11AA1234",
            "vehicle_type": "R",
            "transporter_id": self.partner_b.id,
        })
        expected = {
            "supplyType": "O",
            "docType": "INV",
            "subSupplyType": "1",
            "transactionType": 1,
            "transDistance": "20",
            "docNo": "INV/18-19/0001",
            "docDate": "01/01/2019",
            "fromGstin": "24AAGCC7144L6ZE",
            "fromTrdName": "Default Company",
            "fromAddr1": "Khodiyar Chowk",
            "fromAddr2": "Sala Number 3",
            "fromPlace": "Amreli",
            "fromPincode": 365220,
            "fromStateCode": 24,
            "actFromStateCode": 24,
            "toGstin": "24ABCPM8965E1ZE",
            "toTrdName": "Partner Intra State",
            "toAddr1": "Karansinhji Rd",
            "toAddr2": "Karanpara",
            "toPlace": "Rajkot",
            "toPincode": 360001,
            "actToStateCode": 24,
            "toStateCode": 24,
            "itemList": [
            {
              "productName": "product_a",
              "hsnCode": "111111",
              "productDesc": "",
              "quantity": 1.0,
              "qtyUnit": "UNT",
              "taxableAmount": 900.0,
              "cgstRate": 2.5,
              "sgstRate": 2.5
            },
            {
              "productName": "product_with_cess",
              "hsnCode": "333333",
              "productDesc": "",
              "quantity": 1.0,
              "qtyUnit": "UNT",
              "taxableAmount": 900.0,
              "cgstRate": 6.0,
              "sgstRate": 6.0,
              "cessRate": 5.0
            }
            ],
            "totalValue": 1800.0,
            "cgstValue": 76.5,
            "sgstValue": 76.5,
            "igstValue": 0.0,
            "cessValue": 45.0,
            "cessNonAdvolValue": 1.59,
            "otherValue": 0.0,
            "totInvValue": 1999.59,
            "transMode": "1",
            "vehicleNo": "GJ11AA1234",
            "vehicleType": "R",
            "transporterName": self.partner_b.name,
        }
        json_value = ewaybill_invoice._ewaybill_generate_direct_json()
        self.assertDictEqual(json_value, expected, "Indian EDI Ewaybill without transporter GST sent json value is not matched")

        # ===================== Unregistered Transporter (No GSTIN) and vehicle number is not present =====================
        ewaybill_invoice_2 = self.env['l10n.in.ewaybill'].create({
            "type_id": self.env.ref("l10n_in_ewaybill.type_tax_invoice_sub_type_supply").id,
            "account_move_id": self.invoice.id,
            "distance": 20,
            "mode": "1",
            "transportation_doc_no": "123456789",
            "vehicle_type": "R",
            "transporter_id": self.partner_b.id,
        })
        expected_msg = _('- Transporter %s does not have a valid GST Number', self.partner_b.name)
        self.assertEqual(ewaybill_invoice_2._check_transporter(), [expected_msg])

    def test_ewaybill_cancel(self):
        ewaybill_invoice = self.env['l10n.in.ewaybill'].create({
            "name": "123456789012",
            "account_move_id": self.invoice.id,
            "cancel_reason": "1",
        })
        expected = {
            "ewbNo": 123456789012,
            "cancelRsnCode": 1,
        }

        with self.subTest(scenario="without remarks"):
            cancel_json_value = ewaybill_invoice._get_cancellation_request_vals()
            self.assertDictEqual(
                cancel_json_value,
                expected,
                "Indian EDI cancellation JSON values do not match the expected values",
            )

        ewaybill_invoice.write({
            "cancel_remarks": "Test Cancel Remarks",
        })
        expected['cancelRmrk'] = "Test Cancel Remarks"

        with self.subTest(scenario="with remarks"):
            cancel_json_value = ewaybill_invoice._get_cancellation_request_vals()
            self.assertDictEqual(
                cancel_json_value,
                expected,
                "Indian EDI cancellation JSON values with remarks do not match the expected values",
            )

    def test_ewaybill_extend_validity(self):
        """ Test E-waybill validity extension updates the record """

        ewaybill = self.env['l10n.in.ewaybill'].create({
            "name": "123456789012",
            "account_move_id": self.invoice.id,
            "distance": 200,
            "state": "generated",
        })
        extend_wizard = self.env['l10n.in.ewaybill.extend'].create({
            'l10n_in_ewaybill_id': ewaybill.id,
            'extension_reason_code': '1',
            'extension_remarks': 'Delay due to natural calamity',
            'from_pincode': '380001',
            'from_state_id': self.env.ref('base.state_in_gj').id,
            'from_place': 'Ahmedabad',
            'remaining_distance': 150,
            'consignment_status': 'M',
            'trans_mode': '1',
            'vehicle_no': 'GJ01XX1234',
        })

        def _submit(valid_upto):
            response = {
                'status_cd': '1',
                'data': {'ewayBillNo': 123456789012, 'validUpto': valid_upto},
            }
            with (
                patch.object(EWayBillApi, '_ewaybill_make_transaction', return_value=response),
                patch.object(self.env.cr, 'commit'),
            ):
                extend_wizard.action_submit_extension()

        # In Movement
        _submit('30/11/2026 11:59:00 PM')
        self.assertRecordValues(ewaybill, [{
            'state': 'extended',
            'ewaybill_expiry_date': date(2026, 11, 30),
            'distance': 150,
            'consignment_status': 'M',
            'vehicle_no': 'GJ01XX1234',
        }])

        # In Transit
        extend_wizard.write({
            'consignment_status': 'T',
            'transit_type': 'W',
            'vehicle_no': False,
            'remaining_distance': 80,
            'address_line1': 'Infocity odoo',
            'address_line2': 'Tower 4 , 4th Floor',
            'address_line3': 'Gandhinagar',
        })

        _submit('02/12/2026 11:59:00 PM')
        self.assertRecordValues(ewaybill, [{
            'state': 'extended',
            'ewaybill_expiry_date': date(2026, 12, 2),
            'distance': 80,
            'consignment_status': 'T',
            'transit_type': 'W',
            'vehicle_no': False,
        }])

    def test_ewaybill_access_accounting_user(self):
        self.env.user.group_ids = self.env.ref('account.group_account_invoice')
        ewaybill = self.env['l10n.in.ewaybill'].create({
            'account_move_id': self.invoice.id,
            'mode': False,
            'type_id': self.env.ref('l10n_in_ewaybill.type_tax_invoice_sub_type_supply').id,
        })
        self.assertTrue(ewaybill)
