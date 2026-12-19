# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
from ast import literal_eval
from collections import defaultdict, Counter
from datetime import datetime, timedelta

from dateutil.relativedelta import MO, relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, MissingError, UserError
from odoo.fields import Domain
from odoo.tools import OrderedSet, is_html_empty
from odoo.tools.constants import IN_MAX
from odoo.tools.misc import clean_context, format_date, groupby
from odoo.addons.base.models.ir_attachment import allow_sudo_search, condition_values
from odoo.addons.mail.tools.discuss import Store
from .mail_message import MAX_COMODELS_FOR_DOMAIN, MAX_SEARCH_LIMIT, _find_allowed_doc_ids, exists_in_cache

_logger = logging.getLogger(__name__)
SECURITY_FIELDS = ('res_model', 'res_id', 'user_id')


class MailActivity(models.Model):
    """ An actual activity to perform. Activities are linked to
    documents using res_id and res_model_id fields. Activities have a deadline
    that can be used in kanban view to display a status. Once done activities
    are unlinked and a message is posted. This message has a new activity_type_id
    field that indicates the activity linked to the message. """
    _name = 'mail.activity'
    _description = 'Activity'
    _order = 'date_deadline ASC, id ASC'
    _rec_name = 'summary'
    _access_domain_heavy = True

    def _valid_field_parameter(self, field, name):
        return super()._valid_field_parameter(field, name) or name == 'allow_sudo_search'

    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        if 'res_model_id' in fields and res.get('res_model'):
            res['res_model_id'] = self.env['ir.model']._get(res['res_model']).id
        return res

    @api.model
    def _default_activity_type(self):
        default_vals = self.default_get(['res_model_id', 'res_model'])
        current_model = default_vals.get('res_model')
        if default_vals.get('res_model_id'):
            current_model = self.env["ir.model"].sudo().browse(default_vals['res_model_id']).model
        return self._default_activity_type_for_model(current_model)

    @api.model
    def _default_activity_type_for_model(self, model):
        """ Take first one found, ordered by sequence. Keep it simple. """
        if model:
            return self.env['mail.activity.type'].search(['|', ('res_model', '=', model), ('res_model', '=', False)], limit=1)
        return self.env['mail.activity.type'].search([('res_model', '=', False)], limit=1)

    # owner
    res_model_id = fields.Many2one(
        'ir.model', 'Document Model',
        allow_sudo_search=True,
        index=True, ondelete='cascade', required=False)
    res_model = fields.Char(
        'Related Document Model',
        allow_sudo_search=True,
        index=True, related='res_model_id.model', precompute=True, store=True, readonly=True)
    res_model_name = fields.Char(string='Model', related='res_model_id.display_name')
    res_id = fields.Many2oneReference(string='Related Document ID', index=True, model_field='res_model', allow_sudo_search=True,
        ondelete=lambda s, model: 'cascade' if isinstance(model, s.env.registry['mail.activity.mixin']) else 'ignore',
    )
    res_name = fields.Char(
        'Document Name', compute='_compute_res_name', compute_sudo=True, store=True,
        readonly=True)
    res_access_read = fields.Boolean(
        groups=fields.NO_ACCESS,
        compute=lambda self: self._compute_res_access('read'),
        search=lambda self, operator, value: self._search_res_access('read', operator),
        compute_sudo=True, depends_context=('uid',))
    res_access_write = fields.Boolean(
        groups=fields.NO_ACCESS,
        compute=lambda self: self._compute_res_access('write'),
        search=lambda self, operator, value: self._search_res_access('write', operator),
        compute_sudo=True, depends_context=('uid',))
    res_access_create = fields.Boolean(
        groups=fields.NO_ACCESS,
        compute=lambda self: self._compute_res_access('create'),
        search=lambda self, operator, value: self._search_res_access('create', operator),
        compute_sudo=True, depends_context=('uid',))
    res_access_unlink = fields.Boolean(
        groups=fields.NO_ACCESS,
        compute=lambda self: self._compute_res_access('unlink'),
        search=lambda self, operator, value: self._search_res_access('unlink', operator),
        compute_sudo=True, depends_context=('uid',))

    # activity
    activity_type_id = fields.Many2one(
        'mail.activity.type', string='Activity Type',
        ui_domain="['|', ('res_model', '=', False), ('res_model', '=', res_model)]", ondelete='restrict', index='btree_not_null',
        allow_sudo_search=True,
        default=_default_activity_type)
    activity_category = fields.Selection(related='activity_type_id.category', readonly=True, allow_sudo_search=True)
    activity_decoration = fields.Selection(related='activity_type_id.decoration_type', readonly=True)
    icon = fields.Char('Icon', related='activity_type_id.icon', readonly=True)
    activity_plan_id = fields.Many2one('mail.activity.plan', string='Plan', ondelete='set null', copy=False, allow_sudo_search=True)
    activity_template_id = fields.Many2one('mail.activity.plan.template', string='Generated From', allow_sudo_search=True,
                                           index='btree_not_null')
    phone = fields.Char('Phone', compute='_compute_phone', readonly=False, store=True)
    summary = fields.Char('Summary', compute='_compute_summary', precompute=True, store=True, readonly=False)
    note = fields.Html('Note', sanitize_style=True, compute='_compute_note', precompute=True, store=True, readonly=False)
    date_deadline = fields.Date('Due Date', index=True, required=True,
        compute='_compute_date_deadline', precompute=True, store=True, readonly=False, allow_sudo_search=True)
    date_done = fields.Date('Done Date', compute='_compute_date_done', store=True, allow_sudo_search=True)
    feedback = fields.Text('Feedback')
    automated = fields.Boolean(
        'Automated activity', readonly=True, allow_sudo_search=True,
        help='Indicates this activity has been created automatically and not by any user.')
    technical_usage = fields.Selection(selection=[('none', 'Non Technical')], default='none', readonly=True, help="Technical identifier", allow_sudo_search=True)
    # Attachments are linked to a document through model / res_id and to the activity through this field.
    attachment_ids = fields.Many2many(
        'ir.attachment', 'activity_attachment_rel',
        'activity_id', 'attachment_id',
        string='Attachments',
        bypass_search_access=True,
    )
    # description
    user_id = fields.Many2one(
        'res.users', 'Assigned to',
        allow_sudo_search=True,
        index=True, required=False, ondelete='cascade',
        compute='_compute_user_id', precompute=True, store=True, readonly=False,
        domain=lambda self: [('share', '=', False), ('role', '!=', 'light_user')],
    )
    role_id = fields.Many2one(
        'res.role', 'Role',
        index='btree_not_null', required=False, ondelete='set null',
        compute='_compute_role_id', precompute=True, store=True, readonly=False)
    user_tz = fields.Selection(string='Timezone', related="user_id.tz", store=True)
    state = fields.Selection([
        ('overdue', 'Overdue'),
        ('today', 'Today'),
        ('planned', 'Planned'),
        ('done', 'Done')], 'State',
        compute='_compute_state')
    mail_template_ids = fields.Many2many(related='activity_type_id.mail_template_ids', readonly=True)
    # access
    can_write = fields.Boolean(compute='_compute_can_write') # used to hide buttons if the current user has no access
    is_assignee_valid = fields.Boolean(compute='_compute_is_assignee_valid')
    active = fields.Boolean(default=True, allow_sudo_search=True)

    # if model: valid res_id
    _check_res_id_is_set_if_model = models.Constraint(
        """CHECK(
            (COALESCE(res_model, '') <> '' AND (res_id IS NOT NULL AND res_id != 0)) OR
            (COALESCE(res_model, '') = '' AND (res_id IS NULL OR res_id = 0))
        )""",
        'Activities have to be linked to records with a not null res_id.',
    )
    # if no model: user_id is required (no personal activities noone can see)
    _check_user_id_is_set_if_model = models.Constraint(
        """CHECK(
            (COALESCE(res_model, '') <> '' OR user_id IS NOT NULL)
        )""",
        'Activities must be assigned if not attached to a document.',
    )

    _unassigned_role_idx = models.Index("(role_id) WHERE user_id IS NULL")

    @api.depends('active')
    def _compute_date_done(self):
        unarchived = self.filtered('active')
        unarchived.date_done = False
        # keep earliest archive date if multi archive
        toupdate = (self - unarchived).filtered(lambda act: not act.date_done)
        toupdate.date_done = fields.Datetime.now()

    @api.depends('res_model', 'res_id')
    def _compute_res_name(self):
        linked = self.filtered(lambda activity: activity.res_model and activity.res_id)
        for res_model, activities in linked.grouped('res_model').items():
            records = self.env[res_model].browse(set(activities.mapped('res_id')))
            records_per_id = records.grouped('id')
            for activity in activities:
                try:
                    activity.res_name = records_per_id[activity.res_id].display_name
                except MissingError:
                    activity.res_name = False
        (self - linked).res_name = False

    @api.depends('active', 'date_deadline')
    def _compute_state(self):
        for record in self.filtered(lambda activity: activity.date_deadline):
            tz = record.user_tz
            date_deadline = record.date_deadline
            record.state = 'done' if not record.active else self._compute_state_from_date(date_deadline, tz)

    @api.depends('res_model', 'res_id', 'activity_type_id')
    def _compute_phone(self):
        call_activities = self.filtered(
            lambda activity: activity.id
            and activity.res_model
            and activity.res_id
            and activity.activity_category == 'phonecall',
        )
        (self - call_activities).phone = False
        phone_numbers_by_activity = call_activities._get_phone_numbers_by_activity()
        for activity in call_activities:
            activity.phone = phone_numbers_by_activity.get(activity, False)

    def _get_phone_numbers_by_activity(self):
        """Batch compute the phone numbers associated with the activities.

        :return: phone number for each activity (obtained from the related
            record itself or from its related partner)
        """
        phone_numbers_by_activity = {}
        data_by_model = self.filtered("res_model")._classify_by_model()
        for model, data in data_by_model.items():
            if model not in self.env:
                continue
            records = self.env[model].browse(data["record_ids"])
            for record, activity in zip(records, data["activities"]):
                try:
                    phone = self._get_phone_number_from_record(record)
                    if not phone:
                        recipient = next(
                            iter(record._mail_get_partners(introspect_fields=True)[record.id]),
                            self.env["res.partner"],
                        )
                        phone = self._get_phone_number_from_record(recipient) if recipient else False
                # cascade-deleted records might make this crash, be defensive
                except MissingError:
                    phone = False
                phone_numbers_by_activity[activity] = phone
        return phone_numbers_by_activity

    def _get_phone_number_from_record(self, record):
        """Hook for phone modules to find the phone number of ``record``."""
        return record.phone if "phone" in record else False

    @api.model
    def _compute_state_from_date(self, date_deadline, tz=False):
        date_deadline = fields.Date.to_date(date_deadline)
        if tz:
            today = fields.Date.context_today(self.with_context(tz=tz))
        else:
            today = fields.Date.context_today(self)
        diff = (date_deadline - today)
        if diff.days == 0:
            return 'today'
        elif diff.days < 0:
            return 'overdue'
        else:
            return 'planned'

    @api.depends('res_model', 'res_id', 'is_assignee_valid')
    @api.depends_context('uid')
    def _compute_can_write(self):
        valid_records = self._filtered_access('write')
        for record in self:
            if not record.is_assignee_valid:
                record.can_write = False
            elif record._origin:
                record.can_write = record in valid_records
            else:
                # sudo: mail.activity - can check access on related record
                record.can_write = record.sudo().res_access_create

    @api.depends('res_model', 'res_id', 'user_id')
    @api.depends_context('uid')
    def _compute_is_assignee_valid(self):
        for record in self:
            new_user = record.user_id - self.env.user - record._origin.user_id
            # sudo: mail.activity - can check access on related record
            record.is_assignee_valid = (
                not (new_user and record.res_model) or record.sudo().res_access_write
            )

    @api.depends('activity_type_id')
    def _compute_date_deadline(self):
        for activity in self:
            if activity.activity_type_id.delay_count:
                activity.date_deadline = activity.activity_type_id._get_date_deadline()
            elif not activity.date_deadline:
                activity.date_deadline = fields.Date.context_today(activity)

    @api.depends('activity_type_id')
    def _compute_note(self):
        for activity in self.filtered(lambda a: a.activity_type_id.default_note):
            activity.note = activity.activity_type_id.default_note

    @api.depends('activity_type_id')
    def _compute_summary(self):
        for activity in self:
            if activity.activity_type_id.summary:
                activity.summary = activity.activity_type_id.summary
            elif not activity.summary:
                activity.summary = activity.activity_type_id.name

    @api.depends('activity_type_id')
    def _compute_user_id(self):
        for activity in self:
            if activity.activity_type_id.default_user_id or activity.activity_type_id.default_role_id:
                activity.user_id = activity.activity_type_id.default_user_id
            elif not activity.user_id and not activity.role_id:
                activity.user_id = self.env.user

    @api.depends('activity_type_id')
    def _compute_role_id(self):
        for activity in self:
            if activity.activity_type_id.default_user_id or activity.activity_type_id.default_role_id:
                activity.role_id = activity.activity_type_id.default_role_id

    def _compute_res_access(self, operation: str):
        """ Determine the subset of ``self`` for which ``operation`` is allowed.
        A custom implementation is done on activities as this document has some
        access rules and is based on related document for activities that are
        not covered by those rules.
        """
        assert self.env.su
        field_name = f'res_access_{operation}'

        if not self or not self.browse().sudo(False).has_access(operation):
            self[field_name] = False
            return

        # now check access on related document of 'activities', and collect the
        # ids of forbidden activities
        model_docid_actids = defaultdict(lambda: defaultdict(list))
        for activity in self:
            if activity.res_model and activity.res_id:
                model_docid_actids[activity.res_model][activity.res_id].append(activity.id)

        allowed = _find_allowed_doc_ids(self.env(su=False), model_docid_actids, operation)
        for activity in self:
            activity[field_name] = activity.id in allowed

    def _make_access_error_message(self, operation, domain):
        self.invalidate_recordset()  # avoid cache pollution
        if not domain.is_false():
            return AccessError(self.env._(
                "The requested operation cannot be completed due to security restrictions. "
                "Please contact your system administrator.\n\n"
                "(Document type: %(type)s, Operation: %(operation)s)\n\n"
                "Records: %(records)s, User: %(user)s",
                type=self._description,
                operation=operation,
                records=self.ids[:6],
                user=self.env.uid,
            ))
        return super()._make_access_error_message(operation, domain)

    # ------------------------------------------------------
    # ORM overrides
    # ------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        activities = super(MailActivity, self).create(vals_list)

        # find partners related to responsible users, separate readable from unreadable
        if any(user != self.env.user for user in activities.user_id):
            user_partners = activities.user_id.partner_id
            readable_user_partners = user_partners._filtered_access('read')
        else:
            readable_user_partners = self.env.user.partner_id

        # when creating activities for other: send a notification to assigned user;
        if self.env.context.get('mail_activity_quick_update'):
            activities_to_notify = self.env['mail.activity']
        else:
            activities_to_notify = activities.filtered(lambda act: act.user_id != self.env.user)
        if activities_to_notify:
            to_sudo, other = activities_to_notify.partitioned(lambda act: act.user_id.partner_id not in readable_user_partners)
            to_sudo.sudo().action_notify()
            other.action_notify()

        # subscribe (batch by model and user to speedup)
        for model, activity_data in activities.filtered('res_model')._classify_by_model().items():
            per_user = defaultdict(set)
            for activity in activity_data['activities'].filtered(lambda act: act.user_id):
                per_user[activity.user_id].add(activity.res_id)
            for user, res_ids in per_user.items():
                pids = user.partner_id.ids if user.partner_id in readable_user_partners else user.sudo().partner_id.ids
                self.env[model].browse(res_ids).message_subscribe(partner_ids=pids)

        # send notifications about activity creation
        today = fields.Date.context_today(activities)
        todo_activities = activities.filtered(lambda act: act.active and act.date_deadline <= today and act.user_id)
        if todo_activities:
            for user, user_activities in todo_activities.grouped('user_id').items():
                user._bus_send("mail.activity/updated", {"activity_created": True, "count_diff": len(user_activities)})
        return activities

    def write(self, vals):
        today = fields.Date.context_today(self)

        def get_user_todo_activity_count(activities):
            return {
                user: len(user_activities.filtered(lambda a: a.active and a.date_deadline <= today))
                for user, user_activities in activities.grouped('user_id').items()
                if user
            }

        original_user_todo_activity_count = None
        if 'date_deadline' in vals or 'active' in vals or 'user_id' in vals:
            original_user_todo_activity_count = get_user_todo_activity_count(self)

        new_user_activities = self.env['mail.activity']
        if vals.get('user_id'):
            new_user_activities = self.filtered(lambda activity: activity.user_id.id != vals.get('user_id'))

        res = super().write(vals)

        # notify new responsibles
        if vals.get('user_id'):
            if vals['user_id'] != self.env.uid:
                if not self.env.context.get('mail_activity_quick_update', False):
                    new_user_activities.action_notify()
            new_user = self.env['res.users'].browse(vals['user_id'])
            for res_model, model_activities in new_user_activities.filtered(
                lambda activity: activity.res_model and activity.res_id
            ).grouped('res_model').items():
                res_ids = OrderedSet(id_ for id_ in model_activities.mapped('res_id') if id_)
                self.env[res_model].browse(res_ids).message_subscribe(partner_ids=new_user.partner_id.ids)

        # update activity counter
        if original_user_todo_activity_count is not None:
            new_user_todo_activity_count = get_user_todo_activity_count(self)
            users = new_user_todo_activity_count.keys() | original_user_todo_activity_count.keys()
            # sorting users by id to ensure deterministic order because keys views are set-like
            for user in sorted(users, key=lambda user: user.id):
                count_diff = new_user_todo_activity_count.get(user, 0) - original_user_todo_activity_count.get(user, 0)
                if count_diff > 0:
                    user._bus_send("mail.activity/updated", {"activity_created": True, "count_diff": count_diff})
                elif count_diff < 0:
                    user._bus_send("mail.activity/updated", {"activity_deleted": True, "count_diff": count_diff})

        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_notify_activities(self):
        todo_activities = self.filtered(lambda act: act.active and act.date_deadline <= fields.Date.today() and act.user_id)
        if todo_activities:
            for user, user_activities in todo_activities.grouped('user_id').items():
                user._bus_send("mail.activity/updated", {"activity_deleted": True, "count_diff": -len(user_activities)})

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None, *, bypass_access=False, **kwargs):
        """Implement custom access rules and `active_test` behavior.

        This method enhances the standard search in two ways:

        1.  **Archived Records Search**: If the search domain includes a filter on
            the 'Done Date' (`date_done`) field, the search automatically includes
            archived records (`active_test=False`). This allows users to find
            past activities that have been completed and subsequently archived.

        2.  **Custom Access Rights**: It filters search results to only include
            activities the current user is allowed to see. An activity is
            accessible if the user is the assignee (`user_id`), or if they have
            read access to the related document (`res_model`, `res_id`). This
            logic is detailed in res_access* fields.
            Superusers bypass this and perform a standard search.
        """
        domain = Domain(domain).optimize(self)

        if any(
            condition.field_expr == 'date_done' and condition.value
            for condition in domain.iter_conditions()
        ):
            kwargs['active_test'] = False

        # Rules do not apply to administrator or when we search only activities assigned to the current user
        domain = Domain(domain).optimize(self)
        if self.env.su or bypass_access or domain.is_false() or tuple(condition_values(self, 'user_id', domain) or ()) == (self.env.uid,):
            return super()._search(domain, offset, limit, order, bypass_access=bypass_access, **kwargs)
        if self.env.context.get('_generating_sql_for_fields'):
            raise ValueError("Cannot generate SQL for whole mail.activity")

        # search by ids
        if (ids := condition_values(self, 'id', domain)) is not None:
            if (not order or order[:2] == 'id') and domain.map_conditions(lambda d: Domain.TRUE if d.field_expr == 'id' and d.operator == 'in' else d).is_true():
                # trivial domain, can skip search, in most cases check access removes inexisting records
                records = exists_in_cache(self.browse(ids), hint_field='res_model')
                records = records._filtered_access('read')
                if order:
                    records = records.sorted(order)
            else:
                records = self.browse(super()._search(domain, order=order, **kwargs))
                records = records._filtered_access('read')
            if offset > 0:
                records = records[offset:]
            if limit is not None:
                records = records[:limit]
            return records._as_query(ordered=bool(order))

        # searching for a subset of models
        res_model_names = condition_values(self, 'res_model', domain) or ()
        if 0 < len(res_model_names) <= MAX_COMODELS_FOR_DOMAIN:
            return super()._search(domain, offset, limit, order, bypass_access=bypass_access, **kwargs)

        active_test = kwargs.get('active_test', True)
        ordered = bool(order)
        fields_to_fetch = [self._fields[name] for name in SECURITY_FIELDS]
        base_domain = domain.map_conditions(lambda c: c if allow_sudo_search(self, c.field_expr) else Domain.TRUE)
        if base_domain == domain:
            domain = Domain.TRUE
        if not allow_sudo_search(self, order):
            query = super()._search(
                base_domain,
                order='res_model nulls first, res_id, id',
                limit=MAX_SEARCH_LIMIT,
                active_test=active_test,
                bypass_access=True,
            )
            records = self._fetch_query(query, fields_to_fetch)
            if len(records) == MAX_SEARCH_LIMIT:  # avoid out of memory
                raise UserError(self.env._("Cannot search, too many activities"))
            until = None if limit is None else offset + limit
            return records._filtered_access('read').filtered(domain).sorted(order)[offset:until]._as_query(ordered)
        if limit is None:
            query = super()._search(
                base_domain,
                order=order,
                active_test=active_test,
                bypass_access=True,
            )
            records = self._fetch_query(query, fields_to_fetch)
            return records._filtered_access('read').filtered(domain)[offset:]._as_query(ordered)
        # Fetch by small batches
        looping_offset = 0
        limit += offset
        result = []
        if not ordered:
            # By default, order by model to batch access checks.
            order = 'res_model nulls first, id'
        while len(result) < limit:
            query = super()._search(
                base_domain,
                offset=looping_offset,
                limit=IN_MAX,
                order=order,
                active_test=active_test,
                bypass_access=True,
            )
            records = self._fetch_query(query, fields_to_fetch)
            result.extend(records._filtered_access('read').filtered(domain)._ids)
            if len(records) < IN_MAX:
                # There are no more records
                break
            looping_offset += IN_MAX
        return self.browse(result[offset:limit])._as_query(ordered)

    def _search_res_access(self, operation, domain_operator):
        assert self.env.su
        if domain_operator != 'in':
            return NotImplemented
        env = self.sudo(False).with_context(active_test=False).env
        domain = self.env.context.get('search_domain')
        if not isinstance(domain, Domain):
            domain = Domain.TRUE
        else:
            domain = domain.optimize_dynamic(self.with_env(env)).map_conditions(lambda c: c if allow_sudo_search(self, c.field_expr) else Domain.TRUE)

        res_model_names = condition_values(self, 'res_model', domain)
        if operation != 'read' or res_model_names is None:
            query = self.with_env(env)._search(
                domain,
                order='id',
                limit=MAX_SEARCH_LIMIT,
                bypass_access=True,
            )
            fields_to_fetch = [self._fields[name] for name in SECURITY_FIELDS]
            records = self._fetch_query(query, fields_to_fetch)
            if len(records) == MAX_SEARCH_LIMIT:  # avoid out of memory
                raise UserError(self.env._("Cannot search, too many activities"))
            records = records.sudo(False)._filtered_access(operation)
            # [('id', 'any!', query_with_ids)] is optimized in sec_domain
            return Domain('id', 'any!', records._as_query(ordered=False))

        # search by model and res_id
        sec_domain = Domain.FALSE
        inverse_field = self.env.context.get('search_from_field')
        if self._fields['res_id'] not in self.env.registry.field_inverses.get(inverse_field, ()):
            inverse_field = None
        for res_model_name in res_model_names:
            if res_model_name not in env:
                continue
            comodel = env[res_model_name]
            codomain = Domain('res_model', '=', comodel._name)
            comodel_res_ids = condition_values(self, 'res_id', domain.map_conditions(
                lambda cond: codomain & cond if cond.field_expr == 'res_model' else cond
            ))
            # similar implementation to what is in mail.message._search
            comodel_domain = Domain.FALSE
            comodel_domain_remaining = Domain.TRUE
            only_read = bool(inverse_field)
            for domain_operation, doc_operation in comodel._mail_get_operation_for_mail_message_operation('read'):
                domain_operation, comodel_domain_remaining = (
                    comodel_domain_remaining & domain_operation,
                    comodel_domain_remaining & ~domain_operation,
                )
                comodel_rule = comodel._access_domain(doc_operation)
                if comodel_rule.is_false():
                    only_read = False
                    continue
                if doc_operation == 'read':
                    comodel_rule = Domain.TRUE  # covered by the search below
                else:
                    only_read = False
                comodel_domain |= (domain_operation & comodel_rule)
            if comodel_res_ids is not None:
                comodel_domain &= Domain('id', 'in', comodel_res_ids)
            if not (only_read and inverse_field.model_name == res_model_name):
                # if we only read and we have access
                comodel_domain &= comodel._access_domain('read')
            comodel = comodel.sudo()
            comodel_domain = comodel_domain.optimize_full(comodel)
            query = comodel._search(comodel_domain)
            if query.is_empty():
                continue
            if query.where_clause:
                codomain &= Domain('res_id', 'any!', query)
            sec_domain |= codomain

        return sec_domain

    @api.depends('summary', 'activity_type_id')
    def _compute_display_name(self):
        for record in self:
            name = record.summary or record.activity_type_id.display_name
            record.display_name = name

    # ------------------------------------------------------
    # Business Methods
    # ------------------------------------------------------

    def action_notify(self):
        classified = self._classify_by_model()
        for model, activity_data in classified.items():
            records_sudo = self.env[model].sudo().browse(activity_data['record_ids'])
            activity_data['record_ids'] = set(records_sudo.exists().ids)  # in case record was cascade-deleted in DB, skipping unlink override

        to_notify = self.filtered(
            lambda act: act.res_model and act.user_id and act.res_id in classified[act.res_model]['record_ids'])
        prefetch_per_model = {res_model: activities.mapped('res_id')
                              for res_model, activities in to_notify.grouped('res_model').items()}
        act_per_notif = to_notify.grouped(lambda act: (act.user_id, act.res_model, act.res_id, act.create_uid))
        for (user, res_model, res_id, user_author_id), activities in act_per_notif.items():
            if user.lang:
                # Send the notification in the assigned user's language
                activities = activities.with_context(lang=user.lang)

            model_description = activities.env['ir.model']._get(res_model).display_name
            tpl_base_values = {'model_description': model_description, 'is_html_empty': is_html_empty,
                               'author': user_author_id.partner_id}
            subtitles = []
            if len(activities) == 1:
                subject = activities.env._('"%(activity_name)s: %(summary)s" assigned to you',
                                           activity_name=activities.res_name,
                                           summary=activities.summary or activities.activity_type_id.name or '')
                if activities.activity_type_id.name:
                    subtitles.append(activities.env._('Activity: %s', activities.activity_type_id.name))
                else:
                    subtitles.append(activities.env._('Activity: Todo'))
            else:
                activities = activities.sorted('date_deadline')
                first_activity = activities[0]
                subject = activities.env._(
                    '%(count)s activities on "%(res_name)s" (%(model_description)s) assigned to you',
                    count=len(activities), res_name=first_activity.res_name, model_description=model_description)
                if first_activity.activity_type_id.name:
                    subtitles.append(activities.env._('First Activity: %s', first_activity.activity_type_id.name))
                else:
                    subtitles.append(activities.env._('Activity: Todo'))
            subtitles.append(
                activities.env._('Deadline: %s', format_date(activities.env, activities[0].date_deadline)))
            body = activities.env['ir.qweb']._render(
                'mail.message_activity_assigned',
                {'activities': activities, **tpl_base_values},
                minimal_qcontext=True,
            )
            record = self.env[res_model].browse(res_id).with_prefetch(prefetch_per_model[res_model])
            record.with_context(
                email_notification_force_header=True,
                email_notification_force_footer=True,
            ).message_notify(
                # author_id not passed to let _message_compute_author resolve it
                partner_ids=user.partner_id.ids,
                body=body,
                model_description=model_description,
                email_layout_xmlid='mail.mail_notification_layout',
                subject=subject,
                subtitles=subtitles,
            )

    def action_done(self):
        """ Wrapper without feedback because web button add context as
        parameter, therefore setting context to feedback """
        return self.filtered(lambda r: r.active).action_feedback()

    def action_done_redirect_to_other(self):
        """ Mark activity as done and return action mail.mail_activity_without_access_action.

        Goal: Unless "keep done" activity is enabled, when marking an activity as done,
        the activity is deleted and can no more be displayed. To overcome this, we return
        an action that will launch the list view displaying the activities corresponding
        to the active_ids from the context (i.e.: the remaining "other activities"). If the
        right context is not available, we recompute the activities to display.
        """
        self.action_done()
        action = self.env["ir.actions.actions"]._for_xml_id('mail.mail_activity_without_access_action')
        action_context = literal_eval(action.get('context', '{}'))
        if self.env.context.get('active_model') == 'mail.activity':
            active_ids = self.env.context.get('active_ids', [])
        else:
            # Wrong context -> we recompute the activities for which the user has no access to the underlying record
            activity_groups = self.env['res.users']._get_activity_groups()
            activity_model_id = self.env['ir.model']._get_id('mail.activity')
            active_ids = next((g['activity_ids'] for g in activity_groups if g['id'] == activity_model_id), [])
        action['context'] = {
            **action_context,
            'active_ids': active_ids,
            'active_model': 'mail.activity',
        }
        return action

    def action_feedback(self, feedback=False, attachment_ids=None):
        messages = self.with_context(
            clean_context(self.env.context)
        )._action_done(feedback=feedback, attachment_ids=attachment_ids)
        return messages[0].id if messages else False

    def action_done_schedule_next(self):
        """ Wrapper without feedback because web button add context as
        parameter, therefore setting context to feedback """
        return self.action_feedback_schedule_next()

    def action_feedback_schedule_next(self, feedback=False, attachment_ids=None):
        ctx = dict(
            clean_context(self.env.context),
            activity_previous_deadline=self.date_deadline,
            active_id=self.res_id,
            active_model=self.res_model,
        )
        # Only set if suggested; sending False disables compute fallback
        if self.activity_type_id.suggested_next_type_id:
            ctx['default_activity_type_id'] = self.activity_type_id.suggested_next_type_id.id
        self._action_done(feedback=feedback, attachment_ids=attachment_ids)  # will unlink activity, dont access self after that
        return {
            'name': _('Schedule Activity'),
            'context': ctx,
            'view_mode': 'form',
            'res_model': 'mail.activity.schedule',
            'views': [(False, 'form')],
            'type': 'ir.actions.act_window',
            'target': 'new',
        }

    def _action_done(self, feedback=False, attachment_ids=None):
        """ Private implementation of marking activity as done: posting a message and
            archiving activity (since done).
            :param feedback: optional feedback from user when marking activity as done
            :param attachment_ids: list of ir.attachment ids to attach to the posted mail.message
            :returns: recordset of posted mail.message
        """
        # marking as 'done'
        messages = self.env['mail.message']
        ongoing_activities = self.filtered(lambda a: not a.date_done)

        # Search for all attachments linked to the activities we are about to archive. This way, we
        # can link them to the message posted and prevent their disparition. The move is done in
        # sudo to avoid losing inaccessible attachments.
        activity_attachments = self.env['ir.attachment'].sudo().search_fetch([
            ('res_model', '=', self._name),
            ('res_id', 'in', self.ids),
        ], ['res_id']).grouped('res_id')
        attachments_to_remove = self.env['ir.attachment']
        activities_to_remove = self.browse()

        for model, activity_data in ongoing_activities.filtered('res_model')._classify_by_model().items():
            # Allow user without access to the record to "mark as done" activities assigned to them. At the end of the
            # method, the activity is archived which ensure the user has enough right on the activities.
            records_sudo = self.env[model].sudo().browse(activity_data['record_ids'])
            existing = records_sudo.exists()  # in case record was cascade-deleted in DB, skipping unlink override
            for record_sudo, activity in zip(records_sudo, activity_data['activities']):

                # post message on activity, before deleting it
                if record_sudo in existing:
                    activity_message = record_sudo.message_post_with_source(
                        'mail.message_activity_done',
                        attachment_ids=attachment_ids,
                        author_id=self.env.user.partner_id.id,
                        render_values={
                            'activity': activity,
                            'feedback': feedback,
                            'display_assignee': activity.user_id != self.env.user,
                            **self._get_activity_done_message_extra_values(activity),
                        },
                        mail_activity_type_id=activity.activity_type_id.id,
                        subtype_xmlid='mail.mt_activities',
                    )
                else:
                    activity_message = self.env['mail.message']
                    activities_to_remove += activity

                message_attachments = activity_attachments.get(activity.id) or self.env['ir.attachment']
                activity_attachment_ids = (attachment_ids or []) + message_attachments.ids
                if activity_attachment_ids:
                    activity.attachment_ids = activity_attachment_ids

                # Moving the attachments in the message
                # TODO: Fix void res_id on attachment when you create an activity with an image
                # directly, see route /web_editor/attachment/add
                message_attachments = activity_attachments.get(activity.id)
                if message_attachments and activity_message:
                    message_attachments.write({
                        'res_id': activity_message.id,
                        'res_model': activity_message._name,
                    })
                    activity_message.attachment_ids = message_attachments.ids
                # removing attachments linked to activity if record is missing
                elif message_attachments:
                    attachments_to_remove += message_attachments
                messages += activity_message

        # remove lost activities and attachments, not actionnable anyway anymore
        if attachments_to_remove:
            attachments_to_remove.unlink()
        if activities_to_remove:
            activities_to_remove.unlink()

        # once done, archive to keep history without keeping them alive
        (self - activities_to_remove).action_archive()
        if feedback:
            (self - activities_to_remove).feedback = feedback
        return messages

    @api.readonly
    def action_close_dialog(self):
        return {'type': 'ir.actions.act_window_close'}

    @api.readonly
    def action_open_document(self):
        """ Opens the related record based on the model and ID, or activity if user has no
         access to the related record."""
        self.ensure_one()
        if not self.res_model:
            view_id = self.env.ref('mail.mail_activity_view_form_popup').id
            return {
                'res_id': self.id,
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'mail.activity',
                'view_id': view_id,
                'views': [(view_id, 'form')],
                'target': 'new',
            }
        if not self.env[self.res_model].browse(self.res_id).has_access('read'):
            return {
                'res_id': self.id,
                'res_model': 'mail.activity',
                'target': 'current',
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'views': [(self.env.ref('mail.mail_activity_view_form_without_record_access').id, 'form')],
            }
        return {
            'res_id': self.res_id,
            'res_model': self.res_model,
            'target': 'current',
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'views': [(False, 'form')],
        }

    def action_reschedule_today(self):
        self.filtered('active').date_deadline = fields.Date.context_today(self)

    def action_reschedule_tomorrow(self):
        self.filtered('active').date_deadline = fields.Date.context_today(self) + timedelta(days=1)

    def action_reschedule_nextweek(self):
        self.filtered('active').date_deadline = fields.Date.context_today(self) + relativedelta(weeks=1, weekday=MO(-1))

    def action_reschedule_customdate(self, date_deadline):
        date_deadline = fields.Date.to_date(date_deadline)
        self.filtered('active').date_deadline = date_deadline

    def _store_activity_fields(self, res: Store.FieldList):
        res.attr("activity_category")
        res.one("activity_type_id", ["name"])
        res.attr("can_write", version=False)
        res.attr("create_date")
        res.one("create_uid", lambda res: res.one("partner_id", ["name"]))
        res.extend(["date_deadline", "date_done", "display_name", "icon", "note"])
        res.extend(["phone", "res_id", "res_model", "state", "summary"])
        res.one("role_id", ["name"])
        res.one("user_id", lambda res: res.one("partner_id", "_store_partner_fields"))
        res.many("attachment_ids", ["name"])
        res.many("mail_template_ids", ["name"])

    @api.readonly
    @api.model
    def get_activity_data(self, res_model, domain, limit=None, offset=0, fetch_done=False):
        """Get aggregate data about records and their activities.

        The goal is to fetch and compute aggregated data about records and
        their activities to display them in the activity views and the
        chatter. For example, the activity view displays it as a table with
        columns and rows being respectively the activity types and the
        activity ``res_ids``, and the grouped activities being the table
        entries with the aggregated data.

        :param str res_model: model of the records to fetch.
        :param list domain: record search domain.
        :param int limit: maximum number of records to fetch.
        :param int offset: offset of the first record to fetch.
        :param bool fetch_done: determines whether "done" activities are
            integrated in the aggregated data or not.

        :returns: a dict with the following keys:

            * ``activity_types`` -- dict of activity type info::

                {id: int, name: str, mail_template: list of {id: int, name: str}}

            * ``activity_res_ids`` -- ``list[int]`` of record IDs ordered
              by closest date (deadline for ongoing activities, and done
              date for done activities).
            * ``grouped_activities`` -- ``dict[dict]`` mapping
              ``res_id -> activity_type_id -> aggregated info``, where the
              aggregated info contains:

              * ``count_by_state`` (dict) -- mapping state to count
                (e.g. ``'planned': 2``);
              * ``ids`` (list) -- activity IDs for the ``res_id`` and
                ``activity_type_id``;
              * ``reporting_date`` (str) -- aggregated date of the related
                activities, as the oldest deadline of ongoing activities
                if there are any, or the most recent done date of
                completed activities;
              * ``state`` (dict) -- aggregated state of the related
                activities;
              * ``user_assigned_ids`` (list) -- activity responsible IDs
                ordered by closest deadline of the related activities;
              * ``role_to_assign_ids`` (list) -- role IDs for activities
                without user_id assigned to them.
                ordered by closest deadline of the related activities;
              * ``attachments_info`` (dict) -- information about the
                attachments, ``{'count': int, 'most_recent_id': int,
                'most_recent_name': str}``.

        :rtype: dict
        """
        user_tz = self.user_id.sudo().tz
        DocModel = self.env[res_model]
        Activity = self.env['mail.activity']

        # 1. Retrieve all ongoing and completed activities according to the parameters
        activity_types = self.env['mail.activity.type'].search([('res_model', 'in', (res_model, False))])
        activity_domain = [('res_model', '=', res_model)]
        is_filtered = domain or limit or offset
        if is_filtered:
            activity_domain.append(('res_id', 'in', DocModel._search(domain or [], offset, limit, DocModel._order) if is_filtered else []))
        all_activities = Activity.with_context(active_test=not fetch_done).search(
            activity_domain, order='date_done DESC, date_deadline ASC')
        all_ongoing, all_completed = all_activities.partitioned('active')

        # 2. Get attachment of completed activities
        if all_completed:
            attachment_ids = all_completed.attachment_ids.ids
            attachments_by_id = {
                a['id']: a
                for a in self.env['ir.attachment'].search_read([['id', 'in', attachment_ids]], ['create_date', 'name'])
            } if attachment_ids else {}
        else:
            attachments_by_id = {}

        # 3. Group activities per records and activity type
        grouped_completed = {group: Activity.browse([v.id for v in values])
                             for group, values in groupby(all_completed, key=lambda a: (a.res_id, a.activity_type_id))}
        grouped_ongoing = {group: Activity.browse([v.id for v in values])
                           for group, values in groupby(all_ongoing, key=lambda a: (a.res_id, a.activity_type_id))}

        # 4. Filter out unreadable records
        res_id_type_tuples = grouped_ongoing.keys() | grouped_completed.keys()
        if not is_filtered:
            filtered = set(DocModel.search([('id', 'in', [r[0] for r in res_id_type_tuples])]).ids)
            res_id_type_tuples = list(filter(lambda r: r[0] in filtered, res_id_type_tuples))

        # 5. Format data
        res_id_to_date_done = {}
        res_id_to_deadline = {}
        grouped_activities = defaultdict(dict)
        for res_id_tuple in res_id_type_tuples:
            res_id, activity_type_id = res_id_tuple
            ongoing = grouped_ongoing.get(res_id_tuple, Activity)
            completed = grouped_completed.get(res_id_tuple, Activity)
            activities = ongoing | completed

            # As completed is sorted on date_done DESC, we take here the max date_done
            date_done = completed and completed[0].date_done
            # As ongoing is sorted on date_deadline ASC, we take here the min date_deadline
            date_deadline = ongoing and ongoing[0].date_deadline
            if date_deadline and (res_id not in res_id_to_deadline or date_deadline < res_id_to_deadline[res_id]):
                res_id_to_deadline[res_id] = date_deadline
            if date_done and (res_id not in res_id_to_date_done or date_done > res_id_to_date_done[res_id]):
                res_id_to_date_done[res_id] = date_done
            # As ongoing is sorted on date_deadline, we get assignees on activity with oldest deadline first
            user_assigned_ids = ongoing.user_id.ids
            role_to_assign_ids = ongoing.filtered(lambda a: not a.user_id).role_id.ids
            attachments = [attachments_by_id[attach.id] for attach in completed.attachment_ids]

            grouped_activities[res_id][activity_type_id.id] = {
                'count_by_state': dict(Counter(
                    self._compute_state_from_date(act.date_deadline, user_tz) if act.active else 'done'
                    for act in activities)),
                'ids': activities.ids,
                'reporting_date': ongoing and date_deadline or date_done or None,
                'state': self._compute_state_from_date(date_deadline, user_tz) if ongoing else 'done',
                'user_assigned_ids': user_assigned_ids,
                'role_to_assign_ids': role_to_assign_ids,
                'summaries': [act.summary if act.summary else '' for act in activities],
            }
            if attachments:
                most_recent_attachment = max(attachments, key=lambda a: (a['create_date'], a['id']))
                grouped_activities[res_id][activity_type_id.id]['attachments_info'] = {
                    'most_recent_id': most_recent_attachment['id'],
                    'most_recent_name': most_recent_attachment['name'],
                    'count': len(attachments),
                }

        # Get record ids ordered by oldest deadline (urgent one first)
        ongoing_res_ids = sorted(res_id_to_deadline, key=lambda item: res_id_to_deadline[item])
        # Get record ids with only completed activities ordered by date done reversed (most recently done first)
        completed_res_ids = [
            res_id for res_id in sorted(
                res_id_to_date_done, key=lambda item: res_id_to_date_done[item], reverse=True
            ) if res_id not in res_id_to_deadline
        ]
        return {
            'activity_res_ids': ongoing_res_ids + completed_res_ids,
            'activity_types': [
                {
                    'id': activity_type.id,
                    'name': activity_type.name,
                    'template_ids': [
                        {'id': mail_template_id.id, 'name': mail_template_id.name}
                        for mail_template_id in activity_type.mail_template_ids
                    ],
                }
                for activity_type in activity_types
            ],
            'grouped_activities': grouped_activities,
        }

    # ----------------------------------------------------------------------
    # TOOLS
    # ----------------------------------------------------------------------

    def _classify_by_model(self):
        """ To ease batch computation of various activities related methods they
        are classified by model. Activities not linked to a valid record through
        res_model / res_id are ignored.

        :returns: for each model having at least one activity in self, have
          a sub-dict containing

            * activities: activities related to that model;
            * record IDs: record linked to the activities of that model, in same
              order;
        :rtype: dict
        """
        data_by_model = {}
        for activity in self.filtered(lambda act: act.res_model and act.res_id):
            if activity.res_model not in data_by_model:
                data_by_model[activity.res_model] = {
                    'activities': self.env['mail.activity'],
                    'record_ids': [],
                }
            data_by_model[activity.res_model]['activities'] += activity
            data_by_model[activity.res_model]['record_ids'].append(activity.res_id)
        return data_by_model

    @api.autovacuum
    def _gc_delete_old_overdue_activities(self):
        """
        Delete old overdue activities
        - If the config_parameter is deleted or 0, the user doesn't want to run this gc routine
        - If the config_parameter is set to a negative number, it's an invalid value, we skip the gc routine
        - If the config_parameter is set to a positive number, we delete only overdue activities which deadline is older than X years
        """
        year_threshold = self.env['ir.config_parameter'].sudo().get_int('mail.activity.gc.delete_overdue_years')
        if year_threshold == 0:
            _logger.warning("The ir.config_parameter 'mail.activity.gc.delete_overdue_years' is missing or set to 0. Skipping gc routine.")
            return
        if year_threshold < 0:
            _logger.warning("The ir.config_parameter 'mail.activity.gc.delete_overdue_years' is set to a negative number "
                            "which is invalid. Skipping gc routine.")
            return
        deadline_threshold_dt = datetime.now() - relativedelta(years=year_threshold)
        old_overdue_activities = self.env['mail.activity'].search([('date_deadline', '<', deadline_threshold_dt)], limit=10_000)
        old_overdue_activities.unlink()

    def _get_activity_done_message_extra_values(self, activity):
        """To ease passing new values to the mail.message_activity_done chatter template."""
        return {}
