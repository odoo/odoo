# Part of Odoo. See LICENSE file for full copyright and licensing details.
# ruff: noqa: E201, E241
import ast
import io
import logging
import time
from hashlib import sha256
from unittest.mock import patch

from lxml import etree
from markupsafe import Markup
from psycopg2.extras import Json

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import BaseCase, TransactionCase, tagged
from odoo.tools import sql
from odoo.tools.babel import extract_python
from odoo.tools.translate import (
    ParsedTranslation,
    StoredTranslations,
    TranslationImporter,
    TranslationModuleReader,
    TranslationReader,
    babel_extract_qweb,
    get_text_alias,
    html_translate,
    quote,
    unquote,
    xml_translate,
)

_stats_logger = logging.getLogger('odoo.tests.stats')

# a string with various unicode characters
SPECIAL_CHARACTERS = " ¥®°²Æçéðπ⁉€∇⓵▲☑♂♥✓➔『にㄅ㊀中한︸🌈🌍👌😀"


@tagged('at_install', '-post_install')
class TranslationToolsTestCase(BaseCase):
    def assertItemsEqual(self, a, b, msg=None):
        self.assertEqual(sorted(a), sorted(b), msg)

    def test_quote_unquote(self):

        def test_string(str):
            quoted = quote(str)
            # print "\n1:", repr(str)
            # print "2:", repr(quoted)
            unquoted = unquote("".join(quoted.split('"\n"')))
            # print "3:", repr(unquoted)
            self.assertEqual(str, unquoted)

        test_string("""test \nall kinds\n \n o\r
         \\\\ nope\n\n"
         """)

        # The ones with 1+ backslashes directly followed by
        # a newline or literal N can fail... we would need a
        # state-machine parser to handle these, but this would
        # be much slower so it's better to avoid them at the moment
        self.assertRaises(AssertionError, quote, """test \nall kinds\n\no\r
         \\\\nope\n\n"
         """)

    def test_translate_xml_base(self):
        """ Test xml_translate() without formatting elements. """
        terms = []
        source = """<form string="Form stuff">
                        <h1>Blah blah blah</h1>
                        Put some more text here
                        <field name="foo"/>
                    </form>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms,
            ['Form stuff', 'Blah blah blah', 'Put some more text here'])

    def test_translate_xml_text(self):
        """ Test xml_translate() on plain text. """
        terms = []
        source = "Blah blah blah"
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms, [source])

    def test_translate_xml_unicode(self):
        """ Test xml_translate() on plain text with unicode characters. """
        terms = []
        source = "Un heureux évènement"
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms, [source])

    def test_translate_xml_text_entity(self):
        """ Test xml_translate() on plain text with HTML escaped entities. """
        terms = []
        source = "Blah&amp;nbsp;blah&amp;nbsp;blah"
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms, [source])

    def test_translate_xml_inline1(self):
        """ Test xml_translate() with formatting elements. """
        terms = []
        source = """<form string="Form stuff">
                        <h1>Blah <i>blah</i> blah</h1>
                        Put some <b>more text</b> here
                        <field name="foo"/>
                    </form>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms,
            ['Form stuff', 'Blah <i>blah</i> blah', 'Put some <b>more text</b> here'])

    def test_translate_xml_inline2(self):
        """ Test xml_translate() with formatting elements embedding other elements. """
        terms = []
        source = """<form string="Form stuff">
                        <b><h1>Blah <i>blah</i> blah</h1></b>
                        Put <em>some <b>more text</b></em> here
                        <field name="foo"/>
                    </form>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms,
            ['Form stuff', 'Blah <i>blah</i> blah', 'Put <em>some <b>more text</b></em> here'])

    def test_translate_xml_inline3(self):
        """ Test xml_translate() with formatting elements without actual text. """
        terms = []
        source = """<form string="Form stuff">
                        <div>
                            <span class="before"/>
                            <h1>Blah blah blah</h1>
                            <span class="after">
                                <i class="hack"/>
                            </span>
                        </div>
                    </form>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms,
            ['Form stuff', 'Blah blah blah'])

    def test_translate_xml_inline4(self):
        """ Test xml_translate() with inline elements with translated attrs only. """
        terms = []
        source = """<form string="Form stuff">
                        <div>
                            <label for="stuff"/>
                            <span class="oi" data-icon="public" title="Title stuff"/>
                        </div>
                    </form>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms,
            ['Form stuff', '<span class="oi" data-icon="public" title="Title stuff"/>'])

    def test_translate_xml_inline5(self):
        """ Test xml_translate() with inline elements with empty translated attrs only. """
        terms = []
        source = """<form string="Form stuff">
                        <div>
                            <label for="stuff"/>
                            <span class="oi" data-icon="public" title=""/>
                        </div>
                    </form>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms, ['Form stuff'])

    def test_translate_xml_groups(self):
        """ Test xml_translate() with groups attributes. """
        terms = []
        source = """<t t-name="stuff">
                        stuff before
                        <span groups="anyone"/>
                        stuff after
                    </t>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms,
            ['stuff before', 'stuff after'])

    def test_translate_xml_t(self):
        """ Test xml_translate() with t-* attributes. """
        terms = []
        source = """<t t-name="stuff">
                        stuff before
                        <span t-field="o.name"/>
                        stuff after
                    </t>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms,
            ['stuff before', 'stuff after'])

    def test_translate_xml_off(self):
        """ Test xml_translate() with attribute translate="off". """
        terms = []
        source = """<div>
                        stuff before
                        <div t-translation="off">Do not translate this</div>
                        stuff after
                    </div>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms,
            ['stuff before', 'stuff after'])

    def test_translate_xml_attribute(self):
        """ Test xml_translate() with <attribute> elements. """
        terms = []
        source = """<field name="foo" position="attributes">
                        <attribute name="string">Translate this</attribute>
                        <attribute name="option">Do not translate this</attribute>
                    </field>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms,
            ['Translate this'])

    def test_translate_xml_a(self):
        """ Test xml_translate() with <a> elements. """
        terms = []
        source = """<t t-name="stuff">
                        <ul class="nav navbar-nav">
                            <li class="nav-item">
                                <a class="nav-link oe_menu_leaf" href="/odoo/action-54?menu_id=42">
                                    <span class="oe_menu_text">Blah</span>
                                </a>
                            </li>
                            <li class="nav-item">
                                <a class="nav-link oe_menu_leaf" href="/odoo/action-54?menu_id=42" role="button">Second Blah</a>
                            </li>
                            <li class="nav-item">
                                <a class="nav-link oe_menu_leaf" href="/odoo/action-54?menu_id=42" type="action">Third Blah</a>
                            </li>
                        </ul>
                    </t>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms,
            ["""<a class="nav-link oe_menu_leaf" href="/odoo/action-54?menu_id=42">
                                    <span class="oe_menu_text">Blah</span>
                                </a>""", "Second Blah", "Third Blah"])

    def test_translate_xml_with_namespace(self):
        """ Test xml_translate() on elements with namespaces. """
        terms = []
        # do not slit the long line below, otherwise the result will not match
        source = """<Invoice xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2" xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2">
                        <cbc:UBLVersionID t-out="version_id"/>
                        <t t-foreach="[1, 2, 3, 4]" t-as="value">
                            Oasis <cac:Test t-out="value"/>
                        </t>
                    </Invoice>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms, ['Oasis'])
        result = xml_translate(lambda term: term, source)
        self.assertEqual(result, source)

    def test_translate_xml_svg(self):
        """ Test xml_translate() on the texts of an inline SVG, with or without
            a xmlns declaration: the term is the content of each <text>, and a
            <tspan> is translated inline.
        """
        for xmlns in ('', ' xmlns="http://www.w3.org/2000/svg"'):
            with self.subTest(xmlns=xmlns):
                terms = []
                source = f"""<div><svg{xmlns} viewBox="0 0 100 40">
                                <circle cx="5" cy="5" r="5"/>
                                <text x="0" y="15">Pay <tspan font-weight="bold">now</tspan></text>
                                <text x="0" y="35">Receive</text>
                            </svg></div>"""
                result = xml_translate(terms.append, source)
                self.assertEqual(result, source)
                self.assertItemsEqual(terms, ['Pay <tspan font-weight="bold">now</tspan>', 'Receive'])

                translations = {
                    'Pay <tspan font-weight="bold">now</tspan>': 'Payer <tspan font-weight="bold">vite</tspan>',
                    'Receive': 'Recevoir',
                }
                result = xml_translate(translations.get, source)
                self.assertEqual(result, source.replace('Pay <', 'Payer <').replace('>now<', '>vite<').replace('Receive', 'Recevoir'))

    def test_translate_xml_svg_wrapper(self):
        """ Test that a <span> wrapping a term (e.g. in translation mode)
            becomes a <tspan> in an inline SVG, where HTML elements are invalid.
        """
        def wrap(term):
            return f'<span data-oe-translation-state="to_translate">{term}</span>'

        for xmlns in ('', ' xmlns="http://www.w3.org/2000/svg"'):
            with self.subTest(xmlns=xmlns):
                source = f"""<div><p>Hello</p><svg{xmlns}><text x="0" y="15">Pay <tspan font-weight="bold">now</tspan></text></svg></div>"""
                self.assertEqual(
                    xml_translate(wrap, source),
                    f"""<div><p><span data-oe-translation-state="to_translate">Hello</span></p><svg{xmlns}><text x="0" y="15"><tspan data-oe-translation-state="to_translate">Pay <tspan font-weight="bold">now</tspan></tspan></text></svg></div>""",
                )

    def test_translate_xml_invalid_tag_name(self):
        """ Test that xml_translate() ignores a translation with an invalid tag
            name, and still translates the other terms.
        """
        translations = {'Contact': 'Contacter <john@example.com>', 'Hi': 'Salut'}
        for xmlns in ('', ' xmlns="http://www.w3.org/2000/svg"'):
            with self.subTest(xmlns=xmlns):
                source = f"""<div><svg{xmlns}><text>Contact</text></svg><p>Hi</p></div>"""
                self.assertEqual(
                    xml_translate(translations.get, source),
                    source.replace('Hi', 'Salut'),
                )

    def test_translate_xml_invalid_translations(self):
        """ Test xml_translate() with invalid translations. """
        source = """<form string="Form stuff">
                        <h1>Blah <i>blah</i> blah</h1>
                        Put some <b>more text</b> here
                        <field name="foo"/>
                    </form>"""
        translations = {
            "Put some <b>more text</b> here": "Mettre <b>plus de texte</i> ici",
        }
        expect = """<form string="Form stuff">
                        <h1>Blah <i>blah</i> blah</h1>
                        Mettre <b>plus de texte ici
                        </b><field name="foo"/>
                    </form>"""
        result = xml_translate(translations.get, source)
        self.assertEqual(result, expect)

    def test_translate_xml_illegal_translations(self):
        # attributes
        make_xml = '<form string="{}">test</form>'.format
        attr = 'Damien Roberts" <d.roberts@example.com>'
        escaped_attr = 'Damien Roberts&quot; &lt;d.roberts@example.com&gt;'

        # {legal: legal(not escaped attr)}
        self.assertEqual(
            xml_translate({'X': attr}.get, make_xml('X')),
            make_xml(escaped_attr),
            'attr should be translated and escaped',
        )

        # {legal(not escaped attr): legal}
        self.assertEqual(
            xml_translate({attr: 'X'}.get, make_xml(escaped_attr)),
            make_xml('X'),
            'attrs should be translated by using unescaped old terms',
        )

        # {illegal(escaped attr): legal}
        self.assertEqual(
            xml_translate({escaped_attr: 'X'}.get, make_xml(escaped_attr)),
            make_xml(escaped_attr),
            'attrs cannot be translated by using escaped old terms',
        )

        # text and elements
        make_xml = '<form string="X">{}</form>'.format
        term = '<i class="oi oi-filled" data-icon="circle" role="img" aria-label="Invalid" title="Invalid"/>'

        # {legal: legal}
        valid = '<i class="oi oi-filled" data-icon="circle" role="img" aria-label="Non-valide" title="Non-valide"/>X'
        self.assertEqual(
            xml_translate({term: valid}.get, make_xml(term)),
            make_xml(valid),
            'content in inline-block should be treated as one term and translated',
        )

        # {legal: illegal(has no text)}
        invalid = '<i class="oi oi-filled" data-icon="circle" role="img"/>'
        self.assertEqual(
            xml_translate({term: invalid}.get, make_xml(term)),
            make_xml(term),
            f'translation {invalid!r} has no text and should be dropped as a translation',
        )
        invalid = '  '
        self.assertEqual(
            xml_translate({term: invalid}.get, make_xml(term)),
            make_xml(term),
            f'translation {invalid!r} has no text and should be dropped as a translation',
        )
        invalid = '<i> </i>'
        self.assertEqual(
            xml_translate({term: invalid}.get, make_xml(term)),
            make_xml(term),
            f'translation {invalid!r} has no text and should be dropped as a translation',
        )

        # {legal: illegal(has non-translatable elements)}
        invalid = '<div>X</div>'
        self.assertEqual(
            xml_translate({term: invalid}.get, make_xml(term)),
            make_xml(term),
            f'translation {invalid!r} has non-translatable elements(elements not in TRANSLATED_ELEMENTS)',
        )

    def test_translate_xml_fstring(self):
        """ Test xml_translate() with formated string (ruby or jinja). """
        terms = []
        source = """<t t-name="stuff">
                        <t t-set="first" t-value="33"/>
                        <t t-set="second" t-valuef="no-translate-{{first}}"/>
                        <t t-set="toto" t-valuef.translate="My ro-{{first}}"/>
                        <span t-attf-title="Big #{toto} first {{first}} second:{{second}}"/>

                        <div data-stuff.translate="cat"/>
                    </t>"""
        result = xml_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms,
            ['My ro-{{0}}', 'Big {{0}} first {{1}} second:{{2}}', 'cat'])

        # try to insert malicious expression
        malicous = {
            'My ro-{{0}}': 'Translated ro-{{0}} and {{1+1}}',
            'Big {{0}} first {{1}} second:{{2}}': 'Big Translated {{0}} second ({{2}}) first {{1+1}}',
            'cat': 'dog',
        }
        result = xml_translate(malicous.get, source)

        self.assertEqual(result, """<t t-name="stuff">
                        <t t-set="first" t-value="33"/>
                        <t t-set="second" t-valuef="no-translate-{{first}}"/>
                        <t t-set="toto" t-valuef.translate="Translated ro-{{first}} and None"/>
                        <span t-attf-title="Big Translated #{toto} second ({{second}}) first None"/>

                        <div data-stuff.translate="dog"/>
                    </t>""")

    def test_translate_html(self):
        """ Test html_translate(). """
        source = """<blockquote>A <h2>B</h2> C</blockquote>"""
        result = html_translate(lambda term: term, source)
        self.assertEqual(result, source)

    def test_translate_html_svg(self):
        """ Test html_translate() on the texts of an inline SVG. """
        terms = []
        source = """<p>A <svg width="100" height="40"><text x="0" y="15">Pay <tspan font-weight="bold">now</tspan></text><text x="0" y="35">Receive</text></svg> B</p>"""
        result = html_translate(terms.append, source)
        self.assertEqual(result, source)
        self.assertItemsEqual(terms, ['A', 'Pay <tspan font-weight="bold">now</tspan>', 'Receive', 'B'])

    def test_translate_html_svg_foreign_object(self):
        """ Test that a <span> stays a <span> in the HTML content of an SVG. """
        source = """<svg><foreignobject><div>Pay <span class="a">now</span></div></foreignobject><text>Receive</text></svg>"""
        self.assertEqual(html_translate(lambda term: term, source), source)
        self.assertEqual(
            html_translate(lambda term: f'<span>{term}</span>', source),
            """<svg><foreignobject><div><span>Pay <span class="a">now</span></span></div></foreignobject><text><tspan>Receive</tspan></text></svg>""",
        )

    def test_translate_html_invalid_tag_name(self):
        """ Test html_translate() on tag names that are invalid in XML, but
            accepted by the HTML parser.
        """
        terms = []
        source = """<div><p>Hello <o:p>big</o:p> <b>world</b></p><p>John <john@example.com></p></div>"""
        html_translate(terms.append, source)
        self.assertItemsEqual(terms, ['Hello', 'big', '<b>world</b>', 'John'])

    def test_translate_html_nbsp(self):
        """ Test html_translate(). """
        source = """<blockquote>A&nbsp;<h2>B&#160</h2>\xa0C</blockquote>"""
        result = html_translate(lambda term: term, source)
        self.assertEqual(result, '<blockquote>A&nbsp;<h2>B&nbsp;</h2>&nbsp;C</blockquote>')

    def test_translate_html_i(self):
        """ Test xml_translate() and html_translate() with <i> elements. """
        source = """<p>A <i class="oi" data-icon="check"></i> B</p>"""
        result = xml_translate(lambda term: term, source)
        self.assertEqual(result, """<p>A <i class="oi" data-icon="check"/> B</p>""")
        result = html_translate(lambda term: term, source)
        self.assertEqual(result, source)

    def test_babel_extract_qweb_filters_non_meaningful_terms(self):
        """QWeb extraction should filter out terms with no letters and keep one-letter terms."""
        source = b"""
            <templates>
                <t t-name="x_test_template">
                    <span>123</span>
                    <span>!@#</span>
                    <span>g</span>
                    <span>hello</span>
                </t>
            </templates>
        """
        extracted = list(babel_extract_qweb(io.BytesIO(source), None, None, None))
        terms = [term for _, _, term, _ in extracted]

        self.assertIn('g', terms)
        self.assertIn('hello', terms)
        self.assertNotIn('123', terms)
        self.assertNotIn('!@#', terms)

    def test_babel_extract_qweb_translate_suffix(self):
        """``.translate`` attributes are extracted on component nodes only."""
        source = b"""
            <templates>
                <t t-name="x_test_template">
                    <Component label.translate="On component" title="Not translated"/>
                    <t t-call="other" aProp.translate="On t-call" title="Not translated"/>
                    <t t-call-slot="default" aProp.translate="On t-call-slot" title="Not translated"/>
                    <div t-component="comp" aProp.translate="On t-component" placeholder="Not translated"/>
                    <t t-set-slot="slot" aProp.translate="On t-set-slot" alt="Not translated"/>
                    <div foo.translate="On plain node"/>
                </t>
            </templates>
        """
        extracted = list(babel_extract_qweb(io.BytesIO(source), None, None, None))
        terms = [term for _, _, term, _ in extracted]

        self.assertIn('On component', terms)
        self.assertIn('On t-call', terms)
        self.assertIn('On t-call-slot', terms)
        self.assertIn('On t-component', terms)
        self.assertIn('On t-set-slot', terms)
        self.assertNotIn('Not translated', terms)
        self.assertNotIn('On plain node', terms)

    def test_gettext_local_user_not_a_user(self):
        """A local variable named 'user' that is no user must not break _()."""
        def get_label():
            user = 'Mitchell Admin'  # noqa: F841
            return get_text_alias("Settings")  # what _() calls

        with self.assertLogs('odoo.tools.translate', 'WARNING'):
            self.assertEqual(get_label(), "Settings")

    def test_extract_python_bracket_after_term(self):
        """Check that a bracket following a translated term is not extracted as a translation call."""
        source = b"""\
foo = {
    'name': _("Foo"),
    'domain': [('bar', '=', baz)],
}
foo = _lt("Foo") + (bar, baz)
foo = [('bar', _("Bar")), ('baz', _("Baz"))]
"""
        terms = [
            message
            for _lineno, _funcname, message, _comments
            in extract_python(io.BytesIO(source), {'_': None, '_lt': None}, [], {})
        ]
        self.assertEqual(terms, ['Foo', 'Foo', 'Bar', 'Baz'])


