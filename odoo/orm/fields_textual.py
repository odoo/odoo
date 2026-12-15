from __future__ import annotations

import collections.abc
import typing
from difflib import unified_diff
from hashlib import sha256
from operator import attrgetter

from markupsafe import Markup
from markupsafe import escape as markup_escape
from psycopg2.extras import Json as PsycopgJson

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.logging import COLOR_PATTERN, DEFAULT, GREEN, RED
from odoo.tools import SQL, config, html_normalize, html_sanitize, html2plaintext, is_html_empty, plaintext2html, sql
from odoo.tools.misc import OrderedSet, SENTINEL, Sentinel
from odoo.tools.sql import pattern_to_translated_trigram_pattern, value_to_translated_trigram_pattern
from odoo.tools.translate import StoredTranslations, ParsedTranslation, html_translate, mark_as_copy

from .fields import Field, _logger
from .utils import COLLECTION_TYPES, SQL_OPERATORS, RegistrySetupError, expand_ids, setup_warning

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Collection
    from .query import TableSQL


class BaseString(Field[str | typing.Literal[False], dict[str, str] | str | StoredTranslations]):
    """ Abstract class for string fields. """
    translate: bool | Callable[[Callable[[str], str | None], str], str] = False  # whether the field is translated
    is_text = True
    falsy_value = ''
    _clean_supported = True

    def __init__(self, string: str | Sentinel = SENTINEL, **kwargs):
        # translate is either True, False, or a callable
        if 'translate' in kwargs and not callable(kwargs['translate']):
            kwargs['translate'] = bool(kwargs['translate'])
        super().__init__(string=string, **kwargs)

    _related_translate = property(attrgetter('translate'))

    def _compute_related(self, records):
        if records.env.context.get('edit_translations'):
            records = records.with_context(edit_translations=None, check_translations=True)
        super()._compute_related(records)

    def _description_translate(self, env):
        return bool(self.translate)

    def _setup(self, model):
        # check before the setup of related fields sets their compute and
        # copies translate from their target
        if self.translate and self.compute and not self.store and not self.inverse:
            # stored computed fields keep their translations, and an inverse may
            # write translations on another field: translate is useful in both cases
            setup_warning(self, "translate attribute has no effect on a non-stored computed field without inverse, use @api.depends_context('lang')")
        super()._setup(model)
        if self.related and self.store and self.translate:
            setup_warning(self, "translated stored related field will not be computed correctly in all languages")

    def get_depends(self, model):
        if self.translate and self.store:
            dep, dep_ctx = super().get_depends(model)
            if dep_ctx:
                setup_warning(self, "translated stored fields cannot depend on context")
            return dep, ()
        return super().get_depends(model)

    def _convert_db_column(self, model, column):
        # specialized implementation for converting from/to translated fields
        if self.translate or column['udt_name'] == 'jsonb':
            sql.convert_column_translatable(model.env.cr, model._table, self.name, self.stored_sql_column_type)
        else:
            sql.convert_column(model.env.cr, model._table, self.name, self.stored_sql_column_type)

    def convert_to_column(self, value, record, values=None, validate=True) -> dict[str, str] | str | StoredTranslations | None:
        # domain condition `(name, '=', {'en_US': 'English, 'fr_FR': 'French'})` is not supported
        assert not (self.translate and isinstance(value, dict))
        return self.convert_to_cache(value, record, validate)

    def convert_to_column_insert(self, value, record, values=None, validate=True) -> PsycopgJson | None:
        if value is False or value is None or not self.translate:
            return super().convert_to_column_insert(value, record, values, validate)
        cache_value = self.convert_to_cache(value, record, validate)
        if cache_value is None:
            return None
        lang = record.env.lang or 'en_US'
        if isinstance(cache_value, str):
            return PsycopgJson({'en_US': cache_value, lang: cache_value})
        if isinstance(cache_value, StoredTranslations):
            return PsycopgJson(cache_value)
        # assert isinstance(cache_value, dict)
        cache_value.setdefault('en_US', cache_value.get(lang, next(iter(cache_value.values()))))
        StoredTranslations(cache_value).validate(record.env, self)
        return PsycopgJson(cache_value)

    def get_column_update(self, record) -> PsycopgJson | None:
        if not self.translate:
            return super().get_column_update(record)

        assert self not in record.env._field_depends_context, f"translated field {self} cannot depend on context"
        value = record.env.transaction.field_data[self][record.id]
        if value is None:
            return None
        if callable(self.translate):
            return PsycopgJson(value)
        # (is_partial, translations)
        if not isinstance(value, StoredTranslations):
            return PsycopgJson((True, value))
        if not dict.__contains__(value, 'en_US'):  # noqa: PLC2801
            # usually impossible, but best effort to fixup the corrupted data
            _logger.warning("auto fix StoredTranslations %s for record %s", dict(value), record)
            value['en_US'] = next(iter(value.values()))
        return PsycopgJson((False, value))

    def convert_to_cache(self, value, records, validate=True):
        """
        Cache format
        ------------
        - non-translate: ``None | str``
        - translate: ``None | str | dict[str, str] | StoredTranslations``
        """
        if value is None or value is False:
            return None

        if self.translate and isinstance(value, dict):
            if isinstance(value, StoredTranslations):
                return value

            active_langs = records.env['res.lang']._get_active_by('code')
            converted = {
                lang: cache_val
                for lang, lang_value in value.items()
                if (lang in active_langs or lang == 'en_US')
                and (cache_val := self.convert_to_cache(lang_value, records, validate)) is not None
            }
            if validate and len(converted) != len(value):
                if any(lang not in active_langs and lang != 'en_US' for lang in value):
                    raise ValidationError(records.env._("Some of the languages are not active: %s", value))
                raise ValidationError(records.env._("Some of the translations are False: %s", value))
            return converted

        return value.decode() if isinstance(value, bytes) else str(value)

    def _sanitize_cache(self, value, env):
        """ Apply the cleaning specific to the field type on ``value``, which
        is a single value in cache format, i.e., ``None`` or a string.
        """
        if value and callable(self.translate):
            # auto fix broken value
            value = self.translate(lambda t: None, value)  # pylint: disable=not-callable
        return value

    def convert_to_cleaned_cache(self, value, records, validate=True):
        """ Convert ``value`` to the cache format and clean it.  Each
        translation of a translated value is cleaned separately.  When
        ``validate`` is true, the cleaning specific to the field type is
        applied by :meth:`_sanitize_cache`.
        """
        if isinstance(value, StoredTranslations):
            return self.convert_to_cache(value, records, validate)
        if self.translate and isinstance(value, dict):
            # each translation is cleaned separately
            value = {lang: self.convert_to_cleaned_cache(lang_value, records, validate) for lang, lang_value in value.items()}
            return self.convert_to_cache(value, records, validate)
        if records.env.context.get('edit_translations'):
            # convert_to_record() decorates translated terms in that context
            records = records.with_context(edit_translations=None)
        value = super().convert_to_cleaned_cache(value, records, validate)
        if validate:
            value = self._sanitize_cache(value, records.env)
        return value

    def convert_to_record(self, value, record):
        if value is None:
            return False
        if not self.translate:
            return value
        if isinstance(value, dict):
            lang = self.translation_lang(record.env)
            # raise a KeyError for the __get__ function
            value = value[lang]
        if (
            callable(self.translate)
            and record.env.context.get('edit_translations')
            and (translated_terms := ParsedTranslation(self, value).terms)
        ):
            field_ = self
            record_ = record
            while not field_.store and field_.related:
                record_ = record_.mapped(field_.related.rsplit('.', 1)[0])[:1]
                field_ = field_.related_field
            if field_ is not self:
                return field_.convert_to_record(value, record_)

            base_lang = record._get_base_lang()
            lang = record.env.lang or 'en_US'
            delay_translation = value != record.with_context(edit_translations=None, check_translations=None, lang=lang)[self.name]

            if lang != base_lang:
                base_value = record.with_context(edit_translations=None, check_translations=True, lang=base_lang)[self.name]
                base_terms = ParsedTranslation(self, base_value).terms
                if len(base_terms) != len(translated_terms):
                    # term number mismatch, ignore all translations
                    value = base_value
                    translated_terms = base_terms
                get_base = dict(zip(translated_terms, base_terms)).__getitem__
            else:
                get_base = lambda term: term

            translations = dict(self._get_stored_translations(record))

            # use a wrapper to let the frontend js code identify each term and
            # its metadata in the 'edit_translations' context
            def translate_func(term):
                source_term = get_base(term)
                if lang == base_lang or (source_term != term and lang in translations):
                    translation_state = 'translated'
                else:
                    translation_state = 'to_translate'

                translation_source_sha = sha256(source_term.encode()).hexdigest()

                return (
                    '<span '
                        f'''{'class="o_delay_translation" ' if delay_translation else ''}'''
                        f'data-oe-model="{markup_escape(record._name)}" '
                        f'data-oe-id="{markup_escape(record.id)}" '
                        f'data-oe-field="{markup_escape(self.name)}" '
                        f'data-oe-translation-state="{translation_state}" '
                        f'data-oe-translation-source-sha="{translation_source_sha}"'
                    '>'
                        f'{term}'
                    '</span>'
                )
            # pylint: disable=not-callable
            value = self.translate(translate_func, value)
        return value

    def convert_to_write(self, value, record):
        return value

    def _get_stored_translations(self, record) -> StoredTranslations | None:
        """
        : return: {'en_US': 'value_en_US', 'fr_FR': 'French'}
        """
        assert self.translate and self.store, f"Field {self} should be a translated and stored to get the translations"
        if self.compute and self.store:
            self.recompute(record)
        field_cache = record.env.transaction.field_data[self]
        value = field_cache.get(record.id, SENTINEL)
        if value is None:
            return None
        if isinstance(value, StoredTranslations):
            return value.copy()
        complete_translations_types = (type(None), StoredTranslations)
        records_to_fetch = record.browse(
            id_ for id_ in expand_ids(record.id, record._prefetch_ids)
            if not isinstance(field_cache.get(id_, SENTINEL), complete_translations_types)
        )
        # refetch field values for all languages
        records_to_fetch.invalidate_recordset([self.name])
        records_to_fetch.with_context(prefetch_langs=True).fetch([self.name])
        value = field_cache.get(record.id, SENTINEL)
        if isinstance(value, StoredTranslations):
            return value.copy()
        # column value is NULL or the record row doesn't exist in database
        return None

    def translation_lang(self, env):
        return (env.lang or 'en_US') if self.translate is True else env._lang

    def _get_cache_impl(self, env):
        cache = super()._get_cache_impl(env)
        if not self.translate or env.context.get('prefetch_langs'):
            return cache
        lang = self.translation_lang(env)
        return LangProxyDict(self, cache, lang)

    def _cache_missing_ids(self, records):
        if self.translate and records.env.context.get('prefetch_langs'):
            # we always need to fetch the current language in the cache
            records = records.with_context(prefetch_langs=False)
        return super()._cache_missing_ids(records)

    def _to_prefetch(self, record):
        if self.translate and record.env.context.get('prefetch_langs'):
            # we always need to fetch the current language in the cache
            return super()._to_prefetch(record.with_context(prefetch_langs=False)).with_env(record.env)
        return super()._to_prefetch(record)

    def _insert_cache(self, records, values):
        if not self.translate:
            super()._insert_cache(records, values)
            return

        assert self not in records.env._field_depends_context, f"translated field {self} cannot depend on context"
        env = records.env
        field_cache = env.transaction.field_data[self]
        if env.context.get('prefetch_langs'):
            for id_, val in zip(records._ids, values):
                if val is None:
                    field_cache.setdefault(id_, None)
                else:
                    field_cache[id_] = StoredTranslations(val)
        else:
            lang = self.translation_lang(env)
            for id_, val in zip(records._ids, values):
                if val is None:
                    field_cache.setdefault(id_, None)
                else:
                    cache_value = field_cache.setdefault(id_, {})
                    if cache_value is not None and lang not in cache_value:
                        # use __contains__ instead of setdefault to avoid contaminating StoredTranslations instances
                        cache_value[lang] = val

    def _update_cache(self, records, cache_value, dirty=False):
        if self.translate and cache_value is not None:
            is_translation_dict = isinstance(cache_value, dict)
            records = records.with_context(prefetch_langs=is_translation_dict)
            if is_translation_dict and len(records) > 1:
                # new dict for each record
                for record in records:
                    super()._update_cache(record, cache_value.copy(), dirty)
                return
        super()._update_cache(records, cache_value, dirty)

    def _inverse_related(self, records):
        if not self.translate:
            return super()._inverse_related(records)
        # store record values, otherwise they may be lost by cache invalidation!
        field_cache = records.env.transaction.field_data[self]
        # Prefer the raw cache value, which may hold several languages. Only
        # read the field on a cache miss: reading a protected field whose cache
        # value lacks the current language would replace it with None.
        record_value = {
            record: field_cache[record.id] if record.id in field_cache else record[self.name]
            for record in records
        }
        path = self.related.split('.')[:-1]
        field = self.related_field
        for record in records:
            target = record
            for name in path:
                target = target[name][:1]
            if not target or bool(target.id) == bool(record.id):
                target[field.name] = record_value[record]
                self.write(record, target[field.name])

    def write(self, records, value):
        if not self.translate:
            super().write(records, value)
            return

        # clean first, as a value may be cleaned to an empty value, which
        # removes all translations, like an empty value
        cache_value = self.convert_to_cleaned_cache(value, records)
        if cache_value is None:
            super().write(records, None)
            return

        records.env.remove_to_compute(self, records)
        lang = records.env.lang or 'en_US'
        if isinstance(cache_value, StoredTranslations):
            assert any(records._ids)
            records = self._filter_not_equal(records.with_context(prefetch_langs=True), cache_value)
            self._update_cache(records.with_context(prefetch_langs=True), cache_value, dirty=bool(self.store))
            return
        elif isinstance(cache_value, dict):
            cache_value_dict = cache_value
            if not cache_value_dict:
                return
            # force update all records
        else:
            cache_value_dict = {self.translation_lang(records.env): cache_value}
            records = self._filter_not_equal(records, cache_value)
        if not records:
            return

        field_cache = self._get_cache(records.env)
        dirty_ids = records.env._field_dirty.get(self, ())

        # flush dirty None values which drop all translations
        dirty_records = records.filtered(lambda rec: rec.id in dirty_ids)
        if any(field_cache.get(record_id, SENTINEL) is None for record_id in dirty_records._ids):
            dirty_records.flush_recordset([self.name])

        dirty = self.store and any(records._ids)
        # not dirty fields
        if not dirty:
            if self.inverse and any(records._ids):
                # only keep the cache_value_dict which will be used in inverse methods
                self._update_cache(records.with_context(prefetch_langs=True), cache_value_dict, dirty=False)
            else:
                # keep as many cache values as possible
                for k, v in cache_value_dict.items():
                    self._update_cache(records.with_context(lang=k, prefetch_langs=False), v, dirty=False)
            return

        base_lang = lang if lang in cache_value_dict else next(iter(cache_value_dict))

        # model translation
        if not callable(self.translate):
            # invalidate clean fields because them may contain fallback value
            clean_records = records.filtered(lambda rec: rec.id not in dirty_ids)
            clean_records.invalidate_recordset([self.name])
            if not records.env['res.lang']._lang_get('en_US') and 'en_US' not in cache_value_dict:
                # if 'en_US' is not active, we always write en_US to make sure value_en is meaningful
                cache_value_dict['en_US'] = cache_value_dict[base_lang]
            for lang_, value_ in cache_value_dict.items():
                # updating language by language instead of replacing the cache value
                # to avoid losing translation for dirty records
                self._update_cache(records.with_context(lang=lang_, prefetch_langs=False), value_, dirty=True)
            return

        # model term translation
        parsed_translation_dict: dict[str, ParsedTranslation]
        # give the current language value a priority to be the base language during ``StoredTranslations.written``
        parsed_translation_dict = {lang: None} if lang in cache_value_dict else {}
        parsed_translation_dict.update(
            {k: ParsedTranslation(self, v)
            for k, v in cache_value_dict.items()
        })
        if len({v.structure for v in parsed_translation_dict.values()}) > 1:
            # check consistency for non translatable data
            raise ValidationError(records.env._(
                "The non translatable content of the written value are not consistent: %s", value
            ))
        if not records.env['res.lang']._lang_get('en_US'):
            parsed_translation_dict['en_US'] = parsed_translation_dict[base_lang]

        if not next(iter(parsed_translation_dict.values())).terms:
            # directly update the cache when no term needs to be translated
            self._update_cache(
                records.with_context(prefetch_langs=True),
                StoredTranslations({**cache_value_dict, 'en_US': cache_value_dict[base_lang]}),
                dirty=True
            )
            return

        delay_translations = records.env.context.get('delay_translations')
        adapt_close_terms = records.env.context.get("install_mode") and lang == 'en_US'
        for record in records.with_context(prefetch_langs=True):
            if not (stored_translations_data := self._get_stored_translations(record)):
                # directly update the cache when no translation existed before
                self._update_cache(record, StoredTranslations({**cache_value_dict, 'en_US': cache_value_dict[base_lang]}), dirty=True)
                continue

            stored_translations = stored_translations_data.written(
                records.env, self, parsed_translation_dict,
                adapt_close_terms=adapt_close_terms, delay_translations=delay_translations
            )
            if stored_translations != stored_translations_data:
                self._update_cache(record, stored_translations, dirty=True)

    def to_sql(self, table: TableSQL) -> SQL:
        if not self.translate or table._model.env.context.get('prefetch_langs'):
            return super().to_sql(table)
        model = table._model
        sql_field = super().to_sql(table._with_model(model.with_context(prefetch_langs=True)))
        lang = self.translation_lang(model.env)
        langs = StoredTranslations.fallback_langs(lang)
        sql_field_langs = [SQL("%s->>%s", sql_field, lang) for lang in langs]
        if len(sql_field_langs) == 1:
            return sql_field_langs[0]
        return SQL("COALESCE(%s)", SQL(", ").join(sql_field_langs))

    def expression_getter(self, field_expr):
        if field_expr != 'display_name.no_error':
            return super().expression_getter(field_expr)

        # when searching by display_name, don't raise AccessError but return an
        # empty value instead
        get_display_name = super().expression_getter('display_name')

        def getter(record):
            try:
                return get_display_name(record)
            except AccessError:
                return ''

        return getter

    def condition_to_sql(self, table: TableSQL, field_expr: str, operator: str, value) -> SQL:
        # build the condition
        model = table._model
        if self.translate and model.env.context.get('prefetch_langs'):
            model = model.with_context(prefetch_langs=False)
        base_condition = super().condition_to_sql(table._with_model(model), field_expr, operator, value)

        # faster SQL for index trigrams
        if (
            self.translate
            and value
            and operator in ('in', 'like', 'ilike', '=like', '=ilike')
            and self.index == 'trigram'
            and model.pool.has_trigram
            and (
                isinstance(value, str)
                or (isinstance(value, COLLECTION_TYPES) and all(isinstance(v, str) for v in value))
            )
        ):
            # a prefilter using trigram index to speed up '=', 'like', 'ilike'
            # '!=', '<=', '<', '>', '>=', 'in', 'not in', 'not like', 'not ilike' cannot use this trick
            if operator == 'in' and len(value) == 1:
                value = value_to_translated_trigram_pattern(next(iter(value)))
            elif operator != 'in':
                value = pattern_to_translated_trigram_pattern(value)
            else:
                value = '%'

            if value == '%':
                return base_condition

            raw_sql_field = self.to_sql(table._with_model(model.with_context(prefetch_langs=True)))
            sql_left = SQL("jsonb_path_query_array(%s, '$.*')::text", raw_sql_field)
            sql_operator = SQL_OPERATORS['like' if operator == 'in' else operator]
            sql_right = SQL("%s", self.convert_to_column(value, model, validate=False))
            unaccent = model.env.registry.unaccent
            return SQL(
                "(%s%s%s AND %s)",
                unaccent(sql_left),
                sql_operator,
                unaccent(sql_right),
                base_condition,
            )
        return base_condition


