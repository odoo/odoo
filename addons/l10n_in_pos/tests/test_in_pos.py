from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.point_of_sale.tests.test_generic_localization import TestGenericLocalization
from odoo.addons.point_of_sale.tests.common import CommonPosTest
from odoo.tests import tagged


@tagged('post_install', '-at_install', 'post_install_l10n')
class TestGenericIN(TestGenericLocalization, CommonPosTest):

    _pos_partner_pos_form_fields = ['l10n_in_gst_treatment']
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    @AccountTestInvoicingCommon.setup_country('in')
    def setUpClass(cls):
        super().setUpClass()
        cls.state_in_gj = cls.env.ref('base.state_in_gj')
        cash_pm = cls.main_pos_config.payment_method_ids.filtered_domain([
            ('type', '=', 'cash'),
        ])
        if not cls.main_pos_config._get_cash_payment_method():
            cls.main_pos_config.write({
                'payment_method_ids': [(4, cash_pm[0].id)],
            })
        cls.main_pos_config.company_id.write({
            'name': "Default Company",
            'state_id': cls.state_in_gj.id,
            'vat': "24AAGCC7144L6ZE",
            'street': "Khodiyar Chowk",
            'street2': "Sala Number 3",
            'city': "Amreli",
            'zip': "365220",
        })
        cls.whiteboard_pen.write({
            'l10n_in_hsn_code': '1111',
        })

        cls.wall_shelf.write({
            'l10n_in_hsn_code': '2222',
        })

    def test_generic_localization(self):
        _, html = super().test_generic_localization()
        self.assertTrue("HSN Code" in html)
        self.assertTrue("Tax Invoice" in html)

    def _get_refund_receipt_html(self, to_invoice=False):
        _, refund = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'order_data': {
                'partner_id': self.partner_a.id,
                'to_invoice': to_invoice,
            },
            'line_data': [
                {'product_id': self.product_a.id},
            ],
            'payment_data': [
                {
                    'payment_method_id': self.main_pos_config.payment_method_ids[0].id,
                }
            ],
            'refund_data': [
                {
                    'payment_method_id': self.main_pos_config.payment_method_ids[0].id,
                }
            ],
        })
        return refund.order_receipt_generate_html()

    def test_refund_order_receipt(self):
        self.assertIn("R-INVOICE", self._get_refund_receipt_html())

    def test_refund_invoice_order_receipt(self):
        self.assertIn("Tax R-Invoice", self._get_refund_receipt_html(to_invoice=True))

    def test_product_long_press_india(self):
        """ Test the long press on product to open the product info """
        self.main_pos_config.company_id.country_id.vat_label = 'Should stay GST even after editing vat_label'

        self.env['product.product'].create({
            'name': 'Test Product',
            'list_price': 100,
            'taxes_id': self.tax_src.ids,
            'available_in_pos': True,
        })
        self.main_pos_config.with_user(self.pos_user).open_ui()
        self.start_pos_tour('test_product_long_press_india')