@tagged('at_install', '-post_install')
class TestLanguageInstall(TransactionCase):
    def test_language_install(self):
        fr = self.env['res.lang'].with_context(active_test=False).search([('code', '=', 'fr_FR')])
        self.assertTrue(fr)
        wizard = self.env['base.language.install'].create({'lang_ids': fr.ids})
        self.env.flush_all()

        # running the wizard calls _load_module_terms() to load PO files
        loaded = []

        def _load_module_terms(self, modules, langs, overwrite=False, imported_module=False):
            loaded.append((modules, langs, overwrite))

        with patch('odoo.addons.base.models.ir_module.IrModuleModule._load_module_terms', _load_module_terms):
            wizard.lang_install()

        # _load_module_terms is called once with lang='fr_FR' and overwrite=True
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0][1], ['fr_FR'])
        self.assertEqual(loaded[0][2], True)


@tagged('post_install', '-at_install')
class TestTranslationExport(TransactionCase):

    def test_export_translatable_resources(self):
        """Read files of installed modules and export translatable terms"""
        with self.assertNoLogs('odoo.tools.translate', "ERROR"):
            TranslationModuleReader(self.env.cr)

    def test_push_translation_filters_no_letter_strings(self):
        """Strings with no letters should not be queued for translation export."""
        reader = TranslationReader(self.env.cr)
        reader._push_translation('module', 'model', 'test_tools.partner,name', 1, 'hello')
        reader._push_translation('module', 'model', 'test_tools.partner,name', 2, '123')
        reader._push_translation('module', 'model', 'test_tools.partner,name', 3, '!@#')
        reader._push_translation('module', 'model', 'test_tools.partner,name', 4, '')
        sources = [entry[1] for entry in reader._to_translate]
        self.assertEqual(sources, ['hello'])

    def test_push_translation_exports_one_letter_strings(self):
        """One-letter strings should be queued for export (e.g. UoM abbreviations like 'g' for grams)."""
        reader = TranslationReader(self.env.cr)
        reader._push_translation('module', 'model', 'test_tools.partner,name', 1, 'g')
        sources = [entry[1] for entry in reader._to_translate]
        self.assertEqual(sources, ['g'])


@tagged('at_install', '-post_install')
class TestTranslation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('fr_FR')
        cls.customers = cls.env['test_tools.partner.category'].create({'name': 'Customers'})

        cls.customers_xml_id = cls.customers.export_data(['id']).get('datas')[0][0]
        po_string = '''
        #. module: __export__
        #: model:test_tools.partner.category,name:%s
        msgid "Customers"
        msgstr "Clients"
        ''' % cls.customers_xml_id
        with io.BytesIO(bytes(po_string, encoding='utf-8')) as f:
            f.name = 'dummy'
            translation_importer = TranslationImporter(cls.env.cr, verbose=True)
            translation_importer.load(f, 'po', 'fr_FR')
            translation_importer.save(overwrite=True)

    def test_101_translation_read(self):
        """ Check the record env.lang behavior """
        category = self.customers
        self.env['res.lang']._activate_lang('fr_FR')
        self.env['res.lang']._activate_lang('nl_NL')
        category.with_context(lang='nl_NL').name = 'Klanten'
        self.env.ref('base.lang_nl').active = False
        self.env.flush_all()
        self.env.transaction.clear()  # remove environments

        category.invalidate_recordset()
        self.assertEqual(category.with_context(lang=None).name, 'Customers')
        category.invalidate_recordset()
        self.assertEqual(category.with_context(lang='en_US').name, 'Customers')
        category.invalidate_recordset()
        self.assertEqual(category.with_context(lang='fr_FR').name, 'Clients')

        with self.assertRaises(UserError):
            # inactive language
            category.with_context(lang='nl_NL').name
        with self.assertRaises(UserError):
            # non-existing language
            category.with_context(lang='Dummy').name
        with self.assertRaises(UserError):
            # technical langauge starts with '_'
            category.with_context(lang='_en_US').name
        with self.assertRaises(UserError):
            # SQL injection language
            category.with_context(lang="'', NOW(").name

        # lang as en_US and None are always readable even when en_US is not activated
        self.env['res.partner'].with_context(active_test=False).search([]).write({'lang': 'fr_FR'})
        self.env.ref('base.lang_en').active = False

        category.invalidate_recordset()
        self.assertEqual(category.with_context(lang=None).name, 'Customers')
        category.invalidate_recordset()
        self.assertEqual(category.with_context(lang='en_US').name, 'Customers')

    def test_101_create_translated_record(self):
        category = self.customers.with_context({})
        self.assertEqual(category.name, 'Customers', "Error in basic name")

        category_fr = category.with_context({'lang': 'fr_FR'})
        self.assertEqual(category_fr.name, 'Clients', "Translation not found")

    def test_102_duplicate_record(self):
        category = self.customers.with_context({'lang': 'fr_FR'}).copy()

        category_no = category.with_context({})
        self.assertEqual(category_no.name, 'Customers (copy)', "Duplication should copy all translations")

        category_fr = category.with_context({'lang': 'fr_FR'})
        self.assertEqual(category_fr.name, 'Clients (copie)', "Did not found translation for initial value")

    def test_103_duplicate_record_fr(self):
        category = self.customers.with_context({'lang': 'fr_FR'}).copy({'name': 'Clients (copie)'})

        category_no = category.with_context({})
        self.assertEqual(category_no.name, 'Clients (copie)', "Duplication should set untranslated value")

        category_fr = category.with_context({'lang': 'fr_FR'})
        self.assertEqual(category_fr.name, 'Clients (copie)', "Did not used default value for translated value")

    def test_104_orderby_translated_field(self):
        """ Test search ordered by a translated field. """
        # create a category with a French translation
        padawans = self.env['test_tools.partner.category'].create({'name': 'Padawans'})
        padawans_fr = padawans.with_context(lang='fr_FR')
        padawans_fr.write({'name': 'Apprentis'})
        # search for categories, and sort them by (translated) name
        categories = padawans_fr.search([('id', 'in', [self.customers.id, padawans.id])], order='name')
        self.assertEqual(categories.ids, [padawans.id, self.customers.id],
            "Search ordered by translated name should return Padawans (Apprentis) before Customers (Clients)")

    def test_105_duplicate_record_multi_no_en(self):
        self.env['res.partner'].with_context(active_test=False).search([]).write({'lang': 'fr_FR'})
        self.env['res.lang']._activate_lang('nl_NL')
        self.customers.with_context(lang='nl_NL').name = 'Klanten'
        self.env['res.lang']._activate_lang('zh_CN')
        self.customers.with_context(lang='zh_CN').name = '客户'
        self.env.ref('base.lang_en').active = False
        self.env.ref('base.lang_zh_CN').active = False

        category = self.customers
        translations = category._get_stored_translations('name')
        self.assertDictEqual(
            translations,
            {
                'en_US': 'Customers',
                'fr_FR': 'Clients',
                'nl_NL': 'Klanten',
                'zh_CN': '客户',
            },
        )

        category_copy = self.customers.with_context(lang='fr_FR').copy()
        translations = category_copy._get_stored_translations('name')

        self.assertDictEqual(
            translations,
            {
                'en_US': 'Customers (copy)',
                'fr_FR': 'Clients (copie)',
                'nl_NL': 'Klanten (kopie)',
            },
            'English, French and Dutch translation should be copied, Chinese translation should be dropped',
        )

    def test_107_duplicate_record_en(self):
        category = self.customers.with_context({'lang': 'en_US'}).copy()

        category_no = category.with_context({})
        self.assertEqual(category_no.name, 'Customers (copy)', "Duplication did not set untranslated value")

        category_fr = category.with_context({'lang': 'fr_FR'})
        self.assertEqual(category_fr.name, 'Clients (copie)', "Did not found translation for initial value")

    def test_108_search_en(self):
        CategoryEn = self.env['test_tools.partner.category'].with_context(lang='en_US')
        category_equal = CategoryEn.search([('name', '=', 'Customers')])
        self.assertEqual(category_equal.id, self.customers.id, "Search with '=' doesn't work for English")
        category_ilike = CategoryEn.search([('name', 'ilike', 'stoMer')])
        self.assertIn(self.customers, category_ilike, "Search with 'ilike' doesn't work for English")
        category_eq_ilike = CategoryEn.search([('name', '=ilike', 'CustoMers')])
        self.assertIn(self.customers, category_eq_ilike, "Search with '=ilike' doesn't work for English")
        category_in = CategoryEn.search([('name', 'in', ['Customers'])])
        self.assertIn(self.customers, category_in, "Search with 'in' doesn't work for English")

    def test_109_search_fr(self):
        CategoryFr = self.env['test_tools.partner.category'].with_context(lang='fr_FR')
        category_equal = CategoryFr.search([('name', '=', 'Clients')])
        self.assertEqual(category_equal.id, self.customers.id, "Search with '=' doesn't work for non English")
        category_ilike = CategoryFr.search([('name', 'ilike', 'lIen')])
        self.assertIn(self.customers, category_ilike, "Search with 'ilike' doesn't work for non English")
        category_eq_ilike = CategoryFr.search([('name', '=ilike', 'clieNts')])
        self.assertIn(self.customers, category_eq_ilike, "Search with '=ilike' doesn't work for non English")
        category_in = CategoryFr.search([('name', 'in', ['Clients'])])
        self.assertIn(self.customers, category_in, "Search with 'in' doesn't work for non English")

    def test_110_search_es(self):
        self.env['res.lang']._activate_lang('es_ES')
        langs = self.env['res.lang'].get_installed()
        self.assertEqual([('en_US', 'English (US)'), ('fr_FR', 'French / Français'), ('es_ES', 'Spanish / Español')],
                         langs, "Test did not start with the expected languages")
        CategoryEs = self.env['test_tools.partner.category'].with_context(lang='es_ES')
        category_equal = CategoryEs.search([('name', '=', 'Customers')])
        self.assertEqual(category_equal.id, self.customers.id, "Search with '=' should use the English name if the current language translation is not available")
        category_ilike = CategoryEs.search([('name', 'ilike', 'usTom')])
        self.assertIn(self.customers, category_ilike, "Search with 'ilike' should use the English name if the current language translation is not available")
        category_eq_ilike = CategoryEs.search([('name', '=ilike', 'CustoMers')])
        self.assertIn(self.customers, category_eq_ilike, "Search with '=ilike' should use the English name if the current language translation is not available")
        category_in = CategoryEs.search([('name', 'in', ['Customers'])])
        self.assertIn(self.customers, category_in, "Search with 'in' should use the English name if the current language translation is not available")

    def test_111_prefetch_langs(self):
        category_en = self.customers.with_context(lang='en_US')

        self.env.ref('base.lang_nl').active = True
        category_nl = category_en.with_context(lang='nl_NL')
        category_nl.name = 'Klanten'

        self.assertTrue(self.env.ref('base.lang_fr').active)
        category_fr = category_en.with_context(lang='fr_FR')

        self.env['res.partner'].with_context(active_test=False).search([]).write({'lang': 'fr_FR'})
        self.env.ref('base.lang_en').active = False

        category_fr.with_context(prefetch_langs=True).name
        category_nl.name
        category_en.name
        category_fr.invalidate_recordset()

        with self.assertQueryCount(1):
            self.assertEqual(category_fr.with_context(prefetch_langs=True).name, 'Clients')

        with self.assertQueryCount(0):
            self.assertEqual(category_nl.name, 'Klanten')
            self.assertEqual(category_en.name, 'Customers')

    def test_get_stored_translations(self):
        self.env.ref('base.lang_nl').active = True

        industries = self.env['res.partner.industry'].create([
            {'name': 'Industry1'},
            {'name': 'Industry2'},
            {'name': 'Industry3'},
        ])
        industries[0].with_context(lang='nl_NL').name = 'Industry1_NL'
        industries[1].with_context(lang='nl_NL').name = None

        industries.invalidate_recordset()
        self.assertEqual(
            industries.with_context(lang='nl_NL').mapped('name'),
            ['Industry1_NL', False, 'Industry3'],
        )

        with self.assertQueryCount(0):
            # None value in cache means no translation and should not trigger a query
            self.assertEqual(
                industries[1]._get_stored_translations('name'),
                None,
            )

        with self.assertQueryCount(1):
            # prefetch all translaitons for all industries
            self.assertEqual(
                industries[0]._get_stored_translations('name'),
                {
                    'en_US': 'Industry1',
                    'nl_NL': 'Industry1_NL',
                },
            )

        with self.assertQueryCount(0):
            # no extra query is needed since all translaitons are cached
            self.assertEqual(
                industries[2]._get_stored_translations('name'),
                {
                    'en_US': 'Industry3',
                },
            )

    # TODO Currently, the unique constraint doesn't work for translatable field
    # def test_111_unique_en(self):
    #     Country = self.env['test_tools.country']
    #     country_1 = Country.create({'name': 'Odoo'})
    #     country_1.with_context(lang='fr_FR').name = 'Odoo_Fr'
    #     country_1.flush_recordset()
    #
    #     country_2 = Country.create({'name': 'Odoo2'})
    #     with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'):
    #         country_2.name = 'Odoo'
    #         country_2.flush_recordset()
    #
    #     with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'):
    #         country_3 = Country.create({'name': 'Odoo'})