class Char(BaseString):
    """ Basic string field, can be length-limited, usually displayed as a
    single-line string in clients.

    :param bool|callable copy: whether the field value should be copied when the
        record is duplicated; default like in base field definition except that
        a normal field named "name" will default to ``copy=mark_as_copy('name')``.

    :param int size: the maximum size of values stored for that field

    :param bool trim: states whether the value is trimmed or not (by default,
        ``True``). Note that the trim operation is applied by both the server code and the web client
        This ensures consistent behavior between imported data and UI-entered data.

        - The web client trims user input during in write/create flows in UI.
        - The server trims values during import (in `base_import`) to avoid discrepancies between
          trimmed form inputs and stored DB values.

    :param translate: enable the translation of the field's values; use
        ``translate=True`` to translate field values as a whole; ``translate``
        may also be a callable such that ``translate(callback, value)``
        translates ``value`` by using ``callback(term)`` to retrieve the
        translation of terms.
    :type translate: bool or callable
    """
    type = 'char'
    trim: bool = True                   # whether value is trimmed (only by web client and base_import)
    size: int | None = None             # maximum size of values

    def _setup_attrs__(self, model_class, name):
        super()._setup_attrs__(model_class, name)
        if self.size is not None and not isinstance(self.size, int):
            raise RegistrySetupError(f"{self}: non-integer size {self.size!r}")

    def _get_attrs(self, model_class, name):
        attrs = super()._get_attrs(model_class, name)
        if self.name in ('name', 'x_name') and attrs.get('translate', False) in (True, False) and 'copy' not in attrs:
            # default name fields are copied with "(copy)" suffix
            attrs['copy'] = mark_as_copy(self.name)
        return attrs

    @property
    def _column_type(self):
        size = self.size
        assert size is None or type(size) is int, "size must be an integer"
        return ('varchar', f'varchar({size})' if size and size > 0 else 'varchar')

    def update_db_column(self, model, column, init_value=None):
        if (
            column and self.column_type[0] == 'varchar' and
            column['udt_name'] == 'varchar' and column['character_maximum_length'] and
            (self.size is None or column['character_maximum_length'] < self.size)
        ):
            # the column's varchar size does not match self.size; convert it
            sql.convert_column(model.env.cr, model._table, self.name, self.stored_sql_column_type)
        super().update_db_column(model, column, init_value)

    _related_size = property(attrgetter('size'))
    _related_trim = property(attrgetter('trim'))
    _description_size = property(attrgetter('size'))
    _description_trim = property(attrgetter('trim'))

    def get_depends(self, model):
        depends, depends_context = super().get_depends(model)

        # display_name may depend on context['lang'] (`test_lp1071710`)
        if (
            self.name == 'display_name'
            and self.compute
            and not self.store
            and model._rec_name
            and model._fields[model._rec_name].base_field.translate
            and 'lang' not in depends_context
        ):
            depends_context = [*depends_context, 'lang']

        return depends, depends_context


