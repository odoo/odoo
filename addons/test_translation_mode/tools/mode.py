"""Translate mode: whether the texts sent to the browser are marked."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, TypeVar

from odoo.http import request

if TYPE_CHECKING:
    from collections.abc import Generator

    from odoo.models import BaseModel
    from odoo.modules.registry import Registry

M = TypeVar('M', bound='BaseModel')

MODULE_NAME = 'test_translation_mode'

# Context key under which views, templates and field descriptions are marked.
# They are cached, where ``in_translate_mode`` is False. The context is part of their cache key,
# so their marked versions are cached apart from the plain ones.
MARKING_CONTEXT_KEY = 'test_translation_mode_marking'

# The routes of files leaving Odoo, which are never marked.
# What the browser posts to them is stripped of its markers (see ``_dispatch`` in models/ir_http.py).
DOCUMENT_PATHS = (
    '/report/',
    '/web/export/csv',
    '/web/export/xlsx',
    '/web/pivot/export_xlsx',
    '/web/cohort/export',
    '/spreadsheet/xlsx',
    '/account_reports',
    '/export/',  # Payroll files.
    '/product/export/',  # Pricelists.
    '/web_studio/export',
)

# True while computing values that outlive the request.
marking_disabled = ContextVar('test_translation_mode_marking_disabled', default=False)


def in_translate_mode() -> bool:
    """Whether to mark the texts sent to the browser.

    True in a request in translate mode, on a database where this module is installed,
    except for documents leaving Odoo and inside ``without_markers``.
    """
    return not marking_disabled.get() and _request_in_translate_mode()


def with_marking(records: M) -> M:  # noqa: UP047
    """Return ``records`` with the marking context key in translate mode, or as they are otherwise."""
    if in_translate_mode() and not records.env.context.get(MARKING_CONTEXT_KEY):
        return records.with_context(**{MARKING_CONTEXT_KEY: True})
    return records


@contextmanager
def without_markers() -> Generator[None, None, None]:
    """Disable marking inside the ``with`` block.

    Use it for values that outlive the request, like cached values and files.
    """
    token = marking_disabled.set(True)
    try:
        yield
    finally:
        marking_disabled.reset(token)


def is_installed(registry: Registry) -> bool:
    """Whether this module is installed in the database of ``registry``.

    The patches apply to every database of the server, so they check it first.
    """
    return MODULE_NAME in registry._init_modules


def is_translate_debug(debug: str | None) -> bool:
    """Whether the debug mode ``debug`` (e.g. "1,translate") includes the translate mode.

    Same as ``isTranslateDebug`` in static/src/core/mode.js.
    """
    # The cheap substring test comes first, because this runs for every value read.
    return bool(debug) and 'translate' in debug and 'translate' in debug.split(',')


def is_document_request() -> bool:
    """Whether the current request produces a document leaving Odoo.

    Values read for it, like the file names of reports, must be the actual ones.
    The HTML previews of reports are not documents.
    """
    path = request.httprequest.path  # nosemgrep: requests-in-models
    return path.startswith(DOCUMENT_PATHS) and not path.startswith('/report/html/')


def _request_in_translate_mode() -> bool:
    if not request:
        return False
    # The session is set once it is loaded, and the environment once a database is bound to the request.
    if not hasattr(request, 'session') or not is_translate_debug(request.session.debug) or request.env is None:  # nosemgrep: requests-in-models
        return False
    return not is_document_request() and is_installed(request.env.registry)  # nosemgrep: requests-in-models
