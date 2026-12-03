# Part of Odoo. See LICENSE file for full copyright and licensing details.
from collections import defaultdict
from collections.abc import Mapping

from odoo import api, models
from math import floor


class _AdaptedPosData(Mapping):
    """Read-only view exposing ``data[model]['records']`` on access."""

    def __init__(self, metadata):
        self._metadata = metadata

    def __getitem__(self, key):
        return self._metadata[key]['records']

    def __contains__(self, key):
        return key in self._metadata

    def __iter__(self):
        return iter(self._metadata)

    def __len__(self):
        return len(self._metadata)


class PosLoadMixin(models.AbstractModel):
    _name = 'pos.load.mixin'
    _description = "PoS data loading mixin"

    @api.model
    def _load_pos_data_domain(self, data):
        """ Return the domain used to filter records """
        return []

    @api.model
    def _load_pos_data_fields(self, config):
        """ Return the list of fields to be loaded """
        return []

    @api.model
    def _load_pos_data_read_fields(self, config):
        fields = list(self._load_pos_data_fields(config))
        if fields and 'write_date' not in fields:
            fields.append('write_date')
        return fields

    @api.model
    def _load_pos_data_read(self, records, config):
        """ Read specific fields from the given records """
        if not config:
            raise ValueError("config must be provided to read PoS data.")
        if not records:
            return []

        fields = self._load_pos_data_read_fields(config)
        records = records._filtered_access("read").read(fields, load=False)
        return records or []

    @api.model
    def _load_pos_data_dependencies(self):
        return []

    @api.model
    def _load_data_relations(self, fields):
        model_fields = self._fields
        relations = {}

        for name, params in model_fields.items():
            if (len(fields) and name not in fields) or (not len(fields) and params.manual):
                continue

            if params.relational:
                relations[name] = {
                    'name': name,
                    'model': params.model_name,
                    'compute': bool(params.compute),
                    'related': bool(params.related),
                    'relation': params.comodel_name,
                    'type': params.type,
                }
                if params.type == 'many2one' and params.ondelete:
                    relations[name]['ondelete'] = params.ondelete
                if params.type == 'one2many' and params.inverse_name:
                    relations[name]['inverse_name'] = params.inverse_name
                if params.type == 'many2many':
                    relations[name]['relation_table'] = params.relation
            else:
                relations[name] = {
                    'name': name,
                    'type': params.type,
                    'compute': bool(params.compute),
                    'related': bool(params.related),
                }

        return relations

    @api.model
    def load_pos_data_force_loading(self):
        """ Override this method to force loading of all records of this model
        each time the POS starts (ignoring the local cache).
        """
        return False

    @api.model
    def _load_pos_data_domain_and_dependencies(self, data, domain=None):
        fields = self._load_pos_data_fields(data["pos.config"]["records"] if data.get("pos.config") else None)
        return {
            'domain': domain or self._load_pos_data_domain(_AdaptedPosData(data)),
            'dependencies': self._load_pos_data_dependencies(),
            'fields': fields,
            'relations': self._load_data_relations(fields),
        }

    @api.model
    def _load_pos_metadata(self, data, search_params={}):
        domain = search_params.get('domain', False)
        result = self._load_pos_data_domain_and_dependencies(data, domain=domain)
        data[self._name] = {
            **result,
            'records': self.search(domain=result['domain'],
                                   limit=search_params.get('limit', False),
                                   offset=search_params.get('offset', 0))
        }
        return data

    @api.model
    def _read_pos_data_from_metadata(self, server_data, local_data, config_id):
        model = self._name
        if model in local_data['models'] and model in local_data['records'] and len(local_data['records'][model]):
            ids = local_data['records'][model].keys()
            records = server_data['records'].filtered(lambda x: self.load_pos_data_force_loading() or not str(x.id) in ids or (x.write_date and floor(x.write_date.timestamp()) > local_data['records'][model][str(x.id)]))
        else:
            records = server_data['records']
        return {
            **server_data,
            'records': records._load_pos_data_read(records, config_id),
        }

    @api.model
    def _convert_pos_data_currency(self, records, config, price_field, currency_field):
        """ Convert ``price_field`` of each loaded record to the POS currency.

        ``records`` is the list of dicts returned by ``_load_pos_data_read`` and is
        updated in place. The source currency of each record is read from
        ``currency_field`` (an ``id``, as fields are read with ``load=False``); records
        already expressed in the ``config`` currency are left untouched.

        ``currency_field`` matters because a product stores its sale price and its cost
        in two potentially different currencies (``currency_id`` and
        ``cost_currency_id``): each price must be converted from its own currency.
        """
        records_by_currency = defaultdict(list)
        for record in records:
            currency_id = record[currency_field]
            if currency_id and currency_id != config.currency_id.id:
                records_by_currency[currency_id].append(record)

        for currency_id, currency_records in records_by_currency.items():
            currency = self.env['res.currency'].browse(currency_id)
            for record in currency_records:
                record[price_field] = currency._convert(
                    record[price_field], config.currency_id, self.env.company
                )