@tagged('at_install', '-post_install')
class TestTranslationWrite(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.category = cls.env['test_tools.partner.category'].create({'name': 'Reblochon'})
        cls.category_xml_id = cls.category.export_data(['id']).get('datas')[0][0]

    def test_00(self):
        self.env['res.lang']._activate_lang('fr_FR')

        langs = self.env['res.lang'].get_installed()
        self.assertEqual([('en_US', 'English (US)'), ('fr_FR', 'French / Français')], langs,
                         "Test did not started with expected languages")

        category = self.env['test_tools.partner.category'].with_context(lang='en_US').create({'name': 'English'})
        self.assertEqual(category.with_context(lang='en_US').name, 'English')
        self.assertEqual(category.with_context(lang='fr_FR').name, 'English')

        category.with_context(lang='en_US').name = 'English 2'
        self.assertEqual(category.with_context(lang='fr_FR').name, 'English 2')

        category2 = self.env['test_tools.partner.category'].with_context(lang='fr_FR').create({'name': 'French'})
        self.assertEqual(category2.with_context(lang='en_US').name, 'French')
        self.assertEqual(category2.with_context(lang='fr_FR').name, 'French')

        category2.with_context(lang='en_US').name = 'English'
        self.assertEqual(category2.with_context(lang='fr_FR').name, 'French')

        category3 = self.env['test_tools.partner.category'].with_context(lang='en_US').create({'name': 'English'})
        self.assertEqual(category3.with_context(lang='en_US').name, 'English')
        self.assertEqual(category3.with_context(lang='fr_FR').name, 'English')

        category3.with_context(lang='fr_FR').name = 'French 2'
        category3.with_context(lang='en_US').name = 'English 2'
        self.assertEqual(category3.with_context(lang='fr_FR').name, 'French 2')

        with self.assertRaises(UserError):
            # Illegal context lang starts with "_" should raise UserError
            category.with_context(lang='_en_US').name = '_Customers'

    def test_01_invalid_lang(self):
        self.env['res.lang']._activate_lang('nl_NL')
        self.category.with_context(lang='nl_NL').name = 'Reblochon nl_NL'
        self.env.ref('base.lang_nl').active = False
        self.env.flush_all()
        self.env.transaction.clear()  # remove environments

        # [inactive_lang, non_existing_lang, technical_lang, sql_injection_lang]
        langs = ['nl_NL', 'Dummy', '_en_US', "'', NOW("]

        for lang in langs:
            with self.assertRaises(UserError):
                self.category.with_context(lang=lang).name = 'new value'
            with self.assertRaises(UserError):
                self.category.with_context(lang=lang).create({'name': 'new value'})

    def test_03_fr_single(self):
        self.env['res.lang']._activate_lang('fr_FR')
        self.env['res.partner'].with_context(active_test=False).search([]).write({'lang': 'fr_FR'})
        self.env.ref('base.lang_en').active = False

        langs = self.env['res.lang'].get_installed()
        self.assertEqual([('fr_FR', 'French / Français')], langs, "Test did not started with expected languages")

        self.category.with_context(lang='fr_FR').write({'name': 'French Name'})

        fr_name = self.category.with_context(lang='fr_FR').read(['name'])
        self.assertEqual(fr_name[0]['name'], "French Name", "Reference field not updated")

        # read from the cache
        self.assertEqual(self.category.with_context(lang='fr_FR').name, "French Name")

        # read from database
        self.category.invalidate_recordset()
        self.assertEqual(self.category.with_context(lang='fr_FR').name, "French Name")

    def test_04_fr_multi(self):
        self.env['res.lang']._activate_lang('fr_FR')

        langs = self.env['res.lang'].get_installed()
        self.assertEqual([('en_US', 'English (US)'), ('fr_FR', 'French / Français')], langs,
            "Test did not started with expected languages")

        po_string = '''
        #. module: __export__
        #: model:test_tools.partner.category,name:%s
        msgid "Reblochon"
        msgstr "Translated Name"
        ''' % self.category_xml_id
        with io.BytesIO(bytes(po_string, encoding='utf-8')) as f:
            f.name = 'dummy'
            translation_importer = TranslationImporter(self.env.cr, verbose=True)
            translation_importer.load(f, 'po', 'fr_FR')
            translation_importer.save(overwrite=True)

        self.category.with_context(lang='fr_FR').write({'name': 'French Name'})
        self.category.with_context(lang='en_US').write({'name': 'English Name'})

        # read from the cache first
        self.assertEqual(self.category.with_context(lang=None).name, "English Name")
        self.assertEqual(self.category.with_context(lang='fr_FR').name, "French Name")
        self.assertEqual(self.category.with_context(lang='en_US').name, "English Name")

        # force save to database and clear the cache: force a clean state
        self.category.invalidate_recordset()

        # read from database
        self.assertEqual(self.category.with_context(lang=None).name, "English Name")
        self.assertEqual(self.category.with_context(lang='fr_FR').name, "French Name")
        self.assertEqual(self.category.with_context(lang='en_US').name, "English Name")

    def test_04_fr_multi_no_en(self):
        self.env['res.lang']._activate_lang('fr_FR')
        self.env['res.lang']._activate_lang('es_ES')
        self.env['res.partner'].with_context(active_test=False).search([]).write({'lang': 'fr_FR'})
        self.env.ref('base.lang_en').active = False

        langs = self.env['res.lang'].get_installed()
        self.assertEqual([('fr_FR', 'French / Français'), ('es_ES', 'Spanish / Español')], langs,
                         "Test did not start with the expected languages")

        self.category.with_context(lang='fr_FR').write({'name': 'French Name'})
        self.category.with_context(lang='es_ES').write({'name': 'Spanish Name'})
        self.category.with_context(lang=None).write({'name': 'None Name'})

        # read from the cache first
        self.assertEqual(self.category.with_context(lang='fr_FR').name, "French Name")
        self.assertEqual(self.category.with_context(lang='es_ES').name, "Spanish Name")
        self.assertEqual(self.category.with_context(lang=None).name, "None Name")

        # force save to database and clear the cache: force a clean state
        self.category.invalidate_recordset()

        # read from database
        self.assertEqual(self.category.with_context(lang='fr_FR').name, "French Name")
        self.assertEqual(self.category.with_context(lang='es_ES').name, "Spanish Name")
        self.assertEqual(self.category.with_context(lang=None).name, "None Name")

    def test_05_remove_multi_false(self):
        self._test_05_remove_multi(False)

    def _test_05_remove_multi(self, empty_value):
        self.env['res.lang']._activate_lang('fr_FR')

        langs = self.env['res.lang'].get_installed()
        self.assertEqual([('en_US', 'English (US)'), ('fr_FR', 'French / Français')], langs,
            "Test did not started with expected languages")

        belgium = self.env.ref('base.be')
        # vat_label is translatable and not required
        belgium.with_context(lang='en_US').write({'vat_label': 'VAT'})
        belgium.with_context(lang='fr_FR').write({'vat_label': 'TVA'})

        # remove the value
        belgium.with_context(lang='fr_FR').write({'vat_label': empty_value})
        # should recover the initial value from db
        self.assertEqual(
            empty_value,
            belgium.with_context(lang='fr_FR').vat_label,
            "Value should be the empty_value",
        )
        self.assertEqual(
            empty_value,
            belgium.with_context(lang='en_US').vat_label,
            "Value should be the empty_value",
        )
        self.assertEqual(
            empty_value,
            belgium.with_context(lang=None).vat_label,
            "Value should be the empty_value",
        )

        belgium.with_context(lang='en_US').write({'vat_label': 'VAT'})
        belgium.with_context(lang='fr_FR').write({'vat_label': 'TVA'})

        # remove the value
        belgium.with_context(lang='en_US').write({'vat_label': empty_value})
        self.assertEqual(
            empty_value,
            belgium.with_context(lang='fr_FR').vat_label,
            "Value should be the empty_value",
        )
        self.assertEqual(
            empty_value,
            belgium.with_context(lang='en_US').vat_label,
            "Value should be the empty_value",
        )
        self.assertEqual(
            empty_value,
            belgium.with_context(lang=None).vat_label,
            "Value should be the empty_value",
        )

    def test_write_empty_and_value(self):
        self.env['res.lang']._activate_lang('fr_FR')
        self.env['res.lang']._activate_lang('nl_NL')

        langs = self.env['res.lang'].get_installed()
        self.assertEqual([('nl_NL', 'Dutch / Nederlands'), ('en_US', 'English (US)'), ('fr_FR', 'French / Français')], langs,
                         "Test did not start with expected languages")

        belgium = self.env.ref('base.be')
        # vat_label is translatable and not required
        belgium.with_context(lang='en_US').write({'vat_label': 'VAT_US'})
        belgium.with_context(lang='fr_FR').write({'vat_label': 'VAT_FR'})
        belgium.with_context(lang='nl_NL').write({'vat_label': 'VAT_NL'})

        belgium.invalidate_recordset()

        belgium.with_context(lang='en_US').write({'vat_label': False})
        belgium.with_context(lang='fr_FR').write({'vat_label': 'TVA_FR2'})
        self.assertEqual(belgium.with_context(lang='en_US').vat_label, 'TVA_FR2')
        self.assertEqual(belgium.with_context(lang='nl_NL').vat_label, 'TVA_FR2')

        belgium.with_context(lang='fr_FR').write({'vat_label': 'TVA_FR3'})
        belgium.with_context(lang='en_US').write({'vat_label': ''})
        self.assertEqual(belgium.with_context(lang='en_US').vat_label, '')
        self.assertEqual(belgium.with_context(lang='nl_NL').vat_label, '')

    def test_create_empty_false(self):
        self._test_create_empty(False)

    # feature removed
    # def test_cresate_emtpy_empty_string(self):
    #     self._test_create_empty('')

    def _test_create_empty(self, empty_value):
        self.env['res.lang']._activate_lang('fr_FR')
        langs = self.env['res.lang'].get_installed()
        self.assertEqual([('en_US', 'English (US)'), ('fr_FR', 'French / Français')], langs,
                         "Test did not started with expected languages")

        group = self.env['test_tools.groups'].create({'name': 'test_group', 'comment': empty_value})
        self.assertEqual(group.with_context(lang='en_US').comment, empty_value)
        self.assertEqual(group.with_context(lang='fr_FR').comment, empty_value)

        group.with_context(lang='fr_FR').comment = 'French comment'
        self.assertEqual(group.with_context(lang='fr_FR').comment, 'French comment')
        self.assertEqual(group.with_context(lang='en_US').comment, 'French comment')

        group.with_context(lang='fr_FR').comment = 'French comment 2'
        self.assertEqual(group.with_context(lang='fr_FR').comment, 'French comment 2')
        self.assertEqual(group.with_context(lang='en_US').comment, 'French comment')

    def test_update_field_translations(self):
        self.env['res.lang']._activate_lang('fr_FR')
        categoryEN = self.category.with_context(lang='en_US')
        categoryFR = self.category.with_context(lang='fr_FR')

        self.category.update_field_translations('name', {'en_US': 'English Name', 'fr_FR': 'French Name'})
        self.assertEqual(categoryEN.name, 'English Name')
        self.assertEqual(categoryFR.name, 'French Name')

        # void fr_FR translation and fallback to en_US
        self.category.update_field_translations('name', {'fr_FR': False})
        self.assertEqual(categoryEN.name, 'English Name')
        self.assertEqual(categoryFR.name, 'English Name')

        categoryEN.name = 'English Name 2'
        self.assertEqual(categoryEN.name, 'English Name 2')
        self.assertEqual(categoryFR.name, 'English Name 2')

        # cannot void en_US
        self.category.update_field_translations('name', {'en_US': 'English Name', 'fr_FR': 'French Name'})
        self.category.update_field_translations('name', {'en_US': False})
        self.assertEqual(categoryEN.name, 'English Name')
        self.assertEqual(categoryFR.name, 'French Name')

        # empty str is a valid translation
        self.category.update_field_translations('name', {'fr_FR': ''})
        self.assertEqual(categoryEN.name, 'English Name')
        self.assertEqual(categoryFR.name, '')

        self.category.update_field_translations('name', {'en_US': '', 'fr_FR': 'French Name'})
        self.assertEqual(categoryEN.name, '')
        self.assertEqual(categoryFR.name, 'French Name')

        # raise error when the translations are in the form for model_terms translated fields
        with self.assertRaises(UserError):
            self.category.update_field_translations('name', {'fr_FR': {'English Name': 'French Name'}})

    def test_update_field_translations_for_empty(self):
        self.env['res.lang']._activate_lang('nl_NL')
        self.env['res.lang']._activate_lang('fr_FR')
        group = self.env['test_tools.groups'].create({'name': 'test_group', 'comment': False})

        groupEN = group.with_context(lang='en_US')
        groupFR = group.with_context(lang='fr_FR')
        groupNL = group.with_context(lang='nl_NL')
        self.assertEqual(groupEN.comment, False)
        groupFR.update_field_translations('comment', {'nl_NL': 'Dutch Name', 'fr_FR': 'French Name'})
        self.assertEqual(groupEN.comment, 'French Name', 'fr_FR value as the current env.lang is chosen as the default en_US value')
        self.assertEqual(groupFR.comment, 'French Name')
        self.assertEqual(groupNL.comment, 'Dutch Name')

        group.comment = False
        groupFR.update_field_translations('comment', {'nl_NL': False, 'fr_FR': False})
        groupFR.flush_recordset()
        self.cr.execute("SELECT comment FROM test_tools_groups WHERE id = %s", (group.id,))
        (comment,) = self.cr.fetchone()
        self.assertEqual(comment, None)

    def test_field_selection(self):
        """ Test translations of field selections. """
        self.env['res.lang']._activate_lang('fr_FR')
        field = self.env['ir.model']._fields['state']
        self.assertEqual([key for key, _ in field.selection], ['manual', 'base'])

        ir_field = self.env['ir.model.fields']._get('ir.model', 'state')
        ir_field = ir_field.with_context(lang='fr_FR')
        ir_field.selection_ids[0].name = 'Custo'
        ir_field.selection_ids[1].name = 'Pas touche!'

        fg = self.env['ir.model'].fields_get(['state'])
        self.assertEqual(fg['state']['selection'], field.selection)

        fg = self.env['ir.model'].with_context(lang='fr_FR').fields_get(['state'])
        self.assertEqual(fg['state']['selection'],
                         (('manual', 'Custo'), ('base', 'Pas touche!')))

    def test_load_views(self):
        """ Test translations of field descriptions in get_view(). """
        self.env['res.lang']._activate_lang('fr_FR')

        # add translation for the string of field ir.model.name
        ir_model_field = self.env['ir.model.fields']._get('ir.model', 'name')
        LABEL = "Description du Modèle"

        ir_model_field_xml_id = ir_model_field.export_data(['id']).get('datas')[0][0]
        po_string = '''
        #. module: __export__
        #: model:ir.model.fields,field_description:%s
        msgid "Model Description"
        msgstr "%s"
        ''' % (ir_model_field_xml_id, LABEL)
        with io.BytesIO(bytes(po_string, encoding='utf-8')) as f:
            f.name = 'dummy'
            translation_importer = TranslationImporter(self.env.cr, verbose=True)
            translation_importer.load(f, 'po', 'fr_FR')
            translation_importer.save(overwrite=True)

        # check that fields_get() returns the expected label
        model = self.env['ir.model'].with_context(lang='fr_FR')
        info = model.fields_get(['name'])
        self.assertEqual(info['name']['string'], LABEL)

        # check that get_views() also returns the expected label
        info = model.get_views([(False, 'form')])
        self.assertEqual(info['models'][model._name]["fields"]['name']['string'], LABEL)


@tagged('at_install', '-post_install')
class TestXMLTranslation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('fr_FR')
        cls.env['res.lang']._activate_lang('nl_NL')

    def create_view(self, archf, terms, **kwargs):
        view = self.env['ir.ui.view'].create({
            'name': 'test',
            'model': 'test_tools.partner',
            'arch': archf % terms,
        })
        view.invalidate_recordset()

        val = {'en_US': archf % terms}
        for lang, trans_terms in kwargs.items():
            val[lang] = archf % trans_terms
        query = """UPDATE ir_ui_view
                      SET arch_db = %s
                    WHERE id = %s"""
        self.env.cr.execute(query, (Json(val), view.id))
        return view

    def test_copy(self):
        """ Create a simple view, fill in translations, and copy it. """
        archf = '<form string="%s"><div>%s</div><div>%s</div></form>'
        terms_en = ('Knife', 'Fork', 'Spoon')
        terms_fr = ('Couteau', 'Fourchette', 'Cuiller')
        view0 = self.create_view(archf, terms_en, fr_FR=terms_fr)

        env_en = self.env(context={'lang': 'en_US'})
        env_fr = self.env(context={'lang': 'fr_FR'})

        # check translated field
        self.assertEqual(view0.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view0.with_env(env_fr).arch_db, archf % terms_fr)

        # copy without lang
        view1 = view0.with_env(env_en).copy({})
        self.assertEqual(view1.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view1.with_env(env_fr).arch_db, archf % terms_fr)

        # copy with lang='fr_FR'
        view2 = view0.with_env(env_fr).copy({})
        self.assertEqual(view2.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view2.with_env(env_fr).arch_db, archf % terms_fr)

        # copy with lang='fr_FR' and translate=html_translate
        self.patch(type(self.env['ir.ui.view']).arch_db, 'translate', html_translate)
        view3 = view0.with_env(env_fr).copy({})
        self.assertEqual(view3.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view3.with_env(env_fr).arch_db, archf % terms_fr)

    def test_spaces(self):
        """ Create translations where value has surrounding spaces. """
        archf = '<form string="%s"><div>%s</div><div>%s</div></form>'
        terms_en = ('Knife', 'Fork', 'Spoon')
        terms_fr = (' Couteau', 'Fourchette ', ' Cuiller ')
        self.create_view(archf, terms_en, fr_FR=terms_fr)

    def test_sync(self):
        """ Check translations after minor change in source terms. """
        archf = '<form string="X">%s</form>'
        terms_en = ('Bread and cheeze',)
        terms_fr = ('Pain et fromage',)
        terms_nl = ('Brood and kaas',)
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr, nl_NL=terms_nl)

        env_nolang = self.env(context={})
        env_en = self.env(context={'lang': 'en_US'})
        env_fr = self.env(context={'lang': 'fr_FR'})
        env_nl = self.env(context={'lang': 'nl_NL'})

        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_fr)
        self.assertEqual(view.with_env(env_nl).arch_db, archf % terms_nl)

        # modify source term in view (fixed type in 'cheeze')
        terms_en = ('Bread and cheese',)
        view.with_env(env_en).write({'arch_db': archf % terms_en})

        # check whether translations have been synchronized
        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_fr)
        self.assertEqual(view.with_env(env_nl).arch_db, archf % terms_nl)

        view = self.create_view(archf, terms_fr, en_US=terms_en, fr_FR=terms_fr, nl_NL=terms_nl)
        # modify source term in view in another language with close term
        new_terms_fr = ('Pains et fromage',)
        view.with_env(env_fr).write({'arch_db': archf % new_terms_fr})

        # check whether translations have been synchronized
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % new_terms_fr)
        self.assertEqual(view.with_env(env_nl).arch_db, archf % terms_nl)

    def test_sync_svg(self):
        """ Check that the existing translations of the texts of an SVG are
            kept: the translation of an arch is stored as a whole, so it does
            not depend on how its terms are extracted.
        """
        for xmlns in ('', ' xmlns="http://www.w3.org/2000/svg"'):
            with self.subTest(xmlns=xmlns):
                archf = (
                    f'<form string="X"><div><svg{xmlns}>'
                    '<text x="0" y="15">%s</text><text x="0" y="35">%s</text>'
                    '</svg></div><div>%s</div></form>'
                )
                terms_en = ('Pay <tspan font-weight="bold">now</tspan>', 'Receive', 'Bread and cheeze')
                terms_fr = ('Payer <tspan font-weight="bold">vite</tspan>', 'Recevoir', 'Pain et fromage')
                view = self.create_view(archf, terms_en, fr_FR=terms_fr)
                env_en = self.env(context={'lang': 'en_US'})
                env_fr = self.env(context={'lang': 'fr_FR'})

                # the terms of the SVG are paired with their translations
                translations = {
                    t['source']: t['value']
                    for t in view.get_field_translations('arch_db', langs=['fr_FR'])[0]
                }
                self.assertEqual(
                    {term: translations[term] for term in terms_en},
                    dict(zip(terms_en, terms_fr)),
                )

                # modify another source term: the translations are synchronized
                terms_en = ('Pay <tspan font-weight="bold">now</tspan>', 'Receive', 'Bread and cheese')
                view.with_env(env_en).write({'arch_db': archf % terms_en})
                self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
                self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_fr)

    def test_svg_edit_translations(self):
        """ Translate the text of an SVG as in the website translate mode: the
            term is wrapped in a <tspan> to edit, and only the content of this
            wrapper is saved, so the translated arch has no wrapper but keeps
            the other <tspan> elements.
        """
        archf = (
            '<form string="X"><div><svg>'
            '<text x="0" y="15">%s</text>'
            '</svg></div></form>'
        )
        term_en = 'Pay <tspan font-weight="bold">now</tspan>'
        term_fr = 'Payer <tspan font-weight="bold">vite</tspan>'
        view = self.create_view(archf, (term_en,), fr_FR=(term_en,))
        field = view._fields['arch_db']

        # read in translate mode: the term is wrapped in a <tspan>
        arch_edit = view.with_context(lang='fr_FR', edit_translations=True).arch_db
        text = etree.fromstring(arch_edit).find('.//text')
        [wrapper] = text
        self.assertEqual(wrapper.tag, 'tspan')
        sha = wrapper.get('data-oe-translation-source-sha')
        self.assertTrue(sha)

        # save the content of the wrapper, as /website/field/translation/update
        view._update_field_translations(
            'arch_db',
            {'fr_FR': {sha: field.translate.term_converter(term_fr)}},
            lambda old_term: sha256(old_term.encode()).hexdigest(),
            source_lang='en_US',
        )
        self.assertEqual(view.with_context(lang='fr_FR').arch_db, archf % term_fr)
        self.assertEqual(view.with_context(lang='en_US').arch_db, archf % term_en)

    def test_sync_xml(self):
        """ Check translations of 'arch' after xml tags changes in source terms. """
        archf = '<form string="X">%s<div>%s</div></form>'
        terms_en = ('Bread and cheese', 'Fork')
        terms_fr = ('Pain et fromage', 'Fourchette')
        terms_nl = ('Brood and kaas', 'Vork')
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr, nl_NL=terms_nl)

        env_nolang = self.env(context={})
        env_en = self.env(context={'lang': 'en_US'})
        env_fr = self.env(context={'lang': 'fr_FR'})
        env_nl = self.env(context={'lang': 'nl_NL'})

        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_fr)
        self.assertEqual(view.with_env(env_nl).arch_db, archf % terms_nl)

        # modify source term in view (add css style)
        terms_en = ('Bread <span style="font-weight:bold">and</span> cheese', 'Fork')
        view.with_env(env_en).write({'arch_db': archf % terms_en})

        # check whether translations have been kept
        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_fr)
        self.assertEqual(view.with_env(env_nl).arch_db, archf % terms_nl)

        # modify source term in view (actual text change)
        terms_en = ('Bread <span style="font-weight:bold">and</span> butter', 'Fork')
        view.with_env(env_en).write({'arch_db': archf % terms_en})

        # check whether translations have been reset
        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % (terms_en[0], terms_fr[1]))
        self.assertEqual(view.with_env(env_nl).arch_db, archf % (terms_en[0], terms_nl[1]))

    def test_sync_xml_no_en(self):
        self.env['res.lang']._activate_lang('fr_FR')
        self.env['res.lang']._activate_lang('nl_NL')

        archf = '<form string="X">%s<div>%s</div></form>'
        terms_en = ('Bread and cheese', 'Fork')
        terms_fr = ('Pain et fromage', 'Fourchetta')
        terms_nl = ('Brood and kaas', 'Vork')
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr, nl_NL=terms_nl)

        self.env['res.partner'].with_context(active_test=False).search([]).write({'lang': 'fr_FR'})
        self.env.ref('base.lang_en').active = False

        env_nolang = self.env(context={})
        env_fr = self.env(context={'lang': 'fr_FR'})
        env_nl = self.env(context={'lang': 'nl_NL'})

        # style change and typo change
        terms_fr = ('Pain <span style="font-weight:bold">et</span> fromage', 'Fourchette')
        view.with_env(env_fr).write({'arch_db': archf % terms_fr})

        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_fr)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_fr)
        self.assertEqual(view.with_env(env_nl).arch_db, archf % terms_nl)

    def test_sync_xml_attribute(self):
        """ check translations with attribute can be cleaned up after write """
        self.env['res.lang']._activate_lang('fr_FR')
        archf = '<form><i title="%s"/></form>'
        terms_en = ('Fork',)
        terms_fr = ('Fourchetta',)
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr)

        terms_en = ('Cheese',)
        view.write({'arch_db': archf % terms_en})

        self.assertEqual(view.arch_db, archf % terms_en)
        self.assertEqual(view.with_context(lang='fr_FR').arch_db, archf % terms_en)

    def test_sync_text_to_xml(self):
        """ Check translations of 'arch' after xml tags changes in source terms. """
        archf = '<form string="X">%s</form>'
        terms_en = ('<span>Hi</span>',)
        terms_fr = ('<span>Salut</span>',)
        terms_nl = ('<span>Hallo</span>',)
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr, nl_NL=terms_nl)

        env_nolang = self.env(context={})
        env_en = self.env(context={'lang': 'en_US'})
        env_fr = self.env(context={'lang': 'fr_FR'})

        # modify the arch view, keep the same text content: 'Hi'
        terms_en = 'Hi'
        archf = '<form string="X"><setting string="%s"><span color="red"/></setting></form>'
        view.with_env(env_en).write({'arch_db': archf % terms_en})

        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        # check that we didn't set string="&lt;span&gt;Salut&lt;/span&gt;"
        self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_en)

    def test_sync_xml_collision(self):
        """ Check translations of 'arch' after xml tags changes in source terms
            when the same term appears in different elements with different
            styles.
        """
        archf = '''<form class="row">
    %s
    <div class="s_table_of_content_vertical_navbar" data-name="Navbar" contenteditable="false">
        <div class="s_table_of_content_navbar" style="top: 76px;"><a href="#table_of_content_heading_1672668075678_4" class="table_of_content_link">%s</a></div>
    </div>
    <div class="s_table_of_content_main" data-name="Content">
        <section class="pb16">
            <h1 id="table_of_content_heading_1672668075678_4">%s</h1>
        </section>
    </div>
</form>'''
        terms_en = ('Bread and cheese', 'Knive and Fork', 'Knive <span style="font-weight:bold">and</span> Fork')
        terms_fr = ('Pain et fromage', 'Couteau et Fourchette', 'Couteau et Fourchette')
        terms_nl = ('Brood and kaas', 'Mes en Vork', 'Mes en Vork')
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr, nl_NL=terms_nl)

        env_nolang = self.env(context={})
        env_en = self.env(context={'lang': 'en_US'})
        env_fr = self.env(context={'lang': 'fr_FR'})
        env_nl = self.env(context={'lang': 'nl_NL'})

        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_fr)
        self.assertEqual(view.with_env(env_nl).arch_db, archf % terms_nl)

        # modify source term in view (small change)
        terms_en = ('Bread and cheese', 'Knife and Fork', 'Knife <span style="font-weight:bold">and</span> Fork')
        view.with_env(env_en).write({'arch_db': archf % terms_en})

        # check whether translations have been kept
        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_fr)
        self.assertEqual(view.with_env(env_nl).arch_db, archf % terms_nl)

        # modify source term in view (actual text change)
        terms_en = ('Bread and cheese', 'Fork and Knife', 'Fork <span style="font-weight:bold">and</span> Knife')
        view.with_env(env_en).write({'arch_db': archf % terms_en})

        # check whether translations have been reset
        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % (terms_fr[0], terms_en[1], terms_en[2]))
        self.assertEqual(view.with_env(env_nl).arch_db, archf % (terms_nl[0], terms_en[1], terms_en[2]))

    def test_sync_xml_inline_modifiers(self):
        """ Check translations of 'arch' after xml tags changes in source terms
            when source term had updated modifiers attributes
        """
        archf = '''<form class="row">
    %s
    <div class="s_table_of_content_vertical_navbar" data-name="Navbar" contenteditable="false">
        <div class="s_table_of_content_navbar" style="top: 76px;"><a href="#table_of_content_heading_1672668075678_4" class="table_of_content_link">%s</a></div>
    </div>
    <div class="s_table_of_content_main" data-name="Content">
        <section class="pb16">
            <h1 id="table_of_content_heading_1672668075678_4">%s</h1>
        </section>
    </div>
</form>'''
        terms_en = ('Bread and cheese', 'Knive and Fork', 'Knive <span style="font-weight:bold">and</span> Fork')
        terms_fr = ('Pain et fromage', 'Couteau et Fourchette', 'Couteau <span style="font-weight:bold">et</span> Fourchette')
        terms_nl = ('Brood and kaas', 'Mes en Vork', 'Mes en Vork')
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr, nl_NL=terms_nl)

        env_nolang = self.env(context={"install_mode": True})
        env_en = self.env(context={'lang': 'en_US', "install_mode": True})
        env_fr = self.env(context={'lang': 'fr_FR', "install_mode": True})
        env_nl = self.env(context={'lang': 'nl_NL', "install_mode": True})

        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_fr)
        self.assertEqual(view.with_env(env_nl).arch_db, archf % terms_nl)

        # modify attributes in source term
        terms_en = ('Bread and cheese', 'Knife and Fork', 'Knife <span invisible="1">and</span> Fork')
        view.with_env(env_en).write({'arch_db': archf % terms_en})
        terms_fr = ('Pain et fromage', 'Couteau et Fourchette', 'Couteau <span style="font-weight:bold" invisible="1">et</span> Fourchette')
        terms_nl = ('Brood and kaas', 'Mes en Vork', 'Knife <span invisible="1">and</span> Fork')

        # check whether translations have been kept
        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_fr)
        self.assertEqual(view.with_env(env_nl).arch_db, archf % terms_nl)

        # modify attributes in source term
        terms_en = ('Bread and cheese', 'Knife and Fork', 'Knife <span style="text-align: center;" readonly="1">and</span> Fork')
        view.with_env(env_en).write({'arch_db': archf % terms_en})
        terms_fr = ('Pain et fromage', 'Couteau et Fourchette', 'Couteau <span style="text-align: center;" readonly="1">et</span> Fourchette')
        terms_nl = ('Brood and kaas', 'Mes en Vork', 'Knife <span style="text-align: center;" readonly="1">and</span> Fork')

        # check whether translations have been kept
        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_fr)
        self.assertEqual(view.with_env(env_nl).arch_db, archf % terms_nl)

    def test_sync_xml_close_terms(self):
        """ Check translations of 'arch' after xml tags changes in source terms. """
        archf = '<form string="X">%s<div>%s</div>%s</form>'
        terms_en = ('RandomRandom1', 'RandomRandom2', 'RandomRandom3')
        terms_fr = ('RandomRandom1', 'AléatoireAléatoire2', 'AléatoireAléatoire3')
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr)

        env_nolang = self.env(context={})
        env_en = self.env(context={'lang': 'en_US'})
        env_fr = self.env(context={'lang': 'fr_FR'})

        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % terms_fr)

        # modify source term in view
        terms_en = ('RandomRandom1', 'SomethingElse', 'RandomRandom3')
        view.with_env(env_en).write({'arch_db': archf % terms_en})

        # check whether close terms have correct translations
        self.assertEqual(view.with_env(env_nolang).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_en).arch_db, archf % terms_en)
        self.assertEqual(view.with_env(env_fr).arch_db, archf % ('RandomRandom1', 'SomethingElse', 'AléatoireAléatoire3'))

    def test_sync_xml_upgrade(self):
        # text term and xml term with the same text content, text term is removed, xml term is changed
        archf = '<form>%s<div>%s</div></form>'
        terms_en = ('Draft', '<span invisible="1">Draft</span>')
        terms_fr = ('Brouillon', '<span invisible="1">Brouillon</span>')
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr)

        archf = '<form><div>%s</div></form>'
        terms_en = ('<span invisible="0">Draft</span>')
        terms_fr = ('<span invisible="0">Brouillon</span>')
        view.with_context(install_mode=True).write({'arch_db': archf % terms_en})

        self.assertEqual(view.arch_db, archf % terms_en)
        self.assertEqual(view.with_context(lang='fr_FR').arch_db, archf % terms_fr)

        # change the order of the text term and the xml term and redo the previous test
        archf = '<form>%s<div>%s</div></form>'
        terms_en = ('<span invisible="1">Draft</span>', 'Draft')
        terms_fr = ('<span invisible="1">Brouillon</span>', 'Brouillon')
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr)

        archf = '<form><div>%s</div></form>'
        terms_en = ('<span invisible="0">Draft</span>')
        terms_fr = ('<span invisible="0">Brouillon</span>')
        view.with_context(install_mode=True).write({'arch_db': archf % terms_en})

        self.assertEqual(view.arch_db, archf % terms_en)
        self.assertEqual(view.with_context(lang='fr_FR').arch_db, archf % terms_fr)

        # xml terms with same text context but different structure, one is removed, another is changed
        archf = '<form>%s<div>%s</div></form>'
        terms_en = ('<i>Draft</i>', '<span invisible="1">Draft</span>')
        terms_fr = ('<i>Brouillon</i>', '<span invisible="1">Brouillon</span>')
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr)

        archf = '<form><div>%s</div></form>'
        terms_en = ('<span invisible="2">Draft</span>')
        terms_fr = ('<span invisible="2">Brouillon</span>')
        view.with_context(install_mode=True).write({'arch_db': archf % terms_en})

        self.assertEqual(view.arch_db, archf % terms_en)
        self.assertEqual(view.with_context(lang='fr_FR').arch_db, archf % terms_fr)

        # terms with same text context but different structure, both are removed
        archf = '<form>%s<div>%s</div></form>'
        terms_en = ('<i>Draft</i>', '<span invisible="1">Draft</span>')
        terms_fr = ('<i>Brouillon</i>', '<span invisible="1">Brouillon</span>')
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr)

        archf = '<form><div title="%s"/>%s</form>'
        terms_en = ('Draft', 'Draft')
        terms_fr = ('Draft', 'Draft')  # ('Brouillon', 'Brouillon') would be better
        view.with_context(install_mode=True).write({'arch_db': archf % terms_en})

        self.assertEqual(view.arch_db, archf % terms_en)
        self.assertEqual(view.with_context(lang='fr_FR').arch_db, archf % terms_fr)

        # text term and xml text term with the same text content, both are removed
        archf = '<form>%s<div>%s</div></form>'
        terms_en = ('Draft', '<span invisible="1">Draft</span>')
        terms_fr = ('Brouillon', '<span invisible="1">Brouillon</span>')
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr)

        archf = '<form><div>%s</div></form>'
        terms_en = ('<i>Draft</i>')
        terms_fr = ('<i>Draft</i>')  # '<i>Brouillon</i> would be better
        view.with_context(install_mode=True).write({'arch_db': archf % terms_en})

        self.assertEqual(view.arch_db, archf % terms_en)
        self.assertEqual(view.with_context(lang='fr_FR').arch_db, archf % terms_fr)

        # attribute term with '&' (stored unescaped) moved to a close xml term
        archf = '<form><div title="%s"/></form>'
        terms_en = ('Top &amp; Up',)
        terms_fr = ('Haut &amp; Bas',)
        view = self.create_view(archf, terms_en, en_US=terms_en, fr_FR=terms_fr)

        archf = '<form><div>%s</div></form>'
        terms_en = ('<i/> Top &amp; Up',)
        view.with_context(install_mode=True).write({'arch_db': archf % terms_en})

        self.assertEqual(view.arch_db, archf % terms_en)
        self.assertEqual(view.with_context(lang='fr_FR').arch_db, archf % terms_en)

    def test_cache_consistency(self):
        view = self.env["ir.ui.view"].create({
            "name": "test_translate_xml_cache_invalidation",
            "model": "test_tools.partner",
            "arch": "<form><b>content</b></form>",
        })
        view_fr = view.with_context({"lang": "fr_FR"})
        self.assertIn("<b>", view.arch_db)
        self.assertIn("<b>", view_fr.arch_db)

        # write with no lang, and check consistency in other languages
        view.write({"arch_db": "<form><i>content</i></form>"})
        self.assertIn("<i>", view.arch_db)
        self.assertIn("<i>", view_fr.arch_db)

    def test_update_field_translations(self):
        archf = '<form string="X">%s<div>%s</div></form>'
        terms_en = ('Bread and cheese', 'Fork')
        terms_fr = ('Pain et fromage', 'Fourchette')
        terms_nl = ('Brood and kaas', 'Vork')
        view = self.create_view(archf, terms_en, fr_FR=terms_fr, nl_NL=terms_nl)

        # cache arch_db
        view.arch_db
        view.with_context(lang='en_US').arch_db
        view.with_context(lang='fr_FR').arch_db
        view_nl = view.with_context(lang='nl_NL').arch_db

        view.update_field_translations('arch_db', {
            'en_US': {'Fork': 'Fork2'},
            'fr_FR': {'Fork': 'Fourchette2'},
        })

        self.assertEqual(view.arch_db, '<form string="X">Bread and cheese<div>Fork2</div></form>')
        self.assertEqual(view.with_context(lang='en_US').arch_db, '<form string="X">Bread and cheese<div>Fork2</div></form>')
        self.assertEqual(view.with_context(lang='fr_FR').arch_db, '<form string="X">Pain et fromage<div>Fourchette2</div></form>')
        self.assertEqual(view.with_context(lang='nl_NL').arch_db, view_nl)

        view.invalidate_recordset()
        self.assertEqual(view.arch_db, '<form string="X">Bread and cheese<div>Fork2</div></form>')
        self.assertEqual(view.with_context(lang='en_US').arch_db, '<form string="X">Bread and cheese<div>Fork2</div></form>')
        self.assertEqual(view.with_context(lang='fr_FR').arch_db, '<form string="X">Pain et fromage<div>Fourchette2</div></form>')
        self.assertEqual(view.with_context(lang='nl_NL').arch_db, view_nl)

        # update translations for fallback values and en_US
        self.env['res.lang']._activate_lang('es_ES')
        self.assertEqual(view.with_context(lang='es_ES').arch_db, '<form string="X">Bread and cheese<div>Fork2</div></form>')
        view.update_field_translations('arch_db', {
            'en_US': {'Fork2': 'Fork3'},
            'es_ES': {'Fork2': 'Tenedor3'},
        })
        self.assertEqual(view.with_context(lang='en_US').arch_db, '<form string="X">Bread and cheese<div>Fork3</div></form>')
        self.assertEqual(view.with_context(lang='es_ES').arch_db, '<form string="X">Bread and cheese<div>Tenedor3</div></form>')

    def test_delay_translations(self):
        archf = '<form string="%s"><div>%s</div><div>%s</div></form>'
        terms_en = ('Knife', 'Fork', 'Spoon')
        terms_fr = ('Couteau', '<i>Fourchette</i>', 'Cuiller')
        view0 = self.create_view(archf, terms_en, fr_FR=terms_fr)

        archf2 = '<form string="%s"><p>%s</p><div>%s</div></form>'
        terms_en2 = ('new Knife', 'Fork', 'Spoon')
        # write en_US with delay_translations
        view0.with_context(lang='en_US', delay_translations=True).arch_db = archf2 % terms_en2
        view0.invalidate_recordset()

        self.assertEqual(
            view0.with_context(lang='en_US').arch_db,
            archf2 % terms_en2,
            'en_US value should be the latest one since it is updated directly',
        )
        self.assertEqual(view0.with_context(lang='en_US', check_translations=True).arch_db, archf2 % terms_en2)

        self.assertEqual(
            view0.with_context(lang='fr_FR').arch_db,
            archf % terms_fr,
            "fr_FR value should keep the same since its translations hasn't been confirmed",
        )
        self.assertEqual(
            view0.with_context(lang='fr_FR', edit_translations=True).arch_db,
            '<form string="'
                '&lt;span '
                     'class=&quot;o_delay_translation&quot; '
                     'data-oe-model=&quot;ir.ui.view&quot; '
                    f'data-oe-id=&quot;{view0.id}&quot; '
                     'data-oe-field=&quot;arch_db&quot; '
                     'data-oe-translation-state=&quot;to_translate&quot; '
                    f'data-oe-translation-source-sha=&quot;{sha256(terms_en2[0].encode()).hexdigest()}&quot;'
                '&gt;'
                    f'{terms_en2[0]}'
                '&lt;/span&gt;"'
            '>'
                '<p>'
                    '<span '
                         'class="o_delay_translation" '
                         'data-oe-model="ir.ui.view" '
                        f'data-oe-id="{view0.id}" '
                         'data-oe-field="arch_db" '
                         'data-oe-translation-state="translated" '
                        f'data-oe-translation-source-sha="{sha256(terms_en2[1].encode()).hexdigest()}"'
                    '>'
                        f'{terms_fr[1]}'
                    '</span>'
                '</p>'
                '<div>'
                    '<span '
                         'class="o_delay_translation" '
                         'data-oe-model="ir.ui.view" '
                        f'data-oe-id="{view0.id}" '
                         'data-oe-field="arch_db" '
                         'data-oe-translation-state="translated" '
                        f'data-oe-translation-source-sha="{sha256(terms_en2[2].encode()).hexdigest()}"'
                    '>'
                        f'{terms_fr[2]}'
                    '</span>'
                '</div>'
            '</form>',
        )
        self.assertEqual(
            view0.with_context(lang='fr_FR', check_translations=True).arch_db,
            archf2 % (terms_en2[0], terms_fr[1], terms_fr[2]),
        )

        self.assertEqual(
            view0.with_context(lang='nl_NL').arch_db,
            archf2 % terms_en2,
            "nl_NL value should fallback to en_US value",
        )
        self.assertEqual(
            view0.with_context(lang='nl_NL', check_translations=True).arch_db,
            archf2 % terms_en2,
        )

        # update and confirm translations
        view0.update_field_translations('arch_db', {'fr_FR': {}})
        self.assertEqual(
            view0.with_context(lang='fr_FR').arch_db,
            archf2 % (terms_en2[0], terms_fr[1], terms_fr[2]),
        )
        self.assertEqual(
            view0.with_context(lang='fr_FR', check_translations=True).arch_db,
            archf2 % (terms_en2[0], terms_fr[1], terms_fr[2]),
        )

    def test_delay_translations_no_term(self):
        archf = '<form string="%s"><div>%s</div><div>%s</div></form>'
        terms_en = ('Knife', 'Fork', 'Spoon')
        terms_fr = ('Couteau', 'Fourchette', 'Cuiller')
        view0 = self.create_view(archf, terms_en, fr_FR=terms_fr)

        archf2 = '<form/>'
        # delay_translations only works when the written value has at least one translatable term
        view0.with_context(lang='en_US', delay_translations=True).arch_db = archf2
        for lang in ('en_US', 'fr_FR', 'nl_NL'):
            self.assertEqual(
                view0.with_context(lang=lang).arch_db,
                archf2,
                f'arch_db for {lang} should be {archf2}',
            )
            self.assertEqual(
                view0.with_context(lang=lang, check_translations=True).arch_db,
                archf2,
                f'arch_db for {lang} should be {archf2} when check_translations',
            )

    def test_translate_xml_select(self):
        # Ensure escaped ampersands in select's options are rendered
        view = self.env['ir.ui.view'].create({
            'type': 'qweb',
            'key': 'test',
            'arch': '<select><option>A&amp;amp;B</option></select>',
        })
        self.assertEqual(
            str(self.env['ir.qweb'].with_context(lang='fr_FR', edit_translations=True)._render('test')),
            '<select>'
                '<option>'
                    '<span data-oe-model="ir.ui.view" '
                    f'data-oe-id="{view.id}" '
                    'data-oe-field="arch_db" '
                    'data-oe-translation-state="to_translate" '
                    f'data-oe-translation-source-sha="925daff9609bfcca0d26f144a1149bcaad0016be35482fbba96588ec7861198f">'
                    'A&amp;B</span></option>'
            '</select>',
        )

    def test_delay_translations_backend_edition(self):
        """ Ensure delayed translations are shown in backend view edition """
        archf = '<form string="%s"><div>%s</div><div>%s</div></form>'
        terms_fr = ('Couteau', 'Fourchette', 'Cuillère')
        terms_en = ('Knife', 'Fork', 'Spoon')
        view0 = self.create_view(archf, terms_fr, en_US=terms_en)
        original_english = view0.arch_db
        new_french = '<form>bonjour monde</form>'
        view0.with_context(lang='fr_FR', delay_translations=True).arch_db = new_french
        self.assertEqual(view0.arch_db, original_english)
        self.assertEqual(view0.with_context(check_translations=True).arch_db, new_french)
        context = ast.literal_eval(self.env.ref('base.action_ui_view').context)
        self.assertTrue(context.get('check_translations'))

    def test_t_call_no_normal_attribute_translation(self):
        self.env['ir.ui.view'].create({
            'type': 'qweb',
            'key': 'test',
            'arch': '<button><t t-out="placeholder"/></button>',
        })
        view0 = self.env['ir.ui.view'].with_context(lang='fr_FR', edit_translations=True).create({
            'type': 'qweb',
            'arch': '<t t-call="test" placeholder="hello"/>',
        })
        self.assertEqual(view0._render_template(view0.id, {'hello': 'world'}), '<button>world</button>')
        self.assertEqual(view0.arch_db, '<t t-call="test" placeholder="hello"/>')

        view0.arch = '<t t-call="test" placeholder.translate="hello"/>'
        translate_node = (
            f'<span data-oe-model="ir.ui.view" data-oe-id="{view0.id}"'
            ' data-oe-field="arch_db" data-oe-translation-state="to_translate"'
            ' data-oe-translation-source-sha="2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824">hello</span>'
        )
        self.assertEqual(view0._render_template(view0.id), f'<button>{translate_node}</button>')
        translate_attr = translate_node.replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
        self.assertEqual(view0.arch_db, f'<t t-call="test" placeholder.translate="{translate_attr}"/>')

    def test_update_field_translations_source_lang(self):
        """ call update_field_translations with source_lang """
        archf = '<form string="%s"><div>%s</div><div>%s</div></form>'
        terms_en = ('Knife', 'Fork', 'Spoon')
        view1 = self.create_view(archf, terms_en)

        # update when fr_FR is not in the jsonb
        # the fr_FR source value falls back to the en_US value
        view1.update_field_translations('arch_db', {
            'fr_FR': {
                'Knife': 'Couteau',
                'Fork': 'Fourchette',
            },
        }, source_lang='fr_FR')
        self.assertEqual(view1.with_context(lang='en_US').arch_db, archf % ('Knife', 'Fork', 'Spoon'))
        self.assertEqual(view1.with_context(lang='fr_FR').arch_db, archf % ('Couteau', 'Fourchette', 'Spoon'))

        view1.update_field_translations('arch_db', {
            'en_US': {
                'Couteau': 'knife',
                'Fourchette': 'fork',
                'Spoon': 'spoon',
            },
            'fr_FR': {
                'Spoon': 'Cuiller',
            },
        }, source_lang='fr_FR')
        self.assertEqual(view1.with_context(lang='en_US').arch_db, archf % ('knife', 'fork', 'spoon'))
        self.assertEqual(view1.with_context(lang='fr_FR').arch_db, archf % ('Couteau', 'Fourchette', 'Cuiller'))

    def test_update_field_translations_empty_str(self):
        """ translate a value to empty will fall back it to the source """
        archf = '<form string="%s"><div>%s</div><div>%s</div></form>'
        terms_en = ('Knife', 'Fork', 'Spoon')
        terms_fr = ('Couteau', 'Fourchette', 'Cuiller')
        view1 = self.create_view(archf, terms_en, fr_FR=terms_fr)

        view1.update_field_translations('arch_db', {
            'en_US': {
                'Fork': 'fork',
                'Spoon': '',
            },
            'fr_FR': {
                'Knife': '',
                'Fork': False,
            },
        })
        self.assertEqual(view1.with_context(lang='en_US').arch_db, archf % ('Knife', 'fork', 'Spoon'))
        self.assertEqual(view1.with_context(lang='fr_FR').arch_db, archf % ('Knife', 'Fork', 'Cuiller'))

    def test_update_field_translations_partially(self):
        # partially translate en_US
        xml = '<form><div>%s</div><div>%s</div></form>'
        # xml developed in fr_FR
        view1 = self.env['ir.ui.view'].with_context(lang='fr_FR').create({
            'name': 'view_1',
            'model': 'test_tools.partner',
            'arch': xml % ('Pomme', 'Poire'),  # with typo
        })  # with typo
        # jsonb column value:
        # {
        #     "en_US": "<form><div>Pomme</div><div>Banane</div></form>",
        #     "fr_FR": "<form><div>Pomme</div><div>Banane</div></form>"
        # }
        view1_us = view1.with_context(lang='en_US')
        view1_fr = view1.with_context(lang='fr_FR')
        view1.update_field_translations('arch_db', {'en_US': {'Pomme': 'Apple'}})
        self.assertEqual(view1_us.arch_db, xml % ('Apple', 'Poire'))
        self.assertEqual(view1_fr.arch_db, xml % ('Pomme', 'Poire'))
        view1.update_field_translations('arch_db', {'en_US': {'Poire': 'Pear'}})
        self.assertEqual(view1_us.arch_db, xml % ('Apple', 'Pear'))  # all en_US terms should be translated
        self.assertEqual(view1_fr.arch_db, xml % ('Pomme', 'Poire'))  # fr_FR shouldn't be changed

    def test_update_field_translations_typofix(self):
        # as a side effect of the behavior in test_update_field_translations_partially
        # term update in one language won't be populated to other translated language values
        self.env['res.lang']._activate_lang('en_GB')
        # fix typo / update terms in en_US
        xml = '<form><div>%s</div><div>%s</div><div>%s</div></form>'
        # xml developed in en_GB
        view1 = self.env['ir.ui.view'].with_context(lang='en_GB').create({
            'name': 'view_1',
            'model': 'test_tools.partner',
            'arch': xml % ('Footbell', 'Clbus', 'Rakning'),  # with typo
        })
        view1.update_field_translations('arch_db', {'en_US': {'Footbell': 'SocceR'}})  # still with a typo
        # jsonb column value:
        # {
        #     "en_US": "<form><div>SocceR</div><div>Clbus</div><div>Rakning</div></form>",
        #     "en_GB": "<form><div>Footbell</div><div>Clbus</div><div>Rakning</div></form>"
        # }
        view1_us = view1.with_context(lang='en_US')
        view1_gb = view1.with_context(lang='en_GB')
        view1_fr = view1.with_context(lang='fr_FR')
        # fix "Clbus" in en_GB
        view1.update_field_translations('arch_db', {'en_GB': {'Clbus': 'Clubs'}})
        self.assertEqual(view1_us.arch_db, xml % ('SocceR', 'Clbus', 'Rakning'))  # nothing should be fixed in en_US
        self.assertEqual(view1_gb.arch_db, xml % ('Footbell', 'Clubs', 'Rakning'))  # "Clbus" should be fixed in en_GB
        self.assertEqual(view1_fr.arch_db, xml % ('SocceR', 'Clbus', 'Rakning'))  # fr_FR should fall back to en_US
        # fix "SocceR" in en_US and "Footbell" in en_GB
        view1.update_field_translations('arch_db', {'en_US': {'SocceR': 'Soccer'}, 'en_GB': {'SocceR': 'Football'}})  # always use old_en_terms to update
        self.assertEqual(view1_us.arch_db, xml % ('Soccer', 'Clbus', 'Rakning'))  # "SocceR" should be fixed in en_US
        self.assertEqual(view1_gb.arch_db, xml % ('Football', 'Clubs', 'Rakning'))  # "Clbus" should be fixed in en_GB
        self.assertEqual(view1_fr.arch_db, xml % ('Soccer', 'Clbus', 'Rakning'))
        # fix "Rakning" in en_US
        view1.update_field_translations('arch_db', {'en_US': {'Rakning': 'Ranking'}})
        self.assertEqual(view1_us.arch_db, xml % ('Soccer', 'Clbus', 'Ranking'))  # "Rakning" should be fixed in en_US
        self.assertEqual(view1_gb.arch_db, xml % ('Football', 'Clubs', 'Rakning'))  # "Rakning" isn't fixed in en_GB
        self.assertEqual(view1_us.arch_db, xml % ('Soccer', 'Clbus', 'Ranking'))  # fr_FR should fall back to en_US


