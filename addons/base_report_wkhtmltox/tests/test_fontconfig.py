# Part of Odoo. See LICENSE file for full copyright and licensing details.
import os

from lxml import etree

from odoo.tests.common import BaseCase
from odoo.tools import file_path


class TestFontconfig(BaseCase):

    def test_bundled_font_families_are_rejected(self):
        """Every font family shipped by Odoo must be listed in data/fonts.conf."""
        conf = etree.parse(file_path('base_report_wkhtmltox/data/fonts.conf'))
        rejected = set(conf.xpath('//rejectfont/pattern/patelt[@name="family"]/string/text()'))
        google_fonts_dir = file_path('web/static/fonts/google')
        shipped = {
            entry.name.replace('_', ' ')
            for entry in os.scandir(google_fonts_dir)
            if entry.is_dir()
        } | {'Lato'}
        self.assertLessEqual(shipped, rejected, "missing font families in base_report_wkhtmltox/data/fonts.conf")
