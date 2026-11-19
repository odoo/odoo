# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests import Form, tagged
from odoo.addons.point_of_sale.tests.common import TestPoSCommon


@tagged('post_install', '-at_install')
class TestPosPrinter(TestPoSCommon):

    def setUp(self):
        super().setUp()
        self.config = self.basic_config

    def _create_printer(self, use_type):
        return self.env['pos.printer'].create({
            'name': 'Printer',
            'printer_ip': '127.0.0.1',
            'use_type': use_type,
            'pos_config_ids': [Command.set(self.config.ids)],
        })

    def test_printer_config_link_follows_use_type(self):
        receipt_printer = self._create_printer('receipt')
        self.assertIn(receipt_printer, self.config.receipt_printer_ids)
        self.assertNotIn(receipt_printer, self.config.preparation_printer_ids)
        self.assertEqual(receipt_printer.pos_config_ids, self.config)

        preparation_printer = self._create_printer('preparation')
        self.assertIn(preparation_printer, self.config.preparation_printer_ids)
        self.assertNotIn(preparation_printer, self.config.receipt_printer_ids)
        self.assertEqual(preparation_printer.pos_config_ids, self.config)

        # Changing the type alone moves the link to the matching relation
        receipt_printer.use_type = 'preparation'
        self.assertIn(receipt_printer, self.config.preparation_printer_ids)
        self.assertNotIn(receipt_printer, self.config.receipt_printer_ids)
        self.assertEqual(receipt_printer.pos_config_ids, self.config)

        preparation_printer.write({'use_type': 'receipt', 'pos_config_ids': [Command.clear()]})
        self.assertNotIn(preparation_printer, self.config.preparation_printer_ids)
        self.assertNotIn(preparation_printer, self.config.receipt_printer_ids)
        self.assertFalse(preparation_printer.pos_config_ids)

    def test_printer_form_type_switch_keeps_configs(self):
        printer_form = Form(self.env['pos.printer'].with_context(
            default_use_type='receipt',
            default_pos_config_ids=self.config.ids,
        ))
        printer_form.name = 'Printer'
        printer_form.printer_ip = '127.0.0.1'
        self.assertEqual(printer_form.pos_config_ids[:], self.config)
        printer_form.use_type = 'preparation'
        self.assertEqual(printer_form.pos_config_ids[:], self.config)
        printer_form.product_categories_ids.add(self.env['pos.category'].create({'name': 'Food'}))
        printer = printer_form.save()

        self.assertIn(printer, self.config.preparation_printer_ids)
        self.assertNotIn(printer, self.config.receipt_printer_ids)
