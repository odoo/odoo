import datetime as dt

from odoo.tests import tagged, common


@tagged('at_install', '-post_install')
class TestQwebFieldTime(common.TransactionCase):
    def value_to_html(self, value, options=None):
        options = options or {}
        return self.env['ir.qweb.field.time'].value_to_html(value, options)

    def test_time_value_to_html(self):
        default_fmt = {'format': 'h:mm a'}
        self.assertEqual(
            self.value_to_html(0, default_fmt),
            "12:00 AM"
        )

        self.assertEqual(
            self.value_to_html(11.75, default_fmt),
            "11:45 AM"
        )

        self.assertEqual(
            self.value_to_html(12, default_fmt),
            "12:00 PM"
        )

        self.assertEqual(
            self.value_to_html(14.25, default_fmt),
            "2:15 PM"
        )

        self.assertEqual(
            self.value_to_html(15.1, {'format': 'HH:mm:SS'}),
            "15:06:00"
        )

        # Only positive values can be used
        with self.assertRaises(ValueError):
            self.value_to_html(-6.5)

        # Only values inferior to 24 can be used
        with self.assertRaises(ValueError):
            self.value_to_html(24)


@tagged('at_install', '-post_install')
class TestQwebFieldInteger(common.TransactionCase):
    def value_to_html(self, value, options=None):
        options = options or {}
        return self.env['ir.qweb.field.integer'].value_to_html(value, options)

    def test_integer_value_to_html(self):
        self.assertEqual(self.value_to_html(1000), "1,000")
        self.assertEqual(self.value_to_html(1000000, {'format_decimalized_number': True}), "1M")
        self.assertEqual(
            self.value_to_html(125125, {'format_decimalized_number': True, 'precision_digits': 3}),
            "125.125k"
        )

    def test_integer_value_to_html_numbering(self):
        self.env['res.lang']._activate_lang('ar_SY')
        qweb_int = self.env['ir.qweb.field.integer'].with_context(lang='ar_SY')
        self.assertEqual(qweb_int.value_to_html(1000, {}), "١,٠٠٠")
        self.assertEqual(qweb_int.value_to_html(1000000, {'format_decimalized_number': True}), "١M")
        self.assertEqual(
            qweb_int.value_to_html(125125, {'format_decimalized_number': True, 'precision_digits': 3}),
            "١٢٥.١٢٥k",
        )


@tagged('at_install', '-post_install')
class TestQwebFieldFloatConverter(common.TransactionCase):
    def value_to_html(self, value, options=None):
        options = options or {}
        return self.env['ir.qweb.field.float'].value_to_html(value, options)

    def test_float_value_to_html_no_precision(self):
        self.assertEqual(self.value_to_html(3), '3')
        self.assertEqual(self.value_to_html(3.1), '3.1')
        self.assertEqual(self.value_to_html(3.1231239), '3.123124')

    def test_float_value_to_html_with_precision(self):
        options = {'precision': 3}
        self.assertEqual(self.value_to_html(3, options), '3')
        self.assertEqual(self.value_to_html(3.1, options), '3.1')
        self.assertEqual(self.value_to_html(3.123, options), '3.123')
        self.assertEqual(self.value_to_html(3.1239, options), '3.124')

    def test_float_value_to_html_with_min_precision(self):
        options = {'min_precision': 3}
        self.assertEqual(self.value_to_html(0, options), '0.000')
        self.assertEqual(self.value_to_html(3, options), '3.000')
        self.assertEqual(self.value_to_html(3.1, options), '3.100')
        self.assertEqual(self.value_to_html(3.123, options), '3.123')
        self.assertEqual(self.value_to_html(3.1239, options), '3.1239')
        self.assertEqual(self.value_to_html(3.1231239, options), '3.123124')
        self.assertEqual(self.value_to_html(528000000.0, options), '528,000,000.000')
        self.assertEqual(self.value_to_html(1234567890.1234567890, options), '1,234,567,890.1235')
        options = {'min_precision': 0}
        self.assertEqual(self.value_to_html(0, options), '0')
        self.assertEqual(self.value_to_html(3, options), '3')
        self.assertEqual(self.value_to_html(3.1, options), '3.1')
        self.assertEqual(self.value_to_html(3.123, options), '3.123')

    def test_float_value_to_html_with_precision_and_min_precision(self):
        options = {'min_precision': 3, 'precision': 4}
        self.assertEqual(self.value_to_html(3, options), '3.000')
        self.assertEqual(self.value_to_html(3.1, options), '3.100')
        self.assertEqual(self.value_to_html(3.123, options), '3.123')
        self.assertEqual(self.value_to_html(3.1239, options), '3.1239')
        self.assertEqual(self.value_to_html(3.12349, options), '3.1235')
        options = {'min_precision': 0, 'precision': 4}
        self.assertEqual(self.value_to_html(3, options), '3')
        self.assertEqual(self.value_to_html(3.1, options), '3.1')
        self.assertEqual(self.value_to_html(3.123, options), '3.123')
        self.assertEqual(self.value_to_html(3.1239, options), '3.1239')
        self.assertEqual(self.value_to_html(3.12349, options), '3.1235')


