# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from contextlib import closing
from datetime import datetime

from freezegun import freeze_time

from odoo.tests import new_test_user, tagged
from odoo.tests.common import TransactionCase


@tagged('-at_install', 'post_install', 'work_entry_pipeline', 'time_rule_pipeline')
class TestTimeRuleAllocationLog(TransactionCase):
    """Allocation log creation, source routing, and reversal for attendance-side rules."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.calendar = cls.env['resource.calendar'].create({
            'name': '40h/week',
            'attendance_ids': [
                (0, 0, {'dayofweek': wd, 'hour_from': h, 'hour_to': h + 4})
                for wd in ['0', '1', '2', '3', '4']
                for h in [8, 13]
            ],
        })
        cls.env.company.resource_calendar_id = cls.calendar
        cls.att_type = cls.env.company._get_default_attendance_work_entry_type()
        cls.env.company.attendance_work_entry_type_id = cls.att_type
        cls.overtime_type = cls.env.ref('hr_work_entry.generic_work_entry_type_overtime')

        cls.env['hr.time.rule'].search([]).write({'active': False})

        # compensatory leave type used across tests
        cls.comp_type = cls.env['hr.work.entry.type'].create({
            'name': 'Compensatory Rest',
            'code': 'COMPLOG',
            'requires_allocation': True,
            'time_off_selectable': True,
            'leave_validation_type': 'no_validation',
        })

        cls.emp = cls._make_employee('Log Employee')

    # helpers
    @classmethod
    def _make_employee(cls, name):
        return cls.env['hr.employee'].create({
            'name': name,
            'tz': 'UTC',
            'attendance_based': False,
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'wage': 3000,
            'resource_calendar_id': cls.calendar.id,
        })

    def _make_rule(self, **kw):
        defaults = {
            'name': 'Test Rule',
            'calendar_source': 'employee',
            'quantity_period': 'day',
            'work_entry_type_id': self.overtime_type.id,
            'condition_work_entry_type_ids': [self.att_type.id],
            'leave_compensation_rate': 1.0,
            'allocation_type_id': self.comp_type.id,
        }
        defaults.update(kw)
        return self.env['hr.time.rule'].create(defaults)

    def _make_att(self, check_in, check_out):
        return self.env['hr.attendance'].create({
            'employee_id': self.emp.id,
            'check_in': check_in,
            'check_out': check_out,
        })

    def _alloc(self):
        return self.env['hr.leave.allocation'].sudo().search([
            ('employee_id', '=', self.emp.id),
            ('work_entry_type_id', '=', self.comp_type.id),
        ])

    def _logs(self):
        return self.env['hr.time.rule.allocation.log'].sudo().search([
            ('allocation_id', 'in', self._alloc().ids),
        ])

    # log source routing
    def test_log_source_inplace(self):
        """In-place case: source IS the overtime record -> log must reference the source att."""
        self._make_rule()
        # Saturday: 0h scheduled -> all 4h excess -> in-place (source becomes OT record)
        att = self._make_att(datetime(2022, 12, 10, 8), datetime(2022, 12, 10, 12))
        att.invalidate_recordset()

        # no child output: source was repurposed in-place
        self.assertFalse(att.overtime_attendance_ids,
                         "In-place scenario must not produce child output records")

        logs = self._logs()
        self.assertEqual(len(logs), 1, "Exactly one log entry expected")
        self.assertEqual(logs.res_model, 'hr.attendance')
        self.assertEqual(logs.res_id, att.id,
                         "Log source must point to the (in-place) source record itself")
        self.assertAlmostEqual(logs.days, 0.5, places=5,
                               msg="4h * 100% / 8h = 0.5 days")

    def test_log_source_subsequent_output(self):
        """Subsequent-output case: child att created -> log must reference the OUTPUT child, not source."""
        self._make_rule()
        # Monday 08:00-19:00: schedule is 08:00-17:00 (8h) -> engine sees 11h worked, 8h expected,
        # 3h excess (lunch gap 12:00-13:00 + post-17:00 both counted as excess).
        # Child att created for the excess portion; source trimmed to scheduled span.
        att = self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 19))
        att.invalidate_recordset()

        children = att.overtime_attendance_ids
        self.assertEqual(len(children), 1, "Subsequent case must produce one child output (prerequisite)")

        logs = self._logs()
        self.assertEqual(len(logs), 1, "Exactly one log entry expected")
        self.assertEqual(logs.res_model, 'hr.attendance')
        self.assertEqual(logs.res_id, children.id,
                         "Log source must point to the OUTPUT child, not the source att")
        self.assertAlmostEqual(logs.days, 3 / 8, places=5,
                               msg="3h excess (11h worked - 8h expected) * 100% / 8h = 0.375 days")

    def test_log_source_pponly(self):
        """PP-only rule (no output WET): no child att created -> log references the source."""
        self._make_rule(work_entry_type_id=False)
        # Saturday: 0h scheduled -> 4h excess, all pp-only (source annotated, no child)
        att = self._make_att(datetime(2022, 12, 10, 8), datetime(2022, 12, 10, 12))
        att.invalidate_recordset()
        self.assertFalse(att.overtime_attendance_ids, "PP-only must not create child records")

        logs = self._logs()
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs.res_id, att.id,
                         "PP-only log source must be the source attendance")

    def test_log_source_acc_displaced(self):
        """Acc-displaced credit: R1 tagged by R2 -> R1's credit log references the SOURCE."""
        # R1: allocate-only (no WET), Saturday, no threshold -> tags all Saturday time
        # R2: output WET, Saturday -> displaces R1 (R1 goes to acc)
        alloc_r1 = self.env['hr.work.entry.type'].create({
            'name': 'Acc R1', 'code': 'ACCR1',
            'requires_allocation': True, 'time_off_selectable': True,
            'leave_validation_type': 'no_validation',
        })
        ot_r2 = self.env['hr.work.entry.type'].create({
            'name': 'OT R2', 'code': 'OTR2LOG',
            'requires_allocation': False,
            'request_unit': 'hour',   # must match condition WET's unit (att_type is 'hour')
        })

        r1 = self.env['hr.time.rule'].create({
            'name': 'R1 Acc Alloc', 'sequence': 10,
            'work_entry_type_id': False,
            'leave_compensation_rate': 1.0, 'allocation_type_id': alloc_r1.id,
            'condition_work_entry_type_ids': [self.att_type.id],
            'apply_monday': False, 'apply_tuesday': False, 'apply_wednesday': False,
            'apply_thursday': False, 'apply_friday': False,
            'apply_saturday': True, 'apply_sunday': False,
        })
        r2 = self.env['hr.time.rule'].create({
            'name': 'R2 OT', 'sequence': 20,
            'work_entry_type_id': ot_r2.id,
            'leave_compensation_rate': 0.0,
            'condition_work_entry_type_ids': [self.att_type.id],
            'apply_monday': False, 'apply_tuesday': False, 'apply_wednesday': False,
            'apply_thursday': False, 'apply_friday': False,
            'apply_saturday': True, 'apply_sunday': False,
        })

        # Saturday 4h: R1 tags first, R2 displaces R1 -> R1 enters acc
        att = self._make_att(datetime(2022, 12, 10, 8), datetime(2022, 12, 10, 12))
        att.invalidate_recordset()

        log_r1 = self.env['hr.time.rule.allocation.log'].sudo().search([
            ('allocation_id.work_entry_type_id', '=', alloc_r1.id),
        ])
        self.assertEqual(len(log_r1), 1, "R1 acc credit must produce one log entry")
        self.assertEqual(log_r1.res_model, 'hr.attendance')
        self.assertEqual(log_r1.res_id, att.id,
                         "Acc-displaced credit must log against the SOURCE, not any output")
        self.assertAlmostEqual(log_r1.days, 0.5, places=5,
                               msg="4h * 100% / 8h = 0.5 days for acc-displaced R1")
        r1.unlink()
        r2.unlink()

    def test_rule_allocation_sends_no_email(self):
        """Overtime creating an allocation notifies neither the employee nor their approver."""
        self.emp.user_id = new_test_user(self.env, login='overtime_employee')
        self.emp.hr_responsible_id = new_test_user(self.env, login='overtime_approver', groups='hr_holidays.group_hr_holidays_manager')
        self.comp_type.allocation_validation_type = 'hr'
        self._make_rule()

        self._make_att(datetime(2022, 12, 10, 8), datetime(2022, 12, 10, 12))
        self.env.cr.precommit.run()

        allocation = self._alloc()
        self.assertEqual(allocation.state, 'validate')
        messages = self.env['mail.message'].search([('model', '=', allocation._name), ('res_id', '=', allocation.id)])
        self.assertTrue(messages)
        self.assertFalse(messages.notified_partner_ids)

    # reversal on output delete
    def test_output_unlink_reverses_allocation(self):
        """Deleting the output attendance child reverses its credited allocation days."""
        self._make_rule()
        # Monday 08:00-19:00 -> 3h excess (11h worked - 8h expected), child output created
        att = self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 19))
        att.invalidate_recordset()
        child = att.overtime_attendance_ids
        self.assertEqual(len(child), 1, "Prerequisite: subsequent output child must exist")

        alloc = self._alloc()
        self.assertAlmostEqual(alloc.number_of_days, 3 / 8, places=5,
                               msg="3h * 100% / 8h = 0.375d allocated before delete")

        child.unlink()

        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 0.0, places=5,
                               msg="Deleting the output child must reverse its allocation credit")
        self.assertFalse(self._logs(), "Log entries must be cleaned up after reversal")

    # reversal on source delete
    def test_source_unlink_inplace_reverses_allocation(self):
        """Deleting an in-place source (log against source) reverses its credit."""
        self._make_rule()
        # Saturday: in-place -> log against source
        att = self._make_att(datetime(2022, 12, 10, 8), datetime(2022, 12, 10, 12))
        alloc = self._alloc()
        self.assertAlmostEqual(alloc.number_of_days, 0.5, places=5,
                               msg="0.5d allocated before delete")

        att.unlink()

        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 0.0, places=5,
                               msg="Deleting in-place source must reverse its allocation credit")

    def test_source_unlink_does_not_reverse_output_logged_credit(self):
        """Deleting the SOURCE leaves output-logged credits intact (outputs remain valid).

        Design choice: when a source is deleted without cascading output deletion,
        the output records are still valid overtime records. Their allocation credits stay.
        """
        self._make_rule()
        # Monday 08:00-19:00 -> 3h excess (11h worked - 8h expected), child output created
        att = self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 19))
        att.invalidate_recordset()
        child = att.overtime_attendance_ids
        self.assertEqual(len(child), 1, "Prerequisite")

        expected_days = 3 / 8
        alloc = self._alloc()
        self.assertAlmostEqual(alloc.number_of_days, expected_days, places=5)

        # delete source (NOT output); output and its credit should survive
        att.with_context(skip_time_rules=True).unlink()

        alloc.invalidate_recordset()
        self.assertAlmostEqual(
            alloc.number_of_days, expected_days, places=5,
            msg="Output-logged credit must survive source deletion (output record still valid)",
        )
        self.assertTrue(self._logs(), "Log entry for output must still exist")

    # reversal on source write
    def test_source_write_reverses_inplace_credit(self):
        self._make_rule()
        # Saturday (in-place case): all 4h is overtime, no output children created.
        # Log is against the source itself; source credit = 0.5d.
        att = self._make_att(datetime(2022, 12, 10, 8), datetime(2022, 12, 10, 12))
        alloc = self._alloc()
        self.assertAlmostEqual(alloc.number_of_days, 0.5, places=5,
                               msg="Before write: 4h * 1.0 / 8h = 0.5d")
        self.assertFalse(att.overtime_attendance_ids,
                         "In-place case: no output children exist")

        # shorten check_out: source credit reversed -> allocation drops to 0
        att.write({'check_out': datetime(2022, 12, 10, 10)})

        alloc.invalidate_recordset()
        self.assertAlmostEqual(
            alloc.number_of_days, 0.0, places=5,
            msg="After write: source credit reversed; engine skips (WET mismatch) -> 0d",
        )

    def test_source_write_no_change_when_non_time_field(self):
        """Writing a non-time field must NOT trigger reversal (allocation stays)."""
        self._make_rule()
        att = self._make_att(datetime(2022, 12, 10, 8), datetime(2022, 12, 10, 12))
        alloc = self._alloc()
        days_before = alloc.number_of_days

        # write a non-time field
        att.write({'in_mode': 'kiosk'})

        alloc.invalidate_recordset()
        self.assertAlmostEqual(
            alloc.number_of_days, days_before, places=5,
            msg="Non-time-field write must not trigger reversal",
        )

    # multi-source selective reversal
    def test_two_sources_independent_reversal(self):
        """Two Saturday attendances both credit the same allocation; deleting one reverses only its share."""
        self._make_rule()
        att1 = self._make_att(datetime(2022, 12, 10, 8), datetime(2022, 12, 10, 12))   # 4h Sat
        self._make_att(datetime(2022, 12, 17, 8), datetime(2022, 12, 17, 16))  # 8h next Sat

        alloc = self._alloc()
        # 4h + 8h excess, all in-place -> 0.5d + 1.0d = 1.5d total
        self.assertAlmostEqual(alloc.number_of_days, 1.5, places=5,
                               msg="Both attendances must credit the same allocation")

        logs = self._logs()
        self.assertEqual(len(logs), 2, "One log entry per source attendance")

        att1.unlink()

        alloc.invalidate_recordset()
        self.assertAlmostEqual(
            alloc.number_of_days, 1.0, places=5,
            msg="Only att1's 0.5d must be reversed; att2's 1.0d stays",
        )

    # leave-source reversal
    def test_leave_source_refuse_reverses_allocation(self):
        """Refusing a source leave that had triggered allocation credits must reverse those credits."""
        leave_type = self.env['hr.work.entry.type'].create({
            'name': 'On Call', 'code': 'ONCALL',
            'time_off_selectable': True, 'requires_allocation': False,
            'leave_validation_type': 'no_validation',
        })
        leave_alloc_type = self.env['hr.work.entry.type'].create({
            'name': 'On Call Comp', 'code': 'ONCCMP',
            'requires_allocation': True, 'time_off_selectable': True,
            'leave_validation_type': 'no_validation',
        })
        # rule: when an on-call leave is created, allocate 100% compensation
        on_call_rule = self.env['hr.time.rule'].create({
            'name': 'On Call Compensation',
            'work_entry_type_id': False,
            'leave_compensation_rate': 1.0,
            'allocation_type_id': leave_alloc_type.id,
            'condition_work_entry_type_ids': [leave_type.id],
        })

        leave = self.env['hr.leave'].with_context(leave_fast_create=True, leave_skip_state_check=True).create({
            'employee_id': self.emp.id,
            'work_entry_type_id': leave_type.id,
            'date_from': datetime(2022, 12, 12, 8),
            'date_to': datetime(2022, 12, 12, 12),
            'state': 'validate',
        })

        alloc = self.env['hr.leave.allocation'].sudo().search([
            ('employee_id', '=', self.emp.id),
            ('work_entry_type_id', '=', leave_alloc_type.id),
        ])
        self.assertEqual(len(alloc), 1, "Allocation must be created after leave validation")
        days_before = alloc.number_of_days
        self.assertGreater(days_before, 0, "Allocation must have days > 0")

        leave.action_refuse()

        alloc.invalidate_recordset()
        self.assertAlmostEqual(
            alloc.number_of_days, 0.0, places=5,
            msg="Refusing the source leave must reverse the allocation credit",
        )
        on_call_rule.unlink()

    def _credits(self, employee):
        """Return the days allocated to ``employee``, by code of time type."""
        self.env.invalidate_all()
        days = defaultdict(float)
        for allocation in self.env['hr.leave.allocation'].sudo().search([('employee_id', '=', employee.id)]):
            days[allocation.work_entry_type_id.code] += allocation.number_of_days
        return {code: round(total, 5) for code, total in days.items() if round(total, 5)}

    def test_reevaluation_matches_first_evaluation(self):
        """Running the rules again, as is or on a changed day, gives the credits of a first evaluation.

        The credits only depend on the attendances of the day, not on how many times the rules ran.
        """
        Rule = self.env['hr.time.rule']
        WorkEntryType = self.env['hr.work.entry.type']
        second_type = WorkEntryType.create({'name': 'Second Time', 'code': 'SECLOG'})
        second_comp_type = WorkEntryType.create({
            'name': 'Second Rest',
            'code': 'SCOMPLOG',
            'requires_allocation': True,
            'time_off_selectable': True,
            'leave_validation_type': 'no_validation',
        })

        def make_credited_overtime_rule(sequence, allocation_type):
            # its output is overtime too, so it takes it again on each run
            Rule.create({
                'name': 'Credited Overtime Rule',
                'sequence': sequence,
                'working_hours_mode': 'day',
                'expected_hours': 0,
                'condition_work_entry_type_ids': [self.overtime_type.id],
                'work_entry_type_id': self.overtime_type.id,
                'leave_compensation_rate': 1.0,
                'allocation_type_id': allocation_type.id,
            })

        def make_second_time_rule(sequence, expected_hours, allocation_type=None):
            credit_vals = {'leave_compensation_rate': 1.0, 'allocation_type_id': allocation_type.id} if allocation_type else {}
            Rule.create({
                'name': 'Second Time Rule',
                'sequence': sequence,
                'working_hours_mode': 'day',
                'expected_hours': expected_hours,
                'condition_work_entry_type_ids': [self.overtime_type.id],
                'work_entry_type_id': second_type.id,
                **credit_vals,
            })

        def chained_rules():
            self._make_rule(sequence=10)
            # the overtime beyond 1h a day becomes second time, with a credit of its own
            make_second_time_rule(20, 1, second_comp_type)

        def rule_matching_its_output():
            # only the first hour of overtime a day is credited
            self._make_rule(sequence=10, allocation_type_id=False)
            make_second_time_rule(20, 1)
            make_credited_overtime_rule(30, self.comp_type)

        def rule_without_type_before_rule_matching_its_output():
            self._make_rule(sequence=10)
            Rule.create({
                'name': 'Rule Without Type',
                'sequence': 15,
                'working_hours_mode': 'day',
                'expected_hours': 0,
                'condition_work_entry_type_ids': [self.overtime_type.id],
                'leave_compensation_rate': 1.0,
                'allocation_type_id': second_comp_type.id,
            })
            make_credited_overtime_rule(20, second_comp_type)

        def later_rule_taking_over_rule_matching_its_output():
            self._make_rule(sequence=10, allocation_type_id=False)
            make_credited_overtime_rule(20, self.comp_type)
            # the overtime beyond 2h a day becomes second time
            make_second_time_rule(30, 2)

        rule_cases = {
            'chained rules': chained_rules,
            'rule matching its output': rule_matching_its_output,
            'rule without type before a rule matching its output': rule_without_type_before_rule_matching_its_output,
            'later rule taking over a rule matching its output': later_rule_taking_over_rule_matching_its_output,
        }
        # Monday: 11h worked for 8h expected, the overtime is cut from the attendance.
        # Saturday: no schedule, the attendance becomes the overtime.
        spans = [
            (datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 19)),
            (datetime(2022, 12, 10, 8), datetime(2022, 12, 10, 12)),
        ]
        earlier_spans = [
            (datetime(2022, 12, 12, 5), datetime(2022, 12, 12, 7)),
            (datetime(2022, 12, 10, 5), datetime(2022, 12, 10, 7)),
        ]

        def create_attendances(employee, attendance_spans):
            return self.env['hr.attendance'].create([
                {'employee_id': employee.id, 'check_in': check_in, 'check_out': check_out}
                for check_in, check_out in attendance_spans
            ])

        for rule_case, make_rules in rule_cases.items():
            for change in ('validation', 'earlier attendances'):
                with self.subTest(rules=rule_case, change=change), closing(self.env.cr.savepoint()):
                    make_rules()
                    attendances = create_attendances(self.emp, spans)
                    if change == 'validation':
                        attendances.action_validate()
                        final_spans = spans
                    else:
                        create_attendances(self.emp, earlier_spans)
                        final_spans = spans + earlier_spans

                    first_employee = self._make_employee('First Evaluation Employee')
                    create_attendances(first_employee, final_spans)
                    self.assertEqual(self._credits(self.emp), self._credits(first_employee))

    def _make_deficit_rule(self, undertime_type, **kw):
        defaults = {
            'name': 'Undertime Rule',
            'threshold_operator': 'less_than',
            'calendar_source': 'employee',
            'quantity_period': 'day',
            'work_entry_type_id': undertime_type.id,
            'condition_work_entry_type_ids': [self.att_type.id],
            'leave_compensation_rate': 1.0,
            'allocation_type_id': self.comp_type.id,
        }
        defaults.update(kw)
        return self.env['hr.time.rule'].create(defaults)

    def _make_deficit_allocation(self, days=2.0):
        alloc = self.env['hr.leave.allocation'].sudo().create({
            'employee_id': self.emp.id,
            'work_entry_type_id': self.comp_type.id,
            'number_of_days': days,
            'date_to': False,
        })
        alloc.action_approve()
        return alloc

    def test_deficit_output_log_keyed_to_output_record(self):
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMLOG',
            'requires_allocation': False,
        })
        self._make_deficit_rule(undertime_type)
        alloc = self._make_deficit_allocation(days=2.0)

        # Monday 08:00-14:00 (6h worked, 8h expected) -> 2h deficit
        # output attendance created for the missing 2h slot; allocation deducted 2/8 = 0.25d
        att = self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 14))
        att.invalidate_recordset()

        output = att.overtime_attendance_ids
        self.assertEqual(len(output), 1, "Deficit rule must create one output attendance")

        logs = self.env['hr.time.rule.allocation.log'].sudo().search([
            ('allocation_id', '=', alloc.id),
        ])
        self.assertEqual(len(logs), 1, "Exactly one log entry for the deficit output")
        self.assertEqual(logs.res_model, 'hr.attendance')
        self.assertEqual(logs.res_id, output.id,
                         "Deficit log source must point to the OUTPUT attendance, not the source")
        self.assertAlmostEqual(logs.days, -2 / 8, places=5,
                               msg="2h deficit * 100% / 8h = -0.25 days (deduction)")

    def test_deficit_output_unlink_restores_allocation(self):
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMREV',
            'requires_allocation': False,
        })
        self._make_deficit_rule(undertime_type)
        alloc = self._make_deficit_allocation(days=2.0)
        days_before = alloc.number_of_days  # 2.0

        # Monday 08:00-14:00 (6h worked, 8h expected) -> 2h deficit -> 0.25d deducted
        att = self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 14))
        att.invalidate_recordset()

        output = att.overtime_attendance_ids
        self.assertEqual(len(output), 1, "Prerequisite: deficit output must be created")

        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, days_before - 2 / 8, places=5,
                               msg="Allocation must be reduced by 0.25d after deficit output creation")

        # delete the output -> allocation must be restored
        output.unlink()

        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, days_before, places=5,
                               msg="Deleting the deficit output must restore the deducted days")
        logs = self.env['hr.time.rule.allocation.log'].sudo().search([
            ('allocation_id', '=', alloc.id),
        ])
        self.assertFalse(logs, "Log entry must be removed after reversal")

    def test_reevaluation_of_vanished_deficit(self):
        """Running the rules again on a day that has no deficit anymore reverses its deficit credit.

        Its outputs are marked for a review.
        """
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMVAN',
            'requires_allocation': False,
        })
        self._make_deficit_rule(undertime_type)
        alloc = self._make_deficit_allocation(days=2.0)
        # 4h worked for 8h expected
        self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 12))
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.5, places=5, msg="2 days - 4h / 8h")
        output = self.env['hr.attendance'].search([('work_entry_type_id', '=', undertime_type.id)])

        # a forgotten attendance completes the day
        self._make_att(datetime(2022, 12, 12, 3), datetime(2022, 12, 12, 7))
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 2.0, places=5, msg="No deficit anymore")
        self.assertTrue(output.source_stale, "No deficit anymore")

    def test_reevaluation_by_other_rules_keeps_deficit_credit(self):
        """Running other rules on a day keeps the deficit credit of a rule that does not run."""
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMWEEK',
            'requires_allocation': False,
        })
        self._make_deficit_rule(undertime_type)
        # a weekly rule with nothing to give on that week
        self.env['hr.time.rule'].create({
            'name': 'Weekly Overtime',
            'working_hours_mode': 'week',
            'expected_hours': 60,
            'work_entry_type_id': self.overtime_type.id,
            'condition_work_entry_type_ids': [self.att_type.id],
        })
        alloc = self._make_deficit_allocation(days=2.0)
        # Monday: 4h worked for 8h expected
        self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 12))
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.5, places=5, msg="2 days - 4h / 8h")

        # the weekly rules of the week starting on Monday 12 run on the next Monday, not the daily ones
        with freeze_time('2022-12-19'):
            self.env['hr.attendance']._cron_process_week_time_rules()
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.5, places=5, msg="The day still lacks 4h")

    def test_reevaluation_deducts_shrunk_deficit(self):
        """Running the rules again on a day that still has a deficit deducts the current deficit.

        An output covering more than the deficit is flagged for a review.
        """
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMSHRINK',
            'requires_allocation': False,
        })
        self._make_deficit_rule(undertime_type)
        alloc = self._make_deficit_allocation(days=2.0)
        # 4h worked for 8h expected
        self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 12))
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.5, places=5, msg="2 days - 4h / 8h")

        # one more hour worked on the same day
        self._make_att(datetime(2022, 12, 12, 7), datetime(2022, 12, 12, 8))
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.625, places=5, msg="2 days - 3h / 8h")
        output = self.env['hr.attendance'].search([('work_entry_type_id', '=', undertime_type.id)])
        self.assertTrue(output.source_stale, "The 4h output covers more than the 3h deficit")

    def test_reevaluation_deducts_grown_deficit(self):
        """Running the rules again on a day whose deficit grows places and deducts the new hours."""
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMGROW',
            'requires_allocation': False,
        })
        self._make_deficit_rule(undertime_type)
        alloc = self._make_deficit_allocation(days=2.0)
        # 4h worked for 8h expected
        att = self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 12))
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.5, places=5, msg="2 days - 4h / 8h")

        # the attendance ends one hour earlier
        att.check_out = datetime(2022, 12, 12, 11)
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.375, places=5, msg="2 days - 5h / 8h")
        outputs = self.env['hr.attendance'].search([('work_entry_type_id', '=', undertime_type.id)], order='check_in')
        self.assertEqual(
            [(o.check_in, o.check_out) for o in outputs],
            [
                (datetime(2022, 12, 12, 11), datetime(2022, 12, 12, 12)),
                (datetime(2022, 12, 12, 13), datetime(2022, 12, 12, 17)),
            ],
            "The new hour of the deficit gets its own output",
        )

    def test_reevaluation_keeps_credit_of_orphan_deficit_output(self):
        """Running the rules again keeps the credit of a deficit output whose source was deleted.

        Only the hours of the deficit it does not cover are deducted.
        """
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMORPHAN',
            'requires_allocation': False,
        })
        self._make_deficit_rule(undertime_type)
        alloc = self._make_deficit_allocation(days=2.0)
        # 6h worked for 8h expected, the 15:00-17:00 output comes from the second attendance
        _morning, afternoon = self.env['hr.attendance'].create([
            {'employee_id': self.emp.id, 'check_in': datetime(2022, 12, 12, 8), 'check_out': datetime(2022, 12, 12, 12)},
            {'employee_id': self.emp.id, 'check_in': datetime(2022, 12, 12, 13), 'check_out': datetime(2022, 12, 12, 15)},
        ])
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.75, places=5, msg="2 days - 2h / 8h")

        afternoon.unlink()
        # one more hour worked on the same day, 3h are missing
        self._make_att(datetime(2022, 12, 12, 6), datetime(2022, 12, 12, 7))
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.625, places=5, msg="2 days - 3h / 8h")

    def test_reevaluation_deducts_deficit_of_each_rule(self):
        """Running the rules again deducts the deficit of each rule.

        The outputs of another rule with the same work entry type don't cover it.
        """
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMSHARED',
            'requires_allocation': False,
        })
        self._make_deficit_rule(undertime_type, name='Morning Undertime', sequence=10, timing_start=0, timing_stop=12.5)
        self._make_deficit_rule(undertime_type, name='Afternoon Undertime', sequence=20, timing_start=12.5, timing_stop=24)
        alloc = self._make_deficit_allocation(days=2.0)
        # morning: 2h worked for 4h expected
        self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 10))
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.75, places=5, msg="2 days - 2h / 8h")

        # afternoon: 2h worked for 4h expected
        self._make_att(datetime(2022, 12, 12, 13), datetime(2022, 12, 12, 15))
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.5, places=5, msg="2 days - (2h + 2h) / 8h")
        outputs = self.env['hr.attendance'].search([('work_entry_type_id', '=', undertime_type.id)], order='check_in')
        self.assertEqual(
            [(o.check_in, o.check_out) for o in outputs],
            [
                (datetime(2022, 12, 12, 10), datetime(2022, 12, 12, 12)),
                (datetime(2022, 12, 12, 15), datetime(2022, 12, 12, 17)),
            ],
            "Each rule places its own deficit",
        )

    def test_reevaluation_places_deficit_after_occupied_hours(self):
        """The missing hours that other records occupy are placed after them, once.

        Running the rules again counts the output hours placed outside the deficit for its first
        missing hours.
        """
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMOCCUP',
            'requires_allocation': False,
        })
        other_type = self.env['hr.work.entry.type'].create({
            'name': 'Other Work', 'code': 'ULMOTHER',
            'requires_allocation': False,
        })
        self._make_deficit_rule(undertime_type)
        alloc = self._make_deficit_allocation(days=2.0)
        self.env['hr.attendance'].create({
            'employee_id': self.emp.id,
            'check_in': datetime(2022, 12, 12, 11),
            'check_out': datetime(2022, 12, 12, 13),
            'work_entry_type_id': other_type.id,
        })
        # 3h worked for 8h expected, the missing 11:00-12:00 hour is occupied
        att = self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 11))
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.375, places=5, msg="2 days - 5h / 8h")
        outputs = self.env['hr.attendance'].search([('work_entry_type_id', '=', undertime_type.id)], order='check_in')
        expected_spans = [
            (datetime(2022, 12, 12, 13), datetime(2022, 12, 12, 14)),
            (datetime(2022, 12, 12, 14), datetime(2022, 12, 12, 18)),
        ]
        self.assertEqual(
            [(o.check_in, o.check_out) for o in outputs], expected_spans,
            "The missing hours follow the occupied ones, without overlapping",
        )

        att.action_validate()
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.375, places=5, msg="The day has the same deficit")
        outputs = self.env['hr.attendance'].search([('work_entry_type_id', '=', undertime_type.id)], order='check_in')
        self.assertEqual(
            [(o.check_in, o.check_out) for o in outputs], expected_spans,
            "The existing outputs cover the deficit, no output is placed again",
        )

    def test_reevaluation_of_next_day_keeps_deficit_credit(self):
        """Running the rules on a day keeps the deficit credit of an output ending at its start."""
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMMIDNIGHT',
            'requires_allocation': False,
        })
        other_type = self.env['hr.work.entry.type'].create({
            'name': 'Other Work', 'code': 'ULMOTHERMID',
            'requires_allocation': False,
        })
        self._make_deficit_rule(undertime_type)
        alloc = self._make_deficit_allocation(days=2.0)
        self.env['hr.attendance'].create({
            'employee_id': self.emp.id,
            'check_in': datetime(2022, 12, 12, 13),
            'check_out': datetime(2022, 12, 12, 20),
            'work_entry_type_id': other_type.id,
        })
        # Monday: 4h worked for 8h expected, the missing hours are placed after the occupied ones
        self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 12))
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.5, places=5, msg="2 days - 4h / 8h")
        output = self.env['hr.attendance'].search([('work_entry_type_id', '=', undertime_type.id)])
        self.assertEqual((output.check_in, output.check_out), (datetime(2022, 12, 12, 20), datetime(2022, 12, 13)))

        # Tuesday: 8h worked for 8h expected
        self._make_att(datetime(2022, 12, 13, 8), datetime(2022, 12, 13, 17))
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.5, places=5, msg="Monday is not evaluated again")
        self.assertFalse(output.source_stale, "Monday is not evaluated again")

    def test_reevaluation_deducts_weekly_deficit(self):
        """Running a weekly deficit rule again on the same deficit keeps its deduction and outputs."""
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMWEEKLY',
            'requires_allocation': False,
        })
        self._make_deficit_rule(undertime_type, quantity_period='week', working_hours_mode='schedule_week')
        alloc = self._make_deficit_allocation(days=2.0)
        # Monday: 8h worked for 40h expected on the week
        self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 16))
        # the weekly rules of the week starting on Monday 12 run on the next Monday
        with freeze_time('2022-12-19'):
            self.env['hr.attendance']._cron_process_week_time_rules()
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, -2.0, places=5, msg="2 days - 32h / 8h")
        outputs = self.env['hr.attendance'].search([('work_entry_type_id', '=', undertime_type.id)])

        with freeze_time('2022-12-19'):
            self.env['hr.attendance']._cron_process_week_time_rules()
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, -2.0, places=5, msg="The week has the same deficit")
        self.assertEqual(
            self.env['hr.attendance'].search([('work_entry_type_id', '=', undertime_type.id)]), outputs,
            "The existing outputs cover the deficit, no output is placed again",
        )

    def test_reevaluation_keeps_credit_of_cut_overtime(self):
        """Running a weekly rule again keeps the credit of the overtime a daily rule cut from an attendance.

        The credit of the weekly rule without output type moves to the attendance ending last.
        """
        self._make_rule()
        self._make_rule(
            name='Weekly Undertime',
            threshold_operator='less_than',
            work_entry_type_id=False,
            quantity_period='week',
            working_hours_mode='schedule_week',
        )
        alloc = self._make_deficit_allocation(days=10.0)
        # Monday: 11h worked, the 3h of overtime are cut
        self._make_att(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 19))
        with freeze_time('2022-12-19'):
            self.env['hr.attendance']._cron_process_week_time_rules()
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 6.375, places=5, msg="10 days + 3h / 8h - 32h / 8h")

        # Tuesday: 4h worked, logged later
        self._make_att(datetime(2022, 12, 13, 8), datetime(2022, 12, 13, 12))
        with freeze_time('2022-12-19'):
            self.env['hr.attendance']._cron_process_week_time_rules()
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 6.875, places=5, msg="10 days + 3h / 8h - 28h / 8h")

    def test_reevaluation_of_weekly_rules_keeps_other_weeks(self):
        """Running weekly rules with different week starts only evaluates the weeks of each start.

        The deficit outputs of a week outside the evaluated range keep their credit and are not
        marked for a review.
        """
        monday_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMWEEKMON',
            'requires_allocation': False,
        })
        wednesday_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime', 'code': 'ULMWEEKWED',
            'requires_allocation': False,
        })
        self._make_deficit_rule(monday_type, quantity_period='week', working_hours_mode='schedule_week')
        self._make_deficit_rule(
            wednesday_type, quantity_period='week', working_hours_mode='schedule_week', week_start='2',
            allocation_type_id=False,
        )
        alloc = self._make_deficit_allocation(days=10.0)
        # Monday 5 to Friday 9: 20h worked for 40h expected on the week
        for day in range(5, 10):
            self._make_att(datetime(2022, 12, day, 8), datetime(2022, 12, day, 12))
        with freeze_time('2022-12-12'):
            self.env['hr.attendance']._cron_process_week_time_rules()
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 7.5, places=5, msg="10 days - 20h / 8h")
        outputs = self.env['hr.attendance'].search([('work_entry_type_id', '=', monday_type.id)])

        # a public holiday on Thursday 15 runs the rules on the weeks holding it
        self.env['resource.calendar.leaves'].create({
            'name': 'Public Holiday',
            'company_id': self.env.company.id,
            'date_from': datetime(2022, 12, 15),
            'date_to': datetime(2022, 12, 15, 23, 59),
        })
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 7.5, places=5, msg="The week of Monday 5 is unchanged")
        self.assertFalse(any(outputs.mapped('source_stale')), "The week of Monday 5 is unchanged")
