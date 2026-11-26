"""Links to the translate page of the terms on Weblate, where they are translated.

A link names the Weblate project of this version, the module, the language, and the checksum of the source.
Weblate computes the checksum as ``format(siphash('Weblate Sip Hash', source), '016x')``, with SipHash-2-4.
"""
import functools
import re
from os.path import basename

from odoo import release
from odoo.tools.translate import get_po_paths

from .markers import TERM_CACHE_SIZE
from .siphash import siphash24

# Odoo language file name -> Weblate language code, when they differ.
LANG_CODES = {
    'ar_001': 'ar',
    'ku': 'ckb',
    'sr@latin': 'sr_Latn',
    'tl': 'fil',
}
# The regional languages that are languages of their own on Weblate, although Odoo reads a more generic .po file
# before theirs (e.g. pt.po before pt_BR.po). The other regional files only override a few terms of a generic one.
FULL_REGIONAL_LANGS = {'es_419', 'pt_BR'}


def get_term_link(base_url: str, module: str, source: str, weblate_lang_code: str) -> str:
    """Return the link to the translate page of a term on Weblate, in a language of ``get_weblate_lang_code``."""
    return f'{base_url}translate/{_get_project()}/{module}/{weblate_lang_code}/?checksum={weblate_checksum(source)}'


def get_weblate_lang_code(lang: str) -> str:
    """Return the code on Weblate of the language ``lang``, for the modules without a .po file in it.

    It is the one of the base module (see ``get_untranslated_lang_code``).
    """
    if lang == 'en_US':
        return 'en'
    po_paths = list(get_po_paths('base', lang))
    return get_untranslated_lang_code(po_paths) if po_paths else LANG_CODES.get(lang, lang)


def get_untranslated_lang_code(po_paths: list[str]) -> str:
    """Return the code on Weblate of the language to translate the terms that the .po files of a module don't.

    ``po_paths`` are the files of a language, from the least specific to the most specific.
    It is the most specific full language among them (e.g. es_419 for es_CL), or else the least specific one
    (e.g. fr for fr_BE), whose translations apply to its regional languages too.
    """
    full_paths = [po_path for po_path in po_paths if basename(po_path)[:-3] in FULL_REGIONAL_LANGS]
    return get_file_lang_code(full_paths[-1] if full_paths else po_paths[0])


def get_file_lang_code(po_path: str) -> str:
    """Return the code on Weblate of the language of a .po file, which Weblate names after the file."""
    code = basename(po_path)[:-3]
    return LANG_CODES.get(code, code)


@functools.lru_cache(maxsize=TERM_CACHE_SIZE)
def weblate_checksum(source: str) -> str:
    """Return the checksum identifying ``source`` on Weblate."""
    return f'{siphash24(b"Weblate Sip Hash", source.encode()):016x}'


@functools.cache
def _get_project() -> str:
    """Return the Weblate project of this version, e.g. odoo-19, or odoo-s19-3 for saas~19.3."""
    # The major version is e.g. 19, or 'saas~19' on SaaS versions.
    version = str(release.version_info[0])
    if release.version_info[1]:
        major = re.split(r'[~-]', version)[-1]
        version = f's{major}-{release.version_info[1]}'
    return f'odoo-{version}'