@tagged('at_install', '-post_install')
class TestXMLDuplicateTranslations(TransactionCase):
    """
    duplicate translations are not supported
    this test is only used to describe all tricky behaviours
    """
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('fr_FR')
        cls.env['res.lang']._activate_lang('es_ES')

        cls.xml = '<form><div>%s</div><div>%s</div></form>'
        cls.view1 = cls.env['ir.ui.view'].with_context(lang='fr_FR').create({
            'name': 'view_1',
            'model': 'test_tools.partner',
            'arch': cls.xml % ('un étudiant', 'une étudiante'),
        })
        # jsonb column value:
        # {
        #     "en_US": "<form><div>un étudiant</div><div>une étudiante</div></form>",
        #     "fr_FR": "<form><div>un étudiant</div><div>une étudiante</div></form>",
        # }
        cls.view1_en = cls.view1.with_context(lang='en_US')
        cls.view1_fr = cls.view1.with_context(lang='fr_FR')
        cls.view1_es = cls.view1.with_context(lang='es_ES')
        # translate 2 fr_FR terms to one en_US term
        cls.view1.update_field_translations('arch_db', {
            'en_US': {'un étudiant': 'a student', 'une étudiante': 'a student'},
            'es_ES': {'un étudiant': 'un estudiante', 'une étudiante': 'una estudiante'},
        })

    # intuitive behaviour
    def test_update_field_translations_result(self):
        # the field value for en_US has 2 same terms
        self.assertEqual(self.view1_en.arch_db, self.xml % ('a student', 'a student'))
        # the field value for fr_FR has two different terms
        self.assertHTMLEqual(self.view1_fr.arch_db, self.xml % ('un étudiant', 'une étudiante'))
        # the field value for es_SP has two different terms
        self.assertHTMLEqual(self.view1_es.arch_db, self.xml % ('un estudiante', 'una estudiante'))
        # jsonb column value:
        # {
        #     "en_US": "<form><div>a student</div><div>a student</div></form>",
        #     "fr_FR": "<form><div>un étudiant</div><div>une étudiante</div></form>",
        #     "es_ES": "<form><div>un estudiante</div><div>una estudiante</div></form>"
        # }

    # tricky behaviour
    def test_update_field_translations_again(self):
        # confirm translation for es_SP
        self.view1.update_field_translations('arch_db', {'es_ES': {}})
        self.assertEqual(self.view1_en.arch_db, self.xml % ('a student', 'a student'))
        self.assertEqual(self.view1_fr.arch_db, self.xml % ('un étudiant', 'une étudiante'))
        self.assertEqual(self.view1_es.arch_db, self.xml % ('un estudiante', 'una estudiante'))

        # capitalize the en_US
        self.view1.update_field_translations('arch_db', {'en_US': {'a student': 'A STUDENT'}})
        self.assertEqual(self.view1_en.arch_db, self.xml % ('A STUDENT', 'A STUDENT'))
        self.assertEqual(self.view1_fr.arch_db, self.xml % ('un étudiant', 'une étudiante'))
        self.assertEqual(self.view1_es.arch_db, self.xml % ('un estudiante', 'una estudiante'))

        # capitalize 'un étudiant' in fr_FR only
        self.view1.update_field_translations('arch_db', {'fr_FR': {'A STUDENT': 'UNE ÉTUDIANTE'}})
        self.assertEqual(self.view1_en.arch_db, self.xml % ('A STUDENT', 'A STUDENT'))
        self.assertEqual(self.view1_fr.arch_db, self.xml % ('UNE ÉTUDIANTE', 'UNE ÉTUDIANTE'))  # 'un étudiant' is dropped
        self.assertEqual(self.view1_es.arch_db, self.xml % ('un estudiante', 'una estudiante'))

    # tricky behaviour
    def test_get_field_translations(self):
        """ open the translation dialog from the form view

        the field value and the translation dialog / translation mapping are
        not consistent
        """

        # there is only one term for fr_FR in the translation dialog
        # {'lang': 'fr_FR', 'src': 'a student', 'value': 'un étudiant'} is missing
        # because the fr_FR term 'une étudiante' appears after the 'un étudiant' and overwrites the translation mapping
        # same for the es_SP
        self.assertItemsEqual(self.view1.get_field_translations('arch_db')[0], [
            {'lang': 'en_US', 'source': 'a student', 'value': ''},
            {'lang': 'fr_FR', 'source': 'a student', 'value': 'une étudiante'},
            {'lang': 'es_ES', 'source': 'a student', 'value': 'una estudiante'},
        ])

    # tricky behaviour
    def test_write(self):
        """ add one more div without changing any term

        translations are lost when 2 other language terms are translated to the
        same term in the current language value
        """

        # write in fr_FR
        new_xml1 = '<form><div>%s</div><div>%s</div><div/></form>'
        self.view1_fr.arch = new_xml1 % ('un étudiant', 'une étudiante')
        self.assertEqual(self.view1_en.arch_db, new_xml1 % ('a student', 'a student'))
        self.assertEqual(self.view1_fr.arch_db, new_xml1 % ('un étudiant', 'une étudiante'))
        self.assertEqual(self.view1_es.arch_db, new_xml1 % ('un estudiante', 'una estudiante'))

        # write in en_US
        new_xml2 = '<form><div>%s</div><div>%s</div><div/><div/></form>'
        self.view1_en.arch = new_xml2 % ('a student', 'a student')
        self.assertEqual(self.view1_en.arch_db, new_xml2 % ('a student', 'a student'))
        self.assertEqual(self.view1_fr.arch_db, new_xml2 % ('une étudiante', 'une étudiante'))  # 'un étudiant' is dropped
        self.assertEqual(self.view1_es.arch_db, new_xml2 % ('una estudiante', 'una estudiante'))  # 'un estudiante' is dropped

    def test_copy(self):
        """ copy record

        translations are kept when 2 other language terms are translated to the
        same term in the current language value
        """

        # copy the record in fr_FR
        view1_fr_copy = self.view1_fr.copy({'name': 'view1_fr_copy'})
        self.assertEqual(view1_fr_copy.with_context(lang='en_US').arch_db, self.xml % ('a student', 'a student'))
        self.assertEqual(view1_fr_copy.arch_db, self.xml % ('un étudiant', 'une étudiante'))
        self.assertEqual(view1_fr_copy.with_context(lang='es_ES').arch_db, self.xml % ('un estudiante', 'una estudiante'))

        # copy the record in en_US
        view1_en_copy = self.view1_en.copy({'name': 'view1_us_copy'})
        self.assertEqual(view1_en_copy.arch_db, self.xml % ('a student', 'a student'))
        self.assertEqual(view1_en_copy.with_context(lang='fr_FR').arch_db, self.xml % ('un étudiant', 'une étudiante'))
        self.assertEqual(view1_en_copy.with_context(lang='es_ES').arch_db, self.xml % ('un estudiante', 'una estudiante'))


