# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.test_pos_report import TestPosReportCommon


@tagged('post_install', '-at_install')
class TestPosDiscountReport(TestPosReportCommon):

    def test_tax_totals_include_global_discount(self):
        chair = self.create_product('Chair', self.categ_basic, 100, tax_ids=self.tax.ids)
        discount_product = self.create_product('Global Discount', self.categ_basic, -10, tax_ids=self.tax.ids)
        # A separate shop keeps the orders of the common setup out of the totals.
        config = self.basic_config.copy({
            'name': 'Global discount shop',
            'module_pos_discount': True,
            'discount_product_id': discount_product.id,
        })
        config.open_ui()
        session = config.current_session_id
        # A 10% global discount on a chair of 100 with 10% tax, the customer pays 99.
        # The UI helper stores positive subtotals, so the discount line amounts are given as the POS sends them.
        order = self._create_report_order([
            (chair, 1),
            {'product': discount_product, 'quantity': 1, 'price_subtotal': -10, 'price_subtotal_incl': -11},
        ], session=session)
        self.assertEqual(order.amount_total, 99)

        session.close_session_from_ui()
        tax_lines = session.sale_move_ids.line_ids.filtered(lambda line: line.tax_line_id == self.tax)
        self.assertEqual(-sum(tax_lines.mapped('balance')), 9)

        # The report shows the same taxes as the accounting entry.
        sections = {s['section_id']: s['values'] for s in self._report_sections(session_id=session.id)}
        self.assertEqual(sections['taxes_sales'], {'tax_amount': 9, 'base_amount': 90, 'amount_total': 99})
        self.assertEqual(sections['global_discounts'], {'discount_count': 1, 'discount_amount': 11})
