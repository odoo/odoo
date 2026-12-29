from odoo.tests import common

from odoo.addons.website.tools import add_seo_rels_to_links, text_from_html


class TestWebsiteSeoRels(common.TransactionCase):
    def test_do_not_modify_html_without_links(self):
        html = "<p>Hello world</p>"

        result = add_seo_rels_to_links(html)

        self.assertEqual(result, html)

    def test_do_not_modify_plain_text(self):
        html = "There aren't any tags here."

        result = add_seo_rels_to_links(html)

        self.assertEqual(result, html)

    def test_add_ugc_no_follow_to_link(self):
        html = '<p>Check <a href="https://example.com">this</a> out</p>'

        result = add_seo_rels_to_links(html)

        self.assertEqual(
            result,
            '<p>Check <a href="https://example.com" rel="nofollow noopener noreferrer ugc">this</a> out</p>',
        )

    def test_add_ugc_no_follow_to_links_existing_rel(self):
        html = '<a href="https://example.com" rel="noreferrer">link</a>'

        result = add_seo_rels_to_links(html)

        self.assertEqual(
            result,
            '<a href="https://example.com" rel="nofollow noopener noreferrer ugc">link</a>',
        )

    def test_add_ugc_no_follow_to_links_multiple_links(self):
        html = (
            '<p><a href="https://a.com">A</a></p>'
            '<p><a href="https://b.com" rel="nofollow">B</a></p>'
            '<p><a href="https://c.com">C</a></p>'
        )

        result = add_seo_rels_to_links(html)

        self.assertEqual(result.count("ugc"), 3)
        self.assertEqual(result.count("nofollow"), 3)

    def test_does_not_remove_plain_text(self):
        html = 'Hello <a href="https://odoo.com">link</a> bye'

        result = add_seo_rels_to_links(html)

        self.assertEqual(
            result,
            'Hello <a href="https://odoo.com" rel="nofollow noopener noreferrer ugc">link</a> bye',
        )

    def test_do_not_modify_relative_links(self):
        html = '<p><a href="/shop">Shop</a> <a href="#top">Top</a> <a href="?page=2">Next</a></p>'

        result = add_seo_rels_to_links(html, "https://www.my-website.com")

        self.assertEqual(result, html)

    def test_do_not_modify_links_to_current_website(self):
        html = (
            '<p><a href="https://www.my-website.com/shop">A</a></p>'
            '<p><a href="https://my-website.com/blog">B</a></p>'
            '<p><a href="https://MY-WEBSITE.COM/event">C</a></p>'
            '<p><a href="//my-website.com/forum">D</a></p>'
        )

        result = add_seo_rels_to_links(html, "https://www.my-website.com")

        self.assertEqual(result, html)

    def test_add_ugc_no_follow_to_links_disguised_as_relative(self):
        html = (
            '<p><a href="///other-website.com/page">A</a></p>'
            '<p><a href="/\\other-website.com">B</a></p>'
            '<p><a href=" //other-website.com">C</a></p>'
            '<p><a href="https://my-website.com@other-website.com">D</a></p>'
        )

        result = add_seo_rels_to_links(html, "https://my-website.com")

        self.assertEqual(result.count("nofollow"), 4)

    def test_add_ugc_no_follow_to_malformed_links(self):
        html = '<a href="https://[">link</a>'

        result = add_seo_rels_to_links(html, "https://my-website.com")

        self.assertIn('rel="nofollow noopener noreferrer ugc"', result)

    def test_add_ugc_no_follow_to_links_to_other_websites(self):
        html = (
            '<p><a href="https://other-website.com/my-website.com">A</a></p>'
            '<p><a href="//my-website.com.evil.com">B</a></p>'
            '<p><a href="/shop">C</a></p>'
        )

        result = add_seo_rels_to_links(html, "https://my-website.com")

        self.assertEqual(
            result,
            '<p><a href="https://other-website.com/my-website.com" rel="nofollow noopener noreferrer ugc">A</a></p>'
            '<p><a href="//my-website.com.evil.com" rel="nofollow noopener noreferrer ugc">B</a></p>'
            '<p><a href="/shop">C</a></p>',
        )


class TestTextFromHtml(common.TransactionCase):
    def test_text_from_html(self):
        cases = [
            # HTML entities
            ('Fish &amp; chips&nbsp; for two people&nbsp; with &lt;sauce&gt;', 'Fish & chips for two people with <sauce>'),
            ('Price&nbsp;100&nbsp;€ &amp; more', 'Price 100 € & more'),
            # Inline elements are part of the same words
            ('Ultra<b>comfy</b> chair', 'Ultracomfy chair'),
            ('see <a href="/shop">our shop</a>.', 'see our shop.'),
            ('2 m<sup>2</sup>', '2 m2'),
            # Blocks and line breaks are separated
            ('<h2>Title</h2><p>First line<br>Second line</p><ul><li>One</li><li>Two</li></ul>', 'Title First line Second line One Two'),
            # Removed elements keep the text that follows them
            ('<p>Hello<style>p { color: red; }</style> world</p>', 'Hello world'),
            ('<a href="/map"><svg xmlns="http://www.w3.org/2000/svg"><text>Icon</text></svg>Get directions</a>', 'Get directions'),
        ]
        for html_fragment, expected in cases:
            with self.subTest(html_fragment=html_fragment):
                self.assertEqual(text_from_html(html_fragment, collapse_whitespace=True), expected)
