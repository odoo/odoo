from __future__ import annotations

import logging
import re
from collections import defaultdict
from typing import TYPE_CHECKING, Literal, NamedTuple, NotRequired, TypedDict

import polib

from odoo import api, models, tools
from odoo.tools.misc import file_path
from odoo.tools.translate import get_po_paths, is_meaningful_term

from odoo.addons.test_translation_mode.tools import weblate
from odoo.addons.test_translation_mode.tools.markers import (
    HTML_TAG_RE,
    get_marked_terms,
    make_term_id,
)

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from odoo.modules.registry import Registry

_logger = logging.getLogger(__name__)

# Indexing every term (up to 160,000) would push the terms being marked out of its cache (TERM_CACHE_SIZE).
_make_term_id_uncached = make_term_id.__wrapped__

# The placeholders of the terms, and the numbers of the texts shown.
# These may differ between a text shown and the term it comes from.
PLACEHOLDER_RE = re.compile(r'%(?:\([^)]*\))?[sdfr]|\{\{.*?\}\}|\{[\w.]*\}|\d+(?:[.,\s\u202f]\d+)*')


class TermDescription(TypedDict):
    """The description of a term, as sent to the browser (``ResolvedTerm`` in static/src/resolve/resolve.js)."""

    # The module whose .pot file holds the term, and its source, as written in the code.
    module: str
    source: str
    # The translation in the language of the request, according to the .po files of the module, or empty.
    translation: str
    # 'translated' or 'untranslated' according to the .po files of the module,
    # 'unknown' if the term is in no .pot file (it can't be on Weblate),
    # or 'ignored' if it is not worth listing: a text without letters,
    # or a term in no .pot file that another worker marked, so nothing is known about it.
    state: Literal['translated', 'untranslated', 'unknown', 'ignored']
    # The translate page of the term on Weblate, or False when it is not there.
    link: str | Literal[False]
    # For texts found by their text: the number of other terms matching it.
    alternatives: NotRequired[int]


class Term(NamedTuple):
    """A term of the .pot file of a module, in the language of an index (see ``PotIndex``)."""

    module: str
    source: str
    # Empty when there is none.
    translation: str
    # The language of the .po file it is translated in (e.g. "es_CL" for es_CL.po, "es" for es.po),
    # or the one to translate it in when it is translated in none (see ``get_untranslated_lang_code``).
    weblate_lang_code: str


class PotSources(NamedTuple):
    """The terms of the .pot files of the loaded modules, in no language (see ``_get_pot_sources``)."""

    # ((module, (source, ...)), ...), the modules in alphabetical order.
    sources_by_module: tuple[tuple[str, tuple[str, ...]], ...]
    # {(model, field, source): module}, the terms of records (their references are
    # "model:<model>,<field>:<xmlid>"), with the first module in alphabetical order for a term in several of them.
    record_modules: dict[tuple[str, str, str], str]


class PotIndex(NamedTuple):
    """The terms of the .pot files of the loaded modules, in one language (see ``_get_pot_index``)."""

    # {term id: term}
    terms: dict[str, Term]
    # {source: [module, ...]}, the modules exporting each source.
    modules_by_source: dict[str, list[str]]
    # {text key: [term id, ...]}, to find the term of an unmarked text by its text (see _make_text_key).
    # In the order they are tried: by translation, by source,
    # then by one of the texts between the tags of a term with markup.
    by_translation_key: dict[str, list[str]]
    by_source_key: dict[str, list[str]]
    by_translation_part_key: dict[str, list[str]]
    by_source_part_key: dict[str, list[str]]


