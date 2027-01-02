# Part of Odoo. See LICENSE file for full copyright and licensing details.

from typing import Self

from odoo.tools import frozendict

from .models import api, Model


class CachedModel(Model):
    """ Base class for models whose records are few and rarely modified.

    The values of the fields listed in ``_cached_data_fields`` for the records
    matching ``_cached_data_domain`` are kept in the ormcache named
    ``'stable'``, which is invalidated when one of those fields is modified.
    Reading those fields on such records then avoids database queries.

    Translated fields may be cached: their value is kept for all the languages
    (as stored in database), so that a single cache entry serves every language
    and the cache key never depends on ``env.lang``.
    """
    _register: bool = False  # not visible in ORM registry, meant to be Python-inherited only

    _clear_cache_name = 'stable'

    _cached_data_domain = []
    """domain of the records to cache"""

    _cached_data_fields: tuple[str, ...] = ()
    """the fields to cache for the records to cache. Please promise all these
    fields don't depend on other models and context."""

    @property
    def _clear_cache_on_fields(self):
        return self._cached_data_fields

    def _use_cached_data(self) -> bool:
        """ Return whether the cached data may be used.

        It may not be either while one of the cached fields is being computed
        (its records are then protected): that computation is no longer pending,
        so ``_cached_data`` would cache the value in database, which is not
        computed yet.  This happens when a compute method reads the field on
        other records, like ``uom.uom.factor`` on ``relative_uom_id``.
        """
        protected = self.env._protected
        return not any(
            protected.get(field)
            for field in map(self._fields.__getitem__, self._cached_data_fields)
        )

    @api.ormcache(cache='stable')  # XXX probably cannot use sharedcache because we have Decimal, dates, StoredTranslations, etc.
    def _cached_data(self) -> frozendict:
        """ Return the cached values for all records that satisfy ``_cached_data_domain``.
        The result is a mapping where keys are field names (including field ``id``)
        and values are tuples of cached values.
        """
        fnames = self._cached_data_fields
        assert fnames, "missing fields to cache"
        # the values are kept across transactions: the pending computations must
        # be done first, otherwise a stored computed field would be cached with
        # the value it had before its dependencies changed.  Only the
        # computations are processed: flushing to database here would run the
        # model constraints in the middle of an unrelated write.
        tocompute = self.env.transaction.tocompute
        for fname in fnames:
            field = self._fields[fname]
            if field.compute and field.store and (ids := tocompute.get(field)):
                field.recompute(self.browse(id_ for id_ in ids if id_))
        # 'prefetch_langs' keeps the value of translated fields for all the
        # languages, so that the cached data does not depend on 'env.lang'
        records = self.sudo().with_context({'active_test': False, 'prefetch_langs': True}).search_fetch(
            self._cached_data_domain, fnames, order='id')

        # each field is mapped to a tuple
        result = {'id': records._ids}
        for fname in fnames:
            field_cache = self._fields[fname]._get_cache(records.env)
            result[fname] = tuple(map(field_cache.__getitem__, records.ids))
        return frozendict(result)

    def _fetch_field(self, field):
        if any(self._ids) and field.name in self._cached_data_fields and self._use_cached_data():
            self.check_field_access(field, 'read')
            data = self._cached_data()
            records = self.browse(data['id'])
            if field.translate:
                records = records.with_context(prefetch_langs=True)
            field._insert_cache(records, data[field.name])
            data_ids = set(data['id'])
            if all(record_id in data_ids for record_id in self._ids):
                self.check_access('read')
                return
        super()._fetch_field(field)

    def exists(self) -> Self:
        # the cached data tells which records exist: no query is needed when
        # all of them are cached
        if self._ids and self._use_cached_data():
            cached_data = self._cached_data.__cache__.get_value(self)
            ids = {id_ for id_ in self._ids if id_}
            if cached_data is not None and ids <= set(cached_data['id']):
                return self
        return super().exists()

    @api.model
    @api.private
    def get_all(self) -> Self:
        """Get all instances in cache.

        Warning: the result is filtered neither by the record rules nor by
        ``active_test``; only use it on models whose records are all visible to
        everyone, and filter explicitly otherwise.
        """
        return self.browse(self._cached_data()['id'])
