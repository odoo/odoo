from odoo.exceptions import ValidationError

from odoo.addons.stock.tests.common import TestStockCommon


class TestBarcodeUniqueness(TestStockCommon):
    _test_user_groups = ()

    def test_barcode_uniqueness_across_models(self):
        """A barcode can't be used by records of different models of the same company.
        """
        records = [
            self.stock_location,
            self.picking_type_in,
            self.product_1,
            self.env['stock.package.type'].create({'name': 'Box'}),
            self.env['product.uom'].create({
                'product_id': self.product_2.id, 'uom_id': self.uom_dozen.id, 'barcode': 'PACKAGING',
            }),
        ]
        for record in records:
            record.barcode = f'BARCODE-{record._name}'
            for other_record in records:
                if other_record != record:
                    with self.subTest(model=record._name, other_model=other_record._name):
                        with self.assertRaises(ValidationError):
                            other_record.barcode = record.barcode

    def test_barcode_uniqueness_other_company(self):
        """A barcode can be used by records of other models of other companies, except packagings and package types.
        """
        self.product_1.write({'barcode': 'PRODUCT', 'company_id': self.company.id})
        self.stock_location.barcode = 'LOCATION'
        self.env['stock.package.type'].create({'name': 'Box', 'barcode': 'PACKAGE-TYPE', 'company_id': self.company.id})
        self.env['product.uom'].create({'product_id': self.product_2.id, 'uom_id': self.uom_dozen.id, 'barcode': 'PACKAGING'})

        company_b = self.env['res.company'].create({'name': 'Company B'})
        env_b = self.env(context={**self.env.context, 'allowed_company_ids': company_b.ids})
        location_b = env_b['stock.warehouse'].search([('company_id', '=', company_b.id)], limit=1).lot_stock_id
        location_b.barcode = 'PRODUCT'
        with self.assertRaises(ValidationError):
            self.product_1.product_tmpl_id.company_id = company_b
        for barcode in ('PACKAGE-TYPE', 'PACKAGING'):
            with self.subTest(barcode=barcode), self.assertRaises(ValidationError):
                location_b.barcode = barcode
        with self.assertRaises(ValidationError):
            env_b['stock.package.type'].create({'name': 'Pallet', 'barcode': 'LOCATION'})
        with self.assertRaises(ValidationError):
            env_b['product.uom'].create({'product_id': self.product_2.id, 'uom_id': self.uom_dozen.id, 'barcode': 'LOCATION'})
