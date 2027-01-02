# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import logging
from ast import literal_eval
from collections import defaultdict

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import float_compare
from odoo.tools.safe_eval import datetime as safe_eval_datetime
from odoo.tools.safe_eval import dateutil as safe_eval_dateutil
from odoo.tools.safe_eval import expr_eval, safe_eval, wrap_module

_logger = logging.getLogger(__name__)

SNOOZE_DELAY_DAYS = 25


class WarningWarning(models.Model):
    _name = 'warning.warning'
    _inherit = ['mail.thread']
    _description = 'Warning'
    _order = 'sequence, name'

    def _get_checked_model_id_domain(self):
        allowed_models = self._get_allowed_models()
        return [('model', 'in', allowed_models)]

    def _get_allowed_models(self):
        """Return the models on which a warning can be defined: the ones a display model can show.

        :rtype: list[str]
        """
        return list({
            checked_model
            for display_model in self._get_display_model_names()
            for checked_model in self.env[display_model]._get_warning_links()
        })

    @api.model
    def _get_display_model_names(self):
        """Return the models displaying the issues of the warnings (see ``warning.display.mixin``).

        :rtype: list[str]
        """
        return [
            model_name
            for model_name in self.env.registry.descendants(['warning.display.mixin'], '_inherit')
            if not self.env[model_name]._abstract
        ]

    name = fields.Char(required=True, translate=True)
    description = fields.Char(translate=True)
    active = fields.Boolean(default=True, tracking=True)
    snooze_date = fields.Date(string="Snoozed Until", tracking=True)
    checked_model_id = fields.Many2one(
        'ir.model',
        string='Checked Model',
        ondelete='cascade',
        ui_domain=_get_checked_model_id_domain,
        required=True,
    )
    checked_model_name = fields.Char(string="Checked Model Name", related='checked_model_id.model', store=True)
    display_model_ids = fields.Many2many(
        'ir.model',
        string="Shown On",
        ui_domain="[('id', 'in', allowed_display_model_ids)]",
        help="Models whose views display this warning as an issue.",
    )
    allowed_display_model_ids = fields.Many2many('ir.model', compute='_compute_allowed_display_model_ids')
    warning_domain = fields.Char("Warning Domain")
    blocking = fields.Boolean("Blocking",
        help="Whether the issues of the warning block the records showing them, unless its evaluation code decides per "
             "issue. What a blocked record can't do depends on the model showing it.")
    country_id = fields.Many2one(
        'res.country',
        string='Country',
        default=lambda self: self.env.company.country_id,
        domain=lambda self: [('id', 'in', self.env.companies.country_id.ids)])
    warning_color_class = fields.Selection(selection=[
        ('warning', "Warning"),
        ('danger', "Danger"),
        ('primary', "Primary"),
        ('secondary', "Secondary"),
        ('info', "Info"),
        ('success', "Success"),
        ('dark', "Dark"),
        ('light', "Light"),
    ], default='warning', string="Color Class", required=True, help="Type of the warning")
    evaluation_code = fields.Text(string='Python Code')
    sequence = fields.Integer(default=10)
    button_name = fields.Char("Button Name", default="Review Records", translate=True, tracking=True, help="The name that will be shown as button on the warning card")
    button_action = fields.Many2one('ir.actions.actions', string="Action", tracking=True, help="Action of the warning button. If empty, the default action opens the records of the warning.")
    action_config = fields.Text(string="Action Configuration", tracking=True, help="Python dictionary overriding the values of the action of the warning button.")

    @api.constrains('action_config')
    def _check_action_config(self):
        """Validate the syntax of the python dictionary."""
        for warning in self:
            if warning.action_config:
                try:
                    parsed_dict = expr_eval(warning.action_config, {'warning_record_ids': []})
                except Exception as e:  # noqa: BLE001
                    raise ValidationError(self.env._(
                        "Invalid Action Configuration format for warning '%(name)s':\n%(error)s",
                        name=warning.name,
                        error=str(e)
                    ))
                if not isinstance(parsed_dict, dict):
                    raise ValidationError(self.env._(
                        "Invalid Action Configuration format for warning '%(name)s':\nThe evaluated configuration must be a dictionary.",
                        name=warning.name,
                    ))

    @api.depends('checked_model_id')
    def _compute_allowed_display_model_ids(self):
        display_models = self.env['ir.model'].search([('model', 'in', self._get_display_model_names())])
        for warning in self:
            warning.allowed_display_model_ids = display_models.filtered(
                lambda display_model: warning.checked_model_id.model in self.env[display_model.model]._get_warning_links()
            )

    def _is_displayed_elsewhere(self):
        """Whether the warning is displayed somewhere else than on the models of ``display_model_ids``,
        e.g. on a dashboard of an application. Such a warning needs no display model.

        :rtype: bool
        """
        self.ensure_one()
        return False

    @api.constrains('display_model_ids', 'checked_model_id')
    def _check_display_on_destination(self):
        for warning in self:
            if not warning.display_model_ids and not warning._is_displayed_elsewhere():
                raise ValidationError(self.env._("The warning %(warning)s must be displayed somewhere: on a model or on a dashboard.", warning=warning.name))
            # a model shows the warning only when its _get_warning_links reach the checked model
            if invalid_models := warning.display_model_ids - warning.allowed_display_model_ids:
                raise ValidationError(self.env._(
                    "These models can't show the warning %(warning)s, they are not linked to the %(checked_model)s records it checks: %(models)s.",
                    warning=warning.name,
                    checked_model=warning.checked_model_id.name,
                    models=invalid_models.mapped('name'),
                ))

    def action_snooze(self):
        self.snooze_date = fields.Date.today() + relativedelta(days=SNOOZE_DELAY_DAYS)

    def _get_effective_warning_domain(self, company):
        """Return the domain of the warnings applicable to the company (its country or no country) and not snoozed.

        :param res.company company: the company.
        :rtype: odoo.fields.Domain
        """
        return Domain.AND([
            ['|', ('country_id', '=', company.country_id.id), ('country_id', '=', False)],
            ['|', ('snooze_date', '=', False), ('snooze_date', '<', 'today')]
        ])

    @api.model
    def _is_restrictable_action(self, action, records):
        """Whether the action lists records of the model of ``records``, so it can be restricted to them."""
        return (
            action.get('type') == 'ir.actions.act_window'
            and action.get('res_model') == records._name
        )

    def _resolve_button_action(self, grouped_records, localdict):
        """Resolve the action of the warning button for the given records.

        The python code action (``warning_action``) takes precedence over the button action, itself
        falling back on the action opening the records. The action configuration overrides the values
        of the action, the contexts are merged and the action is restricted to the records when it
        lists their model.
        """
        self.ensure_one()
        custom_action = {}
        if warning_action := localdict.get('warning_action'):
            button_action = dict(warning_action)
        else:
            if self.action_config:
                custom_action = expr_eval(self.action_config, {'warning_record_ids': grouped_records.ids})
            overrides = {k: v for k, v in custom_action.items() if k != 'context'}

            if self.button_action:
                button_action = self.env[self.button_action.sudo().type].browse(self.button_action.id)._get_action_dict()
                button_action.update(overrides)
            else:
                button_action = grouped_records._get_records_action(**{'name': self.name, **overrides})

        base_context = button_action.get('context', {})
        base_context = literal_eval(base_context) if isinstance(base_context, str) else dict(base_context)

        button_action['context'] = {**base_context, **custom_action.get('context', {}), **(localdict.get('additional_context') or {})}

        if not (warning_action or custom_action).get('domain') and self._is_restrictable_action(button_action, grouped_records):
            button_action['domain'] = [('id', 'in', grouped_records.ids)]

        return button_action

    def _get_warning_domain_records(self, companies, records_to_check=None):
        """Return the records matching the domain of a ``domain`` warning, restricted to the companies (and the warning country).

        :param res.company companies: allowed companies.
        :param records_to_check: if of the warning model, filter these records instead of searching.
        :raise UserError: if the domain is invalid.
        :rtype: recordset
        """
        try:
            warning_model = self.env[self.sudo().checked_model_id.model]
            warning_domain = literal_eval(self.warning_domain or '[]')
            if 'company_id' in warning_model:
                if self.sudo().country_id:
                    warning_domain.extend([
                        ('company_id.partner_id.country_id', '=', self.sudo().country_id.id),
                    ])
                warning_domain.extend([
                    '|',
                        ('company_id', '=', False),
                        ('company_id', 'in', companies.ids),
                ])
            if self.sudo().checked_model_id.model == 'res.company' and self.sudo().country_id:
                warning_domain.extend([
                    ('partner_id.country_id', '=', self.sudo().country_id.id),
                ])

            if warning_model._name == 'res.company':
                return companies.filtered_domain(warning_domain)
            if records_to_check is not None and records_to_check._name == warning_model._name:
                return records_to_check.filtered_domain(warning_domain)
            return warning_model.search(warning_domain)
        except (ValueError, SyntaxError, TypeError) as e:
            error = str(e).split(" while evaluating")[0]
            raise UserError(
                self.env._(
                    "Wrong warning domain defined for:\n"
                    "- Warning: %(warning)s\n"
                    "- Error: %(error)s\n"
                    "- Code: %(code)s",
                    warning=self.name,
                    error=error,
                    code=self.evaluation_code,
                ),
            )

    def _get_warning_eval_context(self):
        """Return the variables the evaluation code of the warnings can use, in addition to the ones of
        :meth:`_get_warning_python_records`. Extended by the modules giving their warnings more tools.

        :rtype: dict
        """
        return {}

    def _get_warning_python_records(self, localdict):
        """Evaluate the code of a warning.

        The code is evaluated with ``safe_eval`` in ``localdict``, completed with ``date``,
        ``datetime``, ``relativedelta``, ``dateutil``, ``float_compare``, ``defaultdict``,
        ``json``, ``Domain``, ``literal_eval``, ``self`` (the warning), ``company`` (the current
        one unless given) and, if the warning has a model, ``model``, as well as the variables of
        :meth:`_get_warning_eval_context`. ``warning_records`` holds the records matching the
        warning domain (see :meth:`_get_warning_records`). The issues computation provides
        ``display_model``, the model showing the issues (``False`` outside of it).

        The code sets the output variables: ``warning_records`` (recordset, required),
        ``warning_summary`` (function ``(concerned_records, display_record)`` returning the issue
        ``{'message', 'level', 'action_text', 'action'}`` or a list of issues shown on the display
        record, the concerned records being its records in ``warning_records``), ``warning_title``,
        ``warning_description``, ``warning_deadline``, ``warning_button``, ``warning_color_class``
        (color of the dashboard cards), ``warning_count``,
        ``warning_action`` (button action), ``additional_context`` and ``warning_multi_results``
        (several dashboard cards).

        :param dict localdict: evaluation context, updated in place.
        :raise UserError: if the code fails.
        :return: ``(warning_records, warning_summary, additional_context, localdict)``.
        :rtype: tuple
        """
        self.ensure_one()
        localdict.setdefault('company', self.env.company)
        localdict.setdefault('warning_records', self.env['base'])
        localdict.setdefault('display_model', False)

        localdict.update({
            'date': safe_eval_datetime.date,
            'datetime': safe_eval_datetime.datetime,
            'relativedelta': safe_eval_dateutil.relativedelta.relativedelta,
            'dateutil': safe_eval_dateutil,
            'float_compare': float_compare,
            'self': self,
            'warning_count': -1,
            'warning_title': False,
            'warning_description': False,
            'warning_deadline': False,
            'warning_button': False,
            'warning_color_class': False,
            'warning_action': False,
            'additional_context': {},
            'defaultdict': defaultdict,
            'json': wrap_module(json, ['dumps', 'loads']),
            'Domain': Domain,
            'literal_eval': literal_eval,
            **self._get_warning_eval_context(),
        })

        if self.checked_model_id:
            localdict['model'] = self.env[self.checked_model_name]

        try:
            safe_eval(self.evaluation_code, localdict, mode='exec')
        except (ValueError, SyntaxError, TypeError, ZeroDivisionError) as e:
            error = str(e).split(" while evaluating")[0]
            raise UserError(
                self.env._(
                    "Wrong warning computation code defined for:\n"
                    "- Warning: %(warning)s\n"
                    "- Error: %(error)s\n"
                    "- Code: %(code)s",
                    warning=self.name,
                    error=error,
                    code=self.evaluation_code,
                )
            )
        return localdict.get('warning_records'), localdict.get('warning_summary'), localdict.get('additional_context'), localdict

    def _get_warning_records(self, companies, *, records_to_check=None, localdict=None):
        self.ensure_one()
        warning_records = self.env['base']
        summary, additional_context = None, None
        localdict = {**(localdict or {}), 'warning_records': warning_records}

        if self.checked_model_id:
            warning_records = self._get_warning_domain_records(companies, records_to_check)
        if self.evaluation_code:
            localdict['warning_records'] = warning_records
            warning_records, summary, additional_context, localdict = self._get_warning_python_records(localdict)

        return warning_records, summary, additional_context, localdict

    def _get_warning_default_issue(self):
        """Return the warning's default issue data.

        Used when the warning's evaluation code gives no ``warning_summary``, and completed by its issues.
        """
        self.ensure_one()
        return {
            'message': self.description or self.name,
            'level': self.warning_color_class if self.warning_color_class in ['warning', 'danger'] else 'warning',
            'action_text': self.button_name,
            'blocking': self.blocking,
        }