class TestTranslationModeResolver(models.AbstractModel):
    _name = 'test_translation_mode.resolver'
    _description = "Translate Mode Term Resolver"

    # ---------------------------------------------------------------------
    # Resolving
    # ---------------------------------------------------------------------

    @api.model
    def _resolve_terms(
        self, term_ids: list[str], browser_marked_terms: dict[str, list[str]] | None = None,
    ) -> dict[str, TermDescription]:
        """Describe the terms identified by the markers found in the page, by term id.

        :param term_ids: term ids (hexadecimal)
        :param browser_marked_terms:
            {term id: [module, source]} for the terms marked by the web client itself
        """
        browser_marked_terms = browser_marked_terms or {}
        marked_terms = get_marked_terms(self.env.registry)
        index = self._get_pot_index(self.env.lang or 'en_US')
        base_url = self._get_weblate_base_url()
        return {
            term_id: self._resolve_term(
                index, base_url, term_id, browser_marked_terms.get(term_id) or marked_terms.get(term_id),
            )
            for term_id in term_ids
        }

    @api.model
    def _resolve_texts(self, texts: list[str], hints: dict[str, list[str]] | None = None) -> dict[str, TermDescription]:
        """Describe the terms of the unmarked texts, by text.

        These are the texts translated without marking them, e.g. by code not giving the module of its terms.
        Only the texts matching the translation or the source of a term are returned.

        :param texts: the unmarked texts
        :param hints: {text: [module, ...]} the modules of the terms shown near each text
            (e.g. on the same page), preferred when several terms match a text
        """
        hints = hints or {}
        index = self._get_pot_index(self.env.lang or 'en_US')
        base_url = self._get_weblate_base_url()
        terms_by_text = {}
        for text in texts:
            key = _make_text_key(text)
            candidates = (
                index.by_translation_key.get(key) or index.by_source_key.get(key)
                # A part of a term with markup, e.g. one of its elements.
                or index.by_translation_part_key.get(key) or index.by_source_part_key.get(key)
            )
            if not candidates:
                continue
            # The term whose module comes first in the hints. The modules not in the hints come last.
            rank = {module: i for i, module in enumerate(hints.get(text) or [])}
            best = min(candidates, key=lambda term_id: rank.get(index.terms[term_id].module, len(rank)))
            terms_by_text[text] = {
                **self._describe_term(base_url, index.terms[best]),
                'alternatives': len(candidates) - 1,
            }
        return terms_by_text

    def _resolve_term(
        self, index: PotIndex, base_url: str, term_id: str, marked: Sequence[str] | None,
    ) -> TermDescription:
        """Describe a term: from the index, or else from the module and source it was marked with.

        :param marked: (module, source) the term was marked with, if known
        """
        if term_id in index.terms:
            return self._describe_term(base_url, index.terms[term_id])
        if not marked:
            # The term is in no .pot file, and was marked by another worker,
            # so nothing is known about it. It is not left pending in the page.
            return {'module': '', 'source': '', 'translation': '', 'state': 'ignored', 'link': False}
        module, source = marked
        if modules := index.modules_by_source.get(source):
            # The term is exported by another module than the one it was marked with,
            # e.g. code terms marked as 'base' in en_US.
            return self._describe_term(base_url, index.terms[make_term_id(modules[0], source)])
        # The term is in no .pot file, so it is not on Weblate.
        # Texts without letters (e.g. "/", passed to _t by Owl) are never exported,
        # so they are not worth listing.
        state = 'unknown' if is_meaningful_term(source) else 'ignored'
        return {'module': module, 'source': source, 'translation': '', 'state': state, 'link': False}

    def _describe_term(self, base_url: str, term: Term) -> TermDescription:
        return {
            'module': term.module,
            'source': term.source,
            'translation': term.translation,
            'state': 'translated' if term.translation else 'untranslated',
            'link': weblate.get_term_link(base_url, term.module, term.source, term.weblate_lang_code),
        }

    @api.model
    def _get_weblate_base_url(self) -> str:
        """Return the Weblate instance the links go to.

        It is Odoo's, unless the system parameter ``test_translation_mode.translation_url`` gives another.
        """
        base_url = self.env['ir.config_parameter'].sudo().get_str('test_translation_mode.translation_url')
        return (base_url or 'https://translate.odoo.com/').rstrip('/') + '/'

    # ---------------------------------------------------------------------
    # Index
    # ---------------------------------------------------------------------
    # What the .pot and .po files of the loaded modules hold, read once, until the modules change.

    @api.model
    @tools.ormcache(cache='stable')
    def _get_pot_sources(self) -> PotSources:
        """Read the .pot files of the loaded modules, once for every language."""
        sources_by_module = []
        record_modules = {}
        for module, entries in _read_pot_files(self.env.registry):
            sources_by_module.append((module, tuple(entry.msgid for entry in entries)))
            for entry in entries:
                for reference, _line in entry.occurrences:
                    # E.g. model:website.menu,name:website.menu_home.
                    kind, _sep, rest = reference.partition(':')
                    model_field = rest.split(':', 1)[0]
                    if kind == 'model' and ',' in model_field:
                        model, fname = model_field.split(',', 1)
                        record_modules.setdefault((model, fname, entry.msgid), module)
        return PotSources(tuple(sources_by_module), record_modules)

    @api.model
    @tools.ormcache('lang', cache='stable')
    def _get_pot_index(self, lang: str) -> PotIndex:
        """Index the terms of the .pot files of the loaded modules, with their translation in ``lang``."""
        return _build_pot_index(self._get_pot_sources(), lang)


