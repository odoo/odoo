# Part of Odoo. See LICENSE file for full copyright and licensing details.

import ast
import logging
from markupsafe import Markup

from odoo import api, fields, models, _
from odoo.addons.mail.tools.parser import parse_res_ids
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import html2plaintext
from odoo.tools.misc import clean_context
_logger = logging.getLogger(__name__)


class MailActivitySchedule(models.TransientModel):
    _name = 'mail.activity.schedule'
    _description = 'Activity schedule plan Wizard'
    _batch_size = 500

    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        context = self.env.context
        active_res_ids = parse_res_ids(context.get('active_ids'), self.env)
        if 'res_ids' in fields:
            if active_res_ids and len(active_res_ids) <= self._batch_size:
                res['res_ids'] = f"{context['active_ids']}"
            elif not active_res_ids and context.get('active_id'):
                res['res_ids'] = f"{[context['active_id']]}"
        res_model = context.get('active_model') or context.get('params', {}).get('active_model', False)
        if 'res_model' in fields:
            res['res_model'] = res_model
        return res

    res_model_id = fields.Many2one(
        'ir.model', string="Applies to",
        compute="_compute_res_model_id", compute_sudo=True,
        ondelete="cascade", precompute=True, readonly=False, required=False, store=True)
    res_model = fields.Char("Model", readonly=False, required=False)
    res_ids = fields.Text(
        'Document IDs', compute='_compute_res_ids',
        readonly=False, store=True, precompute=True)
    is_batch_mode = fields.Boolean('Use in batch', compute='_compute_is_batch_mode')
    company_id = fields.Many2one(
        'res.company', 'Company',
        compute='_compute_company_id', required=False)
    # usage
    error = fields.Html(compute='_compute_error')
    has_error = fields.Boolean(compute='_compute_error')
    warning = fields.Html(compute='_compute_error')
    has_warning = fields.Boolean(compute='_compute_error')
    # plan-based
    plan_available_ids = fields.Many2many('mail.activity.plan', compute='_compute_plan_available_ids',
                                          store=True, compute_sudo=True)
    plan_id = fields.Many2one('mail.activity.plan', ui_domain="[('id', 'in', plan_available_ids)]",
                              compute='_compute_plan_id', store=True, readonly=False)
    plan_has_user_on_demand = fields.Boolean(related="plan_id.has_user_on_demand")
    schedule_as_plan = fields.Boolean(compute='_compute_schedule_as_plan')
    plan_schedule_line_ids = fields.One2many('mail.activity.schedule.line', 'activity_schedule_id',
                                             string='Schedule Lines', compute='_compute_plan_schedule_line_ids')
    plan_on_demand_user_id = fields.Many2one(
        'res.users', 'Assigned To',
        help='Choose assignation for activities with on demand assignation.',
        default=lambda self: self.env.user)
    plan_on_demand_role_id = fields.Many2one(
        'res.role', 'Assigned Role',
        help='Choose assignation for activities with on demand assignation.')
    plan_date = fields.Date(
        'Plan Date', compute='_compute_plan_date',
        store=True, readonly=False)
    # activity-based
    activity_type_available_ids = fields.Many2many(
        'mail.activity.type',
        compute='_compute_activity_type_available_ids',
        compute_sudo=True)
    activity_type_id = fields.Many2one(
        'mail.activity.type', string='Activity Type',
        compute='_compute_activity_type_id', store=True, readonly=False,
        ui_domain="['|', ('res_model', '=', False), ('res_model', '=', res_model)]", ondelete='set null')
    activity_category = fields.Selection(related='activity_type_id.category', readonly=True)
    date_deadline = fields.Date(
        'Due Date', compute="_compute_date_deadline",
        readonly=False, store=True)
    summary = fields.Char(
        'Summary', compute="_compute_summary",
        readonly=False, store=True)
    phone = fields.Char(
        'Phone', compute="_compute_phone",
        readonly=False, store=True, compute_sudo=False)
    note = fields.Html(
        'Note', compute="_compute_note",
        readonly=False, store=True, sanitize_style=True)
    activity_user_id = fields.Many2one(
        'res.users', 'Assigned to', compute='_compute_activity_user_id',
        readonly=False, store=True,
        domain=lambda self: [('share', '=', False), ('role', '!=', 'light_user')],
    )
    activity_role_id = fields.Many2one(
        'res.role', 'Role', compute='_compute_activity_role_id',
        readonly=False, store=True)
    # used in both (plan- and activity- based)
    activity_user_id_fname = fields.Char('User Field', help="Field name of the user to choose on the record")
    # logging an activity on the document of the user's choice, e.g. a call that took
    # place (see `mail.activity.schedule.call`)
    activity_type_id_domain = fields.Char(
        compute='_compute_activity_type_id_domain', export_string_translation=False)
    contact_id = fields.Many2one(
        'res.partner', compute='_compute_contact_id',
        readonly=False, store=False)
    contact_id_domain = fields.Char(
        compute='_compute_contact_id_domain', export_string_translation=False)
    res_model_selection = fields.Selection(
        selection='_selection_res_model', string="Related Model",
        inverse='_inverse_res_model_selection', store=False)

    @api.depends('res_model')
    def _compute_res_model_id(self):
        self.filtered(lambda a: not a.res_model).res_model_id = False
        for scheduler in self.filtered('res_model'):
            scheduler.res_model_id = self.env['ir.model']._get_id(scheduler.res_model)

    @api.depends(lambda self: ('res_model_selection', *self._get_res_model_fields().values()))
    def _compute_res_ids(self):
        context = self.env.context
        for scheduler in self.filtered(lambda scheduler: not scheduler.res_ids):
            active_res_ids = parse_res_ids(context.get('active_ids'), self.env)
            if active_res_ids and len(active_res_ids) <= self._batch_size:
                scheduler.res_ids = f"{context['active_ids']}"
            elif not active_res_ids and context.get('active_id'):
                scheduler.res_ids = f"{[context['active_id']]}"
        fields_map = self._get_res_model_fields()
        for scheduler in self:
            field_name = fields_map.get(scheduler.res_model_selection)
            if not field_name:
                continue
            record = scheduler[field_name]
            scheduler.res_ids = f"{[record.id]}" if record else False

    @api.depends('res_model_id', 'res_ids')
    def _compute_company_id(self):
        self.filtered(lambda a: not a.res_model).company_id = False
        for scheduler in self.filtered('res_model'):
            applied_on = scheduler._get_applied_on_records()
            scheduler.company_id = (applied_on and 'company_id' in applied_on[0]._fields and applied_on[0].company_id
                                    ) or self.env.company

    @api.depends('company_id', 'res_model_id', 'res_ids',
                 'plan_id', 'plan_on_demand_user_id', 'plan_on_demand_role_id', 'plan_available_ids',  # plan specific
                 'activity_type_id', 'activity_user_id')  # activity specific
    def _compute_error(self):
        for scheduler in self:
            errors = set()
            warnings = set()
            if scheduler.res_model:
                applied_on = scheduler._get_applied_on_records()
                if applied_on and ('company_id' in scheduler.env[applied_on._name]._fields and
                                len(applied_on.mapped('company_id')) > 1):
                    errors.add(_('The records must belong to the same company.'))
            if scheduler.plan_id:
                if scheduler.schedule_as_plan:
                    errors |= set(scheduler._check_plan_templates_error(applied_on))
                    warnings |= set(scheduler._check_plan_templates_warning(applied_on))
                if not scheduler.res_ids:
                    errors.add(_("Can't launch a plan without a record."))
            if not scheduler.res_ids and not scheduler.activity_user_id:
                errors.add(_("Can't schedule activities without either a record or a user."))
            if errors:
                error_header = (
                    _('The plan "%(plan_name)s" cannot be launched:', plan_name=scheduler.plan_id.name) if scheduler.plan_id
                    else _('The activity cannot be launched:')
                )
                error_body = Markup('<ul>%s</ul>') % (
                    Markup().join(Markup('<li>%s</li>') % error for error in errors)
                )
                scheduler.error = f'{error_header}{error_body}'
                scheduler.has_error = True
                scheduler.has_warning = False
            else:
                scheduler.error = False
                scheduler.has_error = False

            if warnings:
                warning_header = (
                    self.env._('Some activities are unassigned and will be assigned to you:') if scheduler.plan_id
                    else self.env._('The activity can be launched, with these additional effects:')
                )
                warning_body = Markup('<ul>%s</ul>') % (
                    Markup().join(Markup('<li>%s</li>') % warning for warning in warnings)
                )
                scheduler.warning = f'{warning_header}{warning_body}'
                scheduler.has_warning = True
            else:
                scheduler.warning = False
                scheduler.has_warning = False

    @api.depends('res_ids')
    def _compute_is_batch_mode(self):
        for scheduler in self:
            scheduler.is_batch_mode = len(scheduler._evaluate_res_ids()) > 1

    @api.depends('plan_id.template_ids')
    def _compute_schedule_as_plan(self):
        for scheduler in self:
            scheduler.schedule_as_plan = len(scheduler.plan_id.template_ids) > 1

    @api.depends('company_id', 'res_model')
    def _compute_plan_available_ids(self):
        for scheduler in self:
            scheduler.plan_available_ids = self.env['mail.activity.plan'].search(scheduler._get_plan_available_base_domain())

    @api.depends('plan_available_ids')
    def _compute_plan_id(self):
        for scheduler in self:
            if self.env.context.get('plan_mode'):
                scheduler.plan_id = scheduler.env['mail.activity.plan'].search(
                    [('id', 'in', scheduler.plan_available_ids.ids)], order='id', limit=1)
            else:
                scheduler.plan_id = False

    @api.onchange('plan_id')
    def _onchange_plan_id(self):
        """ Reset UX """
        if not self.plan_id:
            return
        if self.schedule_as_plan:
            self.activity_type_id = False
            return
        template = self.plan_id.template_ids
        self.activity_type_id = template.activity_type_id
        self.summary = template.summary
        self.note = template.note
        self.date_deadline = template._get_date_deadline(self.plan_date)
        self.activity_role_id = template.role_id
        responsible = self._get_plan_template_responsible(template)
        if not responsible and not template.role_id:
            responsible = self.env.user
        self.activity_user_id = responsible

    @api.depends('res_model', 'res_ids')
    def _compute_plan_date(self):
        self.plan_date = fields.Date.context_today(self)

    @api.depends('plan_date', 'plan_id', 'plan_on_demand_user_id', 'plan_on_demand_role_id', 'res_model', 'res_ids')
    def _compute_plan_schedule_line_ids(self):
        self.plan_schedule_line_ids = False
        for scheduler in self:
            schedule_line_values_list = []
            for template in scheduler.plan_id.template_ids:
                schedule_line_values = {
                    'line_description': template.summary or template.activity_type_id.name,
                }

                responsible_user = scheduler._get_plan_template_responsible(template)
                if responsible_user:
                    schedule_line_values['responsible_user_id'] = responsible_user.id
                if template.responsible_type == 'role':
                    role = template.role_id
                elif template.responsible_type == 'on_demand':
                    role = scheduler.plan_on_demand_role_id
                else:
                    role = self.env['res.role']
                if role:
                    schedule_line_values['role_id'] = role.id
                activity_date_deadline = False
                if scheduler.plan_date:
                    activity_date_deadline = template._get_date_deadline(scheduler.plan_date)
                    schedule_line_values['line_date_deadline'] = activity_date_deadline

                # append main line before handling next activities
                schedule_line_values_list.append(schedule_line_values)

                scheduler.plan_schedule_line_ids = [(5,)] + [(0, 0, values) for values in schedule_line_values_list]

    @api.depends("res_model")
    def _compute_activity_type_available_ids(self):
        for scheduler in self:
            scheduler.activity_type_available_ids = self.env["mail.activity.type"].search(
                scheduler._get_activity_type_available_base_domain()
            )

    @api.depends('res_model')
    def _compute_activity_type_id(self):
        for scheduler in self:
            if not scheduler.activity_type_id or (
                scheduler.activity_type_id.res_model and scheduler.res_model and scheduler.activity_type_id.res_model != scheduler.res_model
            ):
                scheduler.activity_type_id = scheduler.env['mail.activity']._default_activity_type_for_model(scheduler.res_model)

    @api.onchange('activity_type_id')
    def _onchange_activity_type_id(self):
        """ Reset UX """
        if self.activity_type_id and (self.schedule_as_plan or self.plan_id.template_ids.activity_type_id != self.activity_type_id):
            self.plan_id = False

    @api.depends('activity_type_id')
    def _compute_date_deadline(self):
        for scheduler in self:
            if scheduler.activity_type_id.delay_count:
                scheduler.date_deadline = scheduler.activity_type_id._get_date_deadline()
            elif not scheduler.date_deadline:
                scheduler.date_deadline = fields.Date.context_today(scheduler)

    @api.depends('activity_type_id')
    def _compute_summary(self):
        for scheduler in self:
            if scheduler.activity_type_id.summary:
                scheduler.summary = scheduler.activity_type_id.summary
            elif not scheduler.summary:
                scheduler.summary = scheduler.activity_type_id.name

    @api.depends('activity_type_id', 'res_model', 'res_ids')
    def _compute_phone(self):
        for scheduler in self:
            records = scheduler._get_applied_on_records()
            if scheduler.activity_category != 'phonecall' or not records or len(records) != 1:
                scheduler.phone = False
                continue
            scheduler.phone = scheduler._get_phone_number(records)

    @api.depends('activity_type_id')
    def _compute_note(self):
        for scheduler in self.filtered(lambda s: s.activity_type_id.default_note):
            scheduler.note = scheduler.activity_type_id.default_note

    @api.depends('activity_type_id')
    def _compute_activity_user_id(self):
        for scheduler in self:
            if scheduler.activity_type_id.default_user_id or scheduler.activity_type_id.default_role_id:
                scheduler.activity_user_id = scheduler.activity_type_id.default_user_id
            elif not scheduler.activity_user_id and not scheduler.activity_role_id:
                scheduler.activity_user_id = self.env.user

    @api.depends('activity_type_id')
    def _compute_activity_role_id(self):
        for scheduler in self:
            if scheduler.activity_type_id.default_user_id or scheduler.activity_type_id.default_role_id:
                scheduler.activity_role_id = scheduler.activity_type_id.default_role_id

    @api.depends_context('log_activity_category')
    @api.depends('res_model_selection')
    def _compute_activity_type_id_domain(self):
        category = self.env.context.get('log_activity_category')
        for scheduler in self:
            # res_model is not reliable here, compute it from res_model_selection instead
            res_model = scheduler._get_res_model_from_selection(scheduler.res_model_selection)
            domain = Domain('res_model', '=', res_model) | Domain('res_model', '=', False)
            if category:
                domain &= Domain('category', '=', category)
            scheduler.activity_type_id_domain = domain

    @api.depends_context('log_contact_id')
    def _compute_contact_id(self):
        self.contact_id = self.env.context.get('log_contact_id')

    @api.depends_context('log_contact_id')
    def _compute_contact_id_domain(self):
        # the call may be logged on any contact of the commercial entity of the
        # contact it was made with, not just on that contact itself
        if contact := self.env['res.partner'].browse(self.env.context.get('log_contact_id')):
            domain = [('id', 'in', contact._search_commercial_partners().ids)]
        else:
            domain = []
        self.contact_id_domain = domain

    # Any writable fields that can change error computed field
    @api.constrains('res_model_id', 'res_ids',  # records (-> responsible)
                    'plan_id', 'plan_on_demand_user_id',  # plan specific
                    'activity_type_id', 'activity_user_id')  # activity specific
    def _check_consistency(self):
        for scheduler in self.filtered('error'):
            raise ValidationError(html2plaintext(scheduler.error))

    @api.constrains('res_ids')
    def _check_res_ids(self):
        """ Check res_ids is a valid list of integers (or Falsy). """
        for scheduler in self:
            scheduler._evaluate_res_ids()

    @api.readonly
    @api.model
    def get_model_options(self):
        """ Return a list of valid models for a user to define an activity on. """
        functional_models = [
            model.model
            for model in self.env['ir.model'].sudo().search(
                ['&', ('is_mail_activity', '=', True), ('transient', '=', False)]
            )
            if model.has_access('read')
        ]
        return functional_models

    # ------------------------------------------------------------
    # PLAN-BASED SCHEDULING API
    # ------------------------------------------------------------

    def action_schedule_plan(self):
        if not self.res_model:
            raise ValueError(_('Plan-based scheduling are available only on documents.'))
        applied_on = self._get_applied_on_records()
        activities_vals_list = []
        for record in applied_on:
            for template in self._plan_filter_activity_templates_to_schedule():
                responsible = template._determine_responsible(
                    self.plan_on_demand_user_id, self.activity_user_id_fname, record,
                    on_demand_role=self.plan_on_demand_role_id,
                )['responsible']
                if template.responsible_type == 'role':
                    role = template.role_id
                elif template.responsible_type == 'on_demand':
                    role = self.plan_on_demand_role_id
                else:
                    role = self.env['res.role']
                date_deadline = template._get_date_deadline(self.plan_date)
                activities_vals_list.extend(record._activity_schedule_create_vals(
                    activity_type_id=template.activity_type_id.id,
                    activity_plan_id=template.plan_id.id,
                    automated=False,
                    date_deadline=date_deadline,
                    summary=template.summary,
                    note=template.note,
                    user_id=responsible.id,
                    role_id=role.id,
                    activity_template_id=template.id,
                ))

        self.env['mail.activity'].with_context(clean_context(self.env.context)).create(activities_vals_list)

        if len(applied_on) == 1:
            return {'type': 'ir.actions.client', 'tag': 'soft_reload'}

        return {
            'type': 'ir.actions.act_window',
            'res_model': self.res_model,
            'name': _('Launch Plans'),
            'view_mode': 'list,form',
            'target': 'current',
            'domain': [('id', 'in', applied_on.ids)],
        }

    def _get_plan_template_responsible(self, template):
        # try to determine responsible user, light re-coding of '_determine_responsible' but
        # we don't always have a target record here
        self.ensure_one()
        if template.responsible_id:
            return template.responsible_id
        if template.responsible_type == 'on_demand':
            return self.plan_on_demand_user_id
        record = self._get_applied_on_records()
        if record and len(record) == 1 and record.exists():
            return template._determine_responsible(
                self.plan_on_demand_user_id, self.activity_user_id_fname, record,
            )['responsible']
        return self.env['res.users']

    def _check_plan_templates_error(self, applied_on):
        self.ensure_one()
        return filter(
            None, [
                activity_template._determine_responsible(self.plan_on_demand_user_id, self.activity_user_id_fname, record, on_demand_role=self.plan_on_demand_role_id)['error']
                for activity_template in self.plan_id.template_ids
                for record in applied_on
            ]
        )

    def _check_plan_templates_warning(self, applied_on):
        self.ensure_one()
        return filter(
            None, [
                activity_template._determine_responsible(self.plan_on_demand_user_id, self.activity_user_id_fname, record, on_demand_role=self.plan_on_demand_role_id)['warning']
                for activity_template in self.plan_id.template_ids
                for record in applied_on
            ]
        )

    # ------------------------------------------------------------
    # ACTIVITY-BASED SCHEDULING API
    # ------------------------------------------------------------

    def action_schedule_activities(self):
        self._action_schedule_activities()

    def action_schedule_activities_done(self):
        self._action_schedule_activities().action_done()

    def _action_schedule_activities(self):
        if not self.res_model:
            return self._action_schedule_activities_personal()
        if self.schedule_as_plan:
            raise ValueError('This plan must be scheduled with "action_schedule_plan".')
        records = self._get_applied_on_records()
        is_single_call = self.activity_category == 'phonecall' and len(records) == 1
        activity_values = {
            'activity_type_id': self.activity_type_id.id,
            'activity_plan_id': self.plan_id.id,
            'activity_template_id': self.plan_id.template_ids.id,
            'automated': False,
            'summary': self.summary,
            'note': self.note,
            'user_id': self.activity_user_id.id,
            'role_id': self.activity_role_id.id,
            'date_deadline': self.date_deadline,
            'activity_user_id_fname': self.activity_user_id_fname,
        }
        if is_single_call:
            activity_values['phone'] = self._get_phone_number_for_activity()
        return records.activity_schedule(**activity_values)

    def _action_schedule_activities_personal(self):
        if not self.activity_user_id:
            raise ValueError(_('Scheduling personal activities requires an assigned user.'))
        return self.env['mail.activity'].create({
            'activity_type_id': self.activity_type_id.id,
            'automated': False,
            'date_deadline': self.date_deadline,
            'note': self.note,
            'res_id': False,
            'res_model_id': False,
            'summary': self.summary,
            'user_id': self.activity_user_id.id,
            'role_id': self.activity_role_id.id,
        })

    # ------------------------------------------------------------
    # CALL LOGGING API
    # ------------------------------------------------------------

    @api.model
    def _get_field_selection_for_model(self, model_name, res_id):
        """ The context pre-filling the wizard with the given record, ``None`` when no
        record type of the wizard accepts it. """
        if model_name == 'res.partner':
            # res.partner is already handled by the default context of the log actions
            return None
        wizard = self.new()
        fields_map = wizard._get_res_model_fields()
        for value, _label in wizard._selection_res_model():
            if wizard._get_res_model_from_selection(value) != model_name:
                continue
            field_name = fields_map.get(value)
            # a record type may restrict what its field offers: only pre-select a
            # record its own domain accepts
            domain_field = f'{field_name}_domain'
            if domain_field in wizard._fields:
                domain = ast.literal_eval(wizard[domain_field] or '[]')
                if not self.env[model_name].search_count(
                    Domain('id', '=', res_id) & Domain(domain), limit=1,
                ):
                    # The record is out of this option's domain: skip it and
                    # try the next option mapping to the same model, e.g. a
                    # plain ``sale.order`` failing the ``sale.subscription``
                    # domain still matches the ``sale.order`` option.
                    continue
            return {
                f'default_{field_name}': res_id,
                'default_res_model_selection': value,
            }
        return None

    def _get_partner_from_target(self):
        """ The partner of the record the activity is logged on, void when it has none. """
        record = self._get_applied_on_records()
        if self.res_model == 'res.partner':
            return record
        if 'partner_id' in record._fields:
            return record.partner_id
        return self.env['res.partner']

    def _get_res_model_fields(self):
        """ The field holding the record of each record type, which a module adding one
        of its own overrides. """
        return {'res.partner': 'contact_id'}

    def _get_res_model_from_selection(self, selection_key):
        """ The model a record type applies on, which a module whose record type is not
        a model of its own overrides. """
        return selection_key

    def _inverse_res_model_selection(self):
        """ Sync res_model when the user changes res_model_selection """
        for scheduler in self.filtered('res_model_selection'):
            scheduler.res_model = scheduler._get_res_model_from_selection(scheduler.res_model_selection)

    def _selection_res_model(self):
        """ The record types the wizard offers, which a module adding one of its own
        overrides. """
        return [('res.partner', _("Contact"))]

    # ------------------------------------------------------------
    # TOOLS
    # ------------------------------------------------------------

    def _get_phone_number(self, record):
        """Hook for phone modules to find the number."""
        return False

    def _get_phone_number_for_activity(self):
        """Hook for phone modules to prepare the number stored on the activity."""
        self.ensure_one()
        return self.phone

    def _evaluate_res_ids(self):
        """ Parse composer res_ids, which can be: an already valid list or
        tuple (generally in code), a list or tuple as a string (coming from
        actions). Void strings / missing values are evaluated as an empty list.

        :return: a list of IDs (empty list in case of falsy strings)"""
        self.ensure_one()
        return parse_res_ids(self.res_ids, self.env) or []

    def _get_applied_on_records(self):
        if not self.res_model:
            return None
        return self.env[self.res_model].browse(self._evaluate_res_ids())

    def _get_plan_available_base_domain(self):
        self.ensure_one()
        return Domain.AND([
            ['|', ('company_id', '=', False), ('company_id', '=', self.company_id.id)],
            ['|', ('res_model', '=', False), ('res_model', '=', self.res_model)],
            ['|', ('user_ids', '=', False), ('user_ids', 'in', self.env.uid)],
            [('template_ids', '!=', False)],  # exclude plan without activities
        ])

    def _plan_filter_activity_templates_to_schedule(self):
        return self.plan_id.template_ids

    def _get_activity_type_available_base_domain(self):
        self.ensure_one()
        return Domain.OR([
            [('res_model', '=', False)],
            [('res_model', '=', self.res_model)],
        ])

    @api.onchange('activity_user_id', 'activity_type_id')
    def _onchange_activity_user_id(self):
        if self.activity_category != "upload_file":
            return
        activity_user = self.activity_user_id
        model = self.res_model
        if model and activity_user:
            accessible = False
            thread = self.with_user(activity_user).env[model].browse(self._evaluate_res_ids())
            for domain, operation in thread._mail_get_operation_for_mail_message_operation('create'):
                if thread.sudo().filtered_domain(domain):
                    accessible = thread.has_access(operation)
                    break
            if not accessible:
                raise UserError(_("Selected user '%(user)s' cannot upload documents on model '%(model)s'",
                                    model=model,
                                    user=activity_user.display_name))
