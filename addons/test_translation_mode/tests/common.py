"""What the tests of translate mode share.
It simulates requests in translate mode, and gives test cases in French
with assertions about markers."""
import json
import re
from contextlib import contextmanager
from unittest.mock import patch

from odoo.tests import HttpCase, TransactionCase

from odoo.addons.test_translation_mode.tools.markers import has_marker, make_term_id

# A complete marker, capturing the digits of its term id. Written apart from the code under test.
MARKER_RE = re.compile(r'\U000E0001([\U000E0030-\U000E0039\U000E0061-\U000E0066]{16})')


def extract_term_ids(text):
    """Return the ids of the terms marked in ``text``, in order, without incomplete markers."""
    return [''.join(chr(ord(digit) - 0xE0000) for digit in tag_digits) for tag_digits in MARKER_RE.findall(text)]


def require_module(test, module):
    """Skip the test unless ``module`` is installed."""
    if module not in test.env.registry._init_modules:
        test.skipTest(f"{module} is not installed")


@contextmanager
def in_translate_mode_request():
    """Simulate a request in translate mode."""
    with patch('odoo.addons.test_translation_mode.tools.mode._request_in_translate_mode', return_value=True):
        yield


class TranslateModeCase(TransactionCase):
    """A test case in French, with the translations of some modules loaded.
    The texts it reads are translated, and marked in translate mode."""

    # These modules are loaded together. For example, the menus of a website get the translations of
    # the website module only when they are loaded with those of base.
    translated_modules = ['base']

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('fr_FR')
        modules = cls.env['ir.module.module'].search([('name', 'in', cls.translated_modules)])
        modules._update_translations(['fr_FR'])
        cls.env_fr = cls.env(context=dict(cls.env.context, lang='fr_FR'))

    def assertMarked(self, value, module, source):
        self.assertIn(make_term_id(module, source), extract_term_ids(value), f"{value!r} should be marked as {module}/{source}")

    def assertNoMarker(self, value):
        # Not str(value), because the repr of a dict escapes its markers.
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
        self.assertFalse(has_marker(text), f"{value!r} should hold no marker")


class TranslateModeHttpCase(TranslateModeCase, HttpCase):
    """The same, for tests sending requests."""
