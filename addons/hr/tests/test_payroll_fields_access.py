# Part of Odoo. See LICENSE file for full copyright and licensing details.

from lxml import etree

from odoo import models
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPayrollFieldsAccess(TransactionCase):
    def test_related_fields_on_version(self):
        """ Some groups have been added to avoid users with basic access to HR app see some critical (like wage field for instance)
            This test makes sure the groups added in version fields is also in the employee fields related.
            The fields inherited through _inherits get the groups of the version field, but a version field
            redefined on the employee could lose them, or lose the link with the version field and be readonly
            instead of editable.
        """
        version_fields = {
            f_name: field
            for f_name, field in self.env['hr.version']._fields.items()
            if field.groups and field.groups not in ['hr.group_hr_user', 'base.group_user'] and not (field.related and field.related.startswith('employee_id'))
        }
        employee_fields = {
            f_name: field
            for f_name, field in self.env['hr.employee']._fields.items()
            if f_name in version_fields
        }
        fields_without_group = []
        fields_without_related = []
        fields_readonly = []
        for f_name, field in employee_fields.items():
            v_field = version_fields[f_name]
            # the employee field may be stricter (e.g. attendance_manager_id), never laxer
            employee_groups = set(field.groups.split(',')) if field.groups else set()
            if not employee_groups or not employee_groups <= set(v_field.groups.split(',')):
                fields_without_group.append(f_name)
            elif not (field.related and field.related == f'version_id.{f_name}'):
                fields_without_related.append(f_name)
            elif field.readonly != v_field.readonly:
                fields_readonly.append(f_name)
        self.assertFalse(fields_without_group, "Inconsistency between some employee fields and version ones (those employees fields should have the same groups than related one in version")
        self.assertFalse(fields_without_related, "Some employee fields have the same name than the version ones but they are not related")
        self.assertFalse(fields_readonly, "(Readonly) Inconsistency between some employee fields and version ones, the both fields (in version and employee) have to be readonly or editable")

    def test_version_fields_redefined_on_employee_stay_linked(self):
        """ A field defined on hr.employee with the name of an hr.version field replaces the field
            inherited through _inherits. If it is not related to the version field (e.g. an override
            with only `groups` of a field hr does not redefine), it silently becomes a standalone field
            and the data is split between the employee and its version.
        """
        Employee = self.env['hr.employee']
        Version = self.env['hr.version']
        # fields that exist on both models on purpose, with a different meaning
        independent_field_names = {
            'display_name', 'name', 'active', 'company_id', 'currency_id', 'company_country_id',
            'member_of_department', 'contract_template_id',
            # computed on the version from the employee
            'child_ids',
            # hr_sign
            'sign_request_ids', 'sign_request_count',
        }

        # fields of the abstract models both inherit (mail.thread, documents.mixin...): the registry class of every
        # parent model is in the MRO of the registry class of the model
        def parent_model_names(model):
            return {cls._name for cls in self.env.registry[model._name].__mro__ if models.is_model_class(cls)}

        independent_field_names.update(models.MAGIC_COLUMNS)
        for model_name in parent_model_names(Employee) & parent_model_names(Version):
            if self.env[model_name]._abstract:
                independent_field_names.update(self.env[model_name]._fields)

        unlinked_field_names = [
            f_name
            for f_name, field in Employee._fields.items()
            if f_name in Version._fields
            and f_name not in independent_field_names
            and not field.inherited
            and field.related != f'version_id.{f_name}'
            # the other way around: the employee holds the data, e.g. the documents in l10n_be_hr_contract_salary
            and Version._fields[f_name].related != f'employee_id.{f_name}'
        ]
        self.assertFalse(
            unlinked_field_names,
            "These employee fields have the name of a version field but are not linked to it. Redefine them in hr "
            "with related='version_id.<field>' and inherited=True, see the notes on inherited fields in hr.employee.",
        )

    def _test_payroll_fields_are_hidden_to_non_payroll_users(self, model_name, view_id, payroll_page_name):
        form_view = self.env.ref(view_id)
        form_view_get_result = self.env['hr.employee'].get_view(form_view.id, 'form')
        form_view_arch = form_view_get_result['arch']
        node = etree.fromstring(form_view_arch)
        self.assertTrue(node.xpath(f"//page[@name='{payroll_page_name}']"), f"[{model_name}] Payroll page should be found in the form view.")
        payroll_field_node_list = node.xpath(f"//page[@name='{payroll_page_name}']//field[not(ancestor::field)]")
        self.assertTrue(payroll_field_node_list, f"[{model_name}] At least one field should be found inside Payroll information page.")
        payroll_field_names = [
            payroll_field_node.attrib['name']
            for payroll_field_node in payroll_field_node_list
        ]
        current_payroll_field_names = {
            f_name
            for f_name, field in self.env[model_name]._fields.items()
            if field.groups and ('hr.group_hr_manager' in field.groups or 'hr_payroll.group_hr_payroll_user' in field.groups)
        }
        whitelist_field_names = [
            'contract_date_start',
            'contract_date_end',
            'fixed_term',
            'trial_date_end',
            'date_start',
            'date_end',
            'is_current',
            'is_past',
            'is_future',
            'is_in_contract',
            'resource_calendar_id',
            'hours_per_week',
            'hours_per_day',
            'tz',
            'currency_id',
            'lang',
            'registration_number',
            'distance_home_work',
            'distance_home_work_unit',
            'show_billable_time_target',
            'billable_time_target',
            'holidays',
            'car_id',
            'has_new_car',
            'new_car_model_id',
            'ordered_car_id',
            'fuel_type',
            'bike_id',
            'new_bike',
            'new_bike_model_id',
            'originated_offer_id',
            'is_non_resident',
            'structure_id',
            'work_entry_source',
        ]
        if self.env['ir.module.module']._get('hr_payroll').state != 'installed':
            # payroll is not installed, payroll-specific fields are not there
            whitelist_field_names.append('contract_template_id')
        missing_group_field_names = [
            f_name
            for f_name in payroll_field_names
            if f_name not in current_payroll_field_names and f_name not in whitelist_field_names
        ]
        self.assertFalse(
            missing_group_field_names,
            "[{}] Missing payroll group on following fields: \n - {}".format(
                model_name,
                '\n - '.join(missing_group_field_names),
            ),
        )

    def test_payroll_fields_are_hidden_to_non_payroll_users_in_employee_form_view(self):
        self._test_payroll_fields_are_hidden_to_non_payroll_users('hr.employee', 'hr.view_employee_form', 'payroll_information')

    def test_payroll_fields_are_hidden_to_non_payroll_users_in_version_form_view(self):
        self._test_payroll_fields_are_hidden_to_non_payroll_users('hr.version', 'hr.hr_contract_template_form_view', 'information')
