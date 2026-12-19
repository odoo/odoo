# Part of Odoo. See LICENSE file for full copyright and licensing details.
import ast
import json

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.exceptions import ValidationError
from odoo.tools.misc import clean_context


class IrFilters(models.Model):
    _name = 'ir.filters'
    _description = 'Filter'
    _order = 'model_id, name, id desc'

    name = fields.Char(string='Filter Name', required=True)
    user_ids = fields.Many2many('res.users', string='Users', ondelete='cascade', help="The users the filter is shared with. If empty, the filter is shared with all users.", context={'active_test': False})
    domain = fields.Text(default='[]', required=True)
    context = fields.Text(default='{}', required=True)
    sort = fields.Char(default='[]', required=True)
    model_id = fields.Selection(selection='_list_all_models', string='Model', required=True)
    is_default = fields.Boolean(string='Default Filter')
    action_id = fields.Many2one('ir.actions.actions', string='Action', ondelete='cascade',
                                help="The menu action this filter applies to. "
                                     "When left empty the filter applies to all menus "
                                     "for this model.")
    embedded_action_id = fields.Many2one('ir.embedded.actions', help="The embedded action this filter is applied to", ondelete="cascade", index='btree_not_null')
    embedded_parent_res_id = fields.Integer(help="id of the record the filter should be applied to. Only used in combination with embedded actions", bigint=True)
    active = fields.Boolean(default=True)

    _get_filters_index = models.Index(
        '(model_id, action_id, embedded_action_id, embedded_parent_res_id)',
    )
    # The embedded_parent_res_id can only be defined when the embedded_action_id field is set.
    # As the embedded model is linked to only one res_model, It ensure the unicity of the filter regarding the
    # embedded_parent_res_model and the embedded_parent_res_id
    _check_res_id_only_when_embedded_action = models.Constraint(
        'CHECK(NOT (embedded_parent_res_id IS NOT NULL AND embedded_action_id IS NULL))',
        "Constraint to ensure that the embedded_parent_res_id is only defined when a top_action_id is defined.",
    )
    _check_sort_json = models.Constraint(
        "CHECK(sort IS NULL OR jsonb_typeof(sort::jsonb) = 'array')",
        "Invalid sort definition",
    )

    @api.constrains('sort', 'model_id')
    def _check_sort(self):
        for ir_filter in self:
            if ir_filter.model_id not in self.env:
                continue
            try:
                sort = json.loads(ir_filter.sort)
            except (TypeError, ValueError):
                continue  # invalid JSON is rejected by _check_sort_json
            Model = self.env[ir_filter.model_id].sudo()
            for term in sort:
                try:
                    Model._order_to_sql(Model._as_query(ordered=False).table, term)
                except ValueError:
                    raise ValidationError(self.env._(
                        "The filter %(filter_name)s cannot be sorted by \"%(sort_term)s\": this field does not exist or cannot be used for sorting (e.g. One2many and Many2many fields).",
                        filter_name=ir_filter.name, sort_term=term,
                    )) from None

    def _sanitize_shared_context(self):
        for shared_filter in self.filtered(lambda f: f.user_ids != self.env.user and f.context.strip()):
            context = ast.literal_eval(shared_filter.context.strip())
            cleaned = clean_context(context)
            defaults = context.keys() - cleaned.keys()
            if defaults:
                shared_filter.context = repr(cleaned)

    @api.model
    def _list_all_models(self):
        lang = self.env.lang or 'en_US'
        self.env.cr.execute(
            "SELECT model, COALESCE(name->>%s, name->>'en_US') FROM ir_model ORDER BY 2",
            [lang],
        )
        return self.env.cr.fetchall()

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)
        # NULL Integer field value read as 0, wouldn't matter except in this case will trigger
        # check_res_id_only_when_embedded_action
        for vals in vals_list:
            if vals.get('embedded_parent_res_id') == 0:
                del vals['embedded_parent_res_id']
        return vals_list

    @api.model_create_multi
    def create(self, vals_list):
        filters = super().create(vals_list)
        filters._sanitize_shared_context()
        return filters

    def write(self, vals):
        shared_filters = self.sudo().filtered(lambda f: f.user_ids - self.env.user)
        new_filter = super().write(vals)
        (self - shared_filters.filtered('user_ids')).check_access('write')
        if 'context' in vals or 'user_ids' in vals:
            self._sanitize_shared_context()
        return new_filter

    def _get_eval_domain(self) -> Domain:
        try:
            return Domain(ast.literal_eval(self.domain))
        except ValueError as e:
            raise ValueError(f"Invalid domain: {self.domain}") from e

    @api.model
    def _get_action_domain(self, action_id=None, embedded_action_id=None, embedded_parent_res_id=None) -> Domain:
        """Return a domain component for matching filters that are visible in the
           same context (menu/view) as the given action."""
        action_condition = Domain('action_id', 'in', [action_id or False, False])
        embedded_condition = Domain('embedded_action_id', '=', embedded_action_id or False)
        embedded_parent_res_id_condition = Domain('embedded_parent_res_id', '=', embedded_parent_res_id if embedded_action_id and embedded_parent_res_id else False)

        return action_condition & embedded_condition & embedded_parent_res_id_condition

    @api.model
    def get_filters(self, model, action_id=None, embedded_action_id=None, embedded_parent_res_id=None):
        """Obtain the list of filters available for the user on the given model.

        :param int model: id of model to find filters for
        :param action_id: optional ID of action to restrict filters to this action
            plus global filters. If missing only global filters are returned.
            The action does not have to correspond to the model, it may only be
            a contextual action.
        :return: list of :meth:`~osv.read`-like dicts containing the
            ``name``, ``is_default``, ``domain``, ``user_ids`` (m2m),
            ``action_id`` (m2o tuple), ``embedded_action_id`` (m2o tuple), ``embedded_parent_res_id``
            and ``context`` of the matching ``ir.filters``.
        """
        # available filters: private filters (user_ids=uids) and public filters (uids=NULL),
        # and filters for the action (action_id=action_id) or global (action_id=NULL)
        user_context = self.env['res.users'].context_get()
        action_domain = self._get_action_domain(action_id, embedded_action_id, embedded_parent_res_id)
        return self.with_context(user_context).search_read(
            action_domain & Domain('model_id', '=', model) & Domain('user_ids', 'in', [self.env.uid, False]),
            ['name', 'is_default', 'domain', 'context', 'user_ids', 'sort', 'embedded_action_id', 'embedded_parent_res_id'],
        )

    @api.model
    def create_filter(self, vals):
        embedded_action_id = vals.get('embedded_action_id')
        if not embedded_action_id and 'embedded_parent_res_id' in vals:
            del vals['embedded_parent_res_id']
        return self.create(vals)
