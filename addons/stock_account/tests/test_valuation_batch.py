# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime

from freezegun import freeze_time

from odoo.addons.stock_account.tests.common import TestStockValuationCommon


class TestValuationBatch(TestStockValuationCommon):
    """ The valuation must be the same for products valued together or one by one. """

    _test_user_groups = (
        'stock.group_stock_manager',
        'product.group_product_manager',
        'account.group_account_invoice',
        'account.group_account_readonly',
    )

    def _create_products(self, category, count=1, **vals):
        return self.env['product.product'].create([{
            **self.product_common_vals,
            'name': f'{category.name} {index}',
            'categ_id': category.id,
            **vals,
        } for index in range(count)])

    def _create_lot_product(self, category):
        product = self._create_products(category, lot_valuated=True, tracking='lot')
        return product, self.env['stock.lot'].create([
            {'name': name, 'product_id': product.id} for name in ('lot1', 'lot2')
        ])

    def _assert_values(self, records, expected, **context):
        """ Check the values together, one by one, and in the reverse order. """
        records = records.with_context(**context)
        for batch in (records, records[::-1], *records):
            self.env.invalidate_all()
            self.assertEqual(
                {record: record.total_value for record in batch},
                {record: expected[record] for record in batch},
            )

    def test_batch_products(self):
        products = self._create_products(self.category_avco, 2) + self._create_products(self.category_fifo, 2)
        avco, avco_oversold, fifo, fifo_oversold = products
        with freeze_time('2026-01-01'):
            for product in (avco, fifo):
                self._make_in_move(product, 10, 10)
            for product in (avco_oversold, fifo_oversold):
                self._make_in_move(product, 2, 10)
        with freeze_time('2026-01-02'):
            for product in (avco, fifo):
                self._make_out_move(product, 4)
            for product in (avco_oversold, fifo_oversold):
                self._make_out_move(product, 5)
        with freeze_time('2026-01-03'):
            for product in (avco, fifo):
                self._make_in_move(product, 4, 20)
            for product in (avco_oversold, fifo_oversold):
                self._make_in_move(product, 5, 12)

        self._assert_values(
            products, {avco: 60, avco_oversold: -30, fifo: 60, fifo_oversold: -30},
            to_date='2026-01-02 12:00:00',
        )
        self._assert_values(products, {avco: 140, avco_oversold: 24, fifo: 140, fifo_oversold: 24})

        remaining_moves = products._get_remaining_moves()
        self.assertEqual([list(remaining_moves[product].values()) for product in products], [[6, 4], [2], [6, 4], [2]])

    def test_batch_lots(self):
        avco, avco_lots = self._create_lot_product(self.category_avco)
        fifo, fifo_lots = self._create_lot_product(self.category_fifo)
        for product, lots in ((avco, avco_lots), (fifo, fifo_lots)):
            with freeze_time('2026-01-01'):
                self._make_in_move(product, 10, 10, lot_ids=lots)
            with freeze_time('2026-01-02'):
                self._make_out_move(product, 4, lot_ids=lots)
            with freeze_time('2026-01-03'):
                self._make_in_move(product, 4, 20, lot_ids=lots[0])

        lots = avco_lots + fifo_lots
        self._assert_values(lots, dict.fromkeys(lots, 30), to_date='2026-01-02 12:00:00')
        self._assert_values(lots, dict(zip(lots, [110, 30, 110, 30])))
        self._assert_values(avco + fifo, {avco: 60, fifo: 60}, to_date='2026-01-02 12:00:00')
        self._assert_values(avco + fifo, {avco: 140, fifo: 140})

    def test_batch_manual_cost(self):
        """ The products start from their own last manual cost. """
        products = self._create_products(self.category_avco, 2)
        with freeze_time('2026-01-01'):
            for product in products:
                self._make_in_move(product, 10, 10)
        with freeze_time('2026-01-02'):
            products[0].standard_price = 15
        with freeze_time('2026-01-03'):
            for product in products:
                self._make_in_move(product, 10, 25)
        self._assert_values(products, dict(zip(products, [400, 350])), to_date='2026-01-04')

    def test_batch_correction(self):
        """ Correct the outgoing moves of several products, with several lots on a move. """
        avco, fifo = self._create_products(self.category_avco) + self._create_products(self.category_fifo)
        avco_lot, avco_lots = self._create_lot_product(self.category_avco)
        fifo_lot, fifo_lots = self._create_lot_product(self.category_fifo)
        in_moves = out_moves = self.env['stock.move']
        for product, kwargs in (
            (avco, {}), (fifo, {}), (avco_lot, {'lot_ids': avco_lots}), (fifo_lot, {'lot_ids': fifo_lots}),
        ):
            with freeze_time('2026-01-01'):
                in_moves += self._make_in_move(product, 10, 10, **kwargs)
            with freeze_time('2026-01-02'):
                out_moves += self._make_out_move(product, 4, **kwargs)
        self.assertEqual(out_moves.mapped('value'), [-40] * 4)

        in_moves.value = 200
        changed_moves = in_moves.product_id._correct_inventory_valuation(datetime.min)
        self.assertEqual(changed_moves, out_moves)
        self.assertEqual(out_moves.mapped('value'), [-80] * 4)

    def test_batch_query_count(self):
        """ The number of queries doesn't depend on the number of products or lots. """
        for category in (self.category_avco, self.category_fifo):
            products = self._create_products(category, 6)
            lot_products = self.env['product.product']
            with freeze_time('2026-01-01'):
                for product in products:
                    self._make_in_move(product, 10, 10)
                for __ in range(6):
                    product, lots = self._create_lot_product(category)
                    self._make_in_move(product, 10, 10, lot_ids=lots)
                    lot_products += product

            for records in (products, lot_products):
                counts = []
                for ids in (records.ids[:2], records.ids[:2], records.ids):  # the first one warms up the caches
                    self.env.invalidate_all()
                    count = self.cr.sql_log_count
                    records.browse(ids).with_context(to_date='2026-01-02').mapped('total_value')
                    counts.append(self.cr.sql_log_count - count)
                self.assertEqual(counts[1], counts[2], f'{category.name}: {counts}')
