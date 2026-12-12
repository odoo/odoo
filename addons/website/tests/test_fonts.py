import re
import unittest
from unittest.mock import Mock, patch

import odoo.tests
from odoo.tools.config import config

from odoo.addons.base.models.ir_qweb import IrQweb


@odoo.tests.common.tagged('post_install', '-at_install')
class TestWebsiteFontUrls(odoo.tests.HttpCase):
    """
    Tests for `website._get_font_urls` and the `website.font_links` template.

    The fonts used by a website are extracted from a dedicated bundle and emitted
    as `<link rel="stylesheet">`tags in the page `<head>`.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env['website'].browse(cls.env.ref('base.default_website').id)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _get_font_urls(self, website=None):
        website = website or self.website
        return website.with_context(website_id=website.id)._get_font_urls()

    def _set_fonts(self, values, website=None):
        website = website or self.website
        self.env['website.assets'].with_context(website_id=website.id).make_scss_customization(
            '/website/static/src/scss/options/user_values.scss', values)

    def _create_font_attachment(self, font_name):
        return self.env['ir.attachment'].create({
            'name': f'{font_name} (google-font)',
            'type': 'binary',
            'mimetype': 'text/css',
            'raw': b'/* test font css */',
            'public': True,
        })

    # ------------------------------------------------------------------
    # Google fonts
    # ------------------------------------------------------------------

    def test_default_google_fonts(self):
        # The default website uses 'Inter' for the body and 'Inter Tight' for
        # the headings. Each of them should be exported once, as a Google
        # Fonts URL.
        urls = self._get_font_urls()
        self.assertEqual(len(urls), 2, urls)
        self.assertTrue(
            urls[0].startswith('https://fonts.googleapis.com/css?family=Inter:100,100i'),
            urls[0],
        )
        self.assertTrue(
            urls[1].startswith('https://fonts.googleapis.com/css?family=Inter+Tight:100,100i'),
            urls[1],
        )
        for url in urls:
            self.assertTrue(url.endswith('&display=swap&subset=latin,latin-ext,vietnamese'), url)

    def test_same_google_font_for_several_aliases_is_deduplicated(self):
        self._set_fonts({'font': "'Roboto'", 'headings-font': "'Roboto'"})
        urls = self._get_font_urls()
        self.assertEqual(len(urls), 1, urls)
        self.assertIn('family=Roboto:100,100i', urls[0])

    def test_user_added_google_font(self):
        # Fonts added with the "add font" dialog are stored in the
        # 'google-fonts' option.
        self._set_fonts({
            'font': "'Lobster'",
            'headings-font': "'SYSTEM_FONTS'",
            'google-fonts': "('Lobster',)",
        })
        urls = self._get_font_urls()
        self.assertEqual(len(urls), 1, urls)
        self.assertIn('family=Lobster:100,100i', urls[0])

    # ------------------------------------------------------------------
    # Local fonts
    # ------------------------------------------------------------------

    def test_google_font_served_locally(self):
        attachment = self._create_font_attachment('Roboto')
        self._set_fonts({
            'font': "'Roboto'",
            'headings-font': "'Roboto'",
            'google-local-fonts': f"('Roboto': {attachment.id})",
        })
        self.assertEqual(
            self._get_font_urls(),
            # Font definitions are deduplicated
            [f'/web/content/{attachment.id}/google-font-Roboto?unique={attachment.checksum}'],
        )

    def test_google_font_made_local_stores_each_file_once(self):
        # A variable font lists the same file for every weight: download and
        # store it once, else browsers fetch the same file once per weight.
        # Like Montserrat: 5 subsets x 2 styles x 9 weights = 90 src, 10 files.
        font_faces = ''.join(
            f"/* {subset} */\n@font-face {{\n  font-family: 'Montserrat';\n"
            f"  font-style: {style};\n  font-weight: {weight};\n"
            f"  src: url(https://fonts.gstatic.com/s/montserrat/v31/{subset}-{style}.woff2) format('woff2');\n}}\n"
            for style in ('normal', 'italic')
            for weight in range(100, 1000, 100)
            for subset in ('cyrillic-ext', 'cyrillic', 'vietnamese', 'latin-ext', 'latin')
        )
        requested = []

        def fake_get(url, **kwargs):
            requested.append(url)
            return Mock(content=font_faces.encode() if 'fonts.googleapis.com' in url else url.encode())

        with patch('requests.Session.get', side_effect=fake_get):
            self._set_fonts({'google-local-fonts': "('Montserrat': '')"})

        css = self.env['ir.attachment'].search([('name', '=', 'Montserrat (google-font)')])
        files = self.env['ir.attachment'].search([('original_id', '=', css.id)])
        src_ids = re.findall(r'/web/content/(\d+)/', css.raw.decode())
        self.assertEqual(len(src_ids), 90)
        self.assertEqual(len(files), 10)
        self.assertEqual(len(requested), 11)  # 1 request for the CSS, 10 for the font files
        self.assertEqual(set(src_ids), {str(file_id) for file_id in files.ids})

    def test_no_remote_font_returns_no_url(self):
        # SYSTEM_FONTS has no URL and no attachment: nothing to export.
        self._set_fonts({'font': "'SYSTEM_FONTS'", 'headings-font': "'SYSTEM_FONTS'"})
        self.assertEqual(self._get_font_urls(), [])

    # ------------------------------------------------------------------
    # Multi-website and caching
    # ------------------------------------------------------------------

    def test_multi_website_isolation(self):
        website_2 = self.env['website'].create({'name': 'Website 2'})
        self._set_fonts({'font': "'Roboto'", 'headings-font': "'SYSTEM_FONTS'"})
        urls_1 = self._get_font_urls()
        urls_2 = self._get_font_urls(website_2)
        self.assertEqual(len(urls_1), 1, urls_1)
        self.assertIn('family=Roboto:100,100i', urls_1[0])
        self.assertNotEqual(urls_1, urls_2)
        self.assertTrue(any('family=Inter:' in url for url in urls_2), urls_2)

    @unittest.skipIf('xml' in config['dev_mode'], "The assets cache is disabled in dev mode")
    def test_font_urls_are_cached(self):
        # `_get_font_urls` is cached: the bundle should only be compiled once
        # for repeated calls on the same website.
        original = IrQweb._get_asset_bundle
        calls = []

        def _patched_get_asset_bundle(self, *args, **kwargs):
            calls.append(1)
            return original(self, *args, **kwargs)

        with patch.object(IrQweb, '_get_asset_bundle', _patched_get_asset_bundle):
            urls_1 = self._get_font_urls()
            urls_2 = self._get_font_urls()
        self.assertEqual(len(calls), 1)
        self.assertEqual(urls_1, urls_2)

    @unittest.skipIf('xml' in config['dev_mode'], "The assets cache is disabled in dev mode")
    def test_local_font_urls_are_cached(self):
        # `_get_font_urls` is called on every page render: once the cache is
        # warm, it must not query the database, even for local fonts.
        attachment = self._create_font_attachment('Roboto')
        self._set_fonts({
            'font': "'Roboto'",
            'headings-font': "'SYSTEM_FONTS'",
            'google-local-fonts': f"('Roboto': {attachment.id})",
        })
        urls = self._get_font_urls()
        # Each request starts with an empty record cache.
        self.env.invalidate_all()
        with self.assertQueryCount(0):
            self.assertEqual(self._get_font_urls(), urls)

    def test_font_urls_cache_invalidated_on_change(self):
        urls = self._get_font_urls()
        self.assertTrue(any('family=Inter:' in url for url in urls), urls)
        # Customizing the fonts must invalidate the assets cache.
        self._set_fonts({'font': "'Roboto'", 'headings-font': "'SYSTEM_FONTS'"})
        urls = self._get_font_urls()
        self.assertEqual(len(urls), 1, urls)
        self.assertIn('family=Roboto:100,100i', urls[0])

    # ------------------------------------------------------------------
    # Rendered pages
    # ------------------------------------------------------------------

    def test_page_head_contains_font_links(self):
        self._set_fonts({'font': "'Roboto'", 'headings-font': "'Roboto'"})
        self._get_font_urls()
        page = self.url_open('/').text
        self.assertIn('<link rel="preconnect" href="https://fonts.googleapis.com"/>', page)
        font_links = [
            tag for tag in re.findall(r'<link\b[^>]*>', page)
            if 'fonts.googleapis.com/css?family=' in tag
        ]
        self.assertEqual(len(font_links), 1, "One <link> per distinct font is expected")
        self.assertIn('rel="stylesheet"', font_links[0])
        self.assertIn('family=Roboto:100,100i', font_links[0])

    def test_page_head_with_google_served_fonts_contains_preconnect_links(self):
        self._set_fonts({'font': "'Roboto'", 'headings-font': "'Roboto'"})
        self._get_font_urls()
        page = self.url_open('/').text
        self.assertIn('<link rel="preconnect" href="https://fonts.googleapis.com"/>', page)
        self.assertIn('<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin=""/>', page)

    def test_page_head_with_locally_served_fonts_does_not_contain_preconnect_links(self):
        attachment = self._create_font_attachment('Roboto')
        self._set_fonts({
            'font': "'Roboto'",
            'headings-font': "'SYSTEM_FONTS'",
            'google-local-fonts': f"('Roboto': {attachment.id})",
        })
        self._get_font_urls()
        page = self.url_open('/').text
        self.assertNotIn('<link rel="preconnect" href="https://fonts.googleapis.com"/>', page)
        self.assertNotIn('<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin=""/>', page)

    def test_page_head_preloads_local_font_file(self):
        # Only the file the headings render with is preloaded: normal style,
        # latin unicode range, and the closest weight to the headings' (500).
        latin = 'U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD'
        font_faces = ''.join(
            f"/* {comment} */\n@font-face {{\n  font-family: 'Arvo';\n"
            f"  font-style: {style};\n  font-weight: {weight};\n"
            f"  src: url(https://fonts.gstatic.com/s/arvo/v23/{file}.woff2) format('woff2');\n"
            f"  unicode-range: {unicode_range};\n}}\n"
            for comment, style, weight, file, unicode_range in (
                ('wrong font style', 'italic', 400, 'italic', latin),
                ('wrong unicode range', 'normal', 400, 'other-range', 'U+FFFF'),
                ('the one we want', 'normal', 400, 'the-one', latin),
                ('wrong font weight', 'normal', 700, 'bold', latin),
            )
        )

        def fake_get(url, **kwargs):
            return Mock(content=font_faces.encode() if 'fonts.googleapis.com' in url else url.encode())

        with patch('requests.Session.get', side_effect=fake_get):
            self._set_fonts({
                'headings-font': "'Arvo'",
                'google-local-fonts': "('Arvo': '')",
            })

        font_file = self.env['ir.attachment'].search([('name', '=', 'google-font-s-arvo-v23-the-one.woff2')])
        page = self.url_open('/').text
        preload_links = [
            tag for tag in re.findall(r'<link\b[^>]*>', page)
            if 'rel="preload"' in tag and '/web/content/' in tag
        ]
        self.assertEqual(preload_links, [
            ('<link rel="preload" as="font" crossorigin="" '
            f'href="/web/content/{font_file.id}/s-arvo-v23-the-one.woff2?unique={font_file.checksum}" '
            'type="font/woff2"/>'),
        ])


@odoo.tests.common.tagged('post_install', '-at_install')
class TestWebsiteIconFont(odoo.tests.HttpCase):
    """
    Tests for `website._get_icon_font_family` and the
    `website.icons_fonts_preload` template.

    Only the icon font the website renders with is preloaded, the other Material
    Symbols variants are never fetched by the visitor's browser.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env['website'].browse(cls.env.ref('base.default_website').id)

    def _set_icon_font(self, value):
        self.env['website.assets'].with_context(website_id=self.website.id).make_scss_customization(
            '/website/static/src/scss/options/user_values.scss', {'icon-font-family': value})

    def _preloaded_icon_fonts(self):
        head = self.url_open('/').text.partition('</head>')[0]
        return re.findall(r'web\.(material_symbols_\w+)\.min\.woff2', head)

    def _get_icon_font_family(self):
        return self.website.with_context(website_id=self.website.id)._get_icon_font_family()

    def test_default_website_preloads_the_outlined_font(self):
        self.assertFalse(self._get_icon_font_family())
        self.assertEqual(self._preloaded_icon_fonts(), ['material_symbols_outlined'])

    def test_website_preloads_the_selected_font_only(self):
        for variant in ('Rounded', 'Sharp'):
            with self.subTest(variant=variant):
                self._set_icon_font(f"'Material Symbols {variant}'")
                self.assertEqual(self._get_icon_font_family(), f'Material Symbols {variant}')
                self.assertEqual(
                    self._preloaded_icon_fonts(),
                    [f'material_symbols_{variant.lower()}'],
                )
