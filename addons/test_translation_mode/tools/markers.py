"""Invisible markers identifying the translatable term a string comes from.

A marker is the LANGUAGE TAG character (U+E0001) followed by the 16 hexadecimal digits of the term id,
each written as its tag character (U+E0030-U+E0039, U+E0061-U+E0066).
Tag characters are default-ignorable, so browsers draw nothing for them.
U+E0001 is deprecated and unused in real text, but the other tag characters appear in some emoji flags.

The term id is the 64-bit FNV-1a hash of ``module + "\\0" + source`` encoded in UTF-8.
The web client computes the same id for the terms it translates itself (see ``static/src/core/markers.js``).
"""
from __future__ import annotations

import functools
import io
import json
import mimetypes
import re
import zipfile
import zlib
from typing import TYPE_CHECKING, TypeVar

from markupsafe import Markup, escape

from odoo.http import request
from odoo.tools.translate import TRANSLATED_ATTRS, is_meaningful_term

if TYPE_CHECKING:
    from odoo.modules.registry import Registry
    from odoo.orm.fields_textual import BaseString

V = TypeVar('V')


# -------------------------------------------------------------------------
# Format
# -------------------------------------------------------------------------

TAG_OFFSET = 0xE0000
MARKER_START = chr(TAG_OFFSET + 1)
HEX_DIGITS = '0123456789abcdef'
HEX_TO_TAG = str.maketrans({c: chr(TAG_OFFSET + ord(c)) for c in HEX_DIGITS})
TAG_DIGITS = HEX_DIGITS.translate(HEX_TO_TAG)
# The size of the caches of the terms. About ten screens' worth: a form view with its menus marks about 700 of them.
# Computing a term costs a few microseconds, so the cache only needs to hold the terms in use.
TERM_CACHE_SIZE = 10_000


@functools.lru_cache(maxsize=TERM_CACHE_SIZE)
def make_term_id(module: str, source: str) -> str:
    """Return the id of a term, in 16 hexadecimal digits (see the top of this file)."""
    # 64-bit FNV-1a.
    fnv_prime = 0x100000001B3
    mask_64 = 0xFFFFFFFFFFFFFFFF
    h = 0xCBF29CE484222325  # FNV offset basis.
    for byte in f'{module}\0{source}'.encode():
        h = ((h ^ byte) * fnv_prime) & mask_64
    return f'{h:016x}'


def make_marker(module: str, source: str) -> str:
    """Return the marker of a term, and record the term in ``get_marked_terms``."""
    term_id = make_term_id(module, source)
    registry = request.registry if request else None  # nosemgrep: requests-in-models
    if registry is not None:
        get_marked_terms(registry).setdefault(term_id, (module, source))
    return MARKER_START + term_id.translate(HEX_TO_TAG)


def get_marked_terms(registry: Registry) -> dict[str, tuple[str, str]]:
    """Return the module and source of the terms marked by this process, by term id.

    The resolver finds the terms of no ``.pot`` file there (not exported yet, or of modules without
    translations). They are kept on the registry, so that a database never sees those of another one.
    The dict only grows until the registry is rebuilt,
    but it holds at most every term (about 160,000 in odoo and enterprise).
    """
    return registry.__dict__.setdefault('_test_translation_mode_marked_terms', {})


# -------------------------------------------------------------------------
# Marking
# -------------------------------------------------------------------------

# The start of a translatable attribute value, in a term of xml_translate.
TRANSLATED_ATTR_RE = re.compile(rf'\s(?:{"|".join(map(re.escape, sorted(TRANSLATED_ATTRS)))})="')
HTML_TAG_RE = re.compile(r'</?[a-zA-Z][^>]*>')
# The texts between the tags of a term, e.g. "Active" and "Users" in "Active <b>Users</b>".
TERM_TEXT_RE = re.compile(r"""
    (?:^|(?<=>))            # At the start of the term or after a tag, never inside a tag.
    (?P<space>\s*)          # The leading whitespace, kept before the marker.
    (?P<text>[^<\s][^<]*)   # The text up to the next tag. Whitespace alone is no text.
""", re.VERBOSE)


def mark(module: str, source: str | None, value: V) -> V:  # noqa: UP047
    """Prefix ``value`` with the marker of the term (module, source).

    A plain string becomes a ``MarkedStr``. Markup stays Markup, or it would be escaped.
    """
    if not value or not source or not isinstance(value, str):
        return value
    marker = make_marker(module, source)
    if value.startswith(marker):
        return value
    if isinstance(value, Markup):
        return escape(marker) + value
    return MarkedStr(marker + value)


