# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime
from psycopg2.errors import CheckViolation

from odoo.tests import tagged
from odoo.tests.common import freeze_time
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import mute_logger

from odoo.addons.hr.models.hr_version import format_date_abbr
from odoo.addons.hr.tests.common import TestHrCommon
from odoo.addons.mail.tests.common import MailCase, mail_new_test_user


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

        # A new contract cannot start before the first version carrying it
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31'
        })

        with self.assertRaises(ValidationError):
            employee.create_version({
                'date_version': '2022-01-01',
                'contract_date_start': '2021-01-01',
                'contract_date_end': '2022-12-31'
            })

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

    def test_contract_start_before_version_date(self):
        """
        Adding a contract start date earlier than the date of the first version
        carrying it is refused, from hr.version as well as from hr.employee.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        v1 = employee.version_id
        v2 = employee.create_version({'date_version': '2020-09-01'})
        self.assertFalse(v2.contract_date_start)

        with self.assertRaises(ValidationError):
            v2.contract_date_start = '2020-08-01'

        with self.assertRaises(ValidationError):
            v2.with_context(multi_update_version_ids=v2.ids).write({'contract_date_start': '2020-08-01'})

        with self.assertRaises(ValidationError):
            employee.contract_date_start = '2020-08-01'

        with self.assertRaises(ValidationError):
            employee.create_version({
                'date_version': '2020-10-01',
                'contract_date_start': '2020-09-15',
            })

        v2.contract_date_start = '2020-09-01'
        self.assertEqual(v2.contract_date_start, date(2020, 9, 1))
        self.assertFalse(v1.contract_date_start)

        v3 = employee.create_version({'date_version': '2020-11-01'})
        self.assertEqual(v3.contract_date_start, date(2020, 9, 1))

    def test_contract_start_before_version_date_single_version(self):
        """
        With a single version, the version date follows the contract start date.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-09-01',
        })
        employee.version_id.contract_date_start = '2020-08-01'
        self.assertEqual(employee.version_id.date_version, date(2020, 8, 1))

    def test_contract_start_with_version_date_same_write(self):
        """
        Moving the version date and the contract start date earlier in the same
        write is allowed: the contract start is checked against the new version date.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2025-01-01',
            'contract_date_start': '2025-01-01',
            'contract_date_end': '2025-03-31',
        })
        version = employee.create_version({
            'date_version': '2025-07-01',
            'contract_date_start': '2025-07-01',
            'contract_date_end': '2025-09-30',
        })
        version.write({
            'date_version': '2025-05-01',
            'contract_date_start': '2025-05-01',
            'contract_date_end': '2025-09-30',
        })
        self.assertEqual(version.date_version, date(2025, 5, 1))
        self.assertEqual(version.contract_date_start, date(2025, 5, 1))

        with self.assertRaises(ValidationError):
            version.write({
                'date_version': '2025-06-01',
                'contract_date_start': '2025-04-01',
            })

        # moving both dates later in the same write is allowed as well
        version.write({
            'date_version': '2025-06-01',
            'contract_date_start': '2025-06-01',
        })
        self.assertEqual(version.date_version, date(2025, 6, 1))
        self.assertEqual(version.contract_date_start, date(2025, 6, 1))

    def test_contract_start_in_version_employee_create(self):
        """
        When an employee is created with a contract, the date of its version is
        synchronized with the contract start.
        """
        employee, employee_no_date, employee_before = self.env['hr.employee'].create([
            {
                'name': 'John Doe',
                'date_version': '2020-09-01',
                'contract_date_start': '2020-08-01',
            },
            {
                'name': 'Jane Doe',
                'contract_date_start': '2020-08-01',
            },
            {
                'name': 'Before Doe',
                'date_version': '2020-01-01',
                'contract_date_start': '2020-08-01',
            },
        ])
        self.assertEqual(employee.version_id.date_version, date(2020, 8, 1))
        self.assertEqual(employee_no_date.version_id.date_version, date(2020, 8, 1))
        self.assertEqual(employee_before.version_id.date_version, date(2020, 8, 1))

    def test_contract_start_in_version_move_version_date(self):
        """
        The version date of the first version of a contract cannot be moved
        after the contract start.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        version = employee.create_version({
            'date_version': '2020-09-01',
            'contract_date_start': '2020-09-01',
        })
        error = "You cannot set this effective date"
        with self.assertRaisesRegex(ValidationError, error):
            version.date_version = '2020-10-01'
        # same with a single version, also from the employee
        single_employee = self.env['hr.employee'].create({
            'name': 'Jane Doe',
            'date_version': '2020-09-01',
            'contract_date_start': '2020-09-01',
        })
        with self.assertRaisesRegex(ValidationError, error):
            single_employee.version_id.date_version = '2020-10-01'
        with self.assertRaisesRegex(ValidationError, error):
            single_employee.date_version = '2020-10-01'
        # moving it earlier is fine
        version.date_version = '2020-08-01'
        self.assertEqual(version.date_version, date(2020, 8, 1))

    def test_contract_start_in_version_of_another_contract(self):
        """
        The contract cannot start on a day covered by a version without that
        contract, even if an earlier version carries the contract.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        v1 = employee.version_id
        employee.create_version({'date_version': '2020-02-01'})
        employee.create_version({'date_version': '2020-06-01'})
        # on Mar 1, the Feb 1 version (without contract) is in effect
        with self.assertRaises(ValidationError):
            v1.contract_date_start = '2020-03-01'
        # on Jan 15, the Jan 1 version is in effect
        v1.contract_date_start = '2020-01-15'
        self.assertEqual(v1.contract_date_start, date(2020, 1, 15))

    def test_contract_start_in_version_archive_unlink_reassign(self):
        """
        Archiving, deleting or reassigning the first version of a contract is
        refused when the contract start is no longer covered by its versions.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        other_employee = self.env['hr.employee'].create({
            'name': 'Jane Doe',
            'date_version': '2019-01-01',
        })
        v_contract = employee.create_version({
            'date_version': '2020-09-01',
            'contract_date_start': '2020-09-01',
        })
        employee.create_version({'date_version': '2020-11-01'})
        self.assertEqual(employee.version_ids[-1].contract_date_start, date(2020, 9, 1))

        error = "You cannot archive, delete or reassign this version of a contract"
        with self.assertRaisesRegex(ValidationError, error):
            v_contract.action_archive()
        with self.assertRaisesRegex(ValidationError, error):
            v_contract.unlink()
        with self.assertRaisesRegex(ValidationError, error):
            v_contract.employee_id = other_employee

    def test_contract_start_in_version_multiple_versions_same_contract(self):
        """
        When a contract has several versions, only its earliest version has to
        cover the contract start: the later versions of the same contract can be
        added, moved, archived or deleted freely.

            A: Jan 1 → no contract
            B: Sep 1 → contract Sep 1  ← earliest version: must cover Sep 1
            C: Nov 1 → contract Sep 1  ← free
            D: Jan 1 → contract Sep 1  ← free
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        v_b = employee.create_version({
            'date_version': '2020-09-01',
            'contract_date_start': '2020-09-01',
        })
        v_c = employee.create_version({'date_version': '2020-11-01'})
        v_d = employee.create_version({'date_version': '2021-01-01'})
        self.assertEqual(v_c.contract_date_start, date(2020, 9, 1))
        self.assertEqual(v_d.contract_date_start, date(2020, 9, 1))

        # the later versions of the contract are free
        v_e = employee.create_version({'date_version': '2020-12-01'})
        self.assertEqual(v_e.contract_date_start, date(2020, 9, 1))
        v_c.date_version = '2020-10-01'
        self.assertEqual(v_c.date_version, date(2020, 10, 1))
        v_d.action_archive()
        self.assertFalse(v_d.active)
        v_e.unlink()
        self.assertFalse(v_e.exists())

        # the earliest version may start before the contract: it is in effect on Sep 1
        v_b.date_version = '2020-08-15'
        self.assertEqual(v_b.date_version, date(2020, 8, 15))

        # but it cannot start after the contract, nor be removed
        with self.assertRaises(ValidationError):
            v_b.date_version = '2020-09-15'
        with self.assertRaises(ValidationError):
            v_b.action_archive()
        with self.assertRaises(ValidationError):
            v_b.unlink()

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

    def test_create_version_in_sudo(self):
        employee = self.employee.with_user(self.res_users_hr_officer).sudo()
        version = employee.create_version({'date_version': '2021-01-01', 'wage': 3000})
        self.assertEqual(version.wage, 3000, "A version created in sudo is written in sudo, whoever the user is")
        self.assertTrue(version.env.su)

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
            'private_city': 'Old City',
        })

        changes = employee.with_user(self.res_users_hr_officer).get_multi_version_changes({
            'job_id': job_manager.id,
            'private_city': 'New City',
        })
        self.assertEqual(changes, {
            'job_id': ('Developer', 'Manager'),
            'private_city': ('Old City', 'New City'),
        })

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

    def test_manager_is_versioned(self):
        manager_1, manager_2, employee = self.env['hr.employee'].create([
            {'name': 'Manager 1'},
            {'name': 'Manager 2'},
            {'name': 'Employee'},
        ])
        employee.write({'date_version': '2020-01-01', 'parent_id': manager_1.id})
        old_version = employee.version_id
        new_version = old_version.copy({'employee_id': employee.id, 'date_version': '2021-01-01', 'parent_id': manager_2.id})

        self.assertEqual(old_version.parent_id, manager_1)
        self.assertEqual(new_version.parent_id, manager_2)
        self.assertEqual(employee.parent_id, manager_2, "The current version drives the employee's manager")
        self.assertEqual(manager_2.child_ids, employee)
        self.assertEqual(manager_2.child_count, 1)
        self.assertFalse(manager_1.child_ids)

    @freeze_time('2026-06-01')
    def test_archive_manager_keeps_past_versions(self):
        manager = self.env['hr.employee'].create({'name': 'Manager'})
        employee = self.env['hr.employee'].create({
            'name': 'Employee', 'parent_id': manager.id, 'date_version': '2020-01-01',
        })
        past_version = employee.version_id
        current_version = past_version.copy({'employee_id': employee.id, 'date_version': '2026-01-01'})
        future_version = past_version.copy({'employee_id': employee.id, 'date_version': '2030-01-01'})
        self.assertEqual(employee.current_version_id, current_version)
        self.assertEqual((past_version | current_version | future_version).parent_id, manager)

        manager.action_archive()
        self.assertEqual(past_version.parent_id, manager, "Past versions keep their manager history")
        self.assertFalse((current_version | future_version).parent_id)

    def test_child_ids_cache_invalidation(self):
        manager_1, manager_2 = self.env['hr.employee'].create([{'name': 'Manager 1'}, {'name': 'Manager 2'}])
        employee = self.env['hr.employee'].create({
            'name': 'Employee', 'parent_id': manager_1.id, 'date_version': '2020-01-01',
        })
        self.assertEqual(manager_1.child_ids, employee)
        self.assertEqual(manager_1.child_count, 1)

        # Change of manager on the version
        employee.version_id.parent_id = manager_2
        self.assertFalse(manager_1.child_ids)
        self.assertEqual(manager_1.child_count, 0)
        self.assertEqual(manager_2.child_ids, employee)
        self.assertEqual(manager_2.child_count, 1)

        # Archiving and unarchiving the subordinate
        employee.action_archive()
        self.assertFalse(manager_2.child_ids)
        employee.action_unarchive()
        self.assertEqual(manager_2.child_ids, employee)

        # A new current version with another manager, then its removal
        new_version = employee.version_id.copy({
            'employee_id': employee.id, 'date_version': '2021-01-01', 'parent_id': manager_1.id,
        })
        self.assertEqual(employee.current_version_id, new_version)
        self.assertEqual(manager_1.child_ids, employee)
        self.assertFalse(manager_2.child_ids)
        new_version.unlink()
        self.assertFalse(manager_1.child_ids)
        self.assertEqual(manager_2.child_ids, employee)

    def test_version_child_ids(self):
        """Every version of a manager shows the employees whose current version has this manager."""
        manager, other_manager = self.env['hr.employee'].create([{'name': 'Manager'}, {'name': 'Other Manager'}])
        manager.date_version = '2020-01-01'
        old_manager_version = manager.version_id
        new_manager_version = old_manager_version.copy({'employee_id': manager.id, 'date_version': '2021-01-01'})
        employee = self.env['hr.employee'].create({'name': 'Employee', 'parent_id': manager.id, 'date_version': '2020-01-01'})

        self.assertEqual(old_manager_version.child_ids, employee)
        self.assertEqual(new_manager_version.child_ids, employee)
        self.assertEqual(manager.with_context(version_id=old_manager_version.id).child_ids, employee)
        self.assertFalse(other_manager.version_id.child_ids)

        # only the current version of the subordinate counts
        employee.version_id.copy({'employee_id': employee.id, 'date_version': '2021-01-01', 'parent_id': other_manager.id})
        self.assertFalse(new_manager_version.child_ids)
        self.assertEqual(other_manager.version_id.child_ids, employee)

        # only active subordinates, as on the employee
        employee.action_archive()
        self.assertFalse(other_manager.version_id.child_ids)
        employee.action_unarchive()
        self.assertEqual(other_manager.version_id.child_ids, employee)

        # new records (onchange, form) get a value too
        self.assertEqual(self.env['hr.version'].new({'employee_id': other_manager.id}).child_ids._origin, employee)
        new_employee = self.env['hr.employee'].new({'name': 'New Employee'})
        self.assertFalse(new_employee.child_ids)
        self.assertFalse(new_employee.version_id.child_ids)
        self.assertEqual(self.env['hr.employee'].new(origin=other_manager).version_id.child_ids._origin, employee)

    def test_search_child_ids(self):
        manager, employee, no_manager = self.env['hr.employee'].create([
            {'name': 'Manager'}, {'name': 'Employee'}, {'name': 'No Manager'},
        ])
        employee.parent_id = manager
        all_employees = manager | employee | no_manager
        Version = self.env['hr.version']

        self.assertEqual(self.env['hr.employee'].search([('child_ids', 'in', employee.ids)]), manager)
        self.assertEqual(Version.search([('child_ids', 'in', employee.ids)]), manager.version_ids)
        any_domain = [('child_ids', 'any', [('name', '=', 'Employee')])]
        self.assertEqual(self.env['hr.employee'].search(any_domain), manager)
        self.assertEqual(Version.search(any_domain), manager.version_ids)
        no_child_domain = [('child_ids', '=', False), ('id', 'in', all_employees.ids)]
        self.assertEqual(self.env['hr.employee'].search(no_child_domain), employee | no_manager)
        self.assertEqual(
            Version.search([('child_ids', '=', False), ('employee_id', 'in', all_employees.ids)]),
            (employee | no_manager).version_ids,
        )
        self.assertEqual(
            Version.search([('child_ids', 'not in', employee.ids), ('employee_id', 'in', all_employees.ids)]),
            (employee | no_manager).version_ids,
        )

        # an archived subordinate is not a direct subordinate anymore
        employee.action_archive()
        self.assertFalse(Version.search([('child_ids', 'in', employee.ids)]))
        self.assertEqual(
            Version.search([('child_ids', '=', False), ('employee_id', 'in', all_employees.ids)]),
            Version.search([('employee_id', 'in', all_employees.ids)]),
        )

    def test_version_child_ids_batched(self):
        Employee = self.env['hr.employee']

        def count_queries(nb_managers):
            managers = Employee.create([{'name': f'Manager {i}'} for i in range(nb_managers)])
            Employee.create([{'name': f'Employee {i}', 'parent_id': manager.id} for i, manager in enumerate(managers)])
            versions = managers.version_id
            self.env.invalidate_all()
            queries_before = self.env.cr.sql_log_count
            self.assertEqual(len(versions.child_ids), nb_managers)
            return self.env.cr.sql_log_count - queries_before

        self.assertEqual(count_queries(3), count_queries(30), "child_ids of versions is computed in batch")

    def test_department_manager_updates_current_and_future_versions(self):
        manager, new_manager, other_manager = self.env['hr.employee'].create([
            {'name': 'Manager'}, {'name': 'New Manager'}, {'name': 'Other Manager'},
        ])
        department = self.env['hr.department'].create({'name': 'Dept', 'manager_id': manager.id})
        employee = self.env['hr.employee'].create({
            'name': 'Employee', 'department_id': department.id, 'parent_id': manager.id, 'date_version': '2020-01-01',
        })
        past_version = employee.version_id
        current_version = past_version.copy({'employee_id': employee.id, 'date_version': '2021-01-01'})
        future_version = current_version.copy({'employee_id': employee.id, 'date_version': '2099-01-01'})
        other_future_version = current_version.copy({
            'employee_id': employee.id, 'date_version': '2100-01-01', 'parent_id': other_manager.id,
        })
        self.assertEqual(employee.current_version_id, current_version)
        department.manager_id = new_manager
        self.assertEqual(employee.parent_id, new_manager)
        self.assertEqual(current_version.parent_id, new_manager, "The current version is updated")
        self.assertEqual(future_version.parent_id, new_manager, "The future versions with the previous manager follow")
        self.assertEqual(other_future_version.parent_id, other_manager, "A future version with another manager is kept")
        self.assertEqual(past_version.parent_id, manager, "The past versions keep the history")

    def test_coach_is_versioned(self):
        manager, coach = self.env['hr.employee'].create([{'name': 'Manager'}, {'name': 'Coach'}])
        employee = self.env['hr.employee'].create({
            'name': 'Employee', 'parent_id': manager.id, 'date_version': '2020-01-01',
        })
        old_version = employee.version_id
        self.assertEqual(old_version.coach_id, manager, "The coach defaults to the manager")

        new_version = employee.create_version({'date_version': '2021-01-01', 'coach_id': coach.id})
        self.assertEqual(old_version.coach_id, manager)
        self.assertEqual(new_version.coach_id, coach)
        self.assertEqual(employee.coach_id, coach, "The current version drives the employee's coach")
        self.assertEqual(employee.with_context(version_id=old_version.id).coach_id, manager)

    @freeze_time('2026-06-01')
    def test_archive_coach_keeps_past_versions(self):
        coach = self.env['hr.employee'].create({'name': 'Coach'})
        employee = self.env['hr.employee'].create({
            'name': 'Employee', 'coach_id': coach.id, 'date_version': '2020-01-01',
        })
        past_version = employee.version_id
        current_version = employee.create_version({'date_version': '2026-01-01'})
        future_version = employee.create_version({'date_version': '2030-01-01'})
        self.assertEqual((past_version | current_version | future_version).coach_id, coach)

        coach.action_archive()
        self.assertEqual(past_version.coach_id, coach, "Past versions keep their coach history")
        self.assertFalse((current_version | future_version).coach_id)


@tagged('post_install', '-at_install')
class TestHrVersionTracking(TestHrCommon, MailCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # tracking assertions need a lang to format the values
        cls.env = cls.env(context={**cls.env.context, 'lang': 'en_US'})

    def _get_employee_msgs(self, func):
        """ Call func and return the messages it logged on employees. """
        self.flush_tracking()
        with self.mock_mail_app():
            func()
            self.flush_tracking()
        return self._new_msgs.filtered(lambda m: m.model == 'hr.employee')

    def _write_and_get_employee_msgs(self, records, vals):
        """ Write vals on records and return the messages logged on employees. """
        return self._get_employee_msgs(lambda: records.write(vals))

    def _assert_employee_logs(self, msgs, expected):
        """ Check msgs are exactly the expected (employee, first version, last version,
        trackings) logs, trackings being given in the `assertTracking` format. """
        self.assertEqual(len(msgs), len(expected))
        for employee, first_version, last_version, trackings in expected:
            label = self.env['hr.version']._get_version_update_log_message(first_version, last_version)
            msg = msgs.filtered(lambda m: m.res_id == employee.id and label in m.body)
            self.assertEqual(len(msg), 1, f"Expected a single message labelled {label} on {employee.name}")
            self.assertTracking(msg, trackings, strict=True)

    def test_version_tracked_on_creation(self):
        """ The creation of a version is logged on the employee with its differences
        with the previous version. """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'private_city': 'A',
        })
        msg = self._get_employee_msgs(lambda: self.env['hr.version'].create({
            'employee_id': employee.id,
            'date_version': '2020-11-01',
            'private_city': 'B',
        }))
        self.assertEqual(len(msg), 1)
        self.assertIn(f"New employee record created at {format_date_abbr(self.env, date(2020, 11, 1))}", msg.body)
        self.assertTracking(msg, [('private_city', 'char', 'A', 'B')], strict=True)

    def test_version_write_tracking_intervals(self):
        """ One message per interval of written versions with contiguous periods, showing
        the changes of the first version of the interval. """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-03-31',
            'private_city': 'A',
        })
        v1 = employee.version_id
        # New contract starting the day after the first one ends: contiguous with v1
        v2 = employee.create_version({
            'date_version': '2020-04-01',
            'contract_date_start': '2020-04-01',
            'contract_date_end': '2020-08-31',
            'private_city': 'B',
        })
        v3 = employee.create_version({'date_version': '2020-06-01'})
        # New contract after a gap: not contiguous with v3
        v4 = employee.create_version({
            'date_version': '2020-10-01',
            'contract_date_start': '2020-10-01',
            'contract_date_end': False,
        })
        other_employee = self.env['hr.employee'].create({'name': 'Jane Doe', 'private_city': 'Other'})

        # Contiguous versions of different contracts: one message with v1's changes only
        self._assert_employee_logs(self._write_and_get_employee_msgs(v1 | v2, {'private_city': 'X'}), [
            (employee, v1, v2, [('private_city', 'char', 'A', 'X')]),
        ])

        # v1/v3 split by the unwritten v2, v3/v4 by the gap between contracts
        other_version = other_employee.version_id
        self._assert_employee_logs(self._write_and_get_employee_msgs(v1 | v3 | v4 | other_version, {'private_city': 'C'}), [
            (employee, v1, v1, [('private_city', 'char', 'X', 'C')]),
            (employee, v3, v3, [('private_city', 'char', 'B', 'C')]),
            (employee, v4, v4, [('private_city', 'char', 'B', 'C')]),
            (other_employee, other_version, other_version, [('private_city', 'char', 'Other', 'C')]),
        ])

    def test_version_write_tracking_skipped(self):
        """ No employee message for templates or when skipped, and no duplicate when
        writing from the employee. """
        employee = self.env['hr.employee'].create({'name': 'John Doe', 'private_city': 'A'})
        template = self.env['hr.version'].create({'name': 'Template', 'private_city': 'A'})

        self.assertFalse(self._write_and_get_employee_msgs(template, {'private_city': 'B'}))
        self.assertFalse(self._write_and_get_employee_msgs(
            employee.version_id.with_context(skip_employee_tracking=True), {'private_city': 'B'}))
        msg = self._write_and_get_employee_msgs(employee, {'private_city': 'C'})
        self.assertEqual(len(msg), 1)
        self.assertTracking(msg, [('private_city', 'char', 'B', 'C')], strict=True)
