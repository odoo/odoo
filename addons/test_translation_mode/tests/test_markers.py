"""Tests of the markers, and of the values that must match code outside of this file:
the term ids of markers.js, the translatable attributes of display_text.js,
the body of Response.render and the checksums of Weblate."""
import inspect
import re

from markupsafe import Markup

from odoo.tests import TransactionCase, tagged
from odoo.tools import file_open
from odoo.tools.translate import TRANSLATED_ATTRS

from .common import extract_term_ids
from odoo.addons.test_translation_mode.tools import patches
from odoo.addons.test_translation_mode.tools.markers import (
    MarkedStr,
    make_marker,
    make_term_id,
    mark,
    mark_terms,
    strip_markers,
)
from odoo.addons.test_translation_mode.tools.weblate import weblate_checksum


@tagged('post_install', '-at_install')
class TestMarkers(TransactionCase):

    def test_term_id(self):
        # Same values as in static/tests/markers.test.js.
        self.assertEqual(make_term_id('web', 'Component'), '7a21b9f9c862a89e')
        self.assertEqual(make_term_id('sale', '漢字 é %s'), 'ff1d66ca8d1daad5')
        # A character outside the Basic Multilingual Plane, which is a surrogate pair in JavaScript.
        self.assertEqual(make_term_id('web', 'Save 💾'), '7bdbdb633d1e79d7')

    def test_display_text_attributes(self):
        # The JavaScript copy of the attributes holding translatable texts.
        with file_open('test_translation_mode/static/src/ui/display_text.js') as f:
            declaration = re.search(r'const TEXT_ATTRIBUTES = \[(.*?)\];', f.read(), re.DOTALL)
        attributes = set(re.findall(r'"([^"]+)"', declaration[1]))
        expected = {attr for attr in TRANSLATED_ATTRS if not attr.startswith('t-attf-')}
        self.assertEqual(attributes, expected)

    def test_response_render_copy(self):
        # The patch of Response.render repeats its body, with the marking context key.
        # If this fails, the original changed: change _patched_response_render (tools/patches.py) the same way.
        source = inspect.getsource(patches._response_render)
        body = [
            line.strip() for line in source.splitlines()
            if line.strip() and not line.strip().startswith(('def ', '"""', '#'))
        ]
        self.assertEqual(body, [
            "self.qcontext['request'] = request",
            'return request.env["ir.ui.view"]._render_template(self.template, self.qcontext)',
        ])

    def test_weblate_checksum(self):
        self.assertEqual(weblate_checksum('Component'), '25c3e74edddbe2ff')

    def test_mark_and_strip(self):
        value = mark('base', 'Belgium', 'Belgique')
        self.assertEqual(extract_term_ids(value), [make_term_id('base', 'Belgium')])
        self.assertTrue(value.endswith('Belgique'))
        self.assertEqual(mark('base', 'Belgium', value), value, "marking twice is a no-op")
        # A term starting with another marked term gets its own marker.
        nested = mark('base', '%s and more', value + ' and more')
        self.assertEqual(extract_term_ids(nested), [make_term_id('base', '%s and more'), make_term_id('base', 'Belgium')])
        # Markup is marked in place too.
        html = mark('base', 'Belgium', Markup('<b>Belgique</b>'))
        self.assertIsInstance(html, Markup)
        self.assertEqual(extract_term_ids(html), [make_term_id('base', 'Belgium')])
        # Incomplete markers (a marked text cut by some code) are removed too.
        # The other tag characters are kept, because some emoji flags use them.
        self.assertEqual(strip_markers(value[:5] + ' and more'), ' and more')
        scotland = '\U0001F3F4\U000E0067\U000E0062\U000E0073\U000E0063\U000E0074\U000E007F'
        self.assertEqual(strip_markers(scotland), scotland)
        self.assertEqual(
            strip_markers({'name': value, 'line_ids': [(0, 0, {'name': nested})]}),
            {'name': 'Belgique', 'line_ids': [(0, 0, {'name': 'Belgique and more'})]},
        )

    def test_marked_texts_compare_without_markers(self):
        """Code comparing a marked text with a plain one behaves as outside of translate mode,
        e.g. when comparing a stored value with ``_('New')``.
        The markers stay in the text, so copies keep them."""
        value = mark('base', 'Belgium', 'Belgique')
        self.assertNotEqual(str(value), 'Belgique')
        self.assertTrue(value == 'Belgique')
        self.assertFalse(value != 'Belgique')
        self.assertEqual({'Belgique': 1}[value], 1)
        self.assertIn(value, {'Belgique'})
        self.assertIn(value, ['Belgique'])
        self.assertEqual(value.lower(), 'belgique')
        self.assertEqual(value.upper().strip(), 'BELGIQUE')
        self.assertEqual(value.lower().title(), 'Belgique')
        capitalized = mark('base', 'south of Belgium', 'sud de la Belgique').capitalize()
        self.assertIsInstance(capitalized, MarkedStr)
        self.assertEqual(capitalized, 'Sud de la belgique')
        self.assertEqual(extract_term_ids(capitalized), [make_term_id('base', 'south of Belgium')])
        self.assertEqual(sorted(['Zambie', value, 'Albanie'])[1], 'Belgique')
        self.assertNotEqual(value, 'Belgium')
        names = ['Europe', value]
        for copy in (f"{value} et plus", ' / '.join(names), '%s' % value):
            self.assertEqual(extract_term_ids(copy), [make_term_id('base', 'Belgium')])

    def test_mark_terms_without_text(self):
        """A term without text (an element with a translatable attribute) is marked in its
        attribute. A marker in front of it would be an empty text node,
        and the attribute would be left unmarked."""
        field = self.env['ir.ui.view']._fields['arch_db']
        icon_en = '<span class="fa fa-building-o" title="Values set here are company-specific."/>'
        arch_en = f'<form><div>{icon_en}</div><p>Hello</p></form>'
        arch_fr = '<form><div><span class="fa fa-building-o" title="Propre à la société."/></div><p>Bonjour</p></form>'
        marked = mark_terms(field, 'snailmail_account', arch_en, arch_fr)
        icon_marker = make_marker('snailmail_account', icon_en)
        self.assertIn(f'title="{icon_marker}Propre à la société."', marked)
        self.assertIn(make_marker('snailmail_account', 'Hello') + 'Bonjour', marked)
        self.assertEqual(strip_markers(marked), arch_fr)

    def test_mark_terms_with_markup(self):
        """Each text of a term with markup is marked.
        This way, every element showing a part of the term holds the marker."""
        field = self.env['ir.ui.view']._fields['arch_db']
        term_en = '<span invisible="count &gt; 1">Active User</span><span invisible="count &lt;= 1">Active Users</span>'
        arch_en = f'<form><div>{term_en}</div></form>'
        arch_fr = (
            '<form><div><span invisible="count &gt; 1">Utilisateur actif</span>'
            '<span invisible="count &lt;= 1">Utilisateurs actifs</span></div></form>'
        )
        marked = mark_terms(field, 'base_setup', arch_en, arch_fr)
        marker = make_marker('base_setup', term_en)
        self.assertIn(f'>{marker}Utilisateur actif<', marked)
        self.assertIn(f'>{marker}Utilisateurs actifs<', marked)
        self.assertEqual(strip_markers(marked), arch_fr)

    def test_mark_terms_with_same_translation(self):
        """Terms with the same translation are each marked with their own source."""
        field = self.env['ir.ui.view']._fields['arch_db']
        arch_en = '<form><p>Date</p><p>Due Date</p></form>'
        arch_fr = '<form><p>Date</p><p>Date</p></form>'
        marked = mark_terms(field, 'account', arch_en, arch_fr)
        self.assertEqual(extract_term_ids(marked), [make_term_id('account', 'Date'), make_term_id('account', 'Due Date')])
        self.assertEqual(strip_markers(marked), arch_fr)

    def test_mark_terms_without_letters(self):
        """Texts without letters are never marked.
        For example, "$0" (the placeholder of QWeb inheritance for the original content) must be
        left untouched."""
        field = self.env['ir.ui.view']._fields['arch_db']
        arch = '<data><xpath expr="//form" position="inside"><div class="o_wrap">$0</div><p>Hello</p></xpath></data>'
        arch_fr = '<data><xpath expr="//form" position="inside"><div class="o_wrap">$0</div><p>Bonjour</p></xpath></data>'
        marked = mark_terms(field, 'website', arch, arch_fr)
        self.assertIn('>$0<', marked)
        self.assertIn(make_marker('website', 'Hello') + 'Bonjour', marked)
