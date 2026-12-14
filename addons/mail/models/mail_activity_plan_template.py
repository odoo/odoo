# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class MailActivityPlanTemplate(models.Model):
    _name = 'mail.activity.plan.template'
    _description = 'Activity plan template'
    _order = 'sequence, id'
    _rec_name = 'summary'

    plan_id = fields.Many2one(
        'mail.activity.plan', string="Plan",
        ondelete='cascade', required=True, index=True)
    res_model = fields.Selection(related="plan_id.res_model")
    company_id = fields.Many2one(related='plan_id.company_id')
    sequence = fields.Integer(default=10)
    activity_type_id = fields.Many2one(
        'mail.activity.type', 'Activity Type',
        default=lambda self: self.env.ref('mail.mail_activity_data_todo'),
        ui_domain="['|', ('res_model', '=', False), '&', ('res_model', '!=', False), ('res_model', '=', parent.res_model)]",
        ondelete='restrict', required=True, index=True,
    )
    # Activity type delay fields are ignored in favor of these
    delay_count = fields.Integer(
        'Interval', default=0,
        help='Number of days/week/month before executing the action after or before the scheduled plan date.')
    delay_unit = fields.Selection([
        ('days', 'days'),
        ('weeks', 'weeks'),
        ('months', 'months')],
        string="Delay units", help="Unit of delay", required=True, default='days')
    delay_from = fields.Selection([
        ('before_plan_date', 'Before Plan Date'),
        ('after_plan_date', 'After Plan Date'),
    ],
        string='Trigger', default="after_plan_date", required=True)
    icon = fields.Char('Icon', related='activity_type_id.icon', readonly=True)
    summary = fields.Char('Summary', compute="_compute_summary", store=True, readonly=False)
    responsible_type = fields.Selection([
        ('on_demand', 'Ask at launch'),
        ('other', 'Specific User'),
        ('role', 'Role'),
    ], default='on_demand', string='Assignment', required=True,
        compute="_compute_responsible_type", store=True, readonly=False, precompute=True)
    responsible_id = fields.Many2one(
        'res.users',
        'Assigned to',
        check_company=True, compute="_compute_responsible_id", store=True, readonly=False)
    role_id = fields.Many2one(
        'res.role',
        'Role',
        compute="_compute_role_id", store=True, readonly=False)
    note = fields.Html('Note', compute="_compute_note", store=True, readonly=False)
    suggested_next_type_id = fields.Many2one(string='Suggested Next Activity', related='activity_type_id.suggested_next_type_id')

    @api.constrains('activity_type_id', 'plan_id')
    def _check_activity_type_res_model(self):
        """ Check that the plan models are compatible with the template activity
        type model. Note that it depends also on "activity_type_id.res_model" and
        "plan_id.res_model". That's why this method is called by those models
        when the mentioned fields are updated.
        """
        for template in self.filtered(lambda tpl: tpl.activity_type_id.res_model):
            if template.activity_type_id.res_model != template.plan_id.res_model:
                raise ValidationError(
                    _('The activity type "%(activity_type_name)s" is not compatible with the plan "%(plan_name)s"'
                      ' because it is limited to the model "%(activity_type_model)s".',
                      activity_type_name=template.activity_type_id.name,
                      activity_type_model=template.activity_type_id.res_model,
                      plan_name=template.plan_id.name,
                     )
                )

    @api.constrains('responsible_id', 'role_id', 'responsible_type')
    def _check_responsible(self):
        for template in self:
            if template.responsible_type == 'other' and not template.responsible_id:
                msg = self.env._('When selecting "Specific User" assignment, you must specify a responsible user.')
                raise ValidationError(msg)
            elif template.responsible_type == 'role' and not template.role_id:
                msg = self.env._('When selecting "Role" assignment, you must specify an assigned role.')
                raise ValidationError(msg)

    @api.depends('activity_type_id')
    def _compute_note(self):
        for template in self:
            template.note = template.activity_type_id.default_note

    @api.depends('activity_type_id', 'responsible_type')
    def _compute_responsible_id(self):
        for template in self:
            template.responsible_id = template.activity_type_id.default_user_id
            if template.responsible_type != 'other' and template.responsible_id:
                template.responsible_id = False

    @api.depends('activity_type_id', 'responsible_type')
    def _compute_role_id(self):
        for template in self:
            template.role_id = template.activity_type_id.default_role_id
            if template.responsible_type != 'role' and template.role_id:
                template.role_id = False

    @api.depends('activity_type_id')
    def _compute_responsible_type(self):
        for template in self:
            if template.activity_type_id.default_user_id:
                template.responsible_type = 'other'
            elif template.activity_type_id.default_role_id:
                template.responsible_type = 'role'
            else:
                template.responsible_type = 'on_demand'

    @api.depends('activity_type_id')
    def _compute_summary(self):
        for template in self:
            template.summary = template.activity_type_id.summary

    def write(self, vals):
        res = super().write(vals)
        if 'plan_id' in vals:
            # users should not be able to move the plan template to a different plan
            # except if they can update that plan (eg "Sale Manager" can manage any
            # plan related to lead).
            self.plan_id.check_access('write')
        return res

    def _get_date_deadline(self, base_date=False):
        """ Return the deadline of the activity to be created given the base date. """
        self.ensure_one()
        base_date = base_date or fields.Date.context_today(self)
        delta = relativedelta(**{self.delay_unit: self.delay_count})
        if self.delay_from == 'after_plan_date':
            return base_date + delta
        return base_date - delta

    def _determine_responsible(self, on_demand_responsible, on_demand_responsible_fname, applied_on_record, on_demand_role=False):
        """ Determine the responsible for the activity based on the template
        for the given record and on demand responsible.

        Based on the responsible_type, this method will determine the responsible
        to set on the activity for the given record (applied_on_record).
        Following the responsible_type:
        - on_demand: on_demand_responsible is used as responsible (allow to set it
        when using the template)
        - other: the responsible field is used (preset user at the template level)

        Other module can extend it and base the responsible on the record on which
        the activity will be set. Ex.: 'coach' on employee record will assign the
        coach user of the employee.

        :param <res.user> on_demand_responsible: on demand responsible
        :param str on_demand_responsible_fname: name of the user field of the applied
            record to find the responsible when not given by 'on_demand_responsible'
        :param recordset applied_on_record: the record on which the activity
            will be created
        :param <res.role> on_demand_role: role chosen at launch, used only to know
            whether a user is still required for on-demand templates
        :returns: {'responsible': <res.users>, 'error': str|False, 'warning': str|False}
        :rtype: dict
        """
        self.ensure_one()
        error = False
        error_detail = False
        warning = False
        if self.responsible_type == 'other':
            responsible = self.responsible_id
        elif self.responsible_type == 'role':
            responsible = self.env['res.users']
        elif self.responsible_type == 'on_demand':
            responsible = on_demand_responsible
            if not responsible and not on_demand_role and on_demand_responsible_fname:
                try:
                    user = applied_on_record.mapped(on_demand_responsible_fname)
                except Exception:  # noqa: BLE001
                    error_detail = _("We were not able to fetch value of field '%(field)s'", field=on_demand_responsible_fname)
                if not error_detail:
                    if not isinstance(user, self.pool['res.users']):
                        error_detail = _(
                            'The field "%(field_name)s" must be related to the res.users model.',
                            field_name=on_demand_responsible_fname,
                        )
                    elif user:
                        responsible = user[0]
            if not responsible and not on_demand_role:
                error = _('No responsible or role specified for %(activity_type_name)s: %(activity_summary)s.%(error_detail)s',
                          activity_type_name=self.activity_type_id.name,
                          activity_summary=self.summary or '-',
                          error_detail=f"\n\n{error_detail}" if error_detail else '')
        else:
            raise ValueError(f'Invalid responsible value {self.responsible_type}.')
        return {
            'responsible': responsible,
            'error': error,
            'warning': warning,
        }