@tagged('at_install', '-post_install')
class TestHTMLTranslation(TransactionCase):
    def test_write_non_existing(self):
        html = '''
<h1>My First Heading</h1>
<p>My first paragraph.</p>
'''
        company = self.env['test_tools.company'].browse(9999)
        company.report_footer = html
        self.assertHTMLEqual(company.report_footer, html)
        # flushing on non-existing records does not break for scalar fields; the
        # same behavior is expected for translated fields
        company.flush_recordset()

    def test_delay_translations_no_term(self):
        self.env['res.lang']._activate_lang('fr_FR')
        self.env['res.lang']._activate_lang('nl_NL')
        Translatable = self.env['translatable.cases']
        translatable0 = Translatable.create({'structured_html': '<h1>Knife</h1>'})
        translatable0.update_field_translations('structured_html', {'fr_FR': {'Knife': 'Couteau'}})

        for html in ('<h1></h1>', '', False):
            # delay_translations only works when the written value has at least one translatable term
            translatable0.with_context(lang='en_US', delay_translations=True).structured_html = html
            for lang in ('en_US', 'fr_FR', 'nl_NL'):
                self.assertEqual(
                    translatable0.with_context(lang=lang).structured_html,
                    html,
                    f'report_footer for {lang} should be {html}',
                )
                self.assertEqual(
                    translatable0.with_context(lang=lang, check_translations=True).structured_html,
                    html,
                    f'report_footer for {lang} should be {html} when check_translations',
                )