@tagged('at_install', '-post_install')
class TestQwebFieldContact(common.TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({
            'name': 'Wood Corner',
            'email': 'wood.corner26@example.com',
            'phone': '(623)-853-7197',
            'website': 'http://www.wood-corner.com',
        })

    def test_value_to_html_with_website_and_phone(self):
        Contact = self.env["ir.qweb.field.contact"]
        result = Contact.value_to_html(self.partner, {"fields": ["phone", "website"]})
        self.assertIn('itemprop="website"', result)
        self.assertIn(self.partner.website, result)
        self.assertIn('itemprop="telephone"', result)
        self.assertIn(self.partner.phone, result)
        self.assertNotIn('itemprop="email"', result)

    def test_value_to_html_without_phone(self):
        Contact = self.env["ir.qweb.field.contact"]
        result = Contact.value_to_html(self.partner, {"fields": ["name", "website"]})
        self.assertIn('itemprop="website"', result)
        self.assertIn(self.partner.website, result)
        self.assertNotIn(self.partner.phone, result)
        self.assertIn('itemprop="telephone"', result, "Empty telephone itemprop should be added to prevent issue with iOS Safari")


@tagged('at_install', '-post_install')
class TestQwebFieldOne2Many(common.TransactionCase):
    def value_to_html(self, value, options=None):
        options = options or {}
        return self.env['ir.qweb.field.one2many'].value_to_html(value, options)

    def test_one2many_empty(self):
        partner = self.env['res.partner'].create({'name': 'Test Parent'})
        self.assertFalse(self.value_to_html(partner.child_ids))

    def test_one2many_with_values(self):
        parent = self.env['res.partner'].create({'name': 'Parent'})
        self.env['res.partner'].create({'name': 'Child', 'parent_id': parent.id})
        self.assertEqual(self.value_to_html(parent.child_ids), "Parent, Child")


@tagged('at_install', '-post_install')
class TestQwebFieldMany2Many(common.TransactionCase):
    def value_to_html(self, value, options=None):
        options = options or {}
        return self.env['ir.qweb.field.many2many'].value_to_html(value, options)

    def test_many2many_empty(self):
        user = self.env['res.users'].create({'name': 'UserTest', 'login': 'usertest@example.com', 'group_ids': None})
        self.assertFalse(self.value_to_html(user.group_ids))

    def test_many2many_with_values(self):
        # remove group_multi_currency, auto-granted since 2+ currencies are active
        group_user = self.env.ref('base.group_user')
        group_mc = self.env.ref('base.group_multi_currency')
        group_user.sudo()._remove_group(group_mc)

        user = self.env['res.users'].create({
            'name': 'User2',
            'login': 'user2@example.com',
        })
        self.assertEqual(
            self.value_to_html(user.all_group_ids[:2].sorted()),
            'Role / User, Technical Features',
        )


@tagged('at_install', '-post_install')
class TestQwebFieldMany2One(common.TransactionCase):
    def value_to_html(self, value, options=None):
        options = options or {}
        return self.env['ir.qweb.field.many2one'].value_to_html(value, options)

    def test_many2one_empty(self):
        partner = self.env['res.partner'].create({'name': 'Lonely'})
        self.assertFalse(self.value_to_html(partner.parent_id))

    def test_many2one_with_value(self):
        parent = self.env['res.partner'].create({'name': 'BigBoss'})
        child = self.env['res.partner'].create({'name': 'Minion', 'parent_id': parent.id})
        self.assertEqual(self.value_to_html(child.parent_id), 'BigBoss')


@tagged('at_install', '-post_install')
class TestQwebFieldText(common.TransactionCase):

    def test_attributes_include_dir_auto(self):
        """Verify that the text widget injects dir="auto" on rendered elements."""
        partner = self.env['res.partner'].create({'name': 'Test', 'comment': 'Test comment'})
        attrs = self.env['ir.qweb.field.text'].attributes(partner, 'comment', {'inherit_branding': False, 'translate': False})
        self.assertEqual(attrs['dir'], 'auto')

    def test_monetary_field_render_without_currency_fields(self):
        converter = self.env['ir.qweb.field.monetary']
        company_currency = self.env.company.currency_id

        html_default = converter.value_to_html(123.45, {})
        self.assertIn('123.45', html_default)
        self.assertIn(company_currency.symbol, html_default)

        html_false = converter.value_to_html(99.95, {'display_currency': False})
        self.assertIn('99.95', html_false)
        self.assertIn(company_currency.symbol, html_false)

        html_empty_rec = converter.value_to_html(123.45, {'display_currency': self.env['res.currency']})
        self.assertIn('123.45', html_empty_rec)
        self.assertIn(company_currency.symbol, html_empty_rec)


@tagged('at_install', '-post_install')
class TestQwebFieldDateTimeNumbering(common.TransactionCase):
    def test_date_time_duration_numbering(self):
        self.env.ref('base.lang_en').numbering = 'arab'
        env = self.env(context={'lang': 'en_US', 'tz': 'UTC'})

        d = dt.date(2026, 12, 8)
        dt_value = dt.datetime(2026, 12, 8, 14, 30, 5)

        qweb_date = env['ir.qweb.field.date']
        self.assertEqual(qweb_date.value_to_html(d, {}), '١٢/٠٨/٢٠٢٦')
        self.assertEqual(qweb_date.value_to_html(d, {'format': 'd MMMM yyyy'}), '٨ December ٢٠٢٦')

        qweb_dt = env['ir.qweb.field.datetime']
        self.assertEqual(qweb_dt.value_to_html(dt_value, {'date_only': True}), '١٢/٠٨/٢٠٢٦')
        self.assertEqual(qweb_dt.value_to_html(dt_value, {'time_only': True, 'hide_seconds': True}), '٠٢:٣٠ PM')
        self.assertEqual(qweb_dt.value_to_html(dt_value, {}), '١٢/٠٨/٢٠٢٦ ٠٢:٣٠:٠٥ PM')

        qweb_time = env['ir.qweb.field.time']
        self.assertEqual(qweb_time.value_to_html(14.25, {'format': 'h:mm a'}), '٢:١٥ PM')

        qweb_float_time = env['ir.qweb.field.float_time']
        self.assertEqual(qweb_float_time.value_to_html(1.5, {}), '٠١:٣٠')

        qweb_duration = env['ir.qweb.field.duration']
        self.assertEqual(qweb_duration.value_to_html(3665, {'digital': True}), '٠١:٠١:٠٥')
        self.assertEqual(
            qweb_duration.value_to_html(3660, {'unit': 'second', 'round': 'minute'}),
            '١ hour ١ minute',
        )

        qweb_relative = env['ir.qweb.field.relative']
        self.assertEqual(
            qweb_relative.value_to_html(
                dt.datetime(2026, 12, 8, 12, 0, 0),
                {'now': '2026-12-08 10:00:00'},
            ),
            'in ٢ hours',
        )
