from __future__ import annotations

from typing import TYPE_CHECKING

from werkzeug.exceptions import BadRequest, NotFound

from odoo import http
from odoo.http import request

from odoo.addons.test_translation_mode.tools.mode import in_translate_mode

if TYPE_CHECKING:
    from collections.abc import Iterable

    from odoo.addons.test_translation_mode.models.test_translation_mode_resolver import (
        TermDescription,
        TestTranslationModeResolver,
    )

# The most terms or texts resolved per request: it bounds the work done per term (index lookups, Weblate links).
# The browser sends larger scans in batches of this size (see resolve.js).
# The rest of the parameters only cost as much as reading the request.
MAX_TERMS = 5000


class TranslateModeResolve(http.Controller):
    """Describe the terms of a page in translate mode, for the panel and the hover cards.

    The routes are public, because some apps log the user out while their pages are still in translate mode,
    e.g. the attendance kiosk (the debug mode stays in the session). Only internal users turn translate mode on,
    so visitors can't have the server index the terms (see ``_handle_debug`` in models/ir_http.py).
    They only return the terms of the modules (their .pot and .po files), as published on Weblate.
    """

    @http.route('/test_translation_mode/resolve_terms', type='jsonrpc', auth='public', readonly=True)
    def resolve_terms(
        self, lang: str | None, term_ids: list[str], browser_marked_terms: dict[str, list[str]] | None = None,
    ) -> dict[str, TermDescription]:
        term_ids = _check_list(term_ids)
        browser_marked_terms = _check_dict(browser_marked_terms)
        Resolver = self._check_request_and_get_resolver(lang, len(term_ids))
        term_ids = [term_id for term_id in term_ids if isinstance(term_id, str)]
        browser_marked_terms = {
            term_id: term for term_id, term in browser_marked_terms.items()
            if isinstance(term, list) and len(term) == 2 and _are_strings(term)
        }
        return Resolver._resolve_terms(term_ids, browser_marked_terms)

    @http.route('/test_translation_mode/resolve_texts', type='jsonrpc', auth='public', readonly=True)
    def resolve_texts(
        self, lang: str | None, texts: list[str], hints: dict[str, list[str]] | None = None,
    ) -> dict[str, TermDescription]:
        texts = _check_list(texts)
        Resolver = self._check_request_and_get_resolver(lang, len(texts))
        texts = [text for text in texts if isinstance(text, str)]
        hints = {
            text: modules for text, modules in _check_dict(hints).items()
            if isinstance(modules, list) and _are_strings(modules)
        }
        return Resolver._resolve_texts(texts, hints)

    def _check_request_and_get_resolver(self, lang: str | None, count: int) -> TestTranslationModeResolver:
        """Return the resolver in ``lang``, after refusing the requests that are not allowed.

        Refused: outside of translate mode, with too many terms, or in a language that is not installed.
        """
        if not in_translate_mode():
            raise NotFound()
        if count > MAX_TERMS:
            msg = "Too many terms"
            raise BadRequest(msg)
        # The pages without a language (no user, no lang attribute) are in the language of the request.
        lang = lang or request.env.lang
        # Only the installed languages, as the language ends up in file paths and cache keys.
        if lang not in dict(request.env['res.lang'].get_installed()):
            msg = "Unknown language"
            raise BadRequest(msg)
        return request.env['test_translation_mode.resolver'].with_context(lang=lang)


def _check_dict(value: object) -> dict:
    """Return the value of an optional parameter expected to be a dict (JSON object), or an empty one."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        msg = "Expected an object"
        raise BadRequest(msg)
    return value


def _check_list(value: object) -> list:
    """Return the value of a parameter expected to be a list (JSON array). Any other value is refused."""
    if not isinstance(value, list):
        msg = "Expected an array"
        raise BadRequest(msg)
    return value


def _are_strings(values: Iterable[object]) -> bool:
    return all(isinstance(value, str) for value in values)
