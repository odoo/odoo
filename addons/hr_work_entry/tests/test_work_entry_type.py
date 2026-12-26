# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import UTC, date, datetime

from lxml import etree

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase, tagged


@tagged('-at_install', 'post_install')
class TestWorkEntryType(TransactionCase):

    def test_default_country_is_current_company_country(self):
        country = self.env.ref('base.be')
        self.env.company.country_id = country

        work_entry_type = self.env['hr.work.entry.type'].create({
            'code': 'TEST_DEFAULT_COUNTRY',
            'name': 'Test default country',
        })

        self.assertEqual(work_entry_type.country_id, country)

    def test_generic_work_entry_types_copied_for_new_country(self):
        """A company of a country without localized time types gets its own copy of the generic
        attendance, out of contract and public holiday types, and nothing else."""
        country = self.env['res.country'].create({'name': 'Generic Time Type Land', 'code': 'XG'})
        self.env['res.company'].create({'name': 'XG Company', 'country_id': country.id})
        country_types = self.env['hr.work.entry.type'].search([('country_id', '=', country.id)])
        self.assertCountEqual(country_types.mapped('code'), ['002.00', '000.00', '006.00'])
        # a second company of the same country does not copy them again
        self.env['res.company'].create({'name': 'XG Company 2', 'country_id': country.id})
        self.assertEqual(self.env['hr.work.entry.type'].search_count([('country_id', '=', country.id)]), 3)

    def test_duplicate_work_entry_type_same_country(self):
        country_be = self.env.ref('base.be')
        self.env['hr.work.entry.type'].create({
            'code': 'test123',
            'name': "Test we type",
            'country_id': country_be.id,

        })
        with self.assertRaises(
            UserError,
            msg="It should not be possible to create two work entry types with the same code in the same country",
        ):
            self.env['hr.work.entry.type'].create({
                'code': 'test123',
                'name': "Test we type",
                'country_id': country_be.id,
            })

        with self.assertRaises(
            UserError,
            msg="It should not be possible to create two work entry types at the same time with the same code in the same country",
        ):
            self.env['hr.work.entry.type'].create([
                {
                    'code': 'test456',
                    'name': "Test we type",
                    'country_id': country_be.id,
                },
                {
                    'code': 'test456',
                    'name': "Test we type",
                    'country_id': country_be.id,
                },
            ])

    def test_duplicate_work_entry_type_all_countries(self):
        self.env['hr.work.entry.type'].create({
            'code': 'test123',
            'name': "Test we type",
            'country_id': False,
        })
        with self.assertRaises(
            UserError,
            msg="It should not be possible to create two work entry types with the same code for all countries",
        ):
            self.env['hr.work.entry.type'].create({
                'code': 'test123',
                'name': "Test we type",
                'country_id': False,
            })

        with self.assertRaises(
            UserError,
            msg="It should not be possible to create two work entry types at the same time with the same code for all countries",
        ):
            self.env['hr.work.entry.type'].create([
                {
                    'code': 'test456',
                    'name': "Test we type",
                    'country_id': False,
                },
                {
                    'code': 'test456',
                    'name': "Test we type",
                    'country_id': False,
                },
            ])

    def test_unique_work_entry_types(self):
        """
        No error should be raised if the work entry codes are unique per country_id
        """
        country_be = self.env.ref('base.be')
        country_us = self.env.ref('base.us')

        # creating them one by one. `self` should contain one record only
        self.env['hr.work.entry.type'].create({
            'code': 'test123',
            'name': "Test we type",
            'country_id': country_be.id,

        })
        self.env['hr.work.entry.type'].create({
            'code': 'test123',
            'name': "Test we type",
            'country_id': country_us.id,
        })

        # creating them in batch. `self` should have multiple records at once
        self.env['hr.work.entry.type'].create([
            {
                'code': 'test456',
                'name': "Test we type",
                'country_id': country_us.id,
            },
            {
                'code': 'test456',
                'name': "Test we type",
                'country_id': country_be.id,
            },
        ])

    def test_copy_work_entry_type_generates_unique_code(self):
        """
        Test that copying a work entry type generates a unique code automatically
        """
        country_us = self.env.ref('base.us')
        work_entry_us = self.env['hr.work.entry.type'].create({
            'code': "MYTEST",
            'name': "My Test",
            'country_id': country_us.id,
        })

        copies = work_entry_us.copy()
        self.assertNotEqual(copies.code, work_entry_us.code)
        self.assertTrue(copies.code.startswith("MYTEST_"))
        self.assertEqual(self.env['hr.work.entry.type'].search_count([('code', '=', copies.code)]), 1)

    def test_name_search_finds_by_name_or_code(self):
        """
        Search should match both the name and the payroll code
        """
        country_us = self.env.ref('base.us')
        absence_type = self.env['hr.work.entry.type'].create({
            'code': 'ABS',
            'name': 'Absence Type',
            'count_as': 'absence',
            'country_id': country_us.id,
        })
        working_type = self.env['hr.work.entry.type'].create({
            'code': 'WORK2',
            'name': 'Working Time',
            'count_as': 'working_time',
            'country_id': country_us.id,
        })

        names = self.env['hr.work.entry.type'].name_search('Absence')
        self.assertIn(absence_type.id, [result[0] for result in names])

        codes = self.env['hr.work.entry.type'].name_search('WORK2')
        self.assertIn(working_type.id, [result[0] for result in codes])

    def test_get_default_attendance_ids_transfers_work_entry_type(self):
        """ Calendar copies built from a company's calendar must carry over the
        attendances' work_entry_type_id, not just their hours. """
        company = self.add_company('base.test_company', {'name': 'Test Co', 'country_id': self.env.ref('base.be').id})
        work_entry_type = self.env['hr.work.entry.type'].create({
            'code': 'TESTATT',
            'name': 'Test Attendance',
            'country_id': company.country_id.id,
        })
        company.resource_calendar_id.attendance_ids.write({'work_entry_type_id': work_entry_type.id})

        new_calendar = self.env['resource.calendar'].create({
            'name': 'Copied Calendar',
            'company_id': company.id,
            'attendance_ids': self.env['resource.calendar']._get_default_attendance_ids(company),
        })
        self.assertTrue(new_calendar.attendance_ids)
        self.assertEqual(set(new_calendar.attendance_ids.mapped('work_entry_type_id')), {work_entry_type}, "All copied attendances should reference the source work_entry_type_id")

    def test_copy_work_entry_type_different_countries(self):
        """
        Test that copying work entry types with different countries generates unique codes
        """
        country_us = self.env.ref('base.us')
        country_be = self.env.ref('base.be')

        work_entry_us, work_entry_be = self.env['hr.work.entry.type'].create([
            {
                'code': "MYTEST",
                'name': "My Test US",
                'country_id': country_us.id,
            },
            {
                'code': "MYTEST",
                'name': "My Test BE",
                'country_id': country_be.id,
            }
        ])

        work_entry_us_copy = work_entry_us.copy()
        work_entry_be_copy = work_entry_be.copy()

        self.assertEqual(work_entry_us_copy.country_id, country_us)
        self.assertEqual(work_entry_be_copy.country_id, country_be)

        self.assertNotEqual(work_entry_us_copy.code, work_entry_us.code)
        self.assertNotEqual(work_entry_be_copy.code, work_entry_be.code)

        self.assertEqual(self.env['hr.work.entry.type'].search_count([('code', '=', work_entry_us_copy.code)]), 1)
        self.assertEqual(self.env['hr.work.entry.type'].search_count([('code', '=', work_entry_be_copy.code)]), 1)

    def test_time_rule_without_country_offers_active_company_types(self):
        country_be = self.env.ref('base.be')
        self.env.company.country_id = country_be
        generic_type = self.env['hr.work.entry.type'].create({'code': 'GENTEST', 'name': "Generic"})
        be_type = self.env['hr.work.entry.type'].create({'code': 'BETEST', 'name': "Belgian", 'country_id': country_be.id})
        rule = self.env['hr.time.rule'].create({
            'name': 'Shared rule',
            'company_id': False,
            'country_id': False,
            'condition_work_entry_type_ids': [(4, generic_type.id)],
        })
        self.assertFalse(rule.country_id)
        self.assertIn(be_type, rule.country_work_entry_type_ids,
            "A rule without company nor country should offer the time types of the active company's country")

    def test_schedule_time_type_domains(self):
        """ The time type dropdowns of the working schedules keep the country domain of the
        model, and the public holidays (absences) are not limited to working time types. """
        def view_domain(model, view_xmlid, view_type):
            arch = self.env[model].get_views([(self.env.ref(view_xmlid).id, view_type)])['views'][view_type]['arch']
            node = etree.fromstring(arch).xpath("//field[@name='work_entry_type_id']")[0]
            return node.get('domain') or self.env[model].fields_get(['work_entry_type_id'])['work_entry_type_id']['domain']

        for view_xmlid, view_type, country_field in [
            ('resource.view_resource_calendar_attendance_tree', 'list', 'parent.country_id'),
            ('resource.view_resource_calendar_attendance_form', 'form', 'allowed_work_entry_type_ids'),
            ('hr_work_entry.view_resource_calendar_multi_create_form', 'form', 'allowed_work_entry_type_ids'),
        ]:
            domain = view_domain('resource.calendar.attendance', view_xmlid, view_type)
            self.assertIn('resource_calendar_selectable', domain, view_xmlid)
            self.assertIn(country_field, domain, view_xmlid)

        for view_xmlid, view_type in [
            ('resource.resource_calendar_leave_tree', 'list'),
            ('resource.resource_calendar_leave_form', 'form'),
        ]:
            domain = view_domain('resource.calendar.leaves', view_xmlid, view_type)
            self.assertNotIn('resource_calendar_selectable', domain, view_xmlid)
            self.assertIn('allowed_work_entry_type_ids', domain, view_xmlid)

        company = self.env['res.company'].create({'name': 'BE Co', 'country_id': self.env.ref('base.be').id})
        calendar = self.env['resource.calendar'].create({'name': 'BE Calendar', 'company_id': company.id})
        public_holiday = self.env['resource.calendar.leaves'].create({
            'name': 'Public Holiday',
            'calendar_id': calendar.id,
            'company_id': company.id,
            'date_from': '2031-12-26 00:00:00',
            'date_to': '2031-12-26 23:59:59',
        })
        self.assertEqual(public_holiday.work_entry_type_id.code, '006.00')
        self.assertIn(public_holiday.work_entry_type_id, public_holiday.allowed_work_entry_type_ids)

    def _offered_time_types(self, attendance):
        """ The time types offered on an attendance, by the domains of its views. """
        offered_in_list = self.env['hr.work.entry.type'].search([
            ('resource_calendar_selectable', '=', True),
            ('country_id', '=', attendance.calendar_id.country_id.id),
        ])
        offered_in_form = attendance.allowed_work_entry_type_ids.filtered('resource_calendar_selectable')
        self.assertEqual(offered_in_list, offered_in_form)
        return offered_in_form

    def _create_country_time_types(self):
        country_be = self.env.ref('base.be')
        country_fr = self.env.ref('base.fr')
        generic_type, be_type, fr_type = self.env['hr.work.entry.type'].create([
            {'code': 'GENSCHED', 'name': "Generic", 'country_id': False},
            {'code': 'BESCHED', 'name': "Belgian", 'country_id': country_be.id},
            {'code': 'FRSCHED', 'name': "French", 'country_id': country_fr.id},
        ])
        return generic_type, be_type, fr_type

    def test_schedule_country_time_types_without_company(self):
        """ The time types offered on the attendances of a working schedule follow the country of
        the schedule, even when the schedule is not linked to a company. """
        country_be = self.env.ref('base.be')
        generic_type, be_type, fr_type = self._create_country_time_types()
        be_company = self.env['res.company'].create({'name': 'BE Co', 'country_id': country_be.id})

        be_calendar, generic_calendar, company_calendar = self.env['resource.calendar'].create([
            {'name': 'BE Calendar', 'company_id': False, 'country_id': country_be.id},
            {'name': 'Generic Calendar', 'company_id': False, 'country_id': False},
            {'name': 'BE Company Calendar', 'company_id': be_company.id},
        ])
        self.assertEqual(be_calendar.country_id, country_be)
        self.assertFalse(generic_calendar.country_id)

        be_allowed = self._offered_time_types(be_calendar.attendance_ids[:1])
        self.assertIn(be_type, be_allowed)
        self.assertNotIn(generic_type, be_allowed)
        self.assertNotIn(fr_type, be_allowed)
        self.assertFalse(be_allowed.filtered(lambda t: t.country_id != country_be))

        generic_allowed = self._offered_time_types(generic_calendar.attendance_ids[:1])
        self.assertIn(generic_type, generic_allowed)
        self.assertFalse(generic_allowed.country_id)

        company_allowed = self._offered_time_types(company_calendar.attendance_ids[:1])
        self.assertIn(be_type, company_allowed)
        self.assertNotIn(generic_type, company_allowed)

    def test_schedule_country_time_types_constraint(self):
        """ A working schedule without company accepts the time types of its own country only. """
        country_be = self.env.ref('base.be')
        generic_type, be_type, fr_type = self._create_country_time_types()
        be_calendar, generic_calendar = self.env['resource.calendar'].create([
            {'name': 'BE Calendar', 'company_id': False, 'country_id': country_be.id},
            {'name': 'Generic Calendar', 'company_id': False, 'country_id': False},
        ])

        be_calendar.attendance_ids[:1].work_entry_type_id = be_type
        self.assertEqual(be_calendar.attendance_ids[:1].work_entry_type_id, be_type)

        with self.assertRaises(ValidationError):
            be_calendar.attendance_ids[:1].work_entry_type_id = fr_type

        with self.assertRaises(ValidationError):
            generic_calendar.attendance_ids[:1].work_entry_type_id = be_type

        generic_calendar.attendance_ids[:1].work_entry_type_id = generic_type
        self.assertEqual(generic_calendar.attendance_ids[:1].work_entry_type_id, generic_type)

    def test_schedule_country_time_types_form(self):
        """ Setting the country of a working schedule without company updates the time types
        offered on its attendances while editing. """
        country_be = self.env.ref('base.be')
        _generic_type, be_type, _fr_type = self._create_country_time_types()
        with Form(self.env['resource.calendar']) as calendar_form:
            calendar_form.name = 'BE Calendar'
            calendar_form.company_id = self.env['res.company']
            calendar_form.country_id = country_be
            with calendar_form.attendance_ids.new() as attendance:
                attendance.dayofweek = '5'
                attendance.hour_from = 8
                attendance.hour_to = 12
                attendance.work_entry_type_id = be_type
        calendar = calendar_form.record
        self.assertEqual(calendar.country_id, country_be)
        self.assertIn(be_type, calendar.attendance_ids.work_entry_type_id)

    def test_schedule_country_public_holiday_type(self):
        """ The time type of a public holiday follows the country of its working schedule before
        the country of the current company. """
        country_be = self.env.ref('base.be')
        fr_company = self.env['res.company'].create({'name': 'FR Co', 'country_id': self.env.ref('base.fr').id})
        be_company = self.env['res.company'].create({'name': 'BE Co', 'country_id': country_be.id})
        be_calendar = self.env['resource.calendar'].create({
            'name': 'BE Calendar', 'company_id': False, 'country_id': country_be.id,
        })

        Leaves = self.env['resource.calendar.leaves'].with_company(fr_company)
        public_holiday = Leaves.create({
            'name': 'Public Holiday',
            'calendar_id': be_calendar.id,
            'company_id': False,
            'date_from': '2031-12-26 00:00:00',
            'date_to': '2031-12-26 23:59:59',
        })
        self.assertEqual(public_holiday.work_entry_type_id.code, '006.00')
        self.assertEqual(public_holiday.work_entry_type_id.country_id, country_be)
        self.assertTrue(public_holiday.allowed_work_entry_type_ids)
        self.assertFalse(public_holiday.allowed_work_entry_type_ids.filtered(lambda t: t.country_id != country_be))

        company_holiday = Leaves.create({
            'name': 'Company Public Holiday',
            'calendar_id': False,
            'company_id': be_company.id,
            'date_from': '2031-12-25 00:00:00',
            'date_to': '2031-12-25 23:59:59',
        })
        self.assertEqual(company_holiday.work_entry_type_id.code, '006.00')
        self.assertEqual(company_holiday.work_entry_type_id.country_id, country_be)

    def test_absence_attendances_are_not_work_intervals(self):
        """The attendances whose work entry type counts as absence are removed from the work
        intervals, like leaves, unless the leaves are not computed. On a duration-based day, the
        other attendances keep the hours they have in the schedule (and in the work entries)."""
        absence_type = self.env['hr.work.entry.type'].create({
            'name': 'Credit time', 'code': 'ABSTEST100', 'count_as': 'absence',
        })
        fixed, duration_based = self.env['resource.calendar'].create([{
            'name': 'Monday with an absence morning',
            'attendance_ids': [Command.clear(),
                Command.create({'dayofweek': '0', 'hour_from': 8, 'hour_to': 12, 'work_entry_type_id': absence_type.id}),
                Command.create({'dayofweek': '0', 'hour_from': 13, 'hour_to': 17}),
            ],
        }, {
            'name': 'Monday duration-based with an absence afternoon',
            'attendance_ids': [Command.clear(),
                Command.create({'dayofweek': '0', 'duration_hours': 4}),
                Command.create({'dayofweek': '0', 'duration_hours': 4, 'work_entry_type_id': absence_type.id}),
            ],
        }])
        employees = self.env['hr.employee'].create([{
            'name': calendar.name,
            'tz': 'UTC',
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
            'resource_calendar_id': calendar.id,
        } for calendar in (fixed, duration_based)])
        monday, tuesday = datetime(2026, 1, 5, tzinfo=UTC), datetime(2026, 1, 6, tzinfo=UTC)
        for employee, work_hours, schedule_hours in (
            (employees[0], [(13, 17)], [(8, 12), (13, 17)]),
            # the 8 hours of the day are placed around noon, the absence attendance included
            (employees[1], [(8, 12)], [(8, 12), (12, 16)]),
        ):
            for compute_leaves, hours in ((True, work_hours), (False, schedule_hours)):
                with self.subTest(calendar=employee.name, compute_leaves=compute_leaves):
                    intervals = employee._work_intervals(monday, tuesday, compute_leaves=compute_leaves)[employee]
                    self.assertEqual([(start, stop) for start, stop, _attendance in intervals], [
                        (monday.replace(hour=hour_from), monday.replace(hour=hour_to)) for hour_from, hour_to in hours
                    ])
        employee = employees[0]

        # the work entry type of the attendances is restricted to HR users, not their work intervals
        user = self.env['res.users'].create({
            'name': 'Not an HR user',
            'login': 'not_hr_user',
            'group_ids': [Command.set(self.env.ref('base.group_user').ids)],
        })
        resource = employee.resource_id.with_user(user)
        intervals = resource._work_intervals(monday, tuesday)[resource]
        self.assertEqual([(start, stop) for start, stop, _attendance in intervals], [
            (monday.replace(hour=13), monday.replace(hour=17)),
        ])

    def test_absence_attendance_in_available_duration_based_day(self):
        """With ``availability``, a duration-based day is a single interval: it stays a work
        interval when one of its attendances is worked, even after an absence one, and it is
        removed when all of them count as absence."""
        absence_type = self.env['hr.work.entry.type'].create({
            'name': 'Credit time', 'code': 'ABSTEST100', 'count_as': 'absence',
        })
        employee = self.env['hr.employee'].create({
            'name': 'Duration-based employee',
            'tz': 'UTC',
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
            'resource_calendar_id': self.env['resource.calendar'].create({
                'name': 'Monday half worked, Tuesday absent',
                'attendance_ids': [Command.clear(),
                    Command.create({'dayofweek': '0', 'duration_hours': 4, 'work_entry_type_id': absence_type.id}),
                    Command.create({'dayofweek': '0', 'duration_hours': 4}),
                    Command.create({'dayofweek': '1', 'duration_hours': 8, 'work_entry_type_id': absence_type.id}),
                ],
            }).id,
        })
        monday, tuesday, wednesday = (datetime(2026, 1, day, tzinfo=UTC) for day in (5, 6, 7))
        intervals = employee._work_intervals(monday, wednesday, availability=True)[employee]
        self.assertEqual([(start, stop) for start, stop, _attendance in intervals], [(monday, tuesday)])

    def test_flexible_work_intervals_with_absence_attendances(self):
        """Leaving the absence attendances out of the work intervals keeps the made-up attendances
        of the flexible calendars, which have no work entry type."""
        flexible, fully_flexible = self.env['resource.calendar'].create([{
            'name': 'Flexible 8h/day',
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 40,
            'hours_per_day': 8,
        }, {
            'name': 'Fully flexible',
            'calendar_type': 'undefined',
            'attendance_ids': [],
        }])
        monday, tuesday = datetime(2026, 1, 5, tzinfo=UTC), datetime(2026, 1, 6, tzinfo=UTC)
        flex_emp, fully_flex_emp = self.env['hr.employee'].create([{
            'name': 'Flex',
            'tz': 'UTC',
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
            'resource_calendar_id': flexible.id,
        }, {
            'name': 'Fully Flex',
            'tz': 'UTC',
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
            'resource_calendar_id': fully_flexible.id,
        }])
        intervals = (flex_emp | fully_flex_emp)._work_intervals(monday, tuesday)
        self.assertEqual(
            [(start, stop) for start, stop, _attendance in intervals[flex_emp]],
            [(monday.replace(hour=8), monday.replace(hour=16))])
        self.assertEqual(
            [(start, stop) for start, stop, _attendance in intervals[fully_flex_emp]],
            [(monday, tuesday)])
