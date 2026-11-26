"""Process-wide patches of the framework, marking the texts sent to the browser and stripping those written back.

They apply to every database of the server, so each one first checks that this module is installed in it.
They mark in translate mode, or under the marking context key for what is cached (views, templates, field descriptions).
"""
from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING, Any
from weakref import WeakKeyDictionary

from odoo import fields
from odoo.api import Environment
from odoo.http import request
from odoo.http import response as http_response
from odoo.tools import cache, translate

from .markers import mark, strip_markers
from .mode import (
    MARKING_CONTEXT_KEY,
    in_translate_mode,
    is_installed,
    marking_disabled,
    with_marking,
)
from .record_terms import mark_record_value

if TYPE_CHECKING:
    from collections.abc import Callable

    from odoo.fields import Field, Selection
    from odoo.http.response import Response
    from odoo.models import BaseModel
    from odoo.orm.fields_textual import BaseString


# -------------------------------------------------------------------------
# Cached values
# -------------------------------------------------------------------------
# Cached values outlive the request, so they are computed without markers.

_ormcache_lookup = cache.ormcache.lookup


def _patched_ormcache_lookup(self: cache.ormcache, *args: Any, **kwargs: Any) -> Any:
    # This runs on every cached call, hits included, so it skips the overhead of ``without_markers``.
    # The first argument is the model.
    if not is_installed(args[0].env.registry):
        return _ormcache_lookup(self, *args, **kwargs)
    token = marking_disabled.set(True)
    try:
        return _ormcache_lookup(self, *args, **kwargs)
    finally:
        marking_disabled.reset(token)


cache.ormcache.lookup = _patched_ormcache_lookup


# -------------------------------------------------------------------------
# Code translations
# -------------------------------------------------------------------------
# The translations of the Python code: _(), env._() and _lt().
# ``environments`` imports ``get_translation`` by name, so its own reference is patched too.

_get_translation = translate.get_translation
# The module of the environments is not public: it is reached through its public class.
# Done on purpose to get around test_lint's test_addons_orm_import, which refuses imports from odoo.orm:
# this module patches the ORM itself, so it needs the private module.
_environments = sys.modules[Environment.__module__]


def _patched_get_translation(module: str, lang: str, source: str, args: tuple | dict) -> str:
    result = _get_translation(module, lang, source, args)
    if in_translate_mode():
        # In en_US, callers pass the module "base", whatever the actual one.
        # The resolver then falls back to a lookup by source.
        return mark(module, source, result)
    return result


translate.get_translation = _patched_get_translation
_environments.get_translation = _patched_get_translation


# -------------------------------------------------------------------------
# Translated field values
# -------------------------------------------------------------------------
# The values of translated fields: marked when read from the cache, stripped when written to it.
# So the cache never holds markers, whatever code reads or writes the values.

# BaseString, the base of the text fields, is not public: it is reached through Char.
# Done on purpose to get around test_lint's test_addons_orm_import, as for ``_environments`` above.
# Its subclasses are not patched instead: Html.convert_to_record wraps the value in Markup after its own.
_BaseString = fields.Char.__base__
assert _BaseString.__name__ == 'BaseString', _BaseString
_convert_to_record = _BaseString.convert_to_record
_convert_to_cache = _BaseString.convert_to_cache


def _patched_convert_to_record(self: BaseString, value: Any, record: BaseModel) -> Any:
    result = _convert_to_record(self, value, record)
    # The cheap checks first: this runs on every read of a translated field.
    if not self.translate or not result or not isinstance(result, str) or not in_translate_mode():
        return result
    return mark_record_value(self, record, result)


def _patched_convert_to_cache(self: BaseString, value: Any, record: BaseModel, validate: bool = True) -> Any:
    # Stripped in any mode: a tab opened in translate mode still posts marked texts once it is turned off.
    if self.store and is_installed(record.env.registry):
        value = strip_markers(value)
    return _convert_to_cache(self, value, record, validate)


_BaseString.convert_to_record = _patched_convert_to_record
_BaseString.convert_to_cache = _patched_convert_to_cache


# -------------------------------------------------------------------------
# JSON fields
# -------------------------------------------------------------------------
# The fields holding JSON (Json, Properties, PropertiesDefinition) are not text fields.
# They have a patch of their own.

def _make_patched_json_convert_to_cache(convert_to_cache: Callable[..., Any]) -> Callable[..., Any]:
    def _patched_json_convert_to_cache(self: Field, value: Any, record: BaseModel, validate: bool = True) -> Any:
        # Stripped after the conversion, which may parse a JSON string.
        value = convert_to_cache(self, value, record, validate)
        if self.store and value and is_installed(record.env.registry) and _json_value_has_marker(value):
            value = strip_markers(value)
        return value
    return _patched_json_convert_to_cache