class Text(BaseString):
    """ Very similar to :class:`Char` but used for longer contents, usually
    displayed as a multiline text box.

    :param translate: enable the translation of the field's values; use
        ``translate=True`` to translate field values as a whole; ``translate``
        may also be a callable such that ``translate(callback, value)``
        translates ``value`` by using ``callback(term)`` to retrieve the
        translation of terms.
    :type translate: bool or callable
    """
    type = 'text'
    _column_type = ('text', 'text')


class Html(BaseString):
    """ Encapsulates an html code content.

    :param bool sanitize: whether value must be sanitized (default: ``True``)
    :param bool sanitize_overridable: whether the sanitation can be bypassed by
        the users part of the `base.group_sanitize_override` group (default: ``False``)
    :param bool sanitize_tags: whether to sanitize tags
        (only a white list of attributes is accepted, default: ``True``)
    :param bool sanitize_attributes: whether to sanitize attributes
        (only a white list of attributes is accepted, default: ``True``)
    :param bool sanitize_style: whether to sanitize style attributes (default: ``False``)
    :param bool sanitize_conditional_comments: whether to kill conditional comments. (default: ``True``)
    :param bool sanitize_output_method: whether to sanitize using html or xhtml (default: ``html``)
    :param bool strip_style: whether to strip style attributes
        (removed and therefore not sanitized, default: ``False``)
    :param bool strip_classes: whether to strip classes attributes (default: ``False``)
    :param callable clean: see :class:`~odoo.fields.Field`; the function
        receives a ``Markup`` value, whose string methods escape their
        arguments. The value is sanitized after the function is applied, and
        the whole cleaning must be idempotent: the function must return a
        sanitized value unchanged once it has been cleaned. For instance, a
        function that reformats the text may undo the markup added by the
        sanitizer, which then adds it again.
    """
    type = 'html'
    _column_type = ('text', 'text')

    sanitize: bool = True                     # whether value must be sanitized
    sanitize_overridable: bool = False        # whether the sanitation can be bypassed by the users part of the `base.group_sanitize_override` group
    sanitize_tags: bool = True                # whether to sanitize tags (only a white list of attributes is accepted)
    sanitize_attributes: bool = True          # whether to sanitize attributes (only a white list of attributes is accepted)
    sanitize_style: bool = False              # whether to sanitize style attributes
    sanitize_form: bool = True                # whether to sanitize forms
    sanitize_conditional_comments: bool = True  # whether to kill conditional comments. Otherwise keep them but with their content sanitized.
    sanitize_output_method: str = 'html'      # whether to sanitize using html or xhtml
    strip_style: bool = False                 # whether to strip style attributes (removed and therefore not sanitized)
    strip_classes: bool = False               # whether to strip classes attributes

    def _get_attrs(self, model_class, name):
        # called by _setup_attrs__(), working together with BaseString._setup_attrs__()
        attrs = super()._get_attrs(model_class, name)
        # Shortcut for common sanitize options
        # Outgoing and incoming emails should not be sanitized with the same options.
        # e.g. conditional comments: no need to keep conditional comments for incoming emails,
        # we do not need this Microsoft Outlook client feature for emails displayed Odoo's web client.
        # While we need to keep them in mail templates and mass mailings, because they could be rendered in Outlook.
        if attrs.get('sanitize') == 'email_outgoing':
            attrs['sanitize'] = True
            attrs.update({key: value for key, value in {
                'sanitize_tags': False,
                'sanitize_attributes': False,
                'sanitize_conditional_comments': False,
                'sanitize_output_method': 'html',
            }.items() if key not in attrs})
        # Translated sanitized html fields must use html_translate or a callable.
        # `elif` intended, because HTML fields with translate=True and sanitize=False
        # where not using `html_translate` before and they must remain without `html_translate`.
        # Otherwise, breaks `--test-tags .test_render_field`, for instance.
        elif attrs.get('translate') is True and attrs.get('sanitize', True):
            attrs['translate'] = html_translate
        return attrs

    def _setup(self, model):
        # check before the setup of related fields copies the sanitize options
        if not self.sanitize and not self.manual:
            # sanitize_tags is still used by the web client
            if ignored := [key for key in (
                'sanitize_attributes', 'sanitize_style', 'sanitize_form', 'sanitize_conditional_comments',
                'sanitize_output_method', 'strip_style', 'strip_classes',
            ) if key in self.__dict__]:
                setup_warning(self, f"{', '.join(ignored)} ignored on a field with sanitize=False")
            if self.sanitize_overridable:
                setup_warning(self, "sanitize_overridable makes no sense on a field with sanitize=False")
        super()._setup(model)

    _related_sanitize = property(attrgetter('sanitize'))
    _related_sanitize_tags = property(attrgetter('sanitize_tags'))
    _related_sanitize_attributes = property(attrgetter('sanitize_attributes'))
    _related_sanitize_style = property(attrgetter('sanitize_style'))
    _related_strip_style = property(attrgetter('strip_style'))
    _related_strip_classes = property(attrgetter('strip_classes'))

    _description_sanitize = property(attrgetter('sanitize'))
    _description_sanitize_tags = property(attrgetter('sanitize_tags'))
    _description_sanitize_attributes = property(attrgetter('sanitize_attributes'))
    _description_sanitize_style = property(attrgetter('sanitize_style'))
    _description_strip_style = property(attrgetter('strip_style'))
    _description_strip_classes = property(attrgetter('strip_classes'))

    @property
    def sanitize_vals(self):
        return {
            'silent': True,
            'sanitize_tags': self.sanitize_tags,
            'sanitize_attributes': self.sanitize_attributes,
            'sanitize_style': self.sanitize_style,
            'sanitize_form': self.sanitize_form,
            'sanitize_conditional_comments': self.sanitize_conditional_comments,
            'output_method': self.sanitize_output_method,
            'strip_style': self.strip_style,
            'strip_classes': self.strip_classes
        }

    def write(self, records, value):
        if self.sanitize_overridable and self.store and any(records._ids) and not records.env.user.has_group('base.group_sanitize_override'):
            langs = OrderedSet(lang.lstrip('_') for lang in value) if self.translate and isinstance(value, dict) else None
            self._check_sanitize_overridable(records, langs)
        return super().write(records, value)

    def _check_sanitize_overridable(self, records, langs: Collection[str] | None = None):
        assert self.sanitize_overridable
        sanitize_vals = self.sanitize_vals
        if langs is None:
            langs = [records.env.lang]

        if callable(self.translate) or len(langs) > 1:
            records = records.with_context(prefetch_langs=True)

        for record in records:
            seen = set()
            for lang in langs:
                original_value = record.with_context(lang=lang)[self.name]
                if not original_value or original_value in seen:
                    continue
                seen.add(original_value)

                # Note that sanitize also normalize
                original_value_sanitized = html_sanitize(original_value, **sanitize_vals)
                original_value_normalized = html_normalize(original_value)

                if (
                    not original_value_sanitized  # sanitizer could empty it
                    or original_value_normalized != original_value_sanitized
                ):
                    # The field contains element(s) that would be removed if
                    # sanitized. It means that someone who was part of a group
                    # allowing to bypass the sanitation saved that field
                    # previously.

                    diff = unified_diff(
                        original_value_sanitized.splitlines(),
                        original_value_normalized.splitlines(),
                    )

                    with_colors = any(config.colors.values())
                    diff_str = f'The field ({record._description}, {self.string}) will not be editable:\n'
                    for line in list(diff)[2:]:
                        if with_colors:
                            color = {'-': RED, '+': GREEN}.get(line[:1], DEFAULT)
                            diff_str += COLOR_PATTERN % (30 + color, 40 + DEFAULT, line.rstrip() + "\n")
                        else:
                            diff_str += line.rstrip() + '\n'
                    _logger.info(diff_str)

                    raise UserError(record.env._(
                        "The field value you're saving (%(model)s %(field)s)(%(record)s) includes content that is "
                        "restricted for security reasons. It is possible that someone "
                        "with higher privileges previously modified it, and you are therefore "
                        "not able to modify it yourself while preserving the content.",
                        model=record._description, field=self.string, record=record,
                    ))

    def _sanitize_cache(self, value, env):
        # skip the auto fix of BaseString, as html_sanitize() fixes broken values, too
        if (
            value and self.sanitize
            and not (self.sanitize_overridable and env.user.has_group('base.group_sanitize_override'))
        ):
            value = html_sanitize(value, **self.sanitize_vals)
        return value

    def convert_to_record(self, value: dict | str | StoredTranslations | None, record) -> Markup | typing.Literal[False]:
        value = super().convert_to_record(value, record)
        return False if value is False else Markup(value)

    escape = staticmethod(markup_escape)
    is_empty = staticmethod(is_html_empty)
    to_plaintext = staticmethod(html2plaintext)
    from_plaintext = staticmethod(plaintext2html)