def mark_terms(field: BaseString, module: str, source_value: str, value: str) -> str:
    """Mark each term of the value of a field translated with a callable, like ``xml_translate``.

    The sources are the terms of ``source_value``, the en_US value, at the same positions.
    When the terms don't match, the value is left unmarked, rather than guessing its sources.
    """
    if not value or not source_value:
        return value
    terms = field.get_trans_terms(value)
    source_terms = field.get_trans_terms(source_value)
    if not terms or len(terms) != len(source_terms):
        return value
    # ``get_trans_terms`` collects the terms in the order ``field.translate`` passes them to its callback.
    sources = iter(source_terms)

    def mark_translated_term(term: str) -> str:
        source = next(sources)
        if MARKER_START in term:
            return term
        return _insert_marker(term, make_marker(module, source))

    result = field.translate(mark_translated_term, value)
    # The value, already markup, with invisible markers in its terms. Serializing it lost the Markup type.
    return Markup(result) if isinstance(value, Markup) else result


def _insert_marker(term: str, marker: str) -> str:
    """Insert ``marker`` before the texts of ``term``, unless it has nothing to read."""
    if not is_meaningful_term(HTML_TAG_RE.sub('', term)) and not TRANSLATED_ATTR_RE.search(term):
        # E.g. "$0", the placeholder of view inheritance for the original content, which a marker would break.
        return term
    # Plain text: in the XML of a term, a '<' in the text is escaped (&lt;).
    if '<' not in term:
        return marker + term
    return _insert_marker_in_markup(term, marker)


def _insert_marker_in_markup(term: str, marker: str) -> str:
    """Insert ``marker`` before each text of a term with markup.

    So every element showing a part of the term holds it. In front of the term, it would be outside them.
    """

    def mark_text(match: re.Match[str]) -> str:
        if not is_meaningful_term(match['text']):
            return match[0]
        return match['space'] + marker + match['text']

    marked = TERM_TEXT_RE.sub(mark_text, term)
    if marked != term:
        return marked
    # An element without text, e.g. <span class="fa fa-building-o" title="..."/>, shows its attribute.
    marked, count = TRANSLATED_ATTR_RE.subn(lambda match: match[0] + marker, term, count=1)
    return marked if count else marker + term


class MarkedStr(str):
    """A marked text that compares as the text without its markers.

    So code like ``if self.name == _('New')`` behaves as outside of translate mode.
    The markers are still part of the text, so they survive every copy (f-strings, joins, JSON...).
    They count in ``len()`` and slicing, and when the text is the argument of another string's method
    (``text.startswith(marked)``).
    """
    __slots__ = ()

    @staticmethod
    def _stripped(other: object) -> object:
        return strip_markers(other) if isinstance(other, str) else other

    def __eq__(self, other: object) -> bool:
        return strip_markers(self) == self._stripped(other)

    def __ne__(self, other: object) -> bool:
        return not self == other

    def __lt__(self, other: str) -> bool:
        return strip_markers(self) < self._stripped(other)

    def __le__(self, other: str) -> bool:
        return strip_markers(self) <= self._stripped(other)

    def __gt__(self, other: str) -> bool:
        return strip_markers(self) > self._stripped(other)

    def __ge__(self, other: str) -> bool:
        return strip_markers(self) >= self._stripped(other)

    def __hash__(self) -> int:
        return hash(strip_markers(self))

    # Markers have no case and no whitespace, so these keep them. The result stays a MarkedStr.

    def lower(self) -> MarkedStr:
        return MarkedStr(str.lower(self))

    def upper(self) -> MarkedStr:
        return MarkedStr(str.upper(self))

    def casefold(self) -> MarkedStr:
        return MarkedStr(str.casefold(self))

    def title(self) -> MarkedStr:
        return MarkedStr(str.title(self))

    def capitalize(self) -> MarkedStr:
        # ``str.capitalize`` would only uppercase the marker, and lowercase the first letter.
        start = LEADING_MARKERS_RE.match(self).end()
        return MarkedStr(self[:start] + str.capitalize(self[start:]))

    def strip(self, chars: str | None = None) -> MarkedStr:
        return MarkedStr(str.strip(self, chars))

    def lstrip(self, chars: str | None = None) -> MarkedStr:
        return MarkedStr(str.lstrip(self, chars))

    def rstrip(self, chars: str | None = None) -> MarkedStr:
        return MarkedStr(str.rstrip(self, chars))


# -------------------------------------------------------------------------
# Stripping
# -------------------------------------------------------------------------

