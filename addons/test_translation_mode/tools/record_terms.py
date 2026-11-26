"""The terms of records: the values of their translated fields, marked with the module of the record."""
from __future__ import annotations

import itertools
from typing import TYPE_CHECKING

from odoo.tools.constants import PREFETCH_MAX

from .markers import mark, mark_terms

if TYPE_CHECKING:
    from odoo.api import Environment
    from odoo.models import BaseModel
    from odoo.orm.fields_textual import BaseString

# These modules are installed, but they hold what customers made, so they are never on Weblate.
CUSTOMER_MODULES = {'studio_customization'}


def mark_record_value(field: BaseString, record: BaseModel, value: str) -> str:
    """Mark the value of a translated field of a record coming from a module.

    Fields translated with a callable are marked term by term, the others as a whole.
    """
    # Only to find the source and the module of the value, which the user can already read.
    # Related fields are computed as superuser, so their path may hold records the user can't read.
    record = record.sudo()
    # For related fields, mark with the record and field holding the translations.
    # Their value is usually marked already, as computed by reading that field, but not when computed without markers.
    while not field.store and field.related:
        record = record.mapped(field.related.rsplit('.', 1)[0])[:1]
        field = field.related_field
    if not field.store or not record or not isinstance(record.id, int):
        return value
    # Not read through the field, which would mark it again (see ``patches.py``).
    translations = field._get_stored_translations(record)
    source = translations and translations.get('en_US')
    if not source:
        return value
    # Records without xmlid that are copies of records of modules (e.g. the menus of a website) are recognized
    # by the term of the same model, field and source in the .pot files.
    module = get_record_module(record)
    if not module:
        record_modules = record.env['test_translation_mode.resolver']._get_pot_sources().record_modules
        module = record_modules.get((field.model_name, field.name, source))
    if not module:
        return value
    if callable(field.translate):
        return mark_terms(field, module, source, value)
    return mark(module, source, value)


def get_record_module(record: BaseModel) -> str | None:
    """Return the module of the xmlid of ``record``, or None if it has none from a module holding terms.

    The modules of its prefetched records are read at once, and kept until the end of the request.
    """
    cache = record.env.cr.cache.setdefault('test_translation_mode_record_modules', {})
    key = (record._name, record.id)
    if key not in cache:
        # As many records as the ORM would prefetch.
        ids = {record.id}
        ids.update(id_ for id_ in itertools.islice(record._prefetch_ids, PREFETCH_MAX) if isinstance(id_, int))
        term_modules = get_term_modules(record.env)
        for res_id, xmlids in record.browse(ids)._get_external_ids().items():
            # The oldest xmlid of a module holding terms wins. None too, so that records without
            # xmlid are not looked up again.
            modules = (xmlid.split('.', 1)[0] for xmlid in xmlids)
            cache[record._name, res_id] = next((module for module in modules if module in term_modules), None)
    return cache[key]


def get_term_modules(env: Environment) -> set[str]:
    """Return the modules whose records and views hold terms.

    These are the installed ones, except those holding what customers made.
    The xmlids of customer data (``__export__``, ``__import__``) are not modules, so they are left out too.
    """
    return env.registry._init_modules - CUSTOMER_MODULES