@tagged('at_install', '-post_install')
class TestStoredTranslations(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('fr_FR')
        cls.env['res.lang']._activate_lang('nl_NL')

    # use methods instead of cls.field because of `Field.__get__` descriptor
    def _get_char_field(self):
        """Get name field with translate=True"""
        char_field = fields.Char()
        char_field.translate = True
        return char_field

    def _get_xml_field(self):
        """Get xml field with translate=xml_translate (callable)"""
        xml_field = fields.Text()
        xml_field.translate = xml_translate
        return xml_field

    def _get_html_field(self):
        """Get html field with translate=html_translate (callable)"""
        html_field = fields.Html()
        html_field.translate = html_translate
        return html_field

    # --- fallback_langs() tests ---

    def test_fallback_langs(self):
        """fallback_langs returns the correct fallback languages."""
        self.assertEqual(StoredTranslations.fallback_langs('en_US'), ('en_US',))
        self.assertEqual(StoredTranslations.fallback_langs('fr_FR'), ('fr_FR', 'en_US'))
        self.assertEqual(StoredTranslations.fallback_langs('_en_US'), ('_en_US', 'en_US'))
        self.assertEqual(StoredTranslations.fallback_langs('_fr_FR'), ('_fr_FR', 'fr_FR', '_en_US', 'en_US'))

    # --- _get_translation_dictionary() tests ---

    def test_get_translation_dictionary(self):
        char_field = self._get_char_field()
        html_field = self._get_html_field()

        mapping = StoredTranslations._get_translation_dictionary(
            char_field,
            'Knife',
            {'fr_FR': 'Couteau', 'nl_NL': 'Mes'},
        )
        self.assertEqual(
            mapping,
            {'Knife': {'fr_FR': 'Couteau', 'nl_NL': 'Mes'}},
        )

        mapping = StoredTranslations._get_translation_dictionary(
            html_field,
            '<p>Knife</p><p>Fork</p>',
            {
                'fr_FR': '<p>Couteau</p><p>Fourchette</p>',
                'nl_NL': '<p>Mes</p><p>Vork</p>',
            },
        )
        self.assertEqual(
            mapping,
            {
                'Knife': {'fr_FR': 'Couteau', 'nl_NL': 'Mes'},
                'Fork': {'fr_FR': 'Fourchette', 'nl_NL': 'Vork'},
            },
        )

        mapping = StoredTranslations._get_translation_dictionary(
            char_field, '', {'fr_FR': 'Couteau'},
        )
        self.assertEqual(mapping, {'': {'fr_FR': 'Couteau'}})

        mapping = StoredTranslations._get_translation_dictionary(
            char_field, '', {'fr_FR': ''},
        )
        self.assertEqual(mapping, {'': {'fr_FR': ''}})

        mapping = StoredTranslations._get_translation_dictionary(
            html_field,
            '<div></div>',
            {'fr_FR': '<div></div>'},
        )
        self.assertEqual(mapping, {})

        # Markup source/target → str keys and values to avoid double quotes in PO export
        mapping = StoredTranslations._get_translation_dictionary(
            char_field,
            Markup('Knife'),
            {'fr_FR': Markup('Couteau')},
        )
        self.assertEqual(mapping, {'Knife': {'fr_FR': 'Couteau'}})
        key = next(iter(mapping))
        self.assertIs(type(key), str)
        self.assertIs(type(mapping[key]['fr_FR']), str)

    def test_get_translation_dictionary_bad_from_lang_value(self):
        char_field = self._get_char_field()
        html_field = self._get_html_field()

        # non-str source → no terms
        for source in (False, None):
            mapping = StoredTranslations._get_translation_dictionary(
                char_field, source, {'fr_FR': 'Couteau'},
            )
            self.assertEqual(mapping, {})

            mapping = StoredTranslations._get_translation_dictionary(
                html_field, source, {'fr_FR': 'Couteau'},
            )
            self.assertEqual(mapping, {})

    def test_get_translation_dictionary_missing_to_lang_values(self):
        char_field = self._get_char_field()
        html_field = self._get_html_field()

        mapping = StoredTranslations._get_translation_dictionary(
            char_field, 'Knife', {},
        )
        self.assertEqual(mapping, {'Knife': {}})

        mapping = StoredTranslations._get_translation_dictionary(
            html_field, '<p>Knife</p>', {},
        )
        self.assertEqual(mapping, {'Knife': {}})

    def test_get_translation_dictionary_bad_to_lang_values(self):
        # bad to_lang_values will fallback to the from_lang_value
        char_field = self._get_char_field()
        html_field = self._get_html_field()

        mapping = StoredTranslations._get_translation_dictionary(
            char_field,
            'Knife',
            {'fr_FR': 'Couteau', 'nl_NL': False, 'es_ES': None},
        )
        self.assertEqual(
            mapping,
            {'Knife': {'fr_FR': 'Couteau', 'nl_NL': 'Knife', 'es_ES': 'Knife'}},
        )

        mapping = StoredTranslations._get_translation_dictionary(
            html_field,
            '<p>Knife</p><p>Fork</p>',
            {'fr_FR': '<p>Couteau</p>', 'nl_NL': None, 'es_ES': False},  # term number mismatch
        )
        self.assertEqual(
            mapping,
            {
                'Knife': {'fr_FR': 'Knife', 'nl_NL': 'Knife', 'es_ES': 'Knife'},
                'Fork': {'fr_FR': 'Fork', 'nl_NL': 'Fork', 'es_ES': 'Fork'},
            },
        )

    # --- dict read tests ---
    # --- __getitem__, __contains__, get ---

    def test_getitem(self):
        st = StoredTranslations({
            'en_US': 'English',
            'fr_FR': 'French',
            'nl_NL': 'Dutch',
            '_nl_NL': '_Dutch',
        })
        self.assertEqual(st['en_US'], 'English')
        self.assertEqual(st['_en_US'], 'English')
        self.assertEqual(st['fr_FR'], 'French')
        self.assertEqual(st['_fr_FR'], 'French')
        self.assertEqual(st['nl_NL'], 'Dutch')
        self.assertEqual(st['_nl_NL'], '_Dutch')
        self.assertEqual(st['es_ES'], 'English')
        self.assertEqual(st['_es_ES'], 'English')

    def test_contains(self):
        st = StoredTranslations({
            'en_US': 'English',
            'fr_FR': 'French',
        })
        self.assertIn('en_US', st)
        self.assertIn('_en_US', st)
        self.assertIn('fr_FR', st)
        self.assertIn('_fr_FR', st)
        self.assertIn('nl_NL', st)
        self.assertIn('_nl_NL', st)

    def test_get(self):
        st = StoredTranslations({
            'en_US': 'English',
            'fr_FR': 'French',
            'nl_NL': 'Dutch',
            '_nl_NL': '_Dutch',
        })
        self.assertEqual(st.get('en_US'), 'English')
        self.assertEqual(st.get('_en_US'), 'English')
        self.assertEqual(st.get('fr_FR'), 'French')
        self.assertEqual(st.get('_fr_FR'), 'French')
        self.assertEqual(st.get('nl_NL'), 'Dutch')
        self.assertEqual(st.get('_nl_NL'), '_Dutch')
        self.assertEqual(st.get('es_ES'), 'English')
        self.assertEqual(st.get('_es_ES'), 'English')

    # illegal data: pin current best-effort behavior (not a contract; may change)
    def test_read_none_value(self):
        st = StoredTranslations({'en_US': 'English', 'fr_FR': None})  # illegal: fr_FR is None
        self.assertEqual(st['fr_FR'], 'English')  # consistent with sql query result

    # illegal data: pin current best-effort behavior (not a contract; may change)
    def test_read_missing_en(self):
        st = StoredTranslations({'fr_FR': 'French'})  # illegal: en_US is missing
        with self.assertLogs('odoo.tools.translate', level='WARNING') as cm:
            result = st['en_US']
        self.assertIsNone(result)
        self.assertTrue(any("no translation for 'en_US'" in m for m in cm.output))

    # --- normalize() / validate() tests ---

    def test_validate_success(self):
        """validated with valid data passes without modification."""
        char_field = self._get_char_field()
        st = StoredTranslations({
            'en_US': 'English',
            'fr_FR': 'French',
        })
        st.validate(self.env, char_field)
        result = st.normalize(self.env, char_field)
        self.assertEqual(dict(result), {
            'en_US': 'English',
            'fr_FR': 'French',
        })

        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<div>English</div>',
            '_en_US': '<p>English</p>',
            'fr_FR': '<p>French</p>',
        })
        st.validate(self.env, html_field)
        result = st.normalize(self.env, html_field)
        self.assertEqual(dict(result), {
            'en_US': '<div>English</div>',
            '_en_US': '<p>English</p>',
            'fr_FR': '<p>French</p>',
        })

        st = StoredTranslations({
            'en_US': '<div>English</div>',
            'fr_FR': '<div>English</div>',
        })
        with patch.object(html_field, 'translate', wraps=html_field.translate) as mocked_translate:
            st.validate(self.env, html_field)
            self.assertEqual(mocked_translate.call_count, 0)

    def test_validate_languages(self):
        """validated with invalid languages."""
        char_field = self._get_char_field()
        st = StoredTranslations({
            'en_US': 'English',
            'fr_FR': 'French',
            'fr_BE': 'Invalid',  # non-active language
        })
        with self.assertRaises(ValidationError):
            st.validate(self.env, char_field)
        result = st.normalize(self.env, char_field)
        self.assertEqual(dict(result), {
            'en_US': 'English',
            'fr_FR': 'French',
            # fr_BE should be popped since the it is not active language
        })

        st = StoredTranslations({
            'en_US': 'English',
            '_en_US': 'Invalid',  # technical language
            'fr_FR': 'French',
        })
        with self.assertRaises(ValidationError):
            st.validate(self.env, char_field)
        result = st.normalize(self.env, char_field)
        self.assertEqual(dict(result), {
            'en_US': 'English',
            # _en_US should be popped for `field.translate is True`
            'fr_FR': 'French',
        })

        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<div>English</div>',
            'fr_FR': '<div>French</div>',
            'fr_BE': '<div>Invalid</div>',  # non-active language
        })
        with self.assertRaises(ValidationError):
            st.validate(self.env, html_field)
        result = st.normalize(self.env, html_field)
        self.assertEqual(dict(result), {
            'en_US': '<div>English</div>',
            'fr_FR': '<div>French</div>',
            # fr_BE should be popped since the it is not active language
        })

        st = StoredTranslations({
            'en_US': '<p>Old English</p>',
            'fr_FR': '<div>French</div>',
            '_en_US': '<div>English</div>',  # technical language
        })
        st.validate(self.env, html_field)  # no error should be raised
        result = st.normalize(self.env, html_field)
        self.assertEqual(dict(result), {
            'en_US': '<p>Old English</p>',
            'fr_FR': '<div>French</div>',
            '_en_US': '<div>English</div>',  # should be kept for callable(field.translate)
        })

    def test_validate_none_value(self):
        """validated with None value."""
        char_field = self._get_char_field()
        st = StoredTranslations({
            'en_US': 'English',
            'fr_FR': None,
        })
        with self.assertRaises(ValidationError):
            st.validate(self.env, char_field)
        result = st.normalize(self.env, char_field)
        self.assertEqual(dict(result), {
            'en_US': 'English',
            # fr_FR should be popped since it has None value
        })

        st = StoredTranslations({
            'en_US': None,
            'fr_FR': 'French',
        })
        with self.assertRaises(ValidationError):
            st.validate(self.env, char_field)
        result = st.normalize(self.env, char_field)
        self.assertEqual(dict(result), {
            'en_US': 'French',  # en_US should be popped and refilled
            'fr_FR': 'French',
        })

        st = StoredTranslations({
            'en_US': None,
            'fr_FR': None,
        })
        with self.assertRaises(ValidationError):
            st.validate(self.env, char_field)
        result = st.normalize(self.env, char_field)
        self.assertIsNone(result)

    def test_validate_missing_en_us(self):
        """validated with missing en_US."""
        char_field = self._get_char_field()
        st = StoredTranslations({
            'fr_FR': 'French',
            'nl_NL': 'Dutch',
        })
        with self.assertRaises(ValidationError):
            st.validate(self.env, char_field)
        result = st.normalize(self.env, char_field)
        self.assertEqual(dict(result), {
            'en_US': 'French',  # en_US should be added
            'fr_FR': 'French',
            'nl_NL': 'Dutch',
        })

        st = StoredTranslations({})
        with self.assertRaises(ValidationError):
            st.validate(self.env, char_field)
        result = st.normalize(self.env, char_field)
        self.assertIsNone(result)

    def test_validate_technical_languages(self):
        """validated with technical languages"""
        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<div>Hello</div>',
            '_en_US': '<p>Hello</p>',
            '_fr_FR': '<p>Bonjour</p>',  # has _fr_FR but not fr_FR
            'nl_NL': '<p>Hallo</p>',
        })
        with self.assertRaises(ValidationError):
            st.validate(self.env, html_field)
        result = st.normalize(self.env, html_field)
        self.assertEqual(dict(result), {
            'en_US': '<div>Hello</div>',
            '_en_US': '<p>Hello</p>',
            'fr_FR': '<div>Hello</div>',  # _fr_FR should be added with en_US value
            '_fr_FR': '<p>Bonjour</p>',
            'nl_NL': '<p>Hallo</p>',
        })

    def test_validate_callable_translate(self):
        """validated with callable(field.translate)"""
        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<div>Hello</div>',
            'fr_FR': '<div>Bonjour</div>',
            '_fr_FR': '<p>Bonjour</p>',  # different structure from en_US
        })
        with self.assertRaises(ValidationError):
            st.validate(self.env, html_field)
        result = st.normalize(self.env, html_field)
        self.assertEqual(dict(result), {
            'en_US': '<div>Hello</div>',
            # fr_FR and _fr_FR are popped since they have different structure from en_US
        })

    # --- written() tests ---

    def test_written_empty_translation_dict(self):
        """written with empty translation_dict returns early."""
        html_field = self._get_html_field()
        st = StoredTranslations({})
        result = st.written(self.env, html_field, {})
        self.assertIsNone(result)

        st = StoredTranslations({'fr_FR': '<div>French</div>'})
        result = st.written(self.env, html_field, {})
        self.assertEqual(dict(result), {'en_US': '<div>French</div>', 'fr_FR': '<div>French</div>'})  # should auto fix en_US

    def test_written_to_empty_stored_translations(self):
        """written to empty StoredTranslations updates values."""
        html_field = self._get_html_field()
        st = StoredTranslations({})
        translation_dict = {
            'fr_FR': ParsedTranslation(html_field, '<div>New French</div>'),
            'nl_NL': ParsedTranslation(html_field, '<div>New Dutch</div>'),
        }
        result = st.written(self.env, html_field, translation_dict)
        self.assertEqual(dict(result), {
            'en_US': '<div>New French</div>',
            'fr_FR': '<div>New French</div>',
            'nl_NL': '<div>New Dutch</div>',
        })

        st = StoredTranslations({})
        result = st.written(self.env, html_field, {})
        self.assertIsNone(result)

    def test_written_model_terms_translations_terms_only(self):
        """written for model terms translated fields (`callable(field.translate)`) without terms updated only"""
        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<p>Old Knife</p>',
            '_en_US': '<div>Knife</div>',
            'fr_FR': '<p>Vieux Couteau</p>',
            '_fr_FR': '<div>Couteau</div>',
        })
        translation_dict = {
            'nl_NL': ParsedTranslation(html_field, '<div>Mes</div>'),  # new translation for nl_NL
            'fr_FR': ParsedTranslation(html_field, '<div>Couteau</div>'),  # confirm the fr_FR translation is not changed
        }
        result = st.written(self.env, html_field, translation_dict)
        self.assertEqual(dict(result), {
            'en_US': '<p>Old Knife</p>',  # delay translation for en_US is kept
            '_en_US': '<div>Knife</div>',  # en_US term translation shouldn't be lost
            'fr_FR': '<div>Couteau</div>',  # confirms old value
            'nl_NL': '<div>Mes</div>',  # use new translation mapping Knife -> Mes
        })

    def test_written_model_terms_translations_content_change(self):
        """written for model terms translated fields (`callable(field.translate)`) with content changes"""
        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<div>Knife</div>',
            'fr_FR': '<p>Couteau</p>',
            '_fr_FR': '<div>Couteau</div>',
            'nl_NL': '<p>Mes</p>',
            '_nl_NL': '<div>Mes</div>',
        })
        translation_dict = {
            'en_US': ParsedTranslation(html_field, '<div>Knife</div><div>Fork</div>'),
            'fr_FR': ParsedTranslation(html_field, '<div>Couteau</div><div>Fourchette</div>'),
        }
        result = st.written(self.env, html_field, translation_dict)
        self.assertEqual(dict(result), {
            'en_US': '<div>Knife</div><div>Fork</div>',
            'fr_FR': '<div>Couteau</div><div>Fourchette</div>',
            'nl_NL': '<div>Mes</div><div>Fork</div>',
        })

    def test_written_model_terms_translations_content_change_delay_translations(self):
        """written for model terms translated fields (`callable(field.translate)`) with `delay_translations=True`"""
        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<p>Knife</p>',
            'fr_FR': '<div>Couteau</div>',
            '_fr_FR': '<p>Couteau</p>',
            'nl_NL': '<div>Mes</div>',
            '_nl_NL': '<p>Mes</p>',
        })
        translation_dict = {
            'en_US': ParsedTranslation(html_field, '<div>Fork</div>'),
            'fr_FR': ParsedTranslation(html_field, '<div>Fourchette</div>'),
        }
        result = st.written(self.env, html_field, translation_dict, delay_translations=True)
        self.assertEqual(dict(result), {
            'en_US': '<div>Fork</div>',
            'fr_FR': '<div>Fourchette</div>',
            'nl_NL': '<div>Mes</div>',  # delay translation for nl_NL is kept
            '_nl_NL': '<div>Fork</div>',
        })

        st = StoredTranslations({
            'en_US': '<p>Knife</p>',
            'fr_FR': '<div>Couteau</div>',
            '_fr_FR': '<p>Couteau</p>',
            'nl_NL': '<div>Mes</div>',
            '_nl_NL': '<p>Mes</p>',
        })
        translation_dict = {
            'en_US': ParsedTranslation(html_field, '<div>Knife</div>'),
            'fr_FR': ParsedTranslation(html_field, '<div>Couteau</div>'),
        }
        result = st.written(self.env, html_field, translation_dict, delay_translations=True)
        self.assertEqual(dict(result), {
            'en_US': '<div>Knife</div>',
            'fr_FR': '<div>Couteau</div>',
            'nl_NL': '<div>Mes</div>',  # new _nl_NL is the same as the old nl_NL, merge them into nl_NL
        })

    def test_written_model_terms_translations_close_match(self):
        """written can migrate term translations from an old term to a new close term"""
        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<p>placeholder</p>',
            '_en_US': '<div>Hella World</div>',  # typo "Hella"
            'fr_FR': '<p>Bonjour le monde</p>',
            '_fr_FR': '<div>Bonjour le monde</div>',
        })
        translation_dict = {
            'en_US': ParsedTranslation(html_field, '<div>Hello World</div>'),
        }
        result = st.written(self.env, html_field, translation_dict)
        self.assertEqual(dict(result), {
            'en_US': '<div>Hello World</div>',
            'fr_FR': '<div>Bonjour le monde</div>',
        })

        st = StoredTranslations({
            'en_US': '<p>placeholder</p>',
            '_en_US': '<div>Hella World</div><div>Hello World</div>',  # typo "Hella"
            'fr_FR': '<p>Bonjaur le monde</p><div>Bonjour le monde</div>',  # typo "Bonjaur"
            '_fr_FR': '<p>Bonjaur le monde</p><div>Bonjour le monde</div>',
        })
        translation_dict = {
            'en_US': ParsedTranslation(html_field, '<div>Hello World</div><div>Hello World</div>'),
        }
        result = st.written(self.env, html_field, translation_dict)
        self.assertEqual(dict(result), {
            'en_US': '<div>Hello World</div><div>Hello World</div>',
            'fr_FR': '<div>Bonjour le monde</div><div>Bonjour le monde</div>',
        })

    def test_written_model_terms_translations_close_match_term_adapter(self):
        """written with `adapt_close_terms=True` adapts close terms with term_adapter."""
        xml_field = self._get_xml_field()
        st = StoredTranslations({
            'en_US': '<form>English<div><i>English</i></div><div><span invisible="1">English</span></div></form>',
            'fr_FR': '<form>French<div><i>French</i></div><div><span invisible="1">French</span></div></form>',
        })
        translation_dict = {
            # old text term 'English' is removed
            # old xml term '<i>English</i>' is removed
            # old xml term '<span invisible="1">English</span>' is removed
            # new xml term '<span invisible="0">English</span>' shares the same text with all old terms
            # but is close to '<span invisible="1">English</span>' and shares the same html structure
            # should reuse and adapt the translation mapping for the old xml term '<span invisible="1">English</span>'
            'en_US': ParsedTranslation(xml_field, '<form><div><span invisible="0">English</span></div></form>'),
        }
        result = st.written(self.env, xml_field, translation_dict, adapt_close_terms=True)
        self.assertEqual(dict(result), {
            'en_US': '<form><div><span invisible="0">English</span></div></form>',
            'fr_FR': '<form><div><span invisible="0">French</span></div></form>',  # <span invisible="1">French</span> is adapted to <span invisible="1">French</span>
        })

    def test_written_model_terms_translations_term_no_get_text_content(self):
        """Ensure terms without text content do not trigger incorrect translation migration."""
        html_field = self._get_html_field()
        self.assertEqual(html_field.translate.get_text_content('<span help="Knife"></span>'), '')
        self.assertEqual(html_field.translate.get_text_content('<span title="Knife"></span>'), '')
        st = StoredTranslations({
            'en_US': '<div><span help="Knife"></span></div><div><span help="Fork"></span></div>',
            'fr_FR': '<div><span help="Couteau"></span></div><div><span help="Fourchette"></span></div>',
        })
        result = st.written(self.env, html_field, ({
            'fr_FR': ParsedTranslation(html_field, '<div><span title="Couteau"></span></div><div><span title="Fourchette"></span></div>'),
        }))
        self.assertEqual(dict(result), {
            'en_US': '<div><span title="Couteau"></span></div><div><span title="Fourchette"></span></div>',
            'fr_FR': '<div><span title="Couteau"></span></div><div><span title="Fourchette"></span></div>',
        })

    def test_written_model_terms_translations_close_match_term_adapter_skip(self):
        """written with `adapt_close_terms=True` skips migration."""
        field = self._get_xml_field()
        st = StoredTranslations({
            'en_US': '<form><i>English</i><div><span invisible="1">English</span></div></form>',
            'fr_FR': '<form><i>French</i><div><span invisible="1">French</span></div></form>',
        })
        translation_dict = {
            # old xml text term '<i>English</i>' is removed
            # old xml term '<span invisible="1">English</span></div>' is removed
            # new text term 'English' used in attribute and text and shares the same text with all old terms
            # it shouldn't reuse the translation mapping for the old xml term '<i>English</i>' and '<span invisible="1">English</span>'
            'en_US': ParsedTranslation(field, '<form><div title="English"/>English</form>'),
        }
        result = st.written(self.env, field, translation_dict, adapt_close_terms=True)
        self.assertEqual(dict(result), {
            'en_US': '<form><div title="English"/>English</form>',
            'fr_FR': '<form><div title="English"/>English</form>',
        })

        st = StoredTranslations({
            'en_US': '<form><i>English</i><div><span invisible="1">English</span></div></form>',
            'fr_FR': '<form><i>French</i><div><span invisible="1">French</span></div></form>',
        })
        translation_dict = {
            # old text term '<i>English</i>' is removed
            # old xml term '<span invisible="1">English</span>' is removed
            # new xml term '<b>English</b>' shares the same text with all old terms
            # it shouldn't reuse the translation mapping because it has different structure
            'en_US': ParsedTranslation(field, '<form><b>English</b></form>'),
        }
        result = st.written(self.env, field, translation_dict, adapt_close_terms=True)
        self.assertEqual(dict(result), {
            'en_US': '<form><b>English</b></form>',
            'fr_FR': '<form><b>English</b></form>',
        })

    # --- translated() tests ---

    def test_translated(self):
        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<p>Knife</p><p>Fork</p>',
            'fr_FR': '<p>Couteau</p><p>Fourchette</p>',
            'nl_NL': '<p>Mes</p><p>Fork</p>',
        })

        result = st.translated(
            self.env,
            html_field,
            'en_US',
            {
                'fr_FR': {'Knife': 'Canif'},
                'nl_NL': {'Fork': 'Vork'},
            },
        )
        self.assertEqual(dict(result), {
            'en_US': '<p>Knife</p><p>Fork</p>',
            'fr_FR': '<p>Canif</p><p>Fourchette</p>',
            'nl_NL': '<p>Mes</p><p>Vork</p>',
        })

    def test_translated_overwrite_false(self):
        """overwrite=False preserves stored terms where source_term != lang_term.
        It does NOT simply mean "preserve untranslated terms".

        A term that visually looks "untranslated" (e.g. it happens to equal the old source
        value) may still be treated as to be updated or not depending on whether it
        differs from the CURRENT source term at the time overwrite=False is evaluated.
        """
        html_field = self._get_html_field()
        env_fr = self.env(context=dict(self.env.context, lang='fr_FR'))

        # --- Scenario A: Write FR, update EN translations, then update NL translations ---

        # Step 1: record written in French; en_US == fr_FR == fr1_fr2
        st = StoredTranslations({
            'en_US': '<p>bonjour</p><p>monde</p>',
            'fr_FR': '<p>bonjour</p><p>monde</p>',
        })

        # Step 2: update EN with FR-keyed terms; nl still falls back to new en_US = en1_en2
        st = st.translated(
            env_fr,
            html_field,
            'fr_FR',
            {'en_US': {'bonjour': 'hello', 'monde': 'world'}},
        )
        self.assertEqual(dict(st), {
            'en_US': '<p>hello</p><p>world</p>',
            'fr_FR': '<p>bonjour</p><p>monde</p>',
            # nl_NL not stored; falls back to en_US = <p>hello</p><p>world</p>
        })

        # Step 3: update NL → only term2 'monde'→'wereld'; term1 not provided
        # nl is not stored but its fallback (en_US = en1_en2) ≠ FR source (fr1_fr2),
        # so old_src2term = {'bonjour': 'hello', 'monde': 'world'} is built from the fallback.
        # Incoming {'monde': 'wereld'} overrides term2; term1 inherits 'bonjour'→'hello'
        # from old_src2term. Result: nl = en1_nl2.
        st = st.translated(
            env_fr,
            html_field,
            'fr_FR',
            {'nl_NL': {'monde': 'wereld'}},
        )
        self.assertEqual(dict(st), {
            'en_US': '<p>hello</p><p>world</p>',
            'fr_FR': '<p>bonjour</p><p>monde</p>',
            'nl_NL': '<p>hello</p><p>wereld</p>',  # term1 = 'hello' (inherited from en_US fallback via old_src2term)
        })

        # Step 4: overwrite=False NL update → try term1 'bonjour'→'hallo'
        # old_src2term = {'bonjour': 'hello', 'monde': 'wereld'}: 'hello' ≠ FR source 'bonjour'
        # → term1 'hello' is treated as a real translation and NOT overwritten by 'hallo'
        st = st.translated(
            env_fr,
            html_field,
            'fr_FR',
            {'nl_NL': {'bonjour': 'hallo'}},
            overwrite=False,
        )
        self.assertEqual(dict(st), {
            'en_US': '<p>hello</p><p>world</p>',
            'fr_FR': '<p>bonjour</p><p>monde</p>',
            'nl_NL': '<p>hello</p><p>wereld</p>',  # term1 unchanged: 'hello' ≠ FR source 'bonjour' → protected
        })

        # --- Scenario B: Write FR, update NL translations, then update EN translations ---

        # Step 1: record written in French; en_US == fr_FR == fr1_fr2
        st = StoredTranslations({
            'en_US': '<p>bonjour</p><p>monde</p>',
            'fr_FR': '<p>bonjour</p><p>monde</p>',
        })

        # Step 2: update NL first → only term2 'monde'→'wereld'; term1 not provided
        # nl is not stored; its fallback (en_US = fr1_fr2) == FR source → old_src2term = {}
        # term1 falls back to FR source 'bonjour', which is STORED explicitly in nl_NL
        st = st.translated(
            env_fr,
            html_field,
            'fr_FR',
            {'nl_NL': {'monde': 'wereld'}},
        )
        self.assertEqual(dict(st), {
            'en_US': '<p>bonjour</p><p>monde</p>',
            'fr_FR': '<p>bonjour</p><p>monde</p>',
            'nl_NL': '<p>bonjour</p><p>wereld</p>',  # term1 = 'bonjour' (FR source) stored explicitly
        })

        # Step 3: update EN with FR-keyed terms; nl_NL is not in term_updates → unchanged
        st = st.translated(
            self.env,
            html_field,
            'en_US',
            {'en_US': {'bonjour': 'hello', 'monde': 'world'}},
        )
        self.assertEqual(dict(st), {
            'en_US': '<p>hello</p><p>world</p>',
            'fr_FR': '<p>bonjour</p><p>monde</p>',
            'nl_NL': '<p>bonjour</p><p>wereld</p>',  # term1 = 'bonjour' ≠ new en1 'hello', but not updated
        })

        # Step 4: overwrite=False NL update → try term1 'bonjour'→'hallo'
        # old_src2term = {'monde': 'wereld'} only: 'bonjour'→'bonjour' has term == FR source → EXCLUDED
        # → term1 'bonjour' is treated as untranslated and IS overwritten by 'hallo'
        st = st.translated(
            env_fr,
            html_field,
            'fr_FR',
            {'nl_NL': {'bonjour': 'hallo'}},
            overwrite=False,
        )
        self.assertEqual(dict(st), {
            'en_US': '<p>hello</p><p>world</p>',
            'fr_FR': '<p>bonjour</p><p>monde</p>',
            'nl_NL': '<p>hallo</p><p>wereld</p>',  # term1 updated: 'bonjour' == FR source 'bonjour' → not protected
        })

    def test_translated_delay_translations(self):
        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<p>Knife</p><p>Fork</p>',
            'fr_FR': '<p>Couteau</p><p>Fourchette</p>',
        })

        result = st.translated(
            self.env,
            html_field,
            'en_US',
            {
                'fr_FR': {'Knife': 'Canif'},
                'nl_NL': {'Knife': 'Mes'},
            },
            delay_translations=True,
        )
        self.assertEqual(dict(result), {
            'en_US': '<p>Knife</p><p>Fork</p>',
            'fr_FR': '<p>Couteau</p><p>Fourchette</p>',
            '_fr_FR': '<p>Canif</p><p>Fourchette</p>',
            'nl_NL': '<p>Knife</p><p>Fork</p>',
            '_nl_NL': '<p>Mes</p><p>Fork</p>',
        })

    def test_translated_with_digest(self):
        html_field = self._get_html_field()

        def digest(term):
            return sha256(term.encode()).hexdigest()

        st = StoredTranslations({
            'en_US': '<p>Knife</p>',
            'fr_FR': '<p>Couteau</p>',
        })

        result = st.translated(
            self.env,
            html_field,
            'en_US',
            {'fr_FR': {digest('Knife'): 'Canif'}},
            digest=digest,
        )
        self.assertEqual(dict(result), {
            'en_US': '<p>Knife</p>',
            'fr_FR': '<p>Canif</p>',
        })

    def test_translated_xml_field(self):
        xml_field = self._get_xml_field()
        st = StoredTranslations({
            'en_US': '<form>Knife</form>',
            'fr_FR': '<form>Couteau</form>',
        })
        result = st.translated(
            self.env,
            xml_field,
            'en_US',
            {'fr_FR': {'Knife': 'Canif'}},
        )
        self.assertEqual(dict(result), {
            'en_US': '<form>Knife</form>',
            'fr_FR': '<form>Canif</form>',
        })

    def test_translated_empty_stored_translations(self):
        html_field = self._get_html_field()
        st = StoredTranslations({})

        result = st.translated(
            self.env,
            html_field,
            'en_US',
            {'fr_FR': {'Knife': 'Couteau'}},
        )
        self.assertIsNone(result)

    def test_translated_empty_term_updates(self):
        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<p>Knife</p>',
            'fr_FR': '<p>Couteau</p>',
            '_fr_FR': '<p>Canif</p>',
        })

        result = st.translated(
            self.env,
            html_field,
            'en_US',
            {'fr_FR': {}},  # confirms translations in '_fr_FR'
        )
        self.assertEqual(dict(result), {
            'en_US': '<p>Knife</p>',
            'fr_FR': '<p>Canif</p>',
        })

    # --- extract_term_translations() tests ---

    def test_extract_term_translations(self):
        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<p>Knife</p><p>Fork</p>',
            'fr_FR': '<p>Couteau</p><p>Fourchette</p>',
            '_fr_FR': '<p>Canif</p><p>Fourchette</p>',
            'nl_NL': '<p>Mes</p><p>Fork</p>',
        })

        result = st.extract_term_translations(self.env, html_field, 'en_US')
        self.assertEqual(result, {
            'fr_FR': {'Knife': 'Canif', 'Fork': 'Fourchette'},
            'nl_NL': {'Knife': 'Mes'},
        })

        st = StoredTranslations({
            'en_US': '<p>Knife</p><p>Fork</p>',
        })
        result = st.extract_term_translations(self.env, html_field, 'en_US')
        self.assertEqual(result, {})

    def test_extract_term_translations_target_languages(self):
        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<p>Knife</p><p>Fork</p>',
            'fr_FR': '<p>Couteau</p><p>Fourchette</p>',
            'nl_NL': '<p>Mes</p><p>Fork</p>',
        })

        result = st.extract_term_translations(
            self.env,
            html_field,
            'en_US',
            target_langs={'nl_NL'},
        )
        self.assertEqual(result, {
            'nl_NL': {'Knife': 'Mes'},
        })

        st = StoredTranslations({
            'en_US': '<p>Knife</p><p>Fork</p>',
        })
        result = st.extract_term_translations(
            self.env,
            html_field,
            'en_US',
            target_langs={'fr_FR'},
        )
        self.assertEqual(result, {})

    def test_extract_term_translations_include_identical(self):
        html_field = self._get_html_field()
        st = StoredTranslations({
            'en_US': '<p>Knife</p><p>Fork</p>',
            'nl_NL': '<p>Mes</p><p>Fork</p>',
        })

        result = st.extract_term_translations(
            self.env,
            html_field,
            'en_US',
            target_langs={'nl_NL'},
            include_identical=True,
        )
        self.assertEqual(result, {
            'nl_NL': {'Knife': 'Mes', 'Fork': 'Fork'},
        })

        result = st.extract_term_translations(
            self.env,
            html_field,
            'en_US',
            include_identical=True,
        )
        self.assertEqual(result, {
            'en_US': {'Knife': 'Knife', 'Fork': 'Fork'},
            'fr_FR': {'Knife': 'Knife', 'Fork': 'Fork'},  # fr_FR is filled since it is an active language
            'nl_NL': {'Knife': 'Mes', 'Fork': 'Fork'},
        })

    def test_extract_term_translations_empty_stored_translations(self):
        html_field = self._get_html_field()
        st = StoredTranslations({})

        result = st.extract_term_translations(
            self.env,
            html_field,
            'en_US',
        )
        self.assertEqual(result, {})


