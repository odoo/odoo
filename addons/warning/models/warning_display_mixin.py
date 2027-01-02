# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
from collections import defaultdict

from odoo import api, fields, models, modules
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools import config


class WarningDisplayMixin(models.AbstractModel):
    _name = 'warning.display.mixin'
    _description = 'Warning Display Mixin'

    @api.model
    def _get_warning_links(self):
        """Return the traversal paths to reach the checked records of each supported checked model from the
        display records.
        This is used to determine how to check for warnings on related models.

        :return: ``{checked_model_name: checked_path}``, the path (or function) being given to mapped(), a falsy
            path giving the display records themselves.
        :rtype: dict
        """
        return {self._name: False}

    @api.model
    def _skip_issues_in_tests(self):
        """Whether the issues are only computed in tests when asked for (see
        :meth:`_is_issues_computation_forced`): the issues of the display records changing often would slow the
        tests down.
        """
        return False

    @api.model
    def _issues_dependencies(self):
        """Return a list of fields that are used to compute the issues on the display records of this model.
        This is used to determine which fields should trigger a recomputation of the issues when they are modified.
        """
        # the company decides which warnings apply
        return ['company_id']

    def _is_issues_computation_disabled(self):
        """Whether the issues are never computed in the current context, e.g. for simulated records.

        :rtype: bool
        """
        return False

    def _is_issues_computation_forced(self):
        """Whether the issues are computed even when the registry is not ready or when testing (see
        :meth:`_skip_issues_in_tests`). The context key acts as an escape hatch for upgrade scripts that need to
        explicitly recompute issues while the registry is still initializing, and for the tests that check the issues.

        :rtype: bool
        """
        return bool(self.env.context.get('warning_force_compute_issue'))

    issues = fields.Json(compute='_compute_issues', groups="base.group_user")
    has_issues = fields.Boolean(compute='_compute_issues', groups="base.group_user")
    error_count = fields.Integer(compute='_compute_issues', groups="base.group_user")
    warning_count = fields.Integer(compute='_compute_issues', groups="base.group_user")
    has_blocking_issues = fields.Boolean(compute='_compute_issues', groups="base.group_user", export_string_translation=False)

    @api.depends(lambda self: self._issues_dependencies())
    def _compute_issues(self):
        self.issues = {}
        self.has_issues = False
        self.error_count = 0
        self.warning_count = 0
        self.has_blocking_issues = False
        if not self or self._is_issues_computation_disabled():
            return
        testing = config["test_enable"] or modules.module.current_test
        if self._skip_issues_in_tests():
            skip = not self.env.registry.ready or testing
        else:
            skip = not self.env.registry.ready and not testing
        if skip and not self._is_issues_computation_forced():
            return

        issues_per_display_record = {}
        # sudo: the warnings read fields the users of the display records may not read (e.g. the payroll fields from
        # the time off)
        for company, company_display_records in self.sudo().grouped('company_id').items():
            if company:
                # evaluate the warnings in the company of the display records (and its branches), not in the companies
                # selected by the user (self.env.companies)
                branches = self.env['res.company'].sudo().search([('id', 'child_of', company.id), ('id', '!=', company.id)])
                # the first allowed company is self.env.company, the 'company' of the warning code
                company_display_records = company_display_records.with_context(allowed_company_ids=[company.id, *branches.ids])
            issues_per_display_record.update(company_display_records._get_issues_per_display_record())

        for display_record in self:
            # the Json field round-trips the values through json: the keys are strings
            issues = {str(warning_id): warning_issues for warning_id, warning_issues in issues_per_display_record.get(display_record, {}).items()}
            levels = [issue['level'] for warning_issues in issues.values() for issue in warning_issues]
            display_record.issues = issues
            display_record.has_issues = bool(issues)
            display_record.error_count = levels.count('danger')
            display_record.warning_count = len(levels) - display_record.error_count
        blocking_issues = self._get_blocking_issues()
        for display_record in self:
            display_record.has_blocking_issues = bool(blocking_issues[display_record])

    def _get_issues_per_display_record(self):
        """Return the issues of the warnings displayed on the display records (``self``), all of the same company.

        :return: ``{display_record: {warning_id: [issue]}}``
        :rtype: dict
        """
        issues_per_display_record = defaultdict(lambda: defaultdict(list))
        domain = Domain([
            ('display_model_ids.model', '=', self._name),
            ('active', '=', True),
            ('country_id', 'in', self.company_id.country_id.ids + [False]),
        ])
        warnings_by_checked_model_name = self.env['warning.warning'].sudo()._read_group(
            domain=domain,
            aggregates=['id:recordset'],
            groupby=['checked_model_name'],
        )

        for checked_model_name, warnings in dict(warnings_by_checked_model_name).items():
            checked_path = self._get_warning_links()[checked_model_name]
            records_to_check = self.mapped(checked_path)

            for warning in warnings:
                warning_issues_per_display_record = self._get_warning_issues_per_display_record(warning, checked_path, records_to_check)
                for display_record, issues in warning_issues_per_display_record.items():
                    issues_per_display_record[display_record][warning.id].extend(issues)
        return issues_per_display_record

    def _get_warning_issues_per_display_record(self, warning, checked_path, records_to_check):
        """Return the issues the warning raises on the display records (``self``).

        :param warning.warning warning: the warning, displayed on this model.
        :param checked_path: the path from the display records to the checked records, see :meth:`_get_warning_links`.
        :param records_to_check: the checked records of ``self``.
        :return: ``{display_record: [issue]}``
        :rtype: dict
        """
        flagged_records, summary, _, _ = warning._get_warning_records(
            self.company_id,
            records_to_check=records_to_check,
            localdict={'display_model': self._name},
        )
        issues_per_display_record = defaultdict(list)
        if not flagged_records:
            return issues_per_display_record
        default_issue = warning._get_warning_default_issue()
        for display_record in self:
            display_flagged_records = display_record.mapped(checked_path) & flagged_records
            if not display_flagged_records:
                continue
            issues = summary(display_flagged_records, display_record) if summary else default_issue
            for issue in [issues] if isinstance(issues, dict) else issues:
                issue = {**default_issue, **issue}
                # an issue can only target some of the flagged records of the display record, with ``records``
                warned_records = issue.pop('records', display_flagged_records)
                issues_per_display_record[display_record].append(display_record._complete_warning_issue(
                    issue, warned_records, warning, len(issues_per_display_record[display_record]),
                ))
        return issues_per_display_record

    def _complete_warning_issue(self, issue, warned_records, warning, issue_index):
        """Complete the issue of this display record with the records it warns about and the action of its button.

        The evaluation code of the warning can give the issue its action, one depending on the issue.
        Otherwise the action is computed when the button is clicked, from the warned records and the
        action of the warning (see :meth:`action_open_warning_records`). There is no button when it
        would only open this display record again.
        """
        issue['warned_records'] = {'model': warned_records._name, 'ids': warned_records.ids}
        if issue.get('action'):
            return issue
        issue.pop('action', None)
        if warned_records == self and not (warning.button_action or warning.action_config):
            return issue
        # called on the display record showing the issue: the widget saves it first (unsaved records have no id)
        issue['action'] = {
            'type': 'object',
            'name': 'action_open_warning_records',
            'args': json.dumps([warning.id, issue_index]),
        }
        return issue

    def action_open_warning_records(self, warning_id, issue_index=0):
        """Return the action of the button of an issue of this display record, computed from the warned records
        stored in the issue (see :meth:`warning.warning._resolve_button_action`).

        :param int warning_id: the warning raising the issue.
        :param int issue_index: position of the issue among the issues of the warning on this display record.
        :rtype: dict
        """
        self.ensure_one()
        issues = (self.issues or {}).get(str(warning_id)) or []
        if issue_index >= len(issues) or 'warned_records' not in issues[issue_index]:
            raise UserError(self.env._("This warning is outdated, please reload the page."))
        warned_records_data = issues[issue_index]['warned_records']
        warned_records = self.env[warned_records_data['model']].browse(warned_records_data['ids']).exists()
        return self.env['warning.warning'].sudo().browse(warning_id).exists()._resolve_button_action(warned_records, {})

    def _get_blocking_issues(self):
        """Return the issues blocking the display records: the ``blocking`` ones, by default the ``blocking`` of
        their warning (see :meth:`warning.warning._get_warning_default_issue`). What a blocked record can't do is
        up to the model showing it. Snoozing a warning only hides it on a dashboard: its issues still block.

        :return: ``{display_record: {warning_id: [issue]}}``, the warning ids being strings like in ``issues``
        :rtype: dict
        """
        return {
            display_record: {
                warning_id: blocking_issues
                for warning_id, warning_issues in (display_record.issues or {}).items()
                if (blocking_issues := [issue for issue in warning_issues if issue.get('blocking')])
            }
            for display_record in self
        }
