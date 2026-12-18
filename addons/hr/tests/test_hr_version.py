# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime
from psycopg2.errors import CheckViolation

from odoo import Command
from odoo.tests import tagged
from odoo.tests.common import freeze_time
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import mute_logger

from odoo.addons.hr.tests.common import TestHrCommon
from odoo.addons.mail.tests.common import mail_new_test_user


@tagged('post_install', '-at_install')
class TestHrVersion(TestHrCommon):
    def test_dates_constraints(self):
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01'
        })
        self.assertFalse(employee.contract_date_start)
        self.assertFalse(employee.contract_date_end)

        employee.write({
            'contract_date_start': '2020-01-01',
            'contract_date_end': False
        })
        self.assertEqual(employee.contract_date_start, date(2020, 1, 1))
        self.assertFalse(employee.contract_date_end)

        employee.write({
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31'
        })
        self.assertEqual(employee.contract_date_start, date(2020, 1, 1))
        self.assertEqual(employee.contract_date_end, date(2020, 12, 31))

        employee.write({
            'contract_date_start': False,
            'contract_date_end': False
        })
        self.assertFalse(employee.contract_date_start)
        self.assertFalse(employee.contract_date_end)

        with self.assertRaises(CheckViolation), mute_logger('odoo.sql_db'):
            employee.write({
                'contract_date_start': False,
                'contract_date_end': '2020-12-31'
            })

        with self.assertRaises(ValidationError):
            employee.write({
                'contract_date_start': '2021-01-01',
                'contract_date_end': '2020-12-31'
            })

    def test_direct_version_write_tracked_on_employee(self):
        """ A write on versions, not through the employee, is logged on the employee's chatter, once per interval of
        consecutive written versions, and bumps their last modification (which flags their validated payslips). """
        employee = self.env['hr.employee'].create({'name': 'John Doe', 'date_version': '2020-01-01', 'wage': 1000})
        version_1 = employee.version_id
        version_2 = employee.create_version({'date_version': '2021-01-01'})
        version_3 = employee.create_version({'date_version': '2022-01-01'})
        self.env.flush_all()
        self.env.cr.flush()

        def wage_messages(messages):
            # the tracked values are rendered in the body: "old -> new (Field)"
            return messages.filtered(lambda m: '(Wage)' in (m.body or ''))

        messages = employee.message_ids
        with freeze_time('2025-01-01'):
            (version_1 | version_3).write({'wage': 2000})
        self.env.flush_all()
        self.env.cr.flush()
        self.assertEqual(len(wage_messages(employee.message_ids - messages)), 2,
            "versions 1 and 3 are not consecutive: one message each")
        self.assertEqual((version_1 | version_3).mapped('last_modified_date'), [datetime(2025, 1, 1)] * 2)

        messages = employee.message_ids
        (version_1 | version_2).write({'wage': 3000})
        self.env.flush_all()
        self.env.cr.flush()
        self.assertEqual(len(wage_messages(employee.message_ids - messages)), 1,
            "versions 1 and 2 are consecutive: a single message")

        messages = employee.message_ids
        version_2.with_context(skip_employee_tracking=True).write({'wage': 4000})
        self.env.flush_all()
        self.env.cr.flush()
        self.assertFalse(wage_messages(employee.message_ids - messages))

    def test_contracts_no_overlap(self):
        # Simple overlap cases
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31'
        })

        with self.assertRaises(ValidationError):
            employee.create_version({
                'date_version': '2019-06-01',
                'contract_date_start': '2019-06-01',
                'contract_date_end': '2020-05-31'
            })

        with self.assertRaises(ValidationError):
            employee.create_version({
                'date_version': '2020-06-01',
                'contract_date_start': '2020-06-01',
                'contract_date_end': '2021-05-31'
            })

        with self.assertRaises(ValidationError):
            employee.create_version({
                'date_version': '2020-02-01',
                'contract_date_start': '2020-02-01',
                'contract_date_end': '2020-10-31'
            })

        # It should not detect overlap with archived versions
        employee.create_version({
            'active': False,
            'date_version': '2019-06-01',
            'contract_date_start': '2019-06-01',
            'contract_date_end': '2020-05-31'
        })

    def test_occupation_dates(self):
        """
        Occupation dates are global for the employee, they are a list of intervals
        (date_from, date_to) where the employee is in contract (date_from and date_to included).
        """
        # A single version and no contract
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01'
        })
        self.assertEqual(employee._get_all_contract_dates(), [])

        # A single version and contract
        employee.write({
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31'
        })
        occupation_dates = [(date(2020, 1, 1), date(2020, 12, 31))]
        self.assertEqual(employee._get_all_contract_dates(), occupation_dates)

        # 2 versions with 1 contract each
        employee.create_version({
            'date_version': '2021-01-01',
            'contract_date_start': '2021-01-01',
            'contract_date_end': '2023-12-31'
        })
        occupation_dates = [
            (date(2020, 1, 1), date(2020, 12, 31)),
            (date(2021, 1, 1), date(2023, 12, 31)),
        ]
        self.assertEqual(employee._get_all_contract_dates(), occupation_dates)

        # 3 versions with 2 sharing the same contract
        employee.create_version({
            'date_version': '2022-01-01',
        })
        self.assertEqual(employee._get_all_contract_dates(), occupation_dates)

        # 4 versions with 2 sharing the same contract, the last one is permanent
        employee.create_version({
            'date_version': '2025-01-01',
            'contract_date_start': '2025-01-01',
        })
        occupation_dates = [
            (date(2020, 1, 1), date(2020, 12, 31)),
            (date(2021, 1, 1), date(2023, 12, 31)),
            (date(2025, 1, 1), False),
        ]
        self.assertEqual(employee._get_all_contract_dates(), occupation_dates)

    def test_dates_new_version_out_of_contract(self):
        """
        If the new version falls on a period out of contract, clear the dates
        """
        # Create a new version after the end of the current contract
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31',
        })

        version = employee.create_version({
            'date_version': '2021-01-01'
        })
        self.assertFalse(version.contract_date_start)
        self.assertFalse(version.contract_date_end)

        # Forcing the contract_date_start and or contract_date_end in the 'create' should override False
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31',
        })

        version = employee.create_version({
            'date_version': '2021-01-01',
            'contract_date_start': '2021-01-01',
            'contract_date_end': '2021-12-31'
        })
        self.assertEqual(version.contract_date_start, date(2021, 1, 1))
        self.assertEqual(version.contract_date_end, date(2021, 12, 31))

        # Create a new version before the start of the current contract
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31',
        })

        version = employee.create_version({'date_version': '2019-01-01'})
        self.assertFalse(version.contract_date_start)
        self.assertFalse(version.contract_date_end)

        # Create a new version between two contracts
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31'
        })

        employee.create_version({
            'date_version': '2022-01-01',
            'contract_date_start': '2022-01-01',
            'contract_date_end': '2022-12-31'
        })

        version = employee.create_version({
            'date_version': '2021-01-01',
        })
        self.assertFalse(version.contract_date_start)
        self.assertFalse(version.contract_date_end)

    def test_dates_new_version_in_contract(self):
        """
        If the new version falls on some contract, copy its contract dates
        """
        # Create a new version on a permanent contract
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
        })

        version = employee.create_version({
            'date_version': '2021-01-01'
        })
        self.assertEqual(version.contract_date_start, date(2020, 1, 1))
        self.assertFalse(version.contract_date_end)

        # Create a new version on a fixed term contract
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2021-12-31'
        })

        version = employee.create_version({'date_version': '2021-01-01'})
        self.assertEqual(version.contract_date_start, date(2020, 1, 1))
        self.assertEqual(version.contract_date_end, date(2021, 12, 31))

        # Create a new version on any contract interval regardless of the version valid at that date
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31'
        })

        employee.create_version({
            'date_version': '2022-01-01',
            'contract_date_start': '2021-01-01',
            'contract_date_end': '2022-12-31'
        })

        version = employee.create_version({
            'date_version': '2021-01-01',
        })
        self.assertEqual(version.contract_date_start, date(2021, 1, 1))
        self.assertEqual(version.contract_date_end, date(2022, 12, 31))

    def test_dates_synchronisation(self):
        """
        All versions that share or will share (at the end of a 'write')
        the same contract_date_start are synchronized.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2021-12-31',
        })
        v1 = employee.version_id

        v2 = employee.create_version({
            'date_version': '2021-01-01',
            'contract_date_end': '2022-12-31',
        })
        self.assertEqual(v2.contract_date_end, date(2022, 12, 31))
        self.assertEqual(v1.contract_date_end, v2.contract_date_end)

        v1.write({
            'contract_date_start': '2021-01-01',
        })
        self.assertEqual(v1.contract_date_start, date(2021, 1, 1))
        self.assertEqual(v1.contract_date_start, v2.contract_date_start)

        v2.write({
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31',
        })
        self.assertEqual(v2.contract_date_start, date(2020, 1, 1))
        self.assertEqual(v1.contract_date_start, v2.contract_date_start)
        self.assertEqual(v2.contract_date_end, date(2020, 12, 31))
        self.assertEqual(v1.contract_date_end, v2.contract_date_end)

        v3 = employee.create_version({
            'date_version': '2030-01-01',
            'contract_date_start': '2030-01-01',
        })
        versions = []
        for i in range(10):
            versions.append(employee.create_version({
                'date_version': f'20{31 + i}-01-01',
            }))
        v3.write({
            'contract_date_end': '2040-12-31',
        })
        for version in versions:
            self.assertEqual(version.contract_date_end, date(2040, 12, 31))

    def test_1_version_contract_synchronisation(self):
        """
        When an employee has only one version, the contract_date_start should
        be synchronized with the date_version.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        version = employee.version_id

        employee.write({'contract_date_start': '2019-01-01'})
        self.assertEqual(version.contract_date_start, version.date_version)

        # date_version should not be reset if the contract_date_start is set to False
        employee.write({'contract_date_start': False})
        self.assertEqual(version.date_version, date(2019, 1, 1))

        employee.write({'contract_date_start': '2021-01-01'})
        self.assertEqual(version.contract_date_start, version.date_version)

    def test_2_versions_contract_synchronisation(self):
        """
        When an employee has two versions, the synchronisation should stop
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        v1 = employee.version_id

        employee.write({'contract_date_start': '2019-01-01'})
        self.assertEqual(v1.contract_date_start, v1.date_version)

        v2 = employee.create_version({'date_version': '2021-01-01'})
        employee.write({'contract_date_start': '2020-01-01'})
        self.assertEqual(v1.date_version, date(2019, 1, 1))
        self.assertEqual(v2.date_version, date(2021, 1, 1))

        # Archived versions do not count.
        # So if we archive v2, the synchronisation should start again.
        v2.active = False
        employee.write({'contract_date_start': '2021-01-01'})
        self.assertEqual(v1.contract_date_start, v1.date_version)

    def test_in_out_contract(self):
        """
        Check that an employee is in or out of the contract at a specific date.
        """
        # If no contract dates are defined, the employee is not considered in contract
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        self.assertFalse(employee._is_in_contract(date(2010, 1, 1)))
        self.assertFalse(employee._is_in_contract(date(2020, 1, 1)))
        self.assertFalse(employee._is_in_contract(date(2030, 1, 1)))

        # In a permanent contract, the employee is contract since the contract_date_start
        employee.contract_date_start = '2020-01-01'
        self.assertFalse(employee._is_in_contract(date(2010, 1, 1)))
        self.assertTrue(employee._is_in_contract(date(2020, 1, 1)))
        self.assertTrue(employee._is_in_contract(date(2030, 1, 1)))

        # In a fixed term contract, the employee is contract in between the contract dates
        employee.contract_date_end = '2029-12-31'
        self.assertFalse(employee._is_in_contract(date(2010, 1, 1)))
        self.assertTrue(employee._is_in_contract(date(2020, 1, 1)))
        self.assertFalse(employee._is_in_contract(date(2030, 1, 1)))

        # Without date, today is checked at the call, not when the module was loaded
        with freeze_time(date(2029, 6, 1)):
            self.assertTrue(employee.version_id._is_in_contract())
        with freeze_time(date(2030, 6, 1)):
            self.assertFalse(employee.version_id._is_in_contract())

    @freeze_time('2020-06-15')
    def test_default_date_is_today(self):
        """
        The default date of the version helpers must be evaluated at call time,
        not when the module is imported.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31',
        })
        v1 = employee.version_id
        employee.create_version({'date_version': '2020-10-01'})
        self.assertEqual(employee._get_version(), v1)
        self.assertTrue(v1._is_in_contract())

    def test_calendar_at_date_with_amendment(self):
        """
        The calendar used at a given date is the one of the version in effect at
        that date, not the one of the first version of the contract.
        """
        calendar_full, calendar_half = self.env['resource.calendar'].create([
            {'name': 'Full Time'},
            {'name': 'Half Time'},
        ])
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'resource_calendar_id': calendar_full.id,
        })
        employee.create_version({
            'date_version': '2020-06-01',
            'resource_calendar_id': calendar_half.id,
        })
        self.assertEqual(employee._get_calendars(date(2020, 3, 15))[employee.id], calendar_full)
        self.assertEqual(employee._get_calendars(date(2020, 7, 15))[employee.id], calendar_half)

    def test_field_block_start_date(self):
        job_a, job_b = self.env['hr.job'].create([{'name': 'Job A'}, {'name': 'Job B'}])
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'job_id': job_a.id,
        })
        v1 = employee.version_id
        v2 = employee.create_version({'date_version': '2022-01-01'})
        v3 = employee.create_version({'date_version': '2024-06-01', 'job_id': job_b.id})
        self.assertEqual(v1._get_field_block_start_date('job_id'), date(2020, 1, 1))
        self.assertEqual(v2._get_field_block_start_date('job_id'), date(2020, 1, 1))
        self.assertEqual(v3._get_field_block_start_date('job_id'), date(2024, 6, 1))

    def test_cron_update_current_version(self):
        cron = self.env.ref('hr.ir_cron_data_employee_update_current_version')

        with freeze_time(date(2020, 1, 1)), self.enter_registry_test_mode():
            employee = self.env['hr.employee'].create({
                'name': 'John Doe',
                'date_version': '2020-01-01',
            })
            v1 = employee.version_id
            v2 = employee.create_version({
                'date_version': '2020-01-02'
            })
            self.assertEqual(v1, employee.current_version_id)
            cron.method_direct_trigger()
            self.assertEqual(v1, employee.current_version_id)

        with freeze_time(date(2020, 1, 2)), self.enter_registry_test_mode():
            self.assertEqual(v1, employee.current_version_id)
            cron.method_direct_trigger()
            self.assertEqual(v2, employee.current_version_id)

    def test_related_fields_on_version(self):
        """ Some groups have been added to avoid users with basic access to HR app see some critical (like wage field for instance)
            This test makes sure the groups added in version fields is also in the employee fields related.
            However, to define the same groups in employee fields, we have to redefine the related fields (readonly=False, related='version_id.{field_name})
            Otherwise, the field we loose the linked with the version field and could be readonly instead of editable.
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
            if not (field.groups and field.groups != v_field):
                fields_without_group.append(f_name)
            elif not (field.related and field.related == f'version_id.{f_name}'):
                fields_without_related.append(f_name)
            elif field.readonly != v_field.readonly:
                fields_readonly.append(f_name)
        self.assertFalse(fields_without_group, "Inconsistency between some employee fields and version ones (those employees fields should have the same groups than related one in version")
        self.assertFalse(fields_without_related, "Some employee fields have the same name than the version ones but they are not related")
        self.assertFalse(fields_readonly, "(Readonly) Inconsistency between some employee fields and version ones, the both fields (in version and employee) have to be readonly or editable")

    def test_multi_edit_contract_sync_same_contract(self):
        """
        Test the multi-edit contract sync feature when the targeted versions share the same contract.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31',
        })
        versions = employee.version_id
        versions |= employee.create_version({'date_version': '2020-04-01'})
        versions |= employee.create_version({'date_version': '2020-08-01'})

        versions[:2].contract_date_end = "2020-9-30"

        for version in versions:
            self.assertEqual(version.contract_date_end, date(2020, 9, 30))

    def test_multi_edit_contract_sync_different_contract(self):
        """
        Test the multi-edit contract sync feature when the targeted versions have different contracts.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-5-31',
        })
        versions = employee.version_id
        versions |= employee.create_version({'date_version': '2020-04-01'})
        versions |= employee.create_version({
            'date_version': '2020-08-01',
            'contract_date_start': '2020-08-01',
        })

        with self.assertRaises(ValidationError):
            versions[:2].contract_date_end = "2020-9-30"

    def test_multi_edit_other(self):
        """
        Test the multi-edit when the targeted versions have different contracts
        Different fields than contract_date_start and contract_date_end are changed.
        """
        jobA = self.env['hr.job'].create({'name': "Job A"})
        jobB = self.env['hr.job'].create({'name': "Job B"})

        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-5-31',
            'job_id': jobA.id,
        })
        versions = employee.version_id
        versions |= employee.create_version({'date_version': '2020-04-01'})
        versions |= employee.create_version({
            'date_version': '2020-08-01',
            'contract_date_start': '2020-08-01',
            'job_id': jobA.id,
        })

        versions[1:].job_id = jobB.id

        self.assertEqual(versions[0].job_id.id, jobA.id)
        for version in versions[1:]:
            self.assertEqual(version.job_id.id, jobB.id)

    def test_multi_edit_other_and_contract_date_sync(self):
        """
        Test the multi-edit when the targeted versions have the same contract
        Different contract_dates and other fields are changed.
        """
        jobA = self.env['hr.job'].create({'name': "Job A"})
        jobB = self.env['hr.job'].create({'name': "Job B"})

        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31',
            'job_id': jobA.id,
        })
        versions = employee.version_id
        versions |= employee.create_version({'date_version': '2020-04-01'})
        versions |= employee.create_version({'date_version': '2020-08-01'})

        versions[1:].write({
            "contract_date_end": "2020-9-30",
            "job_id": jobB.id,
        })

        self.assertEqual(versions[0].job_id.id, jobA.id)
        self.assertEqual(versions[0].contract_date_end, date(2020, 9, 30))
        for version in versions[1:]:
            self.assertEqual(version.job_id.id, jobB.id)
            self.assertEqual(version.contract_date_end, date(2020, 9, 30))

    def test_delete_version(self):
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        v1 = employee.version_id
        v2 = employee.create_version({
            'date_version': '2021-01-01',
        })
        v3 = employee.create_version({
            'date_version': '2022-01-01',
        })
        self.assertEqual(employee.current_version_id, v3)

        v3.unlink()
        self.assertEqual(employee.current_version_id, v2)
        v1.unlink()
        self.assertEqual(employee.current_version_id, v2)
        with self.assertRaises(ValidationError):
            v2.unlink()

    def test_multi_edit_multi_employees_no_contract(self):
        """
        Test the multi-edit when there is one version per employee, without contract
        """
        employee_john, employee_rob = self.env['hr.employee'].create([
            {
                'name': 'John Doe',
                'date_version': '2020-01-01',
            },
            {
                'name': 'Rob Carter',
                'date_version': '2020-10-18',
            }
        ])
        versions = (employee_john | employee_rob).version_id
        versions.write({
            'contract_date_start': '2021-10-10'
        })
        self.assertEqual(versions[0].contract_date_start, date(2021, 10, 10))
        self.assertEqual(versions[1].contract_date_start, date(2021, 10, 10))

    def test_multi_edit_multi_employees_mix_contract(self):
        """
        Test the multi-edit when there is one version per employee, some with contract
        """
        employee_john, employee_rob = self.env['hr.employee'].create([
            {
                'name': 'John Doe',
                'date_version': '2020-01-01',
                'contract_date_start': '2020-01-01',
            },
            {
                'name': 'Rob Carter',
                'date_version': '2020-10-18',
            }
        ])
        versions = (employee_john | employee_rob).version_id
        versions.write({
            'contract_date_start': '2021-10-10'
        })
        self.assertEqual(versions[0].contract_date_start, date(2021, 10, 10))
        self.assertEqual(versions[1].contract_date_start, date(2021, 10, 10))

    def test_multi_edit_multi_employees_all_contract(self):
        """
        Test the multi-edit when there is one version per employee, all with different contract
        """
        employee_john, employee_rob = self.env['hr.employee'].create([
            {
                'name': 'John Doe',
                'date_version': '2020-01-01',
                'contract_date_start': '2020-01-01',
            },
            {
                'name': 'Rob Carter',
                'date_version': '2020-10-18',
                'contract_date_start': '2020-10-18',
            }
        ])
        versions = (employee_john | employee_rob).version_id
        versions |= employee_john.create_version({
            'date_version': '2021-08-01',
            'contract_date_start': '2020-01-01',
        })
        versions.write({
            'contract_date_start': '2021-10-10'
        })
        self.assertEqual(versions[0].contract_date_start, date(2021, 10, 10))
        self.assertEqual(versions[1].contract_date_start, date(2021, 10, 10))
        self.assertEqual(versions[2].contract_date_start, date(2021, 10, 10))

    def test_multi_edit_multi_employees_incompatible(self):
        """
        Test the multi-edit when there is one version per employee, one with incompatible dates
        """
        employee_john, employee_rob = self.env['hr.employee'].create([
            {
                'name': 'John Doe',
                'date_version': '2020-01-01',
                'contract_date_start': '2020-01-01',
                'contract_date_end': '2020-10-10'
            },
            {
                'name': 'Rob Carter',
                'date_version': '2020-10-18',
                'contract_date_start': '2020-10-18',
            }
        ])
        versions = (employee_john | employee_rob).version_id
        versions |= employee_john.create_version({
            'date_version': '2021-08-01',
            'contract_date_start': '2021-08-01',
        })
        with self.assertRaises(ValidationError):
            versions.write({
                'contract_date_start': '2021-10-10'
            })

    def test_hr_version_fields_tracking(self):
        tracking_blacklist = {
            "__last_update",
            "active_employee",
            "activity_ids",
            "company_country_id",
            "country_code",
            "create_date",
            "create_uid",
            "currency_id",
            "date_end",
            "date_start",
            "departure_id",
            "display_name",
            "id",
            "is_current",
            "is_future",
            "is_in_contract",
            "is_past",
            "job_title",
            "last_modified_date",
            "last_modified_on",
            "last_modified_uid",
            "member_of_department",
            "message_follower_ids",
            "message_ids",
            "message_partner_ids",
            "rating_ids",
            "template_warning",
            "tz",
            "work_location_name",
            "work_location_type",
            "write_date",
            "write_uid",
        }

        hr_version_model = self.env['hr.version']
        fields_without_tracking = []

        for field_name, field in hr_version_model._fields.items():
            if field_name in tracking_blacklist:
                continue
            if field.compute and not field.inverse:
                continue
            if field.related:
                continue
            if hasattr(field, 'store') and field.store is False:
                continue
            if hasattr(field, 'tracking') and not field.tracking:
                fields_without_tracking.append(field_name)

        self.assertFalse(
            fields_without_tracking,
            f"The following hr.version fields should have tracking=True: {fields_without_tracking}",
        )

    def test_related_fields_on_version_onchange(self):
        """ This test is to ensure that each _onchange method on version has a corresponding _onchange on employee that calls it. """
        version_methods = {method for method in dir(self.env['hr.version']) if method.startswith('_onchange')}
        employee_methods = {method for method in dir(self.env['hr.employee']) if method.startswith('_onchange')}
        not_implemented_onchanges = version_methods - employee_methods
        self.assertFalse(
            not_implemented_onchanges,
            f"""The following _onchange methods on hr.version should have corresponding methods implemented on hr.employee: {not_implemented_onchanges}\n
                You might need to implement methods with the same name on hr.employee and call the corresponding self.version_id._onchange inside"""
        )

    def test_search_on_version_fields(self):
        Department = self.env['hr.department']
        rd_dep = Department.create({
            'name': 'Research and devlopment',
        })
        employee1, employee2 = employees = self.env['hr.employee'].create([
            {
                'contract_date_start': '2020-10-10',
                'wage': 3000,
                'name': 'Employee1',
                'hr_responsible_id': self.res_users_hr_manager.id,
                'department_id': rd_dep.id,
            },
            {
                'contract_date_start': '2022-10-10',
                'wage': 2000,
                'name': 'Employee2',
            },
        ])
        internal_user = mail_new_test_user(
            self.env,
            email='internal_user@example.com',
            login='internal_user',
            name='Internal User',
        )
        self.employee.department_id = rd_dep
        self.employee.user_id = internal_user

        HrEmployeePublic_with_internal_user = self.env['hr.employee.public'].with_user(internal_user)
        with self.assertRaises(AccessError, msg="Internal user should not be able to access to hr.employee model"):
            HrEmployeePublic_with_internal_user.search([
                ('employee_id.contract_date_start', '<', '2022-01-01'),
                ('id', 'in', employees.ids),
            ])
        with self.assertRaises(AccessError, msg="Internal user should not be able to access to hr.employee model"):
            HrEmployeePublic_with_internal_user.search([('employee_id.wage', '=', 2000), ('id', 'in', employees.ids)])
        with self.assertRaises(AccessError, msg="Internal user should not be able to access to hr.employee model"):
            HrEmployeePublic_with_internal_user.search([('employee_id.version_id.wage', '=', 2000), ('id', 'in', employees.ids)])
        self.assertEqual(
            HrEmployeePublic_with_internal_user.search([('name', '=', 'Employee2'), ('id', 'in', employees.ids)]),
            self.env['hr.employee.public'].browse(employee2.id),
        )
        self.assertEqual(
            HrEmployeePublic_with_internal_user.search([('member_of_department', '=', True), ('id', 'in', employees.ids)]),
            self.env['hr.employee.public'].browse(employee1.id),
        )

        HrEmployee_with_office_user = self.env['hr.employee'].with_user(self.res_users_hr_officer)
        self.employee.user_id = self.res_users_hr_officer
        with self.assertRaises(AccessError, msg="HR Officer should not be able to access to 'payroll fields'"):
            HrEmployee_with_office_user.search([('wage', '=', 2000), ('id', 'in', employees.ids)])
        with self.assertRaises(AccessError, msg="HR Officer should not be able to access to 'payroll fields'"):
            HrEmployee_with_office_user.search([('version_id.wage', '=', 2000), ('id', 'in', employees.ids)])
        self.assertEqual(HrEmployee_with_office_user.search([('name', '=', 'Employee1'), ('id', 'in', employees.ids)]), employee1)
        self.assertEqual(HrEmployee_with_office_user.search([('hr_responsible_id', '=', self.res_users_hr_manager.id), ('id', 'in', employees.ids)]), employee1)
        self.assertEqual(HrEmployee_with_office_user.search([('version_id.hr_responsible_id', '=', self.res_users_hr_manager.id), ('id', 'in', employees.ids)]), employee1)
        self.assertEqual(HrEmployee_with_office_user.search([('member_of_department', '=', True), ('id', 'in', employees.ids)]), employee1)

        if payroll_group := self.env.ref('hr_payroll.group_hr_payroll_user', raise_if_not_found=False):
            self.res_users_hr_manager.group_ids += payroll_group
        HrEmployee_with_manager_user = self.env['hr.employee'].with_user(self.res_users_hr_manager)
        self.employee.user_id = self.res_users_hr_manager
        self.assertEqual(HrEmployee_with_manager_user.search([('wage', '=', 2000), ('id', 'in', employees.ids)]), employee2)
        self.assertEqual(HrEmployee_with_manager_user.search([('version_id.wage', '=', 2000), ('id', 'in', employees.ids)]), employee2)
        self.assertEqual(HrEmployee_with_manager_user.search([('hr_responsible_id', '=', self.res_users_hr_manager.id), ('id', 'in', employees.ids)]), employee1)
        self.assertEqual(HrEmployee_with_manager_user.search([('version_id.hr_responsible_id', '=', self.res_users_hr_manager.id), ('id', 'in', employees.ids)]), employee1)
        self.assertEqual(HrEmployee_with_manager_user.search([('member_of_department', '=', True), ('id', 'in', employees.ids)]), employee1)

    def test_archive_or_unassign_all_versions(self):
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        another_employee = self.env['hr.employee'].create({
            'name': 'Jane Doe'
        })
        employee.create_version({
            'date_version': '2021-01-01',
        })
        # make sure there are at least 2 versions
        self.assertEqual(len(employee.version_ids), 2)
        # attempt to archive all versions
        with self.assertRaises(ValidationError):
            employee.version_ids.action_archive()
        # attempt to reassign all versions
        with self.assertRaises(ValidationError):
            employee.version_ids.write({"employee_id": another_employee.id})

    def test_unlink_version_except_one(self):
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        version = employee.create_version({
            'date_version': '2021-01-01',
        })
        self.assertEqual(len(employee.version_ids), 2)
        version.unlink()
        self.assertEqual(len(employee.version_ids), 1)

    def test_unlink_employee_unlinks_versions(self):
        """Deleting an employee deletes its versions: no orphan version is left, as it
        would be taken for a contract template."""
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        employee.create_version({
            'date_version': '2021-01-01',
        })
        versions = employee.version_ids
        self.assertEqual(len(versions), 2)
        employee.unlink()
        self.env.flush_all()
        self.assertFalse(versions.exists())
        templates = self.env['hr.version'].search([('employee_id', '=', False)])
        self.assertFalse(templates & versions)

    def test_create_employee_with_contract_template(self):
        """The values of a contract template given at the employee creation are applied
        to its first version, explicit values having priority."""
        job = self.env['hr.job'].create({'name': 'Template Job'})
        template = self.env['hr.version'].create({
            'name': 'Template',
            'job_id': job.id,
            'wage': 2500,
        })
        employee, employee_explicit_wage = self.env['hr.employee'].create([{
            'name': 'John Doe',
            'contract_template_id': template.id,
        }, {
            'name': 'Jane Doe',
            'contract_template_id': template.id,
            'wage': 3000,
        }])
        self.assertEqual(employee.job_id, job)
        self.assertEqual(employee.version_id.wage, 2500)
        self.assertEqual(employee_explicit_wage.job_id, job)
        self.assertEqual(employee_explicit_wage.version_id.wage, 3000)

    def test_first_contract_date_on_create(self):
        employee = self.env['hr.employee'].create({
            'name': 'Youssef Ahmed',
            'date_version': '2026-01-01',
            'contract_date_start': '2026-01-01',
        })

        self.assertEqual(employee.first_contract_date, date(2026, 1, 1), "First contract date should be 2026-01-01 when creating an employee with a single contract.")

    def test_first_contract_date_with_new_version(self):
        employee = self.env['hr.employee'].create({
            'name': 'Youssef Ahmed',
            'date_version': '2026-01-01',
            'contract_date_start': '2026-01-01',
        })

        employee.create_version({
            'date_version': '2026-02-01',
        })

        self.assertEqual(employee.first_contract_date, date(2026, 1, 1))

    def test_first_contract_date_with_new_contract(self):
        employee = self.env['hr.employee'].create({
            'name': 'Youssef Ahmed',
            'date_version': '2026-01-01',
            'contract_date_start': '2026-01-01',
            'contract_date_end': '2026-01-31',
        })

        employee.create_version({
            'date_version': '2026-02-01',
            'contract_date_start': '2026-02-01',
            'contract_date_end': '2026-02-28',
        })

        employee.create_version({
            'date_version': '2026-03-01',
            'contract_date_start': '2026-03-01',
        })

        self.assertEqual(employee.first_contract_date, date(2026, 1, 1))

    def test_first_contract_date_with_unlink_versions(self):
        employee = self.env['hr.employee'].create({
            'name': 'Youssef Ahmed',
        })

        version_1 = employee.create_version({
            'date_version': '2026-01-01',
            'contract_date_start': '2026-01-01',
            'contract_date_end': '2026-01-31',
        })
        employee.create_version({
            'date_version': '2026-02-01',
            'contract_date_start': '2026-02-01',
        })

        self.assertEqual(employee.first_contract_date, date(2026, 1, 1))

        version_1.unlink()

        self.assertEqual(employee.first_contract_date, date(2026, 2, 1))

    def test_version_date_start_end_search(self):
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2026-01-01',
        })
        employee.write({'contract_date_start': '2026-01-01', 'contract_date_end': '2026-12-31'})
        v1 = employee.version_id
        v2 = employee.create_version({
            'date_version': '2026-06-01',
        })
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_start', '>', '2026-02-01')])
        self.assertEqual(versions, v2)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_start', '<', '2026-02-01')])
        self.assertEqual(versions, v1)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', '<', '2026-06-01')])
        self.assertEqual(versions, v1)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', '>', '2026-06-01')])
        self.assertEqual(versions, v2)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', '=', '2026-05-31')])
        self.assertEqual(versions, v1)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', '=', False)])
        self.assertFalse(versions)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', '!=', False)])
        self.assertEqual(versions, v1 | v2)
        employee.contract_date_end = False
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', '=', False)])
        self.assertEqual(versions, v2)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', 'in', [False, '2026-05-31'])])
        self.assertEqual(versions, v1 | v2)
        # Contract templates are not chained together
        template_1, template_2 = self.env['hr.version'].create([
            {'name': 'Template 1', 'date_version': '2026-01-01'},
            {'name': 'Template 2', 'date_version': '2026-02-01'},
        ])
        versions = self.env['hr.version'].search([('id', 'in', (template_1 | template_2).ids), ('date_end', '=', False)])
        self.assertEqual(versions, template_1 | template_2)

    def test_multi_version_changes_hr_officer(self):
        # HR officer who edits the old version must get the summary of the changes to apply to the next versions (without access error)
        job_developer, job_manager = self.env['hr.job'].create([{'name': 'Developer'}, {'name': 'Manager'}])
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'job_id': job_developer.id,
            'job_title': 'Old Title',
        })

        changes = employee.with_user(self.res_users_hr_officer).get_multi_version_changes({
            'job_id': job_manager.id,
            'job_title': 'New Title',
        })
        self.assertEqual(changes, [
            {'label': '(Job)', 'values': ('Developer', 'Manager')},
            {'label': '(Job Title)', 'values': ('Old Title', 'New Title')},
        ])

    def test_multi_version_changes_untrackable_field(self):
        """A changed html field is listed as changed, without old and new values."""
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'job_title': 'Old Title',
        })

        # Tracking cannot format html (nor json, like the analytic distribution):
        # the field is only flagged as changed, the other fields keep their values
        changes = employee.get_multi_version_changes({
            'job_title': 'New Title',
            'departure_description': '<p>New description</p>',
        })
        self.assertEqual(changes, [
            {'label': '(Job Title)', 'values': ('Old Title', 'New Title')},
            {'label': '(Additional Information)', 'values': False},
        ])

    def test_multi_version_changes_many2many(self):
        """A many2many change shows the records before and after the form's commands."""
        country = self.env['res.country'].create({'name': 'Testland', 'code': 'XT'})
        state_a = self.env['res.country.state'].create({'name': 'State A', 'code': 'A', 'country_id': country.id})
        self.env['res.country.state'].create({'name': 'State B', 'code': 'B', 'country_id': country.id})
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'private_country_id': country.id,
        })

        # The allowed states are the states of the private country, A and B.
        # The form sends a command to remove A, so only B is left
        changes = employee.get_multi_version_changes({
            'allowed_country_state_ids': [Command.unlink(state_a.id)],
        })
        self.assertEqual(changes, [
            {'label': '(Allowed Country State)', 'values': ('State A (XT), State B (XT)', 'State B (XT)')},
        ])

    def test_multi_version_changes_archived_or_other_company(self):
        """The names of archived records and of records of a company that is not selected are shown."""
        other_company = self.env['res.company'].create({'name': 'Other Company'})
        sales, support = self.env['hr.department'].create([
            {'name': 'Sales', 'company_id': other_company.id},
            {'name': 'Support', 'company_id': other_company.id},
        ])
        archived_job = self.env['hr.job'].create({'name': 'Archived Job', 'active': False})
        employee = self.env['hr.employee'].create({'name': 'John Doe', 'department_id': sales.id})
        self.env.invalidate_all()

        changes = employee.with_user(self.res_users_hr_officer).get_multi_version_changes({
            'department_id': support.id,
            'job_id': archived_job.id,
        })
        self.assertEqual(changes, [
            {'label': '(Department)', 'values': ('Sales', 'Support')},
            {'label': '(Job)', 'values': ('None', 'Archived Job')},
        ])

    def test_change_all_ignores_unchanged_fields(self):
        """A field set back to its old value is not in the dialog, and not copied to the next versions."""
        belgium, france = self.env.ref('base.be'), self.env.ref('base.fr')
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2026-01-01',
            'job_title': 'Developer',
            'country_id': belgium.id,
            'passport_expiration_date': '2030-01-01',
            'distance_home_work': 10,
        })
        version_1 = employee.version_id
        version_2 = employee.create_version({'date_version': '2026-04-01'})
        version_2.write({
            'job_title': 'Manager',
            'country_id': france.id,
            'passport_expiration_date': '2035-01-01',
        })

        # the form sends all the fields the user touched, even if only the distance has a new value
        employee_form = employee.with_context(version_id=version_1.id)
        changes = {
            'job_title': 'Developer',
            'country_id': belgium.id,
            'passport_expiration_date': '2030-01-01',
            'passport_id': False,
            'distance_home_work': 20,
        }
        self.assertEqual(
            employee_form.get_multi_version_changes(changes),
            [{'label': '(Home-Work Distance)', 'values': ('10', '20')}],
        )
        employee_form.with_context(
            multi_update_version_ids=(version_1 + version_2).ids,
            multi_update_field_names=list(changes),
        ).web_save(changes, {})
        self.assertRecordValues(version_1 + version_2, [
            {'job_title': 'Developer', 'country_id': belgium.id, 'distance_home_work': 20},
            {'job_title': 'Manager', 'country_id': france.id, 'distance_home_work': 20},
        ])
        self.assertEqual(version_2.passport_expiration_date, date(2035, 1, 1))

    def test_change_all_only_if_save_succeeds(self):
        """The next versions are only changed by "Change all" if the edited version can be saved."""
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2026-01-01',
            'job_title': 'Old Title',
        })
        version_2 = employee.create_version({'date_version': '2026-04-01'})
        version_3 = employee.create_version({'date_version': '2026-07-01'})
        versions = employee.version_ids
        # the user edits version 2 in the form and clicks on "Change all"
        form_employee = employee.with_user(self.res_users_hr_officer).with_context(
            version_id=version_2.id,
            multi_update_version_ids=(version_2 + version_3).ids,
            multi_update_field_names=['job_title'],
        )

        # a PIN can only contain digits: the save is refused
        with self.assertRaises(ValidationError):
            form_employee.web_save({'job_title': 'New Title', 'pin': 'abc'}, {})
        self.assertEqual(versions.mapped('job_title'), ['Old Title', 'Old Title', 'Old Title'])

        form_employee.web_save({'job_title': 'New Title', 'pin': '1234'}, {})
        self.assertEqual(versions.mapped('job_title'), ['Old Title', 'New Title', 'New Title'])

    def test_change_all_returns_values_after_saving_all_versions(self):
        """After "Change all", the form gets values read once all the versions are saved."""
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2026-01-01',
            'job_title': 'Old Title',
        })
        version_1 = employee.version_id
        version_2 = employee.create_version({'date_version': '2026-04-01'})

        [form_values] = employee.with_context(
            version_id=version_1.id,
            multi_update_version_ids=(version_1 + version_2).ids,
            multi_update_field_names=['job_title'],
        ).web_save({'job_title': 'New Title'}, {'version_ids': {'fields': {'job_title': {}}}})
        self.assertEqual(form_values['version_ids'], [
            {'id': version_1.id, 'job_title': 'New Title'},
            {'id': version_2.id, 'job_title': 'New Title'},
        ])

    def test_version_id_context_multi_employees(self):
        """The ``version_id`` context key applies to its employee in a multi-employee recordset."""
        employee_a, employee_b = self.env['hr.employee'].create([
            {'name': 'Employee A', 'date_version': '2020-01-01'},
            {'name': 'Employee B', 'date_version': '2020-01-01'},
        ])
        current_version_a = employee_a.version_id
        old_version_a = employee_a.create_version({'date_version': '2019-01-01'})
        self.assertEqual(employee_a.version_id, current_version_a)

        employees = (employee_a | employee_b).with_context(version_id=old_version_a.id)
        self.assertEqual(employees[0].version_id, old_version_a)
        self.assertEqual(employees[1].version_id, employee_b.current_version_id)
        self.assertEqual(employees[0].with_context(version_id=old_version_a.id).version_id, old_version_a)

    def test_date_versions_date_version_before_contract_start(self):
        """
        The first version starts (date_version) before its contract, and the next version starts
        on the contract start date: the first version must end the day before the next one,
        instead of staying open and overlapping it.
        """
        employee = self.env['hr.employee'].create({
            'name': 'Version Before Contract',
            'work_location_id': self.work_location.id,
            'contract_date_start': date(2024, 1, 1),
            'contract_date_end': False,
        })
        version_1 = employee.version_id
        version_1.date_version = date(2022, 1, 1)
        version_1.flush_recordset()
        version_2 = employee.create_version({
            'date_version': date(2024, 1, 1),
            'contract_date_start': date(2024, 1, 1),
            'contract_date_end': False,
        })

        self.assertEqual(version_1.date_start, date(2024, 1, 1))
        self.assertEqual(version_1.date_end, date(2023, 12, 31))
        self.assertEqual(version_2.date_start, date(2024, 1, 1))
        self.assertFalse(version_2.date_end)

    def test_work_address_follows_work_location(self):
        """The work address of a version is the address of its work location (the company's address without one)."""
        company_address = self.env.company.partner_id
        other_address = self.env['res.partner'].create({'name': 'Second site', 'parent_id': company_address.id})
        other_location = self.env['hr.work.location'].create({
            'name': 'Second site',
            'address_id': other_address.id,
            'location_type': 'office',
        })
        employee = self.env['hr.employee'].create({'name': 'Site worker', 'work_location_id': other_location.id})
        self.assertEqual(employee.version_id.address_id, other_address)

        employee.version_id.work_location_id = self.work_location
        self.assertEqual(employee.version_id.address_id, self.work_location.address_id)

        previous_address = self.work_location.address_id
        third_address = self.env['res.partner'].create({'name': 'Third site', 'parent_id': company_address.id})
        self.work_location.address_id = third_address
        # the versions keep their work address: a site moving is a new version from the date of the move
        self.assertEqual(employee.version_id.address_id, previous_address)
        employee.version_id.work_location_id = other_location
        employee.version_id.work_location_id = self.work_location
        self.assertEqual(employee.version_id.address_id, third_address)

        # without a work location, the hidden work address does not keep the one of the former work location
        employee.version_id.work_location_id = False
        self.assertEqual(employee.version_id.address_id.commercial_partner_id, company_address)
        no_location = self.env['hr.employee'].create({'name': 'No location'})
        self.assertEqual(no_location.version_id.address_id.commercial_partner_id, company_address)

    @freeze_time('2026-03-01')
    def test_is_current_after_a_new_version(self):
        """ A version read as current is no longer current once a later version starts before today, even when
        its state was read (e.g. by the tracking of a write) before the new version was created. """
        employee = self.env['hr.employee'].create({'name': 'Moved', 'date_version': date(2026, 1, 1)})
        first_version = employee.version_id
        self.assertTrue(first_version.is_current)
        second_version = employee.create_version({'date_version': date(2026, 2, 1)})
        self.assertFalse(first_version.is_current)
        self.assertTrue(first_version.is_past)
        self.assertTrue(second_version.is_current)
        self.assertEqual(employee.current_version_id, second_version)