class LangProxyDict(collections.abc.MutableMapping):
    """A view on a dict[id, dict[lang, value]] that maps id to value given a
    fixed language."""
    __slots__ = ('_cache', '_field', '_lang')

    def __init__(self, field: BaseString, cache: dict, lang: str):
        super().__init__()
        self._field = field
        self._cache = cache
        self._lang = lang

    def get(self, key, default=None):
        # just for performance
        vals = self._cache.get(key, SENTINEL)
        if vals is SENTINEL:
            return default
        if vals is None:
            return None
        if not (self._field.compute or (self._field.store and (key or key.origin))):
            # the field's value is neither computed, nor in database
            # (non-stored field or new record without origin), so fallback on
            # its 'en_US' value in cache
            return vals.get(self._lang, vals.get('en_US', default))
        return vals.get(self._lang, default)

    def __getitem__(self, key):
        vals = self._cache[key]
        if vals is None:
            return None
        if not (self._field.compute or (self._field.store and (key or key.origin))):
            # the field's value is neither computed, nor in database
            # (non-stored field or new record without origin), so fallback on
            # its 'en_US' value in cache
            return vals.get(self._lang, vals.get('en_US'))
        return vals[self._lang]

    def __setitem__(self, key, value):
        if value is None:
            self._cache[key] = None
            return
        vals = self._cache.get(key)
        if vals is None:
            # key is not in cache, or {key: None} is in cache
            self._cache[key] = vals = {self._lang: value}
        else:
            vals[self._lang] = value
        if not (self._field.compute or (self._field.store and (key or key.origin))):
            # the field's value is neither computed, nor in database
            # (non-stored field or new record without origin), so the cache
            # must contain the fallback 'en_US' value for other languages
            vals.setdefault('en_US', value)

    def __delitem__(self, key):
        vals = self._cache.get(key)
        if vals:
            vals.pop(self._lang, None)

    def __iter__(self):
        for key, vals in self._cache.items():
            if vals is None or self._lang in vals:
                yield key

    def __len__(self):
        return sum(1 for _ in self)

    def clear(self):
        for vals in self._cache.values():
            if vals:
                vals.pop(self._lang, None)

    def __repr__(self):
        return f"<LangProxyDict lang={self._lang!r} size={len(self._cache)} at {hex(id(self))}>"
