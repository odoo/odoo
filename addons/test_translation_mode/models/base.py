from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from odoo import api, models

from odoo.addons.test_translation_mode.tools.markers import strip_markers
from odoo.addons.test_translation_mode.tools.mode import (
    MARKING_CONTEXT_KEY,
    with_marking,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Collection

    from odoo.api import ValuesType


class Base(models.AbstractModel):
    _inherit = 'base'

    @api.model
    @api.readonly
    def get_views(self, views, options=None):
        return super(Base, with_marking(self)).get_views(views, options)

    @api.model
    def fields_get(
        self, allfields: Collection[str] | None = None, attributes: Collection[str] | None = None,
    ) -> dict[str, ValuesType]:
        return super(Base, with_marking(self)).fields_get(allfields, attributes)

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type='form', **options):
        # Views computed with the marking context key hold markers, so they are cached apart from the others.
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return (*key, bool(self.env.context.get(MARKING_CONTEXT_KEY)))

    def _update_field_translations(
        self,
        field_name: str,
        translations: dict[str, str | Literal[False] | dict[str, str]],
        digest: Callable[[str], str] | None = None,
        source_lang: str = '',
    ) -> bool:
        # Never store markers, e.g. from the translations dialog of a field opened in translate mode.
        # Plain translated fields are written with SQL, which the patches of stored values don't see
        # (see tools/patches.py).
        translations = strip_markers(translations)
        return super()._update_field_translations(field_name, translations, digest=digest, source_lang=source_lang)