@tagged('post_install', '-at_install')
class TestLanguageInstallPerformance(TransactionCase):
    def test_language_install(self):
        """ Install a language on a complete database. """
        fr_CA = self.env.ref('base.lang_fr_CA')
        self.assertFalse(fr_CA.active)

        t0 = time.time()
        fr_CA.action_unarchive()
        t1 = time.time()
        _stats_logger.info("installed language fr_CA in %.3fs", t1 - t0)


@tagged('at_install', '-post_install')
class TestTranslationTrigramIndexPatterns(BaseCase):
    def test_value_conversion(self):
        sc = SPECIAL_CHARACTERS
        cases = [
            ( 'abc',    '%abc%',      'simple text is not escaped correctly'),
            ( 'a"bc',  r'%a\\"bc%',   '" is not escaped correctly'),
            (r'a\bc',  r'%a\\\\bc%', r'\ is not escaped correctly'),
            ( 'a\nbc', r'%a\\nbc%',  r'\n is not escaped correctly'),
            ( 'a_bc',  r'%a\_bc%',    '_ is not escaped correctly'),
            ( 'a%bc',  r'%a\%bc%',    '% is not escaped correctly'),
            ( 'a_',     '%',          'values with less than 3 characters should be dropped'),
            ( sc,      f'%{sc}%',     'special characters should not be escaped'),
        ]
        for value, expected, message in cases:
            self.assertEqual(sql.value_to_translated_trigram_pattern(value), expected, message)

    def test_pattern_conversion(self):
        sc = SPECIAL_CHARACTERS
        cases = [
            ( 'abc',      '%abc%',      'simple pattern is not escaped correctly'),
            ( 'a"bc',    r'%a\\"bc%',   '" is not escaped correctly'),
            (r'a\\bc',   r'%a\\\\bc%', r'\ is not escaped correctly'),
            ( 'a\nbc',   r'%a\\nbc%',  r'\n is not escaped correctly'),
            (r'a\_bc',   r'%a\_bc%',   r"\_ shouldn't be escaped"),
            (r'a\%bc',   r'%a\%bc%',   r"\% shouldn't be escaped"),
            ( 'abc_def',  '%abc%def%',  'wildcard character _ should be changed to %'),
            ( 'abc%def',  '%abc%def%',  "wildcard character % shouldn't be escaped"),
            (r'a\bc',     '%abc%',     r'redundant \ for pattern should be removed'),
            ( 'abc_de',   '%abc%',      'sub patterns less than 3 characters should be dropped'),
            ( 'ab',       '%',          'patterns without trigram should be simplified'),
            ( sc,        f'%{sc}%',     'special characters should not be escaped'),
        ]
        for original_pattern, escaped_pattern, message in cases:
            self.assertEqual(sql.pattern_to_translated_trigram_pattern(original_pattern), escaped_pattern, message)