# Markers, including those cut by the code showing them.
# Other tag characters are kept, because some emoji flags use them.
STRIP_RE = re.compile(MARKER_START + f'[{TAG_DIGITS}]{{0,16}}')
LEADING_MARKERS_RE = re.compile(f'(?:{STRIP_RE.pattern})*')
# The same, as escaped by Python's ``json.dumps`` (a pair of surrogates per character), e.g. in spreadsheets.
# The browser never escapes them.
JSON_MARKER_START = json.dumps(MARKER_START)[1:-1]
JSON_TAG_DIGITS = '|'.join(re.escape(json.dumps(digit)[1:-1]) for digit in TAG_DIGITS)
JSON_STRIP_RE = re.compile(re.escape(JSON_MARKER_START) + f'(?:{JSON_TAG_DIGITS}){{0,16}}')
MARKER_STARTS = (MARKER_START, JSON_MARKER_START)
MARKER_BYTES_STARTS = tuple(start.encode() for start in MARKER_STARTS)
# Zip files, and the Office documents made of zipped XML files.
ZIP_MIMETYPES = ('application/zip', 'application/vnd.openxmlformats-', 'application/vnd.oasis.opendocument.')
# The largest zip file whose content is checked, once unzipped, in bytes. Protects against zip bombs.
# The same as base_import_module, for the files of the modules it imports.
MAX_UNZIPPED_SIZE = 100 * 1024 * 1024


def has_marker(value: str | bytes) -> bool:
    """Whether a text, or its UTF-8 bytes, holds a marker, as is or escaped in JSON."""
    starts = MARKER_STARTS if isinstance(value, str) else MARKER_BYTES_STARTS
    return any(start in value for start in starts)


def strip_markers(value: V) -> V:  # noqa: UP047
    """Remove the markers from a string, or from the strings in a dict, list or tuple, recursively.

    The markers escaped in JSON are removed too. Subclasses of list and tuple come back as plain ones.
    """
    if isinstance(value, str):
        if not has_marker(value):
            return value
        stripped = JSON_STRIP_RE.sub('', STRIP_RE.sub('', value))
        # The value, already markup, without its invisible markers. re.sub lost the Markup type.
        return Markup(stripped) if isinstance(value, Markup) else stripped
    if isinstance(value, dict):
        return {strip_markers(key): strip_markers(val) for key, val in value.items()}
    if isinstance(value, list):
        return [strip_markers(val) for val in value]
    if isinstance(value, tuple):
        return tuple(strip_markers(val) for val in value)
    return value


def strip_markers_from_file(content: bytes, mimetype: str | None) -> bytes | None:
    """Remove the markers from the content of a file, if it is UTF-8 text.

    Return None when there is nothing to remove: no marker, or not a text file.
    """
    if not is_text_mimetype(mimetype or '') or not has_marker(content):
        return None
    try:
        return strip_markers(content.decode()).encode()
    except UnicodeDecodeError:
        return None


def strip_markers_from_document(content: bytes, mimetype: str | None) -> bytes | None:
    """Remove the markers from the content of a file: a text file, or a zip file of them (e.g. an Office document).

    Return None when there is nothing to remove, or when the file can't be read.
    """
    stripped = strip_markers_from_file(content, mimetype)
    if stripped is None and (mimetype or '').startswith(ZIP_MIMETYPES):
        stripped = strip_markers_from_zip(content)
    return stripped


def strip_markers_from_zip(content: bytes) -> bytes | None:
    """Return the zip file without markers in its text files, e.g. the XML files of an Office document.

    Return None when there is nothing to remove, or when it can't be read: too large once unzipped,
    encrypted, damaged...
    """
    output = io.BytesIO()
    changed = False
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as source:
            if sum(info.file_size for info in source.infolist()) > MAX_UNZIPPED_SIZE:
                return None
            # The compression is that of each entry: the same entries, in the same order and with the same settings.
            # E.g. the first file of OpenDocument files must stay first, uncompressed.
            with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as target:
                for info in source.infolist():
                    data = source.read(info)
                    stripped = strip_markers_from_file(data, mimetypes.guess_type(info.filename)[0])
                    if stripped is not None:
                        data = stripped
                        changed = True
                    target.writestr(info, data)
    # Damaged (BadZipFile, zlib.error, EOFError), encrypted (RuntimeError), or compressed with an unsupported
    # method (NotImplementedError). The file is kept as it is.
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError):
        return None
    return output.getvalue() if changed else None


def is_text_mimetype(mimetype: str) -> bool:
    """Whether files of ``mimetype`` hold text. Zip files don't, even with "xml" in their mimetype (Office files)."""
    return mimetype.startswith('text/') or (
        any(kind in mimetype for kind in ('xml', 'json', 'javascript', 'csv'))
        and not mimetype.startswith(ZIP_MIMETYPES)
    )