def _build_pot_index(pot_sources: PotSources, lang: str) -> PotIndex:
    """Index the terms of ``pot_sources``, with their translation in ``lang``.

    The translations come from the .po files of each module (see ``_read_module_terms``).
    """
    terms = {}
    modules_by_source = defaultdict(list)
    by_translation_key = defaultdict(list)
    by_source_key = defaultdict(list)
    by_translation_part_key = defaultdict(list)
    by_source_part_key = defaultdict(list)
    default_lang_code = weblate.get_weblate_lang_code(lang)
    for module, sources in pot_sources.sources_by_module:
        for term in _read_module_terms(module, sources, lang, default_lang_code):
            term_id = _make_term_id_uncached(term.module, term.source)
            terms[term_id] = term
            modules_by_source[term.source].append(term.module)
            if term.translation:
                by_translation_key[_make_text_key(term.translation)].append(term_id)
            by_source_key[_make_text_key(term.source)].append(term_id)
            if HTML_TAG_RE.search(term.source):
                for key in _make_part_keys(term.translation):
                    by_translation_part_key[key].append(term_id)
                for key in _make_part_keys(term.source):
                    by_source_part_key[key].append(term_id)
    _logger.info("Indexed %s translatable terms for %s", len(terms), lang)
    return PotIndex(
        terms=terms,
        modules_by_source=dict(modules_by_source),
        by_translation_key=dict(by_translation_key),
        by_source_key=dict(by_source_key),
        by_translation_part_key=dict(by_translation_part_key),
        by_source_part_key=dict(by_source_part_key),
    )


def _make_text_key(text: str) -> str:
    """Return the key to match an unmarked text with the term it comes from.

    It ignores placeholders and numbers, case and spacing.
    """
    text = PLACEHOLDER_RE.sub('#', HTML_TAG_RE.sub(' ', text))
    return ' '.join(text.split()).casefold()


def _make_part_keys(text: str) -> Iterator[str]:
    """Return the keys of the texts between the tags of a term with markup (see ``_make_text_key``)."""
    return (_make_text_key(part) for part in HTML_TAG_RE.split(text) if part.strip())


def _read_pot_files(registry: Registry) -> Iterator[tuple[str, list[polib.POEntry]]]:
    """Return the .pot file of each loaded module that has one, in alphabetical order.

    :return: an iterator of (module, the entries of its .pot file, without the obsolete ones)
    """
    for module in sorted(registry._init_modules):
        try:
            pot_path = file_path(f'{module}/i18n/{module}.pot')
        except FileNotFoundError:
            continue
        yield module, [entry for entry in polib.pofile(pot_path) if not entry.obsolete]


def _read_module_terms(module: str, sources: Sequence[str], lang: str, default_lang_code: str) -> Iterator[Term]:
    """Return the terms of a module, from the sources of its .pot file, with their translation in ``lang``.

    ``default_lang_code`` is the Weblate language of the terms of a module without a .po file in ``lang``.
    """
    translation_by_source = dict.fromkeys(sources, '')
    lang_code_by_source = {}
    # The generic language first, then the regional one overrides it.
    po_paths = list(get_po_paths(module, lang))
    for po_path in po_paths:
        lang_code = weblate.get_file_lang_code(po_path)
        for entry in polib.pofile(po_path):
            if not entry.obsolete and entry.msgid in translation_by_source and entry.msgstr:
                translation_by_source[entry.msgid] = entry.msgstr
                lang_code_by_source[entry.msgid] = lang_code
    # The terms translated in no file of the module.
    untranslated_lang_code = weblate.get_untranslated_lang_code(po_paths) if po_paths else default_lang_code
    for source, translation in translation_by_source.items():
        yield Term(module, source, translation, lang_code_by_source.get(source, untranslated_lang_code))
