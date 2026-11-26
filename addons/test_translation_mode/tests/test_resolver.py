"""Resolving the terms found in a page, by their id or by their text."""
import polib

from odoo.exceptions import AccessError
from odoo.models import get_public_method
from odoo.tests import JsonRpcException, tagged
from odoo.tools.misc import file_path

from .common import TranslateModeCase, TranslateModeHttpCase
from odoo.addons.test_translation_mode.models.test_translation_mode_resolver import (
    PotSources,
    _build_pot_index,
)
from odoo.addons.test_translation_mode.tools.markers import make_term_id
from odoo.addons.test_translation_mode.tools.weblate import weblate_checksum

BELGIUM = make_term_id('base', 'Belgium')


@tagged('post_install', '-at_install')
class TestResolver(TranslateModeCase):

    def test_resolve_texts(self):
        """The unmarked texts are found by their text, ignoring numbers and placeholders,
        or by a part of a term with markup."""
        Resolver = self.env_fr['test_translation_mode.resolver']
        result = Resolver._resolve_texts([
            'Belgique', 'Some text that is nowhere', 'Code-barres 4006381', '(module Python)',
        ])
        self.assertEqual(result['Belgique']['source'], 'Belgium')
        self.assertEqual(result['Belgique']['module'], 'base')
        self.assertNotIn('Some text that is nowhere', result)
        # A number where the term has a placeholder.
        self.assertEqual(result['Code-barres 4006381']['source'], 'Barcode %s')
        # A part of a term with markup, shown by an element of its own.
        # Several terms have this part (datetime, dateutil...), and any one of them is accepted.
        self.assertRegex(result['(module Python)']['source'], r'^<code>\w+</code> \(Python module\)$')

    def test_resolve_terms(self):
        Resolver = self.env_fr['test_translation_mode.resolver']
        belgium = make_term_id('base', 'Belgium')
        unknown = make_term_id('web', 'A term that is in no .pot file')
        result = Resolver._resolve_terms([belgium, unknown], {unknown: ['web', 'A term that is in no .pot file']})

        self.assertEqual(result[belgium]['module'], 'base')
        self.assertEqual(result[belgium]['source'], 'Belgium')
        self.assertEqual(result[belgium]['translation'], 'Belgique')
        self.assertEqual(result[belgium]['state'], 'translated')
        self.assertTrue(result[belgium]['link'].startswith('https://translate.odoo.com/translate/odoo-'))
        self.assertTrue(result[belgium]['link'].endswith(f"/base/fr/?checksum={weblate_checksum('Belgium')}"))

        self.assertEqual(result[unknown]['state'], 'unknown')
        self.assertFalse(result[unknown]['link'])

        # A term marked with a module that doesn't export it is described with a module that does.
        # Code terms are marked as 'base' in en_US.
        log_in = make_term_id('base', 'Log in')
        result = Resolver._resolve_terms([log_in], {log_in: ['base', 'Log in']})[log_in]
        self.assertEqual(result['source'], 'Log in')
        self.assertNotEqual(result['module'], 'base')
        self.assertIn(result['state'], ('translated', 'untranslated'))
        self.assertTrue(result['link'])

        # Texts without letters are never exported, so they are not worth listing.
        slash = make_term_id('web', '/')
        self.assertEqual(Resolver._resolve_terms([slash], {slash: ['web', '/']})[slash]['state'], 'ignored')

        # A term in no .pot file and marked by another worker is not left pending.
        elsewhere = make_term_id('web', 'A term marked by another worker')
        self.assertEqual(Resolver._resolve_terms([elsewhere])[elsewhere]['state'], 'ignored')

    def test_weblate_language_of_each_term(self):
        """Each term links to the Weblate language of the .po file it is translated in.

        Most regional .po files only override a few terms of a more generic one (e.g. fr_BE.po of fr.po).
        A term translated in none of them is translated in the generic language, or in the regional one when it
        is a language of its own (e.g. pt_BR). In Chilean Spanish, the files are es.po, es_419.po (Latin American
        Spanish, a language of its own), then es_CL.po.
        """
        # Indexed from the terms of base only, and without caching these partial indexes.
        untranslated = 'A term translated in no .po file'
        sources = [entry.msgid for entry in polib.pofile(file_path('base/i18n/base.pot')) if not entry.obsolete]
        pot_sources = PotSources((('base', (*sources, untranslated)),), {})

        def lang_codes(lang, *sources):
            index = _build_pot_index(pot_sources, lang)
            return [index.terms[make_term_id('base', source)].weblate_lang_code for source in sources]

        self.assertEqual(lang_codes('es_CL', 'Company', 'Belgium', untranslated), ['es_CL', 'es_419', 'es_419'])
        self.assertEqual(lang_codes('fr_BE', 'Belgium', untranslated), ['fr', 'fr'])
        self.assertEqual(lang_codes('pt_BR', 'Belgium', untranslated), ['pt_BR', 'pt_BR'])


@tagged('post_install', '-at_install')
class TestResolveRoutes(TranslateModeHttpCase):
    """The routes resolving terms and texts. They are public, because some apps log the user out,
    e.g. the attendance kiosk."""

    def setUp(self):
        super().setUp()
        # A public session in translate mode, as in a kiosk opened by a translator who was logged in.
        self.authenticate(None, None, session_extra={'debug': 'translate'})

    def resolve_terms(self, params):
        route = '/test_translation_mode/resolve_terms?debug=translate'
        return self.make_jsonrpc_request(route, {'lang': 'fr_FR', **params})

    def resolve_texts(self, params):
        route = '/test_translation_mode/resolve_texts?debug=translate'
        return self.make_jsonrpc_request(route, {'lang': 'fr_FR', **params})

    def test_refused_with_an_unknown_language(self):
        # The language ends up in file paths.
        with self.assertRaisesRegex(JsonRpcException, 'BadRequest'):
            self.resolve_terms({'lang': '../../etc', 'term_ids': [BELGIUM]})

    def test_refused_with_parameters_of_the_wrong_type(self):
        for resolve, params in [
            (self.resolve_terms, {'term_ids': BELGIUM}),
            (self.resolve_terms, {'term_ids': [BELGIUM], 'browser_marked_terms': [['web', 'Save']]}),
            (self.resolve_texts, {'texts': 'Belgique'}),
            (self.resolve_texts, {'texts': ['Belgique'], 'hints': ['base']}),
        ]:
            with self.subTest(params=params), self.assertRaisesRegex(JsonRpcException, 'BadRequest'):
                resolve(params)  # noqa: OLS01007

    def test_malformed_items_are_left_out(self):
        """Malformed items inside the parameters are left out, without an error."""
        result = self.resolve_terms({'term_ids': [BELGIUM, ['x']], 'browser_marked_terms': {'x': 'not a term'}})
        self.assertEqual(list(result), [BELGIUM])
        result = self.resolve_texts({'texts': ['Belgique'], 'hints': {'Belgique': 'base'}})
        self.assertEqual(result['Belgique']['source'], 'Belgium')

    def test_methods_are_not_reachable_over_rpc(self):
        """The methods are only reachable through the routes, which check what they are given."""
        Resolver = self.env['test_translation_mode.resolver']
        for method in ('_resolve_terms', '_resolve_texts'):
            with self.assertRaisesRegex(AccessError, 'Private methods'):
                get_public_method(Resolver, method)
