from datetime import datetime
from unittest.mock import patch

from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestMySettings(TransactionCase):

    def test_save_website_settings(self):
        website = self.env['website'].create({'name': 'Test Website'})

        def save_settings(date):
            with patch.object(self.env.cr, 'now', lambda: date):
                form = Form(self.env['res.config.settings'])
                form.website_id = website
                form.save()
        save_settings(datetime(2026, 12, 24))
        date_before = website.write_date
        save_settings(datetime(2026, 12, 25))
        self.assertEqual(website.write_date, date_before)
