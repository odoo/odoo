from num2words import num2words

from odoo.tests.common import BaseCase, TransactionCase


class TestNum2WordsTr(BaseCase):

    def test_ones_kept_in_compound_groups(self):
        for number, expected in [
            (101001, "yüzbirbinbir"),
            (101500, "yüzbirbinbeşyüz"),
            (111500, "yüzonbirbinbeşyüz"),
            (121500, "yüzyirmibirbinbeşyüz"),
            (301661, "üçyüzbirbinaltıyüzaltmışbir"),
            (1101500, "birmilyonyüzbirbinbeşyüz"),
            (1001000001, "birmilyarbirmilyonbir"),
            (81006738304, "seksenbirmilyaraltımilyonyediyüzotuzsekizbinüçyüzdört"),
            (-101500, "eksiyüzbirbinbeşyüz"),
            (101500.0, "yüzbirbinbeşyüz"),
            (101500.3, "yüzbirbinbeşyüzvirgülotuz"),
        ]:
            with self.subTest(number=number):
                self.assertEqual(num2words(number, lang="tr"), expected)

    def test_one_omitted_before_bare_thousand(self):
        for number, expected in [
            (1000, "bin"),
            (1001, "binbir"),
            (1500, "binbeşyüz"),
            (1001500, "birmilyonbinbeşyüz"),
            (-1000, "eksibin"),
        ]:
            with self.subTest(number=number):
                self.assertEqual(num2words(number, lang="tr"), expected)

    def test_unaffected_numbers(self):
        for number, expected in [
            (0, "sıfır"),
            (1, "bir"),
            (100, "yüz"),
            (101, "yüzbir"),
            (11000, "onbirbin"),
            (21460, "yirmibirbindörtyüzaltmış"),
            (101000, "yüzbirbin"),
            (120800, "yüzyirmibinsekizyüz"),
            (1000000, "birmilyon"),
            (2301439, "ikimilyonüçyüzbirbindörtyüzotuzdokuz"),
            (0.5, "sıfırvirgülelli"),
        ]:
            with self.subTest(number=number):
                self.assertEqual(num2words(number, lang="tr"), expected)


class TestNum2WordsTrAmountToText(TransactionCase):

    def test_amount_to_text(self):
        self.env['res.lang']._activate_lang('tr_TR')
        currency = self.env.ref('base.TRY').with_context(lang='tr_TR')

        for amount, expected in [
            (1000.00, "Bin "),
            (21460.00, "Yirmibirbindörtyüzaltmış "),
            (101500.00, "Yüzbirbinbeşyüz "),
            (121500.30, "Yüzyirmibirbinbeşyüz "),
        ]:
            with self.subTest(amount=amount):
                self.assertIn(expected, currency.amount_to_text(amount))