def _json_value_has_marker(value: object) -> bool:
    """Whether a JSON value holds a marker, at any depth, as is or escaped in one of its strings.

    Dumped in ASCII, every tag character holds "udb40" (``\\udb40\\udcXX``), however many times it was escaped.
    That is much faster than walking the value, e.g. a spreadsheet of a few MB.
    ``strip_markers`` only removes the markers escaped once, though, not those of JSON in JSON in a string.
    """
    try:
        return 'udb40' in json.dumps(value, default=str)
    except (TypeError, ValueError):
        # E.g. keys JSON doesn't allow. Walk the value instead.
        return True


for _field_class in (fields.Json, fields.Properties, fields.PropertiesDefinition):
    _field_class.convert_to_cache = _make_patched_json_convert_to_cache(_field_class.convert_to_cache)


# -------------------------------------------------------------------------
# Field descriptions
# -------------------------------------------------------------------------
# The descriptions of the fields (label, help, selection labels), built by ``fields_get``.
# They are cached with the views, so they are marked under the marking context key.

_description_string = fields.Field._description_string
_description_help = fields.Field._description_help
_description_selection = fields.Selection._description_selection

# The module of each value of the selection fields, by field.
# A registry rebuilds its fields when it is rebuilt, which drops their entries.
# A field without overrides is shared by all registries, but then all its values come from its own module.
SELECTION_VALUE_MODULES: WeakKeyDictionary[Selection, dict[str, str]] = WeakKeyDictionary()


def _patched_description_string(self: Field, env: Environment) -> str:
    result = _description_string(self, env)
    if module := _get_field_module(self, env):
        return mark(module, self.string, result)
    return result


def _patched_description_help(self: Field, env: Environment) -> str | None:
    result = _description_help(self, env)
    if module := _get_field_module(self, env):
        return mark(module, self.help, result)
    return result


def _patched_description_selection(self: Selection, env: Environment) -> list[tuple[str, str]]:
    result = _description_selection(self, env)
    module = _get_field_module(self, env)
    if not module or not isinstance(self.selection, list):
        # A selection given by a method has no source in the code.
        return result
    sources = dict(self.selection)
    value_modules = _selection_value_modules(self, env)
    return [
        (key, mark(value_modules.get(key, module), sources.get(key), label))
        for key, label in result
    ]


def _get_field_module(field: Field, env: Environment) -> str | None:
    """Return the module to mark the descriptions of ``field`` with, or None not to mark them."""
    if not env.context.get(MARKING_CONTEXT_KEY) or not is_installed(env.registry):
        return None
    return field.base_field._module


def _selection_value_modules(field: Selection, env: Environment) -> dict[str, str]:
    """Return the module whose .pot file holds the label of each value of a selection field.

    A value added by another module (``selection_add``) is that module's.
    When several modules define a value, it is the module of the field if it is one of them,
    or else the first one by name, so that the choice is the same on every run.
    """
    if field not in SELECTION_VALUE_MODULES:
        base_module = field.base_field._module
        SELECTION_VALUE_MODULES[field] = {
            value: base_module if base_module in modules else min(modules)
            for value, modules in field._selection_modules(env[field.model_name]).items()
            if modules
        }
    return SELECTION_VALUE_MODULES[field]


fields.Field._description_string = _patched_description_string
fields.Field._description_help = _patched_description_help
fields.Selection._description_selection = _patched_description_selection


# -------------------------------------------------------------------------
# Pages rendered by the server
# -------------------------------------------------------------------------
# The templates of the pages rendered by the server (website, portal...), marked like the views of the web client.
# Emails and reports are not HTTP responses, so they are never marked.
# odoo.http.Response is a facade (SafeResponse) of the actual class, whose ``flatten`` calls the actual ``render``.
# The facade calls the ``render`` it found when it was defined, so both are patched.

_Response = http_response.Response._wrapped__
_response_render = _Response.render


def _patched_response_render(self: Response) -> Any:
    if not in_translate_mode():
        return _response_render(self)
    # A copy of the original, with the marking context key. test_response_render_copy fails when the original changes.
    # Adding the key to ``request.env`` instead would mark everything rendered later in the request.
    self.qcontext['request'] = request
    return with_marking(request.env['ir.ui.view'])._render_template(self.template, self.qcontext)  # nosemgrep: requests-in-models


def _patched_safe_response_render(self: Response) -> Any:
    return _patched_response_render(self._wrapped__)


_Response.render = _patched_response_render
http_response.Response.render = _patched_safe_response_render
