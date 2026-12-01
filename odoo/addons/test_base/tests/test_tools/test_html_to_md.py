# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged
from odoo.tests.common import BaseCase
from odoo.tools.html_to_md import convert_html_string


@tagged('at_install', '-post_install')
class TestHtmlToMd(BaseCase):
    """ Conversion of HTML to Markdown (see :mod:`odoo.tools.html_to_md`), on the cases of
    html2plaintext's uses. """

    def _test_cases(self, cases, options=None):
        """Assert that each case's source converts to its expected output.

        The line breaks after the opening quotes of an expected output and the indentation of
        its closing quotes are not part of it: its leading indentation is.
        """
        for case, source, expected in cases:
            with self.subTest(case=case):
                result = convert_html_string(source, options=options)
                self.assertEqual(expected.lstrip("\n").rstrip(), result)

    def test_html_to_formatted_plaintext(self):
        cases = [
            (
                "Several lines in p",
                "<p>First <br/>Second Paragraph</p><p><hr/></p>",
                "First  \nSecond Paragraph\n\n---",
            ),
            (
                "Several lines in p (2)",
                "<div><p>First <br/>Second <br/>Third Paragraph</p><p><hr/></p>",
                "First  \nSecond  \nThird Paragraph\n\n---",
            ),
            (
                "Two ps without br",
                "<div><p>First</p><p>Second <br/>Third Paragraph</p><p><hr/></p>",
                "First\n\nSecond  \nThird Paragraph\n\n---",
            ),
            (
                "No splitting markup",
                "<div><p>Hello, this is a long line with many words ending in the word with markup <b>bold</b>.</p></div>",
                "Hello, this is a long line with many words ending in the word with markup\n**bold**.",
            ),
            (
                "Multiple Links at the end",
                (
                    '<div><p>A <a href="link1">first</a> link.</p>'
                    '<p>--<br/>Signature paragraph with a <a href="./link">link</a></p></div>'
                ),
                (
                    "A [first][1] link.\n\n--  \nSignature paragraph with a [link][2]"
                    "\n\n\n[1]: link1  \n[2]: ./link"
                ),
            ),
            (
                "Entities and whitespace",
                "<p>Now =&gt; processing&nbsp;entities&#8203;and extra whitespace too.  </p>",
                "Now => processing\u00a0entities\u200band extra whitespace too.",
            ),
            (
                "Unmatched tags",
                "<div>Look what happens with <p>unmatched tags</div>",
                "Look what happens with\n\nunmatched tags",
            ),
            (
                "Unclosed tags",
                "<div>Look what happens with <p unclosed tags</div> Are we good?",
                "Look what happens with\n\nAre we good?",
            ),
        ]
        self._test_cases(cases, options={"line_width": 80})

    def test_complex_base(self):
        cases = [
            (
                "More peas and beers",
                """<body style="margin: 0; padding: 0; background: #ffffff;-webkit-text-size-adjust: 100%;"
data-o-mail-quote-container="1">

  <p>Please call me as soon as possible this afternoon!</p>

  <p data-o-mail-quote="1">--<br data-o-mail-quote="1">
     Sylvie
  </p><p data-o-mail-quote="1">
 </p></body>""",
                "Please call me as soon as possible this afternoon!\n\n--  \nSylvie",
            ),
        ]
        self._test_cases(cases)

    def test_html_to_formatted_plaintext_link_inline(self):
        cases = [
            (
                "Inline links",
                '<div><p>Paragraph with a <a href="./link">link</a></p></div>',
                "Paragraph with a [link](./link)",
            ),
            (
                "Multiple Inline links",
                (
                    "<div>"
                    '<p>Paragraph with a <a href="./link">link</a></p>'
                    '<p>And another <a href="./link_here">Here</a></p>'
                    "</div>"
                ),
                "Paragraph with a [link](./link)\n\nAnd another [Here](./link_here)",
            ),
            (
                "Link with nested label",
                '<div><p>Paragraph with a link in a <a href="./link">Button</a></p></div>',
                "Paragraph with a link in a [Button](./link)",
            ),
        ]
        self._test_cases(cases, options={"inline_links": True})

    def test_html_to_formatted_plaintext_handling_inline_images(self):
        cases = [
            (
                "Inline image",
                '<div><p>Paragraph with an <img src="./src.png"/></p></div>',
                "Paragraph with an ![src](./src.png)",
            ),
        ]
        self._test_cases(cases, options={"inline_images": True})

    def test_html_to_formatted_plaintext_handling_inline_link_and_images(self):
        cases = [
            (
                "Link and image at the end",
                (
                    '<div><p>--<br/>Signature paragraph with a <a href="./link">link</a>'
                    '<img src="a_dog.png"/></p></div>'
                ),
                "--  \nSignature paragraph with a [link](./link)![a_dog](a_dog.png)",
            ),
        ]
        self._test_cases(cases, options={"inline_links": True, "inline_images": True})

    def test_html_to_formatted_plaintext_handling_inline_link_and_footnote_images(self):
        cases = [
            (
                "Link and image at the end",
                (
                    '<div><p>--<br/>Signature paragraph with a <a href="./link">link</a>'
                    '<img src="a_dog.png"/></p></div>'
                ),
                "--  \nSignature paragraph with a [link](./link)![a_dog][1]\n\n\n[1]: a_dog.png",
            ),
        ]
        self._test_cases(cases, options={"inline_links": True})

    def test_html_to_formatted_plaintext_handling_footnote_link_and_inline_image(self):
        cases = [
            (
                "Link and image at the end",
                (
                    '<div><p>--<br/>Signature paragraph with a <a href="./link">link</a>'
                    '<img src="a_dog.png"/></p></div>'
                ),
                "--  \nSignature paragraph with a [link][1]![a_dog](a_dog.png)\n\n\n[1]: ./link",
            ),
        ]
        self._test_cases(cases, options={"inline_images": True})

    def test_linked_images(self):
        linked_logo = '<p><a href="https://odoo.com"><img src="logo.png"></a></p>'
        options_and_expected = [
            ({}, "[![logo][1]][2]\n\n\n[1]: logo.png  \n[2]: https://odoo.com"),
            ({"inline_links": True}, "[![logo][1]](https://odoo.com)\n\n\n[1]: logo.png"),
            ({"inline_images": True}, "[![logo](logo.png)][1]\n\n\n[1]: https://odoo.com"),
            ({"inline_links": True, "inline_images": True}, "[![logo](logo.png)](https://odoo.com)"),
        ]
        for options, expected in options_and_expected:
            self._test_cases([(f"Linked image {options}", linked_logo, expected)], options=options)

        cases = [
            (
                "Footnotes follow reading order",
                '<p>See <a href="a">A</a> and <a href="b"><img src="b.png"></a> then <a href="c">C</a></p>',
                "See [A][1] and [![b][2]][3] then [C][4]\n\n\n[1]: a  \n[2]: b.png  \n[3]: b  \n[4]: c",
            ),
        ]
        self._test_cases(cases)

    def test_image_labels(self):
        cases = [
            (
                "Label from alt",
                '<p><img src="https://cdn.odoo.com/x/123?sig=abc" alt="Company logo"></p>',
                "![Company logo][1]\n\n\n[1]: https://cdn.odoo.com/x/123?sig=abc",
            ),
            (
                "Alt whitespace is collapsed",
                '<p><img src="https://cdn.odoo.com/x/123" alt=" Company\n  logo "></p>',
                "![Company logo][1]\n\n\n[1]: https://cdn.odoo.com/x/123",
            ),
            (
                "Label from title without alt",
                '<p><img src="https://cdn.odoo.com/x/123" title="Logo"></p>',
                "![Logo][1]\n\n\n[1]: https://cdn.odoo.com/x/123",
            ),
            (
                "Default label without alt, title or filename",
                '<p>Hello <img src="./src"/></p>',
                "Hello ![Image][1]\n\n\n[1]: ./src",
            ),
            (
                "Decorative image (empty alt) is dropped",
                '<p>Hi<img src="pixel.gif" alt=""></p>',
                "Hi",
            ),
            (
                "Decorative image (blank alt) is dropped",
                '<p>Hi<img src="pixel.gif" alt=" "></p>',
                "Hi",
            ),
            (
                "Link around a decorative image is dropped",
                '<p>Hi <a href="https://odoo.com"><img src="logo.png" alt=""></a></p>',
                "Hi",
            ),
        ]
        self._test_cases(cases)

    def test_tracking_pixels(self):
        """Images at most 1 pixel wide or high, such as tracking pixels, are not rendered."""
        logo = "![logo][1]\n\n\n[1]: logo.png"
        cases = [
            ("size attributes", '<p>Hi<img src="https://t.example/o/abc123.gif" width="1" height="1"></p>', "Hi"),
            (
                "inline style",
                '<p>Hi<img src="https://t.example/open?id=9" style="width:1px;height:1px"></p>',
                "Hi",
            ),
            ("zero size", '<p>Hi<img src="https://t.example/o.gif" width="0" height="0"></p>', "Hi"),
            ("one dimension", '<p>Hi<img src="https://t.example/o.gif" height="1"></p>', "Hi"),
            (
                "style case and !important",
                '<p>Hi<img src="https://t.example/o.gif" style="WIDTH: 1PX !important"></p>',
                "Hi",
            ),
            (
                "link around a pixel",
                '<p>Hi <a href="https://t.example/c"><img src="https://t.example/o.gif" width="1" height="1"></a></p>',
                "Hi",
            ),
            ("alt text", '<p><img src="logo.png" alt="Logo" width="1" height="1"></p>', ""),
            # Not tracking pixels
            ("larger image", '<p><img src="logo.png" width="10" height="10"></p>', logo),
            ("other units", '<p><img src="logo.png" style="width:1em;height:1%"></p>', logo),
            ("style wins over the attribute", '<p><img src="logo.png" width="1" style="width:200px"></p>', logo),
        ]
        self._test_cases(cases)

    def test_unreachable_images(self):
        """`data:` and `cid:` sources can't be followed: render the alt text only."""
        data_logo = '<p>Logo: <img src="data:image/png;base64,iVBORw0KGgo=" alt="Company logo"></p>'
        for options in ({}, {"inline_images": True}):
            self._test_cases([(f"data: with alt {options}", data_logo, "Logo: Company logo")], options=options)

        cases = [
            ("no source", '<p>x <img alt="Logo"></p>', "x Logo"),
            ("blank source", '<p>x <img src=" " alt="Logo"></p>', "x Logo"),
            ("no source, no alt", '<p>x <img title="t"></p>', "x"),
            (
                "data: without alt",
                '<p>Logo: <img src="data:image/png;base64,iVBORw0KGgo="></p>',
                "Logo:",
            ),
            (
                "cid: with alt",
                '<p><img src="cid:image001.png@01D9A1B2" alt="Signature"></p>',
                "Signature",
            ),
            (
                "Scheme ignores case and surrounding whitespace",
                '<p><img src=" DATA:image/png;base64,AAAA" alt="x"></p>',
                "x",
            ),
            (
                "Linked data: image keeps the link",
                '<p><a href="https://odoo.com"><img src="data:image/png;base64,AAAA" alt="Odoo"></a></p>',
                "[Odoo][1]\n\n\n[1]: https://odoo.com",
            ),
        ]
        self._test_cases(cases)

    def test_ignored_content(self):
        cases = [
            (
                "Inline comment",
                "<p>Hello <!-- internal note --> world</p>",
                "Hello world",
            ),
            (
                "Comment between blocks",
                "<p>Hello</p><!-- internal note --><p>World</p>",
                "Hello\n\nWorld",
            ),
            (
                "Outlook conditional comment",
                (
                    "<body><p>Hi</p><!--[if mso]><table><tr><td>Outlook only</td></tr></table><![endif]-->"
                    "<p>Bye</p></body>"
                ),
                "Hi\n\nBye",
            ),
            (
                "Style and script in body",
                (
                    "<body><p>Hi</p><style>.a { color: red; }</style><script>var a = 1;</script>"
                    "<p>Bye</p></body>"
                ),
                "Hi\n\nBye",
            ),
            (
                "Tail of skipped element is kept",
                "<p>Hello<script>var a = 1;</script> world</p>",
                "Hello world",
            ),
            (
                "Iframe content is not rendered, as by browsers",
                '<p>Before<iframe src="https://example.com">Fallback</iframe> after</p>',
                "Before after",
            ),
            (
                "Head without body",
                "<html><head><title>Subject</title><style>p {}</style></head></html>",
                "",
            ),
        ]
        self._test_cases(cases)

    def test_tables_markdown(self):
        cases = [
            (
                "Consecutive layout tables of an email, as for the lines of an order",
                (
                    '<table role="presentation"><tr><td>Desk</td><td>$ 750.00</td></tr></table>'
                    '<table role="presentation"><tr><td>Chair</td><td>$ 240.00</td></tr></table>'
                ),
                "Desk\n$ 750.00\n\nChair\n$ 240.00",
            ),
            (
                "1x2",
                "<table><thead></thead><tr><td>table element 1</td><td>table element 2</td></tr></table>",
                """|                 |                 |
|-----------------|-----------------|
| table element 1 | table element 2 |""",
            ),
            (
                "2x2",
                """<table><tr><td>table element 1</td><td>table element 2</td></tr>
                <tr><td>table element 3</td><td>table element 4</td></tr></table>""",
                """|                 |                 |
|-----------------|-----------------|
| table element 1 | table element 2 |
| table element 3 | table element 4 |""",
            ),
            (
                "2+1x2",
                """<table>
                <tr><th>Odd elements</th><th>Even elements</th></tr>
                <tr><td>table element 1</td><td>table element 2</td></tr>
                <tr><td>table element 3</td><td>table element 4</td></tr></table>""",
                """| Odd elements    | Even elements   |
|-----------------|-----------------|
| table element 1 | table element 2 |
| table element 3 | table element 4 |""",
            ),
        ]
        self._test_cases(cases, options={"before_eol": ""})
