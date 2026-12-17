# Part of Odoo. See LICENSE file for full copyright and licensing details.

import textwrap

from lxml import etree, html
from lxml.builder import E

from odoo.tests import tagged, common
from odoo.tests.common import BaseCase
from odoo.addons.html_editor.models.ir_qweb_fields import html_to_text


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestHTMLToText(BaseCase):
    def test_rawstring(self):
        self.assertEqual(
            "foobar",
            html_to_text(E.div("foobar")))

    def test_br(self):
        self.assertEqual(
            "foo\nbar",
            html_to_text(E.div("foo", E.br(), "bar")))

        self.assertEqual(
            "foo\n\nbar\nbaz",
            html_to_text(E.div(
                "foo", E.br(), E.br(),
                "bar", E.br(),
                "baz")))

    def test_p(self):
        self.assertEqual(
            "foo\n\nbar\n\nbaz",
            html_to_text(E.div(
                "foo",
                E.p("bar"),
                "baz")))

        self.assertEqual(
            "foo",
            html_to_text(E.div(E.p("foo"))))

        self.assertEqual(
            "foo\n\nbar",
            html_to_text(E.div("foo", E.p("bar"))))
        self.assertEqual(
            "foo\n\nbar",
            html_to_text(E.div(E.p("foo"), "bar")))

        self.assertEqual(
            "foo\n\nbar\n\nbaz",
            html_to_text(E.div(
                E.p("foo"),
                E.p("bar"),
                E.p("baz"),
            )))

    def test_div(self):
        self.assertEqual(
            "foo\nbar\nbaz",
            html_to_text(E.div(
                "foo",
                E.div("bar"),
                "baz"
            )))

        self.assertEqual(
            "foo",
            html_to_text(E.div(E.div("foo"))))

        self.assertEqual(
            "foo\nbar",
            html_to_text(E.div("foo", E.div("bar"))))
        self.assertEqual(
            "foo\nbar",
            html_to_text(E.div(E.div("foo"), "bar")))

        self.assertEqual(
            "foo\nbar\nbaz",
            html_to_text(E.div(
                "foo",
                E.div("bar"),
                E.div("baz")
            )))

    def test_other_block(self):
        self.assertEqual(
            "foo\nbar\nbaz",
            html_to_text(E.div(
                "foo",
                E.section("bar"),
                "baz"
            )))

    def test_inline(self):
        self.assertEqual(
            "foobarbaz",
            html_to_text(E.div("foo", E.span("bar"), "baz")))

    def test_whitespace(self):
        self.assertEqual(
            "foo bar\nbaz",
            html_to_text(E.div(
                "foo\nbar",
                E.br(),
                "baz")
            ))

        self.assertEqual(
            "foo bar\nbaz",
            html_to_text(E.div(
                E.div(E.span("foo"), " bar"),
                "baz")))


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestConvertBack(common.TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context={'inherit_branding': True})

    def field_rountrip_result(self, field, value, expected):
        model = 'html_editor.converter.test'
        record = self.env[model].create({field: value})

        t = etree.Element('t')
        e = etree.Element('span')
        t.append(e)
        field_value = 'record.%s' % field
        e.set('t-field', field_value)

        rendered = self.env['ir.qweb']._render(t, {'record': record})

        element = html.fromstring(rendered, parser=html.HTMLParser(encoding='utf-8'))
        model = 'ir.qweb.field.' + element.get('data-oe-type', '')
        converter = self.env[model] if model in self.env else self.env['ir.qweb.field']
        value_back = converter.from_html(model, record._fields[field], element)

        if isinstance(expected, bytes):
            expected = expected.decode('utf-8')
        self.assertEqual(value_back, expected)

    def field_roundtrip(self, field, value):
        self.field_rountrip_result(field, value, value)

    def test_integer(self):
        self.field_roundtrip('integer', 42)
        self.field_roundtrip('integer', 42000)

    def test_float(self):
        self.field_roundtrip('float', 42.567890)
        self.field_roundtrip('float', 324542.567890)

    def test_numeric(self):
        self.field_roundtrip('numeric', 42.77)

    def test_char(self):
        self.field_roundtrip('char', "foo bar")
        self.field_roundtrip('char', "ⒸⓄⓇⒼⒺ")

    def test_selection_str(self):
        self.field_roundtrip('selection_str', 'B')

    def test_text(self):
        self.field_roundtrip('text', textwrap.dedent("""\
            You must obey the dance commander
            Givin' out the order for fun
            You must obey the dance commander
            You know that he's the only one
            Who gives the orders here,
            Alright
            Who gives the orders here,
            Alright

            It would be awesome
            If we could dance-a
            It would be awesome, yeah
            Let's take the chance-a
            It would be awesome, yeah
            Let's start the show
            Because you never know
            You never know
            You never know until you go"""))

    def test_m2o(self):
        """ the M2O field conversion (from html) is markedly different from
        others as it directly writes into the m2o and returns nothing at all.
        """
        field = 'many2one'

        subrec1 = self.env['html_editor.converter.test.sub'].create({'name': "Foo"})
        subrec2 = self.env['html_editor.converter.test.sub'].create({'name': "Bar"})
        record = self.env['html_editor.converter.test'].create({field: subrec1.id})

        t = etree.Element('t')
        e = etree.Element('span')
        t.append(e)
        field_value = 'record.%s' % field
        e.set('t-field', field_value)

        rendered = self.env['ir.qweb']._render(t, {'record': record})
        element = html.fromstring(rendered, parser=html.HTMLParser(encoding='utf-8'))

        # emulate edition
        element.set('data-oe-many2one-id', str(subrec2.id))
        element.text = "New content"

        model = 'ir.qweb.field.' + element.get('data-oe-type')
        converter = self.env[model] if model in self.env else self.env['ir.qweb.field']
        value_back = converter.from_html('html_editor.converter.test', record._fields[field], element)

        self.assertIsNone(
            value_back, "the m2o converter should return None to avoid spurious"
                        " or useless writes on the parent record")
        self.assertEqual(
            subrec1.name,
            "Foo",
            "element edition can't change directly the m2o record"
        )
        self.assertEqual(
            record.many2one.name,
            "Bar",
            "element edition should have been change the m2o id"
        )

    def test_numbering_roundtrip(self):
        self.env.ref('base.lang_en').numbering = 'arab'
        self.env.user.tz = 'UTC'

        self.field_roundtrip('integer', 42000)
        self.field_roundtrip('float', 324542.567890)
        self.field_rountrip_result('date', '2026-12-08', '2026-12-08')
        self.field_rountrip_result('datetime', '2026-12-08 14:30:05', '2026-12-08 14:30:05')

        record = self.env['html_editor.converter.test'].create({
            'date': '2026-12-08',
            'datetime': '2026-12-08 14:30:05',
        })
        date_attrs = self.env['ir.qweb.field.date'].attributes(
            record, 'date', {'inherit_branding': True, 'translate': False},
        )
        self.assertEqual(date_attrs['data-oe-original-with-format'], '١٢/٠٨/٢٠٢٦')

        dt_attrs = self.env['ir.qweb.field.datetime'].attributes(
            record, 'datetime', {'inherit_branding': True, 'translate': False},
        )
        self.assertEqual(dt_attrs['data-oe-original-with-format'], '١٢/٠٨/٢٠٢٦ ٠٢:٣٠:٠٥ PM')


class TestHtmlSanitizePreventEdition(common.TransactionCase):
    def test_sanitize_prevent_edition(self):
        """ A user who cannot bypass the sanitizer cannot edit a field whose
        content was saved by a user who can, as part of it would be lost. """
        self.patch(self.env['html_editor.converter.test']._fields['html'], 'sanitize_overridable', True)
        user = common.new_test_user(self.env, login='restricted', groups='base.group_user')
        record = self.env['html_editor.converter.test'].create({'html': '<p>Hello</p>'})

        def render_as_user():
            # su=True only grants read access, the check is done for the user
            env = self.env(user=user, su=True, context={'inherit_branding': True})
            template = etree.fromstring('<div t-field="record.html"/>')
            return html.fromstring(env['ir.qweb']._render(template, {'record': record.with_env(env)}))

        self.assertIsNone(render_as_user().get('data-oe-sanitize-prevent-edition'))

        record.with_user(self.env.ref('base.user_admin')).html = '<p>Hello</p><script>alert(1)</script>'
        self.assertEqual(render_as_user().get('data-oe-sanitize-prevent-edition'), '1')
