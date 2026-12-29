# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo.addons.l10n_vn_edi_viettel.tests.test_edi import TestVNEDI
from odoo.tests import tagged


@tagged("post_install_l10n", "post_install", "-at_install")
class TestVNEDIPOSTour(TestVNEDI, TestPointOfSaleHttpCommon):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.template = "2/0024"
        cls.symbol = cls.env['l10n_vn.symbol'].create({
            'name': 'C25MNK',
            'invoice_template_code': cls.template,
        })
        # Orders are invoiced by default in Vietnam, and SInvoice needs exactly one tax per line.
        cls.small_shelf.taxes_id = cls.tax_sale_a

    @staticmethod
    def _mock_sinvoice_send_request(method, endpoint, json_data=None, params=None, headers=None):
        if "InvoiceAPI/InvoiceWS/createInvoice" in endpoint:
            return {
                "result": {
                    "reservationCode": "123456",
                    "invoiceNo": "K24TUT01",
                },
            }, None

        if "InvoiceAPI/InvoiceWS/searchInvoiceByTransactionUuid" in endpoint:
            return {"result": []}, None

        if "InvoiceAPI/InvoiceUtilsWS/getInvoiceRepresentationFile" in endpoint:
            return {
                "fileToBytes": "",
                "fileName": "sinvoice.pdf",
            }, None

        return {}, None

    def test_l10n_vn_edi_pos_config_error_tour(self):
        self.main_pos_config.write({
            "l10n_vn_auto_send_to_sinvoice": True,
            "l10n_vn_pos_symbol": False,
        })
        self.company.l10n_vn_pos_default_symbol = False

        with patch(
            "odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService._send_request",
            side_effect=self._mock_sinvoice_send_request,
        ):
            self.start_pos_tour("L10nVnEdiPosConfigErrorTour", login="pos_admin")

    def test_l10n_vn_edi_pos_refund_reason_tour(self):
        self.company.l10n_vn_pos_default_symbol = self.symbol
        self.main_pos_config.write({
            "l10n_vn_auto_send_to_sinvoice": True,
            "l10n_vn_pos_symbol": self.symbol.id,
            "use_download_invoice": True,
        })

        with patch("odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService._send_request", side_effect=self._mock_sinvoice_send_request), \
             patch("odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.get_access_token", return_value=({"access_token": "test_access_token", "expires_in": "3600"}, None)):
            self.start_pos_tour("L10nVnEdiPosRefundReasonTour", login="pos_admin")
